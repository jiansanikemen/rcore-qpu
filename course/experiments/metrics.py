"""Window, drain and seed-paired summaries for validated event streams."""
from collections import defaultdict
import json
from math import ceil, sqrt
from statistics import mean, stdev

from model import require


def distribution(values):
    ordered = sorted(values)
    count = len(ordered)
    def percentile(fraction):
        return ordered[ceil(fraction * count) - 1] if count else None

    return dict(n=count, mean=mean(ordered) if count else None,
                p95=percentile(0.95), p99=percentile(0.99),
                max=ordered[-1] if count else None)


def fraction(numerator, denominator):
    return numerator / denominator if denominator else None


def summarize(run):
    cfg, header = run.trace.config, run.header
    start, end = (run.host_tick(cfg[k]) for k in ("start", "end"))
    scale = header["units_per_tick"]
    horizon = run.footer["t"]
    limit = cfg["wait_limit"] * scale
    records = list(run.observations.values())
    busy_cycles = run.footer.get("busy_cycles")
    busy_seconds = busy_cycles / header["device_hz"] if busy_cycles is not None else None
    seconds = (end - start) / header["host_hz"]
    busy_start, busy_end = run.footer.get("busy_window", (start, end))
    busy_window_seconds = (busy_end - busy_start) / header["host_hz"]

    def in_window(time):
        return time is not None and start <= time < end

    def unfinished(row):
        return row.terminal is None or row.terminal >= end

    def group(kind):
        subset = [r for r in records if kind == "all" or r.job.kind == kind
                  or (kind == "workload" and r.job.kind != "placeholder")]
        offered = [r for r in subset if in_window(r.offered)]
        rejected = [r for r in offered if r.outcome == "rejected"]
        accepted = [r for r in subset if in_window(r.arrival)]
        completed = [r for r in accepted if r.outcome == "complete"]
        pending = [r for r in accepted if unfinished(r)]
        # A pending job may have unknown final wait. Observe it through the deadline.
        def observed_wait(row, cutoff):
            exits = [t for t in (row.dispatch, row.terminal, cutoff) if t is not None]
            return min(exits) - row.arrival

        return dict(
            planned=sum(cfg["start"] <= r.job.planned < cfg["end"] for r in subset),
            submitted=len(offered),
            acceptance_lag=distribution((r.offered - run.host_tick(r.job.planned)) / scale
                                        for r in offered),
            accepted=len(accepted), rejected=len(rejected),
            rejection_reasons={reason: sum(r.reason == reason for r in rejected)
                               for reason in sorted({r.reason for r in rejected})},
            reject_rate=fraction(len(rejected), len(offered)),
            completed_in_window=sum(r.outcome == "complete" and in_window(r.terminal)
                                    for r in subset),
            cohort_completed_in_window=sum(in_window(r.terminal) for r in completed),
            completed_after_drain=len(completed),
            failed_after_drain=sum(r.outcome == "fail" for r in accepted),
            unresolved_after_drain=sum(r.terminal is None for r in accepted),
            unfinished_at_end=len(pending),
            unfinished_rate=fraction(len(pending), len(accepted)),
            backlog_at_end=sum(r.arrival is not None and r.arrival < end and unfinished(r)
                               for r in subset),
            waiting_at_end=sum(r.dispatch is None or r.dispatch >= end for r in pending),
            wait=distribution((r.dispatch - r.arrival) / scale for r in accepted
                              if r.dispatch is not None),
            wait_at_end=distribution(observed_wait(r, end) / scale for r in accepted),
            wait_at_least_limit_at_end_rate=fraction(
                sum(observed_wait(r, end) >= limit for r in accepted), len(accepted)),
            wait_at_least_limit_observed_rate=fraction(
                sum(observed_wait(r, horizon) >= limit for r in accepted), len(accepted)),
            turnaround=distribution((r.terminal - r.arrival) / scale for r in completed),
            user_latency=distribution((r.reaped - r.arrival) / scale
                                      for r in completed if r.reaped is not None),
            slowdown=distribution((r.terminal - r.arrival) / (scale * r.job.actual_ticks)
                                  for r in completed),
        )

    groups = {kind: group(kind) for kind in ("all", "short", "long", "placeholder")}
    overhead = {}
    for key, timestamp in (("submit_ticks", "offered"), ("select_ticks", "dispatch"),
                           ("isr_ticks", "terminal"), ("notify_ticks", "terminal")):
        overhead[key] = distribution(row.costs[key] / scale for row in records
                                     if key in row.costs and in_window(getattr(row, timestamp)))
    poll_ticks = run.footer.get("cpu_poll_ticks")
    # Placeholders remain visible in traffic/device counters and get their own group.
    return dict(
        source=header["source"], trace=header["trace"], policy=run.policy.label,
        config=cfg, clock={key: header[key] for key in ("host_hz", "device_hz", "units_per_tick")},
        environment=header.get("environment"), overflow=run.footer["overflow"],
        window_seconds=seconds, busy_cycles=busy_cycles,
        utilization=busy_seconds / busy_window_seconds if busy_seconds is not None else None,
        throughput=groups["all"]["completed_in_window"] / seconds,
        throughput_per_tick=groups["all"]["completed_in_window"] / (cfg["end"] - cfg["start"]),
        groups=groups, workload=group("workload"), overhead=overhead,
        cpu_poll_fraction=poll_ticks / (end - start) if poll_ticks is not None else None,
        clean=all(r.outcome == "complete" for r in records),
    )


