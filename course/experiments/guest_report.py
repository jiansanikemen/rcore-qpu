#!/usr/bin/env python3
"""Validate real guest serial replay and summarize measured policy pairs."""

from argparse import ArgumentParser
from collections import Counter
import csv
import gzip
import json
from pathlib import Path

from experiment import read_json, write_json
from guest_prepare import POLICIES
from logs import check, kernel_event
from metrics import distribution, pair, summarize
from model import Job, Trace, require

U64_MASK = (1 << 64) - 1


def serial_rows(stream):
    for line in stream:
        fields = line.strip().split()
        if fields and fields[0].startswith("QPB_"):
            yield fields[0], fields[1:]


def reports(raw, manifest, environment, out):
    traces = {}
    for row in manifest["traces"]:
        trace = Trace(row["config"], [Job(**job) for job in row["jobs"]])
        traces[trace.digest()] = trace

    with raw.open(encoding="utf-8", errors="replace") as stream:
        serial = serial_rows(stream)

        def take(key):
            label, fields = next(serial, (None, []))
            require(label == key, f"expected {key}, got {label}")
            return fields

        host_hz, device_hz = map(int, take("QPB_CLOCK"))
        for session_id, session in enumerate(manifest["sessions"], 1):
            trace = traces[session["trace"]]
            observed_id, policy, origin, threshold, scale = map(int, take("QPB_CASE"))
            require(observed_id == session_id and POLICIES.index(session["policy"]) == policy
                    and threshold == session["threshold"] * scale
                    and scale > 0 and scale * device_hz == host_hz, "session metadata mismatch")
            require(take("QPB_TRACE") == [session["trace"]], "guest tape digest mismatch")
            start, busy_start, end, busy_end = map(int, take("QPB_WINDOW"))
            attempts, total_busy, irqs, resets = map(int, take("QPB_COUNTER"))
            events = [dict(event="header", version=1, source="qemu", trace=trace.digest(),
                           policy=dict(name=session["policy"], threshold=threshold), origin=origin,
                           units_per_tick=scale, host_hz=host_hz, device_hz=device_hz,
                           environment=environment)]

            while True:
                event_fields = tuple(map(int, take("QPB_EVT")))
                event = kernel_event(*event_fields)
                events.append(event)
                if event["event"] == "end":
                    require(event_fields[-1] == total_busy, "inconsistent full-session BUSY")
                    break
            require(take("QPB_DONE") == [str(session_id)], "invalid session terminator")

            footer = events[-1]
            counts = Counter(e["event"] for e in events)
            diagnostic = dict(session=session_id, trace=trace.digest(), attempts=attempts,
                              total_busy=total_busy, irqs=irqs, resets=resets,
                              overflow=footer["overflow"])
            if footer["overflow"]:
                yield None, diagnostic
                continue
            require(attempts == counts["accept"] + counts["reject"], "lost submission outcomes")
            offered = {e["id"] for e in events if e["event"] in ("accept", "reject")}
            missed = sorted({j.id for j in trace.jobs} - offered)
            cfg = trace.config
            planned_start = origin + cfg["start"] * scale
            planned_end = origin + cfg["end"] * scale
            require(start <= origin if cfg["start"] == 0 else start >= planned_start,
                    "invalid first BUSY sample")
            # With zero warmup, the pre-release snapshot holds until the first
            # permitted submission. For online warmup use the actual sample time.
            effective_start = max(start, planned_start)
            diagnostic.update(missed=missed, busy_sample_before=start,
                              busy_start_delta_us=(effective_start - planned_start) / scale,
                              busy_end_delta_us=(end - planned_end) / scale)
            footer.update(missed_ids=missed, busy_window=[effective_start, end],
                          busy_cycles=(busy_end - busy_start) & U64_MASK)
            run = check(trace, events)
            require(counts["accept"] == counts["reap"], "guest did not drain and reap")
            require(counts["complete"] <= irqs <= counts["complete"] + counts["fail"],
                    "QPU result and completion IRQ counts disagree")
            if not counts["fail"] and resets == 0:
                expected_busy = sum(row.job.actual_ticks for row in run.observations.values()
                                    if row.outcome == "complete")
                require(total_busy == expected_busy, "completed service and BUSY counter disagree")

            rows = run.observations.values()
            planned_ids = {r.job.id for r in rows if cfg["start"] <= r.job.planned < cfg["end"]}
            admitted_ids = {r.job.id for r in rows if r.arrival is not None
                            and planned_start <= r.arrival < planned_end}
            diagnostic.update(
                cohort_symmetric_difference=len(planned_ids ^ admitted_ids),
                late_offers=sum(r.offered is not None and r.offered >= planned_end for r in rows),
                all_arrival_lag_us=distribution((r.offered - run.host_tick(r.job.planned)) / scale
                                                for r in rows if r.offered is not None),
                offered_by_class=dict(Counter(r.job.kind for r in rows if r.offered is not None)),
                rejected_by_class=dict(Counter(r.job.kind for r in rows if r.outcome == "rejected")),
                missed_by_class=dict(Counter(r.job.kind for r in rows if r.job.id in missed)),
                admitted_by_class=dict(Counter(r.job.kind for r in rows if r.arrival is not None)),
                finished_by_class=dict(Counter(r.job.kind for r in rows if r.outcome == "complete")),
            )
            summary = summarize(run)
            summary["clean"] = summary["clean"] and planned_ids == admitted_ids and resets == 0
            summary["guest"] = diagnostic
            with gzip.open(out / f"{session_id:04}.jsonl.gz", "wt", encoding="utf-8") as output:
                for event in events:
                    print(json.dumps(event, separators=(",", ":")), file=output)
            yield summary, diagnostic

        require(take("QPB_PASSED") == [str(len(manifest["sessions"]))], "incomplete replay")
        require(next(serial, None) is None, "unexpected extra benchmark output")
        require(any("Idle process exit with exit_code 0" in line for line in
                    raw.read_text(encoding="utf-8", errors="replace").splitlines()),
                "guest did not exit successfully")


