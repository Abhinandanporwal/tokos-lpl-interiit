"""Candidate gold and crypto models: shape, positivity, parameter sanity. Run: python -B -m unittest discover -s price_model_lab -p "test_gc_models.py" """
import math
import pathlib
import sys
import unittest

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gc_models as M  # noqa: E402


def garch_data(n, seed, nu=6.0, a=0.08, b=0.9, v=1e-4):
    rng = np.random.default_rng(seed)
    z = rng.standard_t(nu, size=n) * math.sqrt((nu - 2) / nu)
    h, out = v, np.empty(n)
    for t in range(n):
        out[t] = math.sqrt(h) * z[t]
        h = v * (1 - a - b) + a * out[t] ** 2 + b * h
    return out


class Candidates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = garch_data(1000, 1)
        cls.fits = {k: f(cls.e) for k, f in M.FITS.items()}

    def test_every_model_fits_and_gives_positive_forecasts_of_the_right_length(self):
        for k, p in self.fits.items():
            self.assertIsNotNone(p, k)
            h = M.variances(self.e, p)
            self.assertEqual(len(h), len(self.e) + 1, k)
            self.assertTrue((h > 0).all() and np.isfinite(h).all(), k)
            ld = M.logdens(self.e, p)
            self.assertEqual(len(ld), len(self.e), k)
            self.assertTrue(np.isfinite(ld).all(), k)
            self.assertTrue(2.3 <= p["nu"] <= 50, k)

    def test_the_fitted_variance_level_is_near_the_sample_variance(self):
        for k, p in self.fits.items():
            self.assertAlmostEqual(float(np.mean(M.variances(self.e, p)[:-1]) / self.e.var()), 1.0, delta=0.35, msg=k)

    def test_persistent_garch_data_gives_persistent_fits(self):
        self.assertGreater(self.fits["bt_egarch"]["phi"], 0.85)
        self.assertGreater(self.fits["cgarch"]["rho"], 0.9)

    def test_figarch_weights_are_zero_without_memory_and_nonnegative_for_typical_values(self):
        self.assertTrue(np.allclose(M.fig_weights(0.0, 0.0, 0.0), 0.0))
        lam = M.fig_weights(0.4, 0.2, 0.5)
        self.assertTrue((lam >= -1e-12).all() and lam.sum() < 1.0)
        self.assertGreater(lam[0], lam[10])                       # hyperbolic decay

    def test_the_regime_model_labels_regime_one_as_the_calmer_one(self):
        p = self.fits["msgarch"]
        self.assertLessEqual(p["w1"] / max(1 - p["a1"] - p["b1"], 1e-6), p["w2"] / max(1 - p["a2"] - p["b2"], 1e-6) + 1e-9)

    def test_scaling_the_data_does_not_change_the_fit_in_scaled_units(self):
        p1, p2 = M.fit_bt_egarch(self.e), M.fit_bt_egarch(1000 * self.e)
        self.assertAlmostEqual(p1["phi"], p2["phi"], delta=1e-3)
        self.assertAlmostEqual(p2["c"] / p1["c"], 1000.0, delta=1e-6)

    def test_the_gap_multiplier_model_recovers_a_calendar_time_effect_and_gives_positive_variances(self):
        rng = np.random.default_rng(3)
        n = 1500
        g = np.where(np.arange(n) % 5 == 0, 3.0, 1.0)                      # every fifth return covers three calendar days
        e = garch_data(n, 4, nu=8.0) * np.sqrt(1.0 + 1.0 * (g - 1.0))      # variance tripled on gap days (theta = 1)
        p = M.fit_garch_gap(e, g)
        self.assertIsNotNone(p)
        self.assertGreater(p["th"], 0.5)
        h = M.var_garch_gap(e, list(g) + [1.0], p)
        self.assertEqual(len(h), n + 1)
        self.assertTrue((h > 0).all())
        self.assertGreater(h[:-1][g == 3.0].mean(), 1.5 * h[:-1][g == 1.0].mean())

    def test_the_regime_filter_returns_weights_and_regime_variances_for_every_day_and_the_next(self):
        p = self.fits["msgarch"]
        var, ld, w, h1, h2 = M._ms(self.e, p)
        self.assertTrue(len(var) == len(w) == len(h1) == len(h2) == len(self.e) + 1 and len(ld) == len(self.e))
        self.assertTrue(np.allclose(np.array(var), np.array(w) * np.array(h1) + (1 - np.array(w)) * np.array(h2)))


if __name__ == "__main__":
    unittest.main()
