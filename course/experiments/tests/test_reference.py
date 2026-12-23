import copy
from dataclasses import replace
from pathlib import Path
import unittest

from experiment import read_trace
from logs import check
from metrics import interval, pair, summarize
from model import Job, Policy, Trace, simulate
from workloads import generate, matrix

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "window.json"


def order(events):
    return [(e["id"], e["t"]) for e in events if e["event"] == "dispatch"]


def tiny(jobs, **overrides):
    config = dict(case="tiny", seed=1, capacity=8, s0=1, start=0, end=10, wait_limit=3)
    return Trace({**config, **overrides}, jobs)


class ReferenceTests(unittest.TestCase):
    def test_same_length_and_seq_ties(self):
        trace = tiny([Job(j, 1, 0, "short", 2, 2, 0) for j in (3, 1, 2)])
        for policy in (Policy("fcfs"), Policy("sjf"), Policy("aging", 1)):
            self.assertEqual(order(simulate(trace, policy)), [(3, 0), (1, 2), (2, 4)])

    def test_hand_fixture_and_window(self):
        trace = read_trace(FIXTURE)
        fcfs = list(simulate(trace, Policy("fcfs")))
        sjf = list(simulate(trace, Policy("sjf")))
        aging = list(simulate(trace, Policy("aging", 3)))
        self.assertEqual(order(fcfs), [(1, 0), (2, 4), (3, 11), (6, 13)])
        self.assertEqual(order(aging), order(fcfs))  # long waited exactly A when selected
        self.assertEqual(order(sjf), [(1, 0), (3, 4), (6, 6), (2, 7)])
        self.assertEqual([e["id"] for e in sjf if e["event"] == "reject"], [4, 5, 7])
        row = summarize(check(trace, sjf))
        cohort = row["workload"]
        self.assertEqual(row["utilization"], 1)
        self.assertEqual(row["throughput_per_tick"], 0.4)
        self.assertEqual(row["groups"]["placeholder"]["completed_in_window"], 1)
        self.assertEqual(cohort["accepted"], 1)
        self.assertEqual(cohort["completed_in_window"], 1)
        self.assertEqual(cohort["cohort_completed_in_window"], 0)
        self.assertEqual(cohort["completed_after_drain"], 1)
        self.assertEqual(cohort["unfinished_at_end"], 1)
        self.assertEqual(cohort["backlog_at_end"], 2)
        self.assertEqual(cohort["rejected"], 3)
        self.assertEqual(cohort["wait"]["mean"], 1)
        self.assertEqual(cohort["turnaround"]["p99"], 2)
        self.assertEqual(cohort["slowdown"]["mean"], 2)

    def test_estimate_and_actual_have_different_roles(self):
        jobs = [Job(1, 1, 0, "short", 4, 4, 0), Job(2, 1, 1, "long", 1, 20, 0),
                Job(3, 1, 1, "short", 3, 2, 0), Job(4, 1, 7, "short", 1, 1, 0)]
        trace = tiny(jobs)
        self.assertEqual(order(simulate(trace, Policy("sjf"))), [(1, 0), (2, 4), (4, 24), (3, 25)])
        trace = tiny([replace(j, estimated_ticks=j.actual_ticks) for j in jobs])
        self.assertEqual(order(simulate(trace, Policy("sjf"))), [(1, 0), (3, 4), (2, 6), (4, 26)])

    def test_starvation_and_drain(self):
        trace = generate("D", capacity=2, window=10)
        sjf = check(trace, simulate(trace, Policy("sjf")))
        aging = check(trace, simulate(trace, Policy("aging", 5 * 64)))
        self.assertEqual(sjf.observations[2].dispatch, 704)
        self.assertEqual(aging.observations[2].dispatch, 384)
        self.assertEqual(summarize(sjf)["groups"]["long"]["waiting_at_end"], 1)
        self.assertEqual(summarize(aging)["groups"]["long"]["waiting_at_end"], 0)
        self.assertEqual(summarize(sjf)["groups"]["long"]["completed_after_drain"], 1)
        self.assertEqual(summarize(sjf)["workload"]["turnaround"]["n"], 11)

    def test_overload_and_idle_window(self):
        trace = generate("C", owners=8, capacity=4, burst=2, window=2)
        row = summarize(check(trace, simulate(trace, Policy("fcfs"))))
        self.assertEqual(row["workload"]["rejected"], 4)
        self.assertEqual(row["workload"]["completed_after_drain"], 4)
        self.assertEqual(row["workload"]["unfinished_at_end"], 3)
        self.assertFalse(row["clean"])
        self.assertEqual(row["utilization"], 1)
        empty = tiny([])
        row = summarize(check(empty, simulate(empty, Policy("sjf"))))
        self.assertEqual(row["utilization"], 0)
        self.assertIsNone(row["workload"]["wait"]["p99"])

    def test_fixed_seed_and_error_control(self):
        traces = [generate("E", seed=22, window=200, error=error)
                  for error in ("exact", "jitter25", "jitter50", "under")]
        exact, *perturbed = traces
        self.assertEqual(exact.digest(), generate("E", seed=22, window=200).digest())
        self.assertNotEqual(exact.digest(), generate("E", seed=23, window=200).digest())
        for trace in perturbed:
            self.assertEqual(exact.jobs, [replace(j, estimated_ticks=j.actual_ticks)
                                          for j in trace.jobs])
            self.assertTrue(any(j.estimated_ticks != j.actual_ticks for j in trace.jobs))
        self.assertTrue(all(j.estimated_ticks >= 1 for trace in traces for j in trace.jobs))
        self.assertEqual(len(list(matrix())), 56)

    def test_invalid_job_timing_and_identity(self):
        for length in (0, -1, 2**32):
            with self.subTest(length=length), self.assertRaisesRegex(ValueError, "uint32"):
                Job(1, 1, 0, "short", 1, length, 0)
        job = Job(1, 1, 0, "short", 1, 1, 0)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            tiny([job, job])


class LogAndAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.trace = read_trace(FIXTURE)
        self.events = list(simulate(self.trace, Policy("sjf")))

    def test_reject_bad_policy_result_overflow_and_truncation(self):
        variants = (
            ("policy", lambda rows: rows[0]["policy"].update(name="fcfs")),
            ("result", lambda rows: next(r for r in rows if r["event"] == "complete")
             .update(result=0)),
            ("overflow", lambda rows: rows[-1].update(overflow=1)),
            ("footer", lambda rows: rows.pop()),
            ("footer", lambda rows: rows.append(None)),
            ("trace", lambda rows: rows[0].update(trace="different")),
            ("BUSY", lambda rows: rows[-1].update(busy_cycles=2)),
        )
        for message, mutate in variants:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                events = copy.deepcopy(self.events)
                mutate(events)
                check(self.trace, events)

    def test_delayed_backend_transitions_clock_and_reap(self):
        trace = tiny([Job(1, 1, 0, "short", 2, 2, 8)])
        events = list(simulate(trace, Policy("fcfs")))
        events[0].update(source="qemu", host_hz=1000, device_hz=2000, units_per_tick=10, origin=37)
        events[1].update(t=39, submit_ticks=2)
        events[2].update(t=42, device_id=55, select_ticks=1)
        events[3].update(t=65, result=8 ^ 55, isr_ticks=3)
        events[4].update(t=67)
        events[-1].update(t=137, busy_cycles=40, cpu_poll_ticks=4)
        row = summarize(check(trace, events))
        self.assertEqual(row["source"], "qemu")
        self.assertAlmostEqual(row["utilization"], 0.2)
        self.assertAlmostEqual(row["workload"]["wait"]["mean"], 0.3)
        self.assertAlmostEqual(row["workload"]["turnaround"]["mean"], 2.6)
        self.assertAlmostEqual(row["workload"]["user_latency"]["mean"], 2.8)
        self.assertAlmostEqual(row["workload"]["slowdown"]["mean"], 1.3)
        self.assertEqual(row["overhead"]["submit_ticks"]["mean"], 0.2)
        self.assertEqual(row["overhead"]["isr_ticks"]["p95"], 0.3)
        self.assertIsNone(row["overhead"]["notify_ticks"]["mean"])
        self.assertEqual(row["cpu_poll_fraction"], 0.04)

    def test_pending_and_failure_backend(self):
        trace = tiny([Job(j, 1, 0, "short", 2, 2, 0) for j in (1, 2)])
        header = next(simulate(trace, Policy("fcfs")))
        header["source"] = "kernel-test"
        events = [header, dict(event="accept", id=1, t=0), dict(event="accept", id=2, t=0),
                  dict(event="dispatch", id=1, t=0),
                  dict(event="fail", id=1, t=2, reason="timeout"), dict(event="end", t=10, overflow=0)]
        row = summarize(check(trace, events))
        group = row["workload"]
        self.assertIsNone(row["utilization"])
        self.assertEqual(group["failed_after_drain"], 1)
        self.assertEqual(group["unresolved_after_drain"], 1)
        self.assertEqual(group["unfinished_at_end"], 1)
        self.assertEqual(group["turnaround"]["n"], 0)
        self.assertEqual(group["wait_at_end"]["mean"], 5)
        events.insert(-1, dict(event="complete", id=1, t=3, result=1))
        with self.assertRaisesRegex(ValueError, "terminal"):
            check(trace, events)

    def test_pairing_and_ci(self):
        rows = []
        for seed in (1, 2, 3):
            trace = Trace({**self.trace.config, "seed": seed}, self.trace.jobs)
            rows.append(summarize(check(trace, simulate(trace, Policy("fcfs")))))
            if seed != 3:
                rows.append(summarize(check(trace, simulate(trace, Policy("sjf")))))
        result = pair(rows)[0]
        comparison, = result["comparisons"]
        self.assertEqual(comparison["seeds"], [1, 2])
        self.assertEqual(comparison["missing_seeds"], [3])
        self.assertEqual(comparison["clean_seeds"], [])
        deltas = comparison["metrics"]["workload.turnaround.mean"]
        self.assertEqual(deltas["mean"], -7)
        self.assertEqual(deltas["ci95"], [-7, -7])
        self.assertIsNone(interval([1])["ci95"])
        self.assertAlmostEqual(interval([4, 6])["ci95"][1], 17.706)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            pair([rows[0], rows[0]])
        with self.assertRaisesRegex(ValueError, "trace mismatch"):
            pair([rows[0], {**rows[1], "trace": "wrong"}])


if __name__ == "__main__":
    unittest.main()