def table_row(summary):
    cfg = summary["config"]
    data = dict(session=summary["guest"]["session"], policy=summary["policy"], clean=summary["clean"])
    for key in ("case", "seed", "rho", "long_pct", "error", "owners", "burst", "divisor"):
        data[key] = cfg[key]
    for key in ("throughput", "utilization", "busy_cycles"):
        data[key] = summary[key]
    for key in ("late_offers", "cohort_symmetric_difference", "busy_start_delta_us", "busy_end_delta_us"):
        data[key] = summary["guest"][key]
    data["arrival_lag_p99_us"] = summary["guest"]["all_arrival_lag_us"]["p99"]
    for key in ("short", "long", "placeholder"):
        row = summary["groups"][key]
        for field in ("planned", "submitted", "accepted", "rejected", "completed_after_drain",
                      "unfinished_at_end", "unresolved_after_drain", "wait_at_least_limit_at_end_rate"):
            data[f"{key}_{field}"] = row[field]
        for kind in ("wait", "turnaround", "user_latency", "slowdown"):
            for stat in ("mean", "p95", "p99", "max"):
                data[f"{key}_{kind}_{stat}"] = row[kind][stat]
    for kind in ("submit_ticks", "select_ticks", "isr_ticks"):
        data[f"{kind}_p95_us"] = summary["overhead"][kind]["p95"]
    return data


def analyze(raw, manifest, out, environment):
    out.mkdir(parents=True, exist_ok=False)
    results = list(reports(raw, read_json(manifest), environment, out))
    summaries = [row for row, _ in results if row is not None]
    diagnostics = [diagnostic for _, diagnostic in results]
    write_json(out / "diagnostics.json", diagnostics)
    write_json(out / "summaries.json", summaries)
    write_json(out / "paired.json", pair(summaries))
    if summaries:
        first = table_row(summaries[0])
        with (out / "sessions.csv").open("x", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=first)
            writer.writeheader()
            writer.writerows(map(table_row, summaries))
    print(f"validated {len(summaries)} real guest runs; excluded {len(results) - len(summaries)} overflows")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--environment", required=True)
    args = parser.parse_args()
    analyze(args.raw, args.manifest, args.out, args.environment)
