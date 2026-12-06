"""The always-on request histogram: bounded memory, interval counts, and bucket-upper-bound percentiles.

Also runs without the HTTP dependencies: cd server && python3 -m unittest discover -s tests -p test_api_timings.py.
"""
import unittest

from kbtu.timings import BOUNDS, Timings


class ApiTimings(unittest.TestCase):
    def test_interval_counts_and_percentiles(self):
        timing = Timings()
        for ms in range(1, 101):
            timing.record("GET", "/api/events/{eid}", ms / 1000)
        with self.assertLogs("uvicorn.error", level="INFO") as logged:
            [row] = timing.flush()
        self.assertEqual((row["method"], row["route"], row["count"]), ("GET", "/api/events/{eid}", 100))
        for key, exact in (("p50_ms", 50), ("p95_ms", 95)):
            self.assertGreaterEqual(row[key], exact)
            self.assertLessEqual(row[key], exact * 1.1)
        self.assertIn("count=100", logged.output[0])
        self.assertEqual(timing.flush(), [])
        timing.record("GET", "/api/events/{eid}", .001)
        self.assertEqual(timing.flush()[0]["count"], 1)

    def test_fixed_storage_methods_and_overflow(self):
        timing = Timings()
        for _ in range(10_000):
            timing.record("GET", "/api/events", .001)
        timing.record("POST", "/api/events", BOUNDS[-1] / 1000 + 1)
        timing.record("GET", "/healthz", 1)
        self.assertEqual(len(timing.routes), 2)
        self.assertTrue(all(len(buckets) == len(BOUNDS) + 1 for buckets in timing.routes.values()))
        rows = {r["method"]: r for r in timing.flush()}
        self.assertEqual(rows["GET"]["count"], 10_000)
        self.assertEqual(rows["POST"]["p95_ms"], "overflow")

    def test_workers_do_not_share_state(self):
        a, b = Timings(), Timings()
        a.record("GET", "/api/me", 0)
        self.assertEqual(b.flush(), [])
        self.assertEqual(a.flush()[0]["p50_ms"], BOUNDS[0])


if __name__ == "__main__":
    unittest.main()
