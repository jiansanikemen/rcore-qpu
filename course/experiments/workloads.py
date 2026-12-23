"""Generate open-loop inputs before running any policy."""
from random import Random

from model import Job, Trace, U32, integer, require

RHOS = (0.3, 0.7, 0.95, 1.2)
ERRORS = ("exact", "jitter25", "jitter50", "under")
CASES = ("A", "B", "B-batch", "C", "D", "E", "F")


def matrix():
    for rho in RHOS:
        yield dict(case="A", rho=rho)
        for mix in (20, 50):
            yield dict(case="B", rho=rho, long_pct=mix)
        for error in ERRORS:
            yield dict(case="E", rho=rho, error=error)
        for divisor in (1, 4, 16, 64):
            yield dict(case="F", rho=rho, divisor=divisor)
    for mix in (20, 50):
        yield dict(case="B-batch", long_pct=mix)
    for owners in (1, 4, 8):
        for burst in (0.5, 1, 2):
            yield dict(case="C", owners=owners, burst=burst)
    yield dict(case="D")


def generate(case="B", seed=1, s0=64, capacity=64, warmup=100, window=6000,
             rho=0.95, long_pct=20, error="exact", owners=1, burst=1, divisor=1,
             wait_limit=None):
    require(case in CASES and rho in RHOS and long_pct in (20, 50), "unknown load")
    require(error in ERRORS and (case == "E" or error == "exact"), "error needs E")
    require(owners in (1, 4, 8) and burst in (0.5, 1, 2), "invalid burst")
    require(divisor in (1, 4, 16, 64) and s0 >= divisor, "invalid service scale")
    require(integer(seed) and integer(s0, 1, U32 // 20), "invalid seed or s0")
    require(integer(capacity, 1) and integer(warmup) and integer(window, 1),
            "invalid capacity/warmup/window")
    require(case == "C" or (owners == 1 and burst == 1), "burst options need C")
    require(case == "F" or divisor == 1, "service scale needs F")
    online = case in ("A", "B", "E", "F")
    start = warmup * s0 if online else 0
    end = start + window * s0
    short = s0 // divisor
    pct = long_pct if case in ("B", "B-batch", "E", "F") else 0
    cfg = dict(case=case, seed=seed, s0=s0, capacity=capacity, start=start, end=end,
               wait_limit=20 * s0 if wait_limit is None else wait_limit,
               rho=rho if online else None, long_pct=pct if online or case == "B-batch" else None,
               owners=owners, burst=burst if case == "C" else None, error=error, divisor=divisor)
    # Independent streams: varying error must preserve arrivals, work and result seeds.
    arrivals, kinds, noise, results = (Random(seed * 4 + i) for i in range(4))
    jobs = []

    def add(time, kind):
        actual = short * (20 if kind == "long" else 1)
        estimate = actual
        if error.startswith("jitter"):
            spread = int(error[-2:]) / 100
            estimate = max(1, min(U32, round(actual * noise.uniform(1-spread, 1+spread))))
        elif error == "under" and kind == "long":
            estimate = max(1, short // 2)
        jobs.append(Job(len(jobs)+1, len(jobs) % owners + 1, time, kind,
                        estimate, actual, results.getrandbits(32)))

    if online:
        mean = short * (1 + 19 * pct / 100)
        time = arrivals.expovariate(rho / mean)
        while time < end:
            add(int(time), "long" if kinds.randrange(100) < pct else "short")
            time += arrivals.expovariate(rho / mean)
    elif case == "D":
        require(capacity >= 2 and s0 >= 2 and window >= 2, "D needs capacity, s0, window >= 2")
        add(0, "placeholder")
        add(1, "long")
        # Keep one short available before each completion, even at capacity two.
        for time in range(1, end, s0):
            add(time, "short")
    else:
        n = max(1, int(capacity * burst))
        num_long = round(n * pct / 100)
        batch = ["long"] * num_long + ["short"] * (n - num_long)
        kinds.shuffle(batch)
        for kind in batch:
            add(0, kind)
    return Trace(cfg, jobs)
