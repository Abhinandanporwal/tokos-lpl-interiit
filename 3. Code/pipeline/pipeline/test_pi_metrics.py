import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pi_metrics as M


def rows(deplete_at, wealth, need=100.0, years=(2027, 2028, 2029)):
    """deplete_at[i] = index of the first year with a shortfall (None = never); wealth[i] = terminal wealth"""
    out = []
    for i, (d, w) in enumerate(zip(deplete_at, wealth)):
        for k, y in enumerate(years):
            out.append({"path": i, "year": y, "age_primary": 88 + k, "wealth_end": w if k == len(years) - 1 else 1.0,
                        "shortfall": need if (d is not None and k >= d) else 0.0, "target_amount_after_tax": need})
    return out


class T(unittest.TestCase):
    def test_single(self):
        v = M.vectors(rows([None, None, 1, None], [10, 20, 0, 40]))
        s = M.single(v, ages=(88, 89, 90))
        self.assertAlmostEqual(s["success_to_90"]["value"], 0.75)
        self.assertEqual(s["median_depletion_age_given_failure"]["value"], 89)
        self.assertAlmostEqual(s["wealth_T"]["p10"], 3.0)    # linear interpolation between the sorted 0 and 10 at position 0.3
        self.assertAlmostEqual(s["goal_completion_mean"], (1 + 1 + (1 - 200 / 300) + 1) / 4)

    def test_no_failures_and_no_need(self):
        v = M.vectors(rows([None] * 4, [1, 2, 3, 4], need=0.0))
        s = M.single(v, ages=(90,))
        self.assertEqual(s["median_depletion_age_given_failure"]["status"], "no_failures")
        self.assertIsNone(s["goal_completion_mean"])                          # not 1.0

    def test_identical_is_not_dominance(self):
        v = M.vectors(rows([None, 1, None, None] * 25, [5, 0, 7, 9] * 25))
        p = M.paired(v, v)
        self.assertEqual(p["dominance_score"]["value"], 0)
        self.assertEqual(p["d_success_points_90"]["value"], 0.0)

    def test_clearly_better_dominates(self):
        n = 200
        ci = M.vectors(rows([1 if i % 2 else None for i in range(n)], [0 if i % 2 else 100 for i in range(n)]))
        pi = M.vectors(rows([None] * n, [100 + i for i in range(n)]))
        p = M.paired(ci, pi)
        self.assertEqual(p["dominance_score"]["label"], "dominates")
        self.assertGreater(p["d_success_points_90"]["value"], 40)

    def test_noise_is_not_dominance(self):
        # PI better on 6 of 100 paths, worse on 5: success difference is noise
        dc = [None] * 100
        dp = [None] * 100
        for i in range(6):
            dc[i] = 1
        for i in range(6, 11):
            dp[i] = 1
        wc = [10.0] * 100
        wp = [10.0] * 100
        p = M.paired(M.vectors(rows(dc, wc)), M.vectors(rows(dp, wp)))
        self.assertEqual(p["dominance_score"]["parts"]["success"], 0)
        self.assertIn("no clear", p["d_success_points_90"]["reading"])

    def test_different_paths_refused(self):
        a, b = M.vectors(rows([None, None], [1, 2])), M.vectors(rows([None, None, None], [1, 2, 3]))
        with self.assertRaises(ValueError):
            M.paired(a, b)


if __name__ == "__main__":
    unittest.main()
