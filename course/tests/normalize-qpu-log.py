#!/usr/bin/env python3
"""Convert a console QPU trace into the experiment analyzer's JSONL format."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from experiment import read_trace
from logs import check

KINDS = {1: "accept", 2: "reject", 3: "dispatch", 4: "complete", 5: "fail", 6: "reap", 7: "end"}
POLICIES = ("fcfs", "sjf", "aging")
ERRORS = {5: "device", 11: "full", 19: "unavailable", 22: "invalid", 28: "quota",
          75: "generation-exhausted", 110: "timeout", 125: "canceled"}


def convert(lines, trace, policy_name, environment, source):
    selected = POLICIES.index(policy_name)
    clock = None
    case = None
    rows = []
    for line in lines:
        fields = line.strip().split()
        if not fields:
            continue
        prefix, *values = fields
        if prefix == "QPU_CLOCK":
            if clock is not None:
                raise ValueError("more than one QPU boot in the raw log")
            clock = tuple(map(int, values))
        elif prefix == "QPU_CASE":
            policy, origin, threshold, scale = map(int, values)
            if policy == selected:
                if case is not None:
                    raise ValueError("duplicate selected policy in the raw log")
                case = (origin, threshold, scale)
        elif prefix == "QPU_WINDOW":
            policy, cycles = map(int, values)
            if policy == selected:
                rows.append(("window", cycles))
        elif prefix == "QPU_EVT":
            policy, kind, time, tag, device_id, value, queued, duration = map(int, values)
            if policy == selected:
                rows.append((KINDS[kind], time, tag, device_id, value, queued, duration))
    if clock is None or case is None:
        raise ValueError("missing QPU clock or selected trace session")
    host_hz, device_hz = clock
    origin, threshold, scale = case
    if scale <= 0:
        raise ValueError("invalid host tick conversion")
    yield dict(event="header", version=1, source=source, trace=trace.digest(),
               policy=dict(name=policy_name, threshold=threshold),
               host_hz=host_hz, device_hz=device_hz, origin=origin,
               units_per_tick=scale, environment=environment)

    measured_cycles = None
    for row in rows:
        if row[0] == "window":
            measured_cycles = row[1]
            continue
        kind, time, tag, device_id, value, queued, duration = row
        if kind == "end":
            event = dict(event=kind, t=time, overflow=value)
            if measured_cycles is not None:
                event["busy_cycles"] = measured_cycles
            yield event
            continue
        event = dict(event=kind, t=time, id=tag)
        if kind in {"accept", "reject"}:
            event["submit_ticks"] = duration
        if kind in {"reject", "fail"}:
            event["reason"] = ERRORS.get(value, f"errno-{value}")
        if kind == "dispatch":
            event.update(device_id=device_id, queued=queued, select_ticks=duration)
        if kind == "complete":
            event.update(result=value, isr_ticks=duration)
        if kind == "fail" and duration:
            event["isr_ticks"] = duration
        yield event


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("raw", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--policy", required=True, choices=POLICIES)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--source", choices=["qemu", "fpga", "kernel-test"], default="qemu")
    args = parser.parse_args()
    trace = read_trace(args.trace)
    with args.raw.open(encoding="utf-8", errors="replace") as raw:
        events = list(convert(raw, trace, args.policy, args.environment, args.source))
    check(trace, events)
    with args.output.open("w", encoding="utf-8", newline="\n") as output:
        for event in events:
            output.write(json.dumps(event, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
