#!/usr/bin/env python3
"""Write the pre-generated workload tape and its auditable replay manifest."""

from argparse import ArgumentParser
from dataclasses import asdict
from pathlib import Path
from struct import pack

from experiment import write_json
from model import U32, require
from workloads import ERRORS, RHOS, generate

POLICIES = ("fcfs", "sjf", "aging")
THRESHOLDS = (5, 20, 100)
S0 = 1024
CAPACITY = 12
MAX_OFFERS = 1024


def configurations(profile):
    if profile == "smoke":
        yield dict(case="B-batch", long_pct=50)
        yield dict(case="C", owners=4, burst=2)
        yield dict(case="D")
        yield dict(case="F", divisor=64)
        return
    if profile == "long-b":
        for rho in RHOS:
            yield dict(case="B", rho=rho, long_pct=20)
        return
    for rho in (0.3, 0.95):
        yield dict(case="A", rho=rho)
    for rho in RHOS:
        for long_pct in (20, 50):
            yield dict(case="B", rho=rho, long_pct=long_pct)
    for long_pct in (20, 50):
        yield dict(case="B-batch", long_pct=long_pct)
    for owners in (1, 4, 8):
        for burst in (0.5, 1, 2):
            yield dict(case="C", owners=owners, burst=burst)
    yield dict(case="D")
    for error in ERRORS:
        yield dict(case="E", error=error)
    for divisor in (1, 4, 16, 64):
        yield dict(case="F", divisor=divisor)


def policies(case):
    thresholds = THRESHOLDS if case == "D" else (20,)
    return [(0, 0), (1, 0)] + [(2, factor * S0) for factor in thresholds]


def prepare(out, profile, seeds, first_seed, selected_rho=None):
    require(seeds >= 1 and first_seed >= 0, "invalid seed range")
    manifest = dict(profile=profile, traces=[], sessions=[])
    blocks = []
    for config in configurations(profile):
        if selected_rho is not None and config.get("rho") != selected_rho:
            continue
        case = config["case"]
        divisor = config.get("divisor", 1)
        warmup = max(1, 40 // divisor)
        window = max(5, 350 // divisor)
        if case == "D":
            window = 125
        elif case == "C":
            window = 60
        elif case == "B-batch":
            window = 155
        if profile == "smoke" and case not in ("C", "B-batch"):
            window = max(2, window // 4)
        if profile == "long-b":
            # Mean work is 4.8*s0 for 80/20. Fix the expected window offers
            # before replay, with headroom for Poisson variation and warmup.
            window = int(820 * 4.8 / config["rho"])
        order = policies(case)
        for offset in range(seeds):
            trace = generate(**config, seed=first_seed + offset, s0=S0, capacity=CAPACITY,
                             warmup=warmup, window=window)
            cfg = trace.config
            require(len(trace.jobs) <= MAX_OFFERS and cfg["end"] <= U32,
                    "trace exceeds the bounded guest tape format")
            digest = trace.digest()
            manifest["traces"].append(asdict(trace))
            offers = b"".join(pack("<5I", j.planned, j.owner, j.estimated_ticks,
                                  j.actual_ticks, j.seed) for j in trace.jobs)
            shift = (trace.config["seed"] - 1) % len(order)
            for policy, threshold in order[shift:] + order[:shift]:
                manifest["sessions"].append(dict(trace=digest, policy=POLICIES[policy],
                                                 threshold=threshold))
                header = pack("<8I", len(trace.jobs), cfg["owners"], policy, threshold,
                              cfg["capacity"], cfg["start"], cfg["end"], case == "B-batch")
                blocks.append(header + bytes.fromhex(digest) + offers)
    require(blocks, "no workload selected")
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "manifest.json", manifest)
    (out / "tape.bin").write_bytes(pack("<4sI", b"QPB1", len(blocks)) + b"".join(blocks))
    print(f"prepared {len(blocks)} guest sessions and {len(manifest['traces'])} fixed traces")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--profile", choices=("smoke", "pilot", "long-b"), default="pilot")
    parser.add_argument("--rho", type=float, choices=RHOS, help="select a single load for long-b")
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--first-seed", type=int, default=1)
    args = parser.parse_args()
    if args.rho is not None and args.profile != "long-b":
        parser.error("--rho requires --profile long-b")
    prepare(args.out, args.profile, args.seeds, args.first_seed, args.rho)
