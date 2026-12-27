"""Surge arithmetic only: no database, app, server, clock sleeps or HTTP requests."""
import unittest

import os

from tools.loadtest import arrival_offset, capacity, cohort, generator_bound, percentile, stat_fields, summarize


class SurgeArithmetic(unittest.TestCase):
    def test_arrivals_and_exact_cohorts(self):
        for people in (1, 7, 300, 1500, 3000):
            with self.subTest(people=people):
                self.assertEqual(arrival_offset(0, people, 5), 0)
                self.assertAlmostEqual(arrival_offset(people - 1, people, 5), 300 - 300 / people)
                self.assertEqual(sum(cohort(i, 20) for i in range(people)), people * 20 // 100)
                self.assertEqual(sum(cohort(i, 10) for i in range(people)), people * 10 // 100)
        self.assertAlmostEqual(arrival_offset(1, 1500, 5), 0.2)
        self.assertAlmostEqual(arrival_offset(1, 3000, 0.5), 0.01)

    def test_nearest_rank_and_small_samples(self):
        self.assertEqual(percentile([], 99), 0)
        self.assertEqual(percentile([0.123], 50), 0.123)
        self.assertEqual(percentile([4, 1, 3, 2], 50), 2)
        self.assertEqual(percentile([4, 1, 3, 2], 99), 4)
        self.assertEqual(percentile(list(range(1, 101)), 95), 95)

    def test_failures_are_not_dropped_from_counts_or_percentiles(self):
        got = summarize([(0.01, 200, ""), (0.02, 204, ""), (0.1, 429, "http_429"),
                         (0.2, 503, "http_503"), (40, 0, "ReadTimeout"), (0.3, 200, "invalid_json"),
                         (1000, 0, "censored")])
        self.assertEqual(got, {"count": 6, "p50_ms": 100, "p95_ms": 40000, "p99_ms": 40000,
                               "errors": 4, "429s": 1, "censored": 1})
        self.assertEqual(summarize([])["count"], 0)

    def test_proc_stat_and_capacity(self):
        tick = os.sysconf("SC_CLK_TCK")
        line = f"42 (python -m uvicorn) S 7 42 42 0 -1 4194560 100 0 0 0 {3 * tick} {tick} 0 0 20 0 9 0 1 2 3"
        self.assertEqual(stat_fields(line), (7, 4.0))
        self.assertEqual(capacity(0.5), 3360)  # 8 cores x 300 s x 0.7 / 0.5 s
        self.assertEqual(capacity(0), 0)
        self.assertFalse(generator_bound(0.15, 0.32))  # the 300-phone run
        self.assertTrue(generator_bound(1.15, 0.78))   # the 600-phone run


if __name__ == "__main__":
    unittest.main()
