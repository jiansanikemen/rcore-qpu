#!/usr/bin/env python3
"""CLI for reference trajectories, event validation and paired analysis."""
from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path
import sys

from logs import check
from metrics import pair, summarize
from model import Job, Policy, Trace, require, simulate
from workloads import CASES, ERRORS, RHOS, generate, matrix


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")


def read_trace(path):
    value = read_json(path)
    return Trace(value["config"], [Job(**job) for job in value["jobs"]])


def read_events(stream):
    for line_number, line in enumerate(stream, 1):
        try:
            yield json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSONL at line {line_number}: {exc.msg}") from exc


def write_events(path, trace, policy):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for event in simulate(trace, policy):
            stream.write(json.dumps(event, separators=(",", ":")) + "\n")


def inspect(trace, path):
    with path.open(encoding="utf-8-sig") as stream:
        return summarize(check(trace, read_events(stream)))


def generate_command(args):
    config = vars(args).copy()
    for key in ("func", "out"):
        del config[key]
    trace = generate(**config)
    write_json(args.out, asdict(trace))
    print(f"generated {len(trace.jobs)} jobs, sha256={trace.digest()}")


def simulate_command(args):
    trace = read_trace(args.trace)
    policy = Policy(args.policy, args.threshold)
    write_events(args.out, trace, policy)
    print(f"wrote reference log for {policy.label}")


def analyze_command(args):
    summary = inspect(read_trace(args.trace), args.log)
    if args.out is None:
        print(json.dumps(summary, indent=2, allow_nan=False))
    else:
        write_json(args.out, summary)
        print(f"validated {summary['source']} log for {summary['policy']}")


def pair_command(args):
    report = pair(read_json(path) for path in args.summaries)
    write_json(args.out, report)
    print(f"paired {len(report)} configurations")


def sweep_command(args):
    require(args.seeds >= 1 and args.first_seed >= 0, "invalid seed range")
    configs = [cfg for cfg in matrix()
               if (args.case is None or cfg["case"] == args.case)
               and (args.rho is None or cfg.get("rho") == args.rho)
               and (args.long_pct is None or cfg.get("long_pct") == args.long_pct)]
    require(configs, "filters do not match any configuration")
    args.out.mkdir(parents=True, exist_ok=False)
    summaries = []
    for index, config in enumerate(configs):
        for seed_offset in range(args.seeds):
            seed = args.first_seed + seed_offset
            trace = generate(**config, seed=seed, s0=args.s0, capacity=args.capacity,
                             window=args.window, warmup=args.warmup)
            directory = args.out / f"{index:02d}-{config['case']}-seed{seed}"
            directory.mkdir()
            write_json(directory / "trace.json", asdict(trace))
            policies = [Policy("fcfs"), Policy("sjf")] + [
                Policy("aging", multiplier * args.s0) for multiplier in (5, 20, 100)
            ]
            shift = seed_offset % len(policies)
            for policy in policies[shift:] + policies[:shift]:
                path = directory / f"{policy.label}.jsonl"
                write_events(path, trace, policy)
                summary = inspect(trace, path)
                write_json(directory / f"{policy.label}.json", summary)
                summaries.append(summary)
    report = pair(summaries)
    write_json(args.out / "paired.json", report)
    print(f"validated {len(summaries)} reference runs across {len(configs)} configurations, "
          f"{args.seeds} seeds each")


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)

    def config_options(command):
        command.add_argument("--s0", type=int, default=64)
        command.add_argument("--capacity", type=int, default=64)
        command.add_argument("--warmup", type=int, default=100, help="warmup in multiples of s0")
        command.add_argument("--window", type=int, default=6000, help="window in multiples of s0")
        command.add_argument("--out", type=Path, required=True)

    cmd = commands.add_parser("generate", help="write a fixed seed trace")
    cmd.set_defaults(func=generate_command)
    config_options(cmd)
    cmd.add_argument("--case", choices=CASES, default="B")
    cmd.add_argument("--seed", type=int, default=1)
    cmd.add_argument("--rho", type=float, choices=RHOS, default=0.95)
    cmd.add_argument("--long-pct", type=int, choices=(20, 50), default=20)
    cmd.add_argument("--error", choices=ERRORS, default="exact")
    cmd.add_argument("--owners", type=int, choices=(1, 4, 8), default=1)
    cmd.add_argument("--burst", type=float, choices=(0.5, 1, 2), default=1)
    cmd.add_argument("--divisor", type=int, choices=(1, 4, 16, 64), default=1)
    cmd.add_argument("--wait-limit", type=int)

    cmd = commands.add_parser("simulate", help="write the logical-time reference JSONL")
    cmd.set_defaults(func=simulate_command)
    cmd.add_argument("trace", type=Path)
    cmd.add_argument("--policy", choices=("fcfs", "sjf", "aging"), required=True)
    cmd.add_argument("--threshold", type=int, default=0)
    cmd.add_argument("--out", type=Path, required=True)

    cmd = commands.add_parser("analyze", help="validate JSONL and report window and drain statistics")
    cmd.set_defaults(func=analyze_command)
    cmd.add_argument("trace", type=Path)
    cmd.add_argument("log", type=Path)
    cmd.add_argument("--out", type=Path)

    cmd = commands.add_parser("pair", help="compare run summaries using identical traces by seed")
    cmd.set_defaults(func=pair_command)
    cmd.add_argument("summaries", nargs="+", type=Path)
    cmd.add_argument("--out", type=Path, required=True)

    cmd = commands.add_parser("sweep", help="run one load family or the full Proposal matrix")
    cmd.set_defaults(func=sweep_command)
    config_options(cmd)
    mode = cmd.add_mutually_exclusive_group(required=True)
    mode.add_argument("--case", choices=CASES)
    mode.add_argument("--all", action="store_true")
    cmd.add_argument("--rho", type=float, choices=RHOS)
    cmd.add_argument("--long-pct", type=int, choices=(20, 50))
    cmd.add_argument("--seeds", type=int, default=10)
    cmd.add_argument("--first-seed", type=int, default=1)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
