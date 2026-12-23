"""Single-slot, logical-time reference. No backend or CPU timing measurements."""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json

U32 = 2**32 - 1


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integer(value, minimum=0, maximum=None):
    return type(value) is int and value >= minimum and (maximum is None or value <= maximum)


@dataclass(frozen=True)
class Job:
    id: int
    owner: int
    planned: int
    kind: str
    estimated_ticks: int
    actual_ticks: int
    seed: int

    def __post_init__(self):
        require(integer(self.id, 1, U32) and integer(self.owner, 1), "invalid identity")
        require(integer(self.planned) and integer(self.seed, 0, U32), "invalid time or seed")
        require(self.kind in ("short", "long", "placeholder"), "invalid class")
        require(all(integer(t, 1, U32) for t in (self.estimated_ticks, self.actual_ticks)),
                "service must be positive uint32")


@dataclass(frozen=True)
class Trace:
    config: dict
    jobs: list[Job]

    def __post_init__(self):
        cfg = self.config
        for key in ("capacity", "s0", "end", "wait_limit"):
            require(integer(cfg[key], 1), f"invalid {key}")
        require(integer(cfg["start"]) and cfg["start"] < cfg["end"], "invalid window")
        require(integer(cfg["seed"]) and isinstance(cfg["case"], str), "invalid case or seed")
        require(len({j.id for j in self.jobs}) == len(self.jobs), "duplicate job id")
        last = 0
        for job in self.jobs:
            require(last <= job.planned < cfg["end"], "unsorted or late submission")
            last = job.planned

    def digest(self):
        data = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return sha256(data.encode()).hexdigest()


@dataclass(frozen=True)
class Candidate:
    seq: int
    arrival: int
    estimate: int


@dataclass(frozen=True)
class Policy:
    name: str
    threshold: int = 0

    def __post_init__(self):
        require(self.name in ("fcfs", "sjf", "aging"), "unknown policy")
        require(integer(self.threshold) and (self.name == "aging" or self.threshold == 0),
                "invalid aging threshold")

    @property
    def label(self):
        return f"aging-{self.threshold}" if self.name == "aging" else self.name

    def select(self, ready: list[Candidate], now: int) -> Candidate:
        """Only queue order, observed arrival and estimate cross this interface."""
        oldest = min(ready, key=lambda item: item.seq)
        if self.name == "fcfs" or (
            self.name == "aging" and now - oldest.arrival >= self.threshold
        ):
            return oldest
        return min(ready, key=lambda item: (item.estimate, item.seq))


def simulate(trace: Trace, policy: Policy):
    """At a tie, finish first, collect all arrivals, then dispatch. Always drain."""
    cfg, jobs = trace.config, trace.jobs
    yield dict(event="header", version=1, source="reference", policy=asdict(policy),
               trace=trace.digest(), host_hz=1, device_hz=1, units_per_tick=1)
    ready = []
    active = None
    finish = None
    now = i = busy = 0
    while i < len(jobs) or active is not None:
        now = jobs[i].planned if i < len(jobs) else finish
        if finish is not None and finish <= now:
            now = finish
            yield dict(event="complete", t=now, id=active.id, result=active.seed ^ active.id)
            yield dict(event="reap", t=now, id=active.id)
            active = finish = None

        while i < len(jobs) and jobs[i].planned == now:
            job = jobs[i]
            if len(ready) >= cfg["capacity"]:
                yield dict(event="reject", t=now, id=job.id, reason="full")
            else:
                ready.append(Candidate(i, now, job.estimated_ticks))
                yield dict(event="accept", t=now, id=job.id)
            i += 1

        if active is None and ready:
            chosen = policy.select(ready, now)
            yield dict(event="dispatch", t=now, id=jobs[chosen.seq].id, queued=len(ready))
            ready.remove(chosen)
            active = jobs[chosen.seq]
            finish = now + active.actual_ticks
            busy += max(0, min(finish, cfg["end"]) - max(now, cfg["start"]))
    yield dict(event="end", t=max(now, cfg["end"]), overflow=0, busy_cycles=busy)
