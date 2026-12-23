"""Validate normalized event logs and reconstruct observed queue decisions."""
from dataclasses import dataclass, field

from model import Candidate, Job, Policy, Trace, integer, require


@dataclass
class Observation:
    job: Job
    offered: int | None = None
    arrival: int | None = None
    dispatch: int | None = None
    device_id: int | None = None
    terminal: int | None = None
    reaped: int | None = None
    outcome: str | None = None
    reason: str | None = None
    costs: dict[str, int] = field(default_factory=dict)


@dataclass
class Run:
    trace: Trace
    header: dict
    policy: Policy
    observations: dict[int, Observation]
    footer: dict

    def host_tick(self, experiment_time):
        return self.header.get("origin", 0) + experiment_time * self.header["units_per_tick"]


def check(trace: Trace, events):
    """Replay event order using observed accept/dispatch times, including ties."""
    events = iter(events)
    header = next(events, {})
    require(isinstance(header, dict) and header.get("event") == "header"
            and integer(header.get("version"), 1, 1), "expected version 1 header")
    require(header.get("trace") == trace.digest(), "trace digest mismatch")
    require(header.get("source") in ("reference", "qemu", "fpga", "kernel-test", "rtl"),
            "invalid source")
    for key in ("host_hz", "device_hz", "units_per_tick"):
        require(integer(header.get(key), 1), f"invalid {key}")
    origin = header.get("origin", 0)
    require(integer(origin), "invalid clock origin")
    policy = Policy(**header["policy"])
    records = {job.id: Observation(job) for job in trace.jobs}
    ready = {}
    active = None
    previous = origin
    sequence = 0
    footer = None
    reference = header["source"] == "reference"
    cap = trace.config["capacity"]
    cost_fields = {
        "accept": ("submit_ticks",), "reject": ("submit_ticks",),
        "dispatch": ("select_ticks",), "complete": ("isr_ticks", "notify_ticks"),
        "fail": ("isr_ticks", "notify_ticks"),
    }
    scale = header["units_per_tick"]
    for line, event in enumerate(events, 2):
        require(isinstance(event, dict), f"line {line}: expected object")
        kind = event.get("event")
        if kind == "end":
            footer = event
            break
        time = event.get("t")
        job_id = event.get("id")
        location = f"line {line}, {kind}, job {job_id}"
        require(integer(time, previous), f"{location}: invalid or descending timestamp")
        require(integer(job_id, 1) and job_id in records, f"{location}: unknown job")
        previous = time
        record = records[job_id]
        job = record.job
        require(isinstance(kind, str), f"{location}: invalid event name")
        for field_name in cost_fields.get(kind, ()):
            if field_name in event:
                require(integer(event[field_name]), f"{location}: invalid {field_name}")
                record.costs[field_name] = event[field_name]

        if kind in ("accept", "reject"):
            planned = origin + job.planned * scale
            require(record.offered is None and time >= planned,
                    f"{location}: duplicate or early submission")
            if reference:
                require(time == planned and (kind == "accept") == (len(ready) < cap),
                        f"{location}: reference admission mismatch")
            record.offered = time
            if kind == "accept":
                require(len(ready) < cap, f"{location}: capacity exceeded")
                record.arrival = time
                ready[job_id] = Candidate(sequence, time, job.estimated_ticks)
                sequence += 1
            else:
                reason = event.get("reason")
                require(isinstance(reason, str) and reason, f"{location}: missing rejection reason")
                require(reason != "full" or len(ready) == cap,
                        f"{location}: queue is not full")
                record.outcome, record.reason = "rejected", reason
        elif kind == "dispatch":
            require(active is None and job_id in ready, f"{location}: invalid dispatch state")
            require(policy.select(list(ready.values()), time).seq == ready[job_id].seq,
                    f"{location}: policy selected a different job")
            if "queued" in event:
                require(integer(event["queued"], len(ready), len(ready)),
                        f"{location}: wrong queue depth")
            del ready[job_id]
            record.dispatch = time
            record.device_id = event.get("device_id", job_id)
            require(integer(record.device_id, 0, 2**32 - 1), f"{location}: invalid device id")
            active = job_id
        elif kind in ("complete", "fail"):
            require(active == job_id or (kind == "fail" and job_id in ready),
                    f"{location}: terminal event without eligible job")
            if kind == "complete":
                result = job.seed ^ record.device_id
                require(integer(event.get("result"), result, result), f"{location}: wrong result")
                if reference:
                    require(time - record.dispatch == job.actual_ticks * scale,
                            f"{location}: wrong reference service duration")
            else:
                require(not reference, f"{location}: reference has no failure path")
                reason = event.get("reason")
                require(isinstance(reason, str) and reason, f"{location}: missing failure reason")
                record.reason = reason
            record.terminal = time
            record.outcome = kind
            if active == job_id:
                active = None
            else:
                del ready[job_id]
        elif kind == "reap":
            require(record.terminal is not None and record.reaped is None,
                    f"{location}: reap without terminal state or duplicate reap")
            record.reaped = time
        else:
            raise ValueError(f"{location}: unknown event")

    sentinel = object()
    require(footer is not None and next(events, sentinel) is sentinel, "missing or misplaced footer")
    finish = footer.get("t", max(previous, origin + trace.config["end"] * scale)
                        if reference else None)
    require(integer(finish, max(previous, origin + trace.config["end"] * scale)),
            "recording ends before measurement window or last event")
    require(integer(footer.get("overflow")), "invalid overflow count")
    require(not footer["overflow"], "log overflow: exclude this run")
    require(all(r.offered is not None for r in records.values()), "missing submission outcomes")
    if reference:
        require(active is None and not ready and all(
            r.outcome != "complete" or r.reaped == r.terminal for r in records.values()
        ), "reference did not drain and reap")
    poll_ticks = footer.get("cpu_poll_ticks")
    require(poll_ticks is None or integer(poll_ticks, 0,
            (trace.config["end"] - trace.config["start"]) * scale), "invalid CPU polling time")
    result = Run(trace, header, policy, records, {**footer, "t": finish})
    cycles = footer.get("busy_cycles")
    if cycles is not None:
        require(integer(cycles), "invalid BUSY cycle delta")
        if reference:
            start, end = (result.host_tick(trace.config[key]) for key in ("start", "end"))
            expected = sum(max(0, min(end, r.terminal) - max(start, r.dispatch))
                           for r in records.values() if r.dispatch is not None)
            require(cycles * header["host_hz"] == expected * header["device_hz"],
                    "reference BUSY cycle delta mismatch")
        else:
            # One cycle of tolerance for independently read window boundaries.
            width = (trace.config["end"] - trace.config["start"]) * scale
            require(cycles * header["host_hz"] <= width * header["device_hz"] + header["host_hz"],
                    "BUSY cycles exceed measurement window")
    else:
        require(not reference, "missing reference BUSY cycles")
    return result
