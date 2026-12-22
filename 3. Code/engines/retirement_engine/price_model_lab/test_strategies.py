"""Each strategy must win on data built to need it, and must not win on data that does not (simulated, seeded)."""
import pathlib
import sys
import unittest

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import strategies as S  # noqa: E402

N, T0 = 500, 250


def mean_scores(x, names):
    r = S.walk_forward(x, names, T0, refit=25)
    return {n: float(np.mean(r[n]["ls"])) for n in names}


class Strategies(unittest.TestCase):
    def test_fat_tails_favour_student_t(self):
        x = 0.005 + 0.04 * np.random.default_rng(1).standard_t(3.5, N) / np.sqrt(3.5 / 1.5)
        s = mean_scores(x, ["normal", "student_t"])
        self.assertGreater(s["student_t"], s["normal"])

    def test_clustering_favours_garch_and_regime(self):
        rng, x, h = np.random.default_rng(2), np.zeros(N), 0.0004
        for i in range(N):
            x[i] = np.sqrt(h) * rng.standard_normal()
            h = 0.00002 + 0.15 * x[i] ** 2 + 0.80 * h
        s = mean_scores(x, ["normal", "garch11_t", "regime2_vol"])
        self.assertGreater(s["garch11_t"], s["normal"])
        self.assertGreater(s["regime2_vol"], s["normal"])

    def test_carry_over_favours_ar1_and_recovers_phi(self):
        rng, x = np.random.default_rng(3), np.zeros(N)
        for i in range(1, N):
            x[i] = 0.7 * x[i - 1] + 0.01 * rng.standard_normal()
        s = mean_scores(x, ["normal", "ar1_normal"])
        self.assertGreater(s["ar1_normal"], s["normal"])
        self.assertAlmostEqual(S.AR1().fit(x, x.mean())[0], 0.7, delta=0.1)

    def test_plain_normal_data_gives_no_big_win_to_complex_models(self):
        x = 0.006 + 0.04 * np.random.default_rng(4).standard_normal(N)
        s = mean_scores(x, ["normal", "student_t", "garch11_t", "regime2_vol"])
        for n in s:  # a richer model may tie or lose slightly, never win by a wide margin
            self.assertLess(s[n] - s["normal"], 0.05)

    def test_hac_se_matches_ordinary_for_white_noise_and_is_larger_for_clustered_series(self):
        rng = np.random.default_rng(6)
        w = rng.standard_normal(4000)
        self.assertAlmostEqual(S.hac_se(w, 21) / (w.std(ddof=1) / np.sqrt(len(w))), 1.0, delta=0.15)
        a = np.zeros(4000)
        for i in range(1, 4000):
            a[i] = 0.8 * a[i - 1] + rng.standard_normal()
        self.assertGreater(S.hac_se(a, 21), 2.0 * a.std(ddof=1) / np.sqrt(len(a)))

    def test_predictive_distribution_is_proper(self):
        x = np.random.default_rng(5).standard_normal(200) * 0.03
        for n, st in S.STRATEGIES.items():
            p = st.predict(st.fit(x, x.mean()), x, x.mean())
            self.assertAlmostEqual(p.cdf(-9.0), 0.0, places=3, msg=n)
            self.assertAlmostEqual(p.cdf(9.0), 1.0, places=3, msg=n)
            grid = np.linspace(-0.3, 0.3, 6001)
            area = np.trapezoid(np.exp([p.logpdf(g) for g in grid]), grid)
            self.assertAlmostEqual(area, 1.0, delta=0.02, msg=n)


if __name__ == "__main__":
    unittest.main()