# Two-sided 95% Student t critical values, df 1–30. Above 30 use df=30
# for a slightly conservative interval instead of adding a SciPy dependency.
T95 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262,
       2.228, 2.201, 2.179, 2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093,
       2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042)


def interval(values):
    n = len(values)
    if n == 0:
        return dict(n=0, mean=None, sd=None, ci95=None)
    center = mean(values)
    if n == 1:
        return dict(n=1, mean=center, sd=None, ci95=None)
    sd = stdev(values)
    margin = T95[min(n-1, len(T95))-1] * sd / sqrt(n)
    return dict(n=n, mean=center, sd=sd, ci95=[center - margin, center + margin])


def report_values(row):
    values = {k: row[k] for k in ("throughput_per_tick", "utilization", "cpu_poll_fraction")}
    for name, data in row["overhead"].items():
        for stat in ("mean", "p95", "p99", "max"):
            values[f"overhead.{name}.{stat}"] = data[stat]
    for kind in ("workload", "short", "long"):
        group = row["workload"] if kind == "workload" else row["groups"][kind]
        for name in ("accepted", "rejected", "reject_rate", "completed_in_window",
                     "completed_after_drain", "failed_after_drain", "unresolved_after_drain",
                     "unfinished_at_end", "unfinished_rate", "wait_at_least_limit_observed_rate"):
            values[f"{kind}.{name}"] = group[name]
        for name in ("wait", "wait_at_end", "turnaround", "user_latency", "slowdown"):
            for stat in ("mean", "p95", "p99", "max"):
                values[f"{kind}.{name}.{stat}"] = group[name][stat]
    return values


def pair(summaries):
    configs = defaultdict(dict)
    for row in summaries:
        require(row["overflow"] == 0, "exclude overflow runs before pairing")
        cfg = {k: v for k, v in row["config"].items() if k != "seed"}
        context = dict(config=cfg, source=row["source"], clock=row["clock"],
                       environment=row.get("environment"))
        seeds = configs[json.dumps(context, sort_keys=True)]
        seed = row["config"]["seed"]
        policies = seeds.setdefault(seed, {})
        require(row["policy"] not in policies, "duplicate policy run for seed")
        require(all(other["trace"] == row["trace"] for other in policies.values()),
                f"trace mismatch for seed {seed}")
        policies[row["policy"]] = row

    result = []
    for context, seeds in sorted(configs.items()):
        labels = sorted({label for policies in seeds.values() for label in policies})
        samples = {label: sum(policies[label]["workload"]["completed_after_drain"]
                              for policies in seeds.values() if label in policies)
                   for label in labels}
        comparisons = []
        for baseline in ("fcfs", "sjf"):
            for label in labels:
                if ((baseline == "fcfs" and label == "fcfs") or
                    (baseline == "sjf" and not label.startswith("aging-"))):
                    continue
                all_diffs = defaultdict(list)
                clean_diffs = defaultdict(list)
                paired_seeds, clean_seeds = [], []
                for seed, policies in sorted(seeds.items()):
                    if baseline not in policies or label not in policies:
                        continue
                    lhs, rhs = policies[baseline], policies[label]
                    paired_seeds.append(seed)
                    clean = lhs["clean"] and rhs["clean"]
                    if clean:
                        clean_seeds.append(seed)
                    base_vals = report_values(lhs)
                    for metric, value in report_values(rhs).items():
                        other = base_vals[metric]
                        if value is not None and other is not None:
                            item = dict(seed=seed, delta=value-other)
                            all_diffs[metric].append(item)
                            if clean:
                                clean_diffs[metric].append(item)
                if paired_seeds:
                    comparisons.append(dict(
                        baseline=baseline, policy=label, seeds=paired_seeds,
                        missing_seeds=sorted(set(seeds) - set(paired_seeds)),
                        clean_seeds=clean_seeds,
                        metrics={metric: dict(
                            **interval([x["delta"] for x in differences]),
                            per_seed=differences,
                            clean=interval([x["delta"] for x in clean_diffs[metric]]),
                        ) for metric, differences in all_diffs.items()},
                    ))
        result.append(dict(**json.loads(context), seeds=sorted(seeds), samples=samples,
                           below_tail_target=[label for label, n in samples.items() if n < 10000],
                           comparisons=comparisons))
    return result
