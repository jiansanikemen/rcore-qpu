#!/usr/bin/env python3
"""Validate real guest serial replay and summarize measured policy pairs."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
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


def open_serial(path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return path.open(encoding="utf-8", errors="replace")


def read_manifest(path):
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8-sig") as stream:
            return json.load(stream)
    return read_json(path)


def serial_rows(stream):
    for line in stream:
        fields = line.strip().split()
        if fields and fields[0].startswith("QPB_"):
            yield fields[0], fields[1:]


def reports(raw, manifest, environment, out, pool=None):
    traces = {}
    for row in manifest["traces"]:
        trace = Trace(row["config"], [Job(**job) for job in row["jobs"]])
        traces[trace.digest()] = trace

    with open_serial(raw) as stream:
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
            if pool is not None:
                pool.add(run)
            with gzip.open(out / f"{session_id:04}.jsonl.gz", "wt", encoding="utf-8") as output:
                for event in events:
                    print(json.dumps(event, separators=(",", ":")), file=output)
            yield summary, diagnostic

        require(take("QPB_PASSED") == [str(len(manifest["sessions"]))], "incomplete replay")
        require(next(serial, None) is None, "unexpected extra benchmark output")
        with open_serial(raw) as exit_stream:
            require(any("Idle process exit with exit_code 0" in line for line in exit_stream),
                    "guest did not exit successfully")


class PooledTails:
    """Empirical tails of completed measurement-window arrivals across seeds."""

    def __init__(self):
        self.values = defaultdict(lambda: defaultdict(list))
        self.seeds = defaultdict(set)

    def add(self, run):
        cfg = run.trace.config
        start = run.host_tick(cfg["start"])
        end = run.host_tick(cfg["end"])
        scale = run.header["units_per_tick"]
        context = dict(config={k: v for k, v in cfg.items() if k != "seed"},
                       source=run.header["source"], policy=run.policy.label,
                       clock={k: run.header[k] for k in ("host_hz", "device_hz", "units_per_tick")},
                       environment=run.header.get("environment"))
        key = json.dumps(context, sort_keys=True)
        self.seeds[key].add(cfg["seed"])
        values = self.values[key]
        for row in run.observations.values():
            if (row.job.kind == "placeholder" or row.outcome != "complete" or
                    not start <= row.arrival < end):
                continue
            wait = (row.dispatch - row.arrival) / scale
            turnaround = (row.terminal - row.arrival) / scale
            user_latency = (row.reaped - row.arrival) / scale
            for group in ("workload", row.job.kind):
                values[group, "wait"].append(wait)
                values[group, "turnaround"].append(turnaround)
                values[group, "user_latency"].append(user_latency)
                values[group, "slowdown"].append(turnaround / row.job.actual_ticks)

    def summarize(self):
        result = []
        for key, values in sorted(self.values.items()):
            groups = defaultdict(dict)
            for (group, metric), samples in values.items():
                groups[group][metric] = distribution(samples)
            result.append(dict(**json.loads(key), seeds=sorted(self.seeds[key]), groups=groups))
        return result


def table_row(summary):
    cfg = summary["config"]
    data = dict(session=summary["guest"]["session"], policy=summary["policy"], clean=summary["clean"])
    if "boot" in summary["guest"]:
        data["boot"] = summary["guest"]["boot"]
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


def analyze(raw, manifest, out, environment, additional=()):
    out.mkdir(parents=True, exist_ok=False)
    results = []
    pool = PooledTails()
    sessions = set()
    for index, (capture, input_manifest) in enumerate([(raw, manifest), *additional], 1):
        loaded = read_manifest(input_manifest)
        for session in loaded["sessions"]:
            key = (session["trace"], session["policy"], session["threshold"])
            require(key not in sessions, "repeated trace and policy in analysis inputs")
            sessions.add(key)
        output = out
        if additional:
            output = out / f"boot-{index:02}"
            output.mkdir()
        for summary, diagnostic in reports(capture, loaded, environment, output, pool):
            if additional:
                diagnostic["boot"] = index
            results.append((summary, diagnostic))
    summaries = [row for row, _ in results if row is not None]
    diagnostics = [diagnostic for _, diagnostic in results]
    write_json(out / "diagnostics.json", diagnostics)
    write_json(out / "summaries.json", summaries)
    write_json(out / "paired.json", pair(summaries))
    write_json(out / "pooled-tails.json", pool.summarize())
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
    parser.add_argument("--additional", action="append", nargs=2, type=Path, default=[],
                        metavar=("RAW", "MANIFEST"))
    args = parser.parse_args()
    analyze(args.raw, args.manifest, args.out, args.environment, args.additional)
