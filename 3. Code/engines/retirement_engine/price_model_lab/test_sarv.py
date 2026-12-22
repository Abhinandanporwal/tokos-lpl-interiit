"""AR-SARV: the properties the comparison relies on. Run from the folder root: python -B -m unittest discover -s price_model_lab -p "test_sarv.py" """
import math
import pathlib
import sys
import unittest

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import sarv  # noqa: E402

NU = 8.0


def shocks(n, T, seed):
    rng = np.random.default_rng(seed)
    z = rng.standard_t(NU, size=(n, T)) * math.sqrt((NU - 2) / NU)
    return z, rng.standard_normal((n, T))


class ArSarv(unittest.TestCase):
    def test_e_abs_z_matches_the_normal_limit_and_a_simulation(self):
        self.assertAlmostEqual(sarv.abs_z_mean(1e6), math.sqrt(2 / math.pi), places=3)
        z, _ = shocks(1, 400000, 1)
        self.assertAlmostEqual(float(np.abs(z).mean()), sarv.abs_z_mean(NU), delta=0.01)

    def test_the_fit_recovers_the_persistence_of_simulated_data_and_is_scale_free(self):
        true = {"m": 0.8, "beta": 0.95, "q": 0.12, "c": 0.01}
        z, u = shocks(1, 3000, 2)
        x = sarv.simulate(true, z, u)[0]
        p = sarv.fit(x, NU)
        self.assertAlmostEqual(p["beta"], 0.95, delta=0.07)
        self.assertTrue(0.7 < sarv.stationary_second_moment(p) < 1.4)
        p100 = sarv.fit(100 * x, NU)                      # the scale of the data does not matter
        self.assertAlmostEqual(p100["beta"], p["beta"], delta=0.02)
        self.assertAlmostEqual(p100["m"], p["m"], delta=0.02)

    def test_forecasts_track_the_true_volatility_better_than_a_constant(self):
        true = {"m": 0.8, "beta": 0.97, "q": 0.10, "c": 0.01}
        n, T = 1, 3000
        z, u = shocks(n, T, 3)
        # simulate with the true volatility path kept, to compare the forecast with it
        m, beta, q, c = true["m"], true["beta"], true["q"], true["c"]
        kappa = 1.0 / math.sqrt(sarv.stationary_second_moment(true))
        s, sig, x = m, [], []
        for t in range(T):
            sig.append(c * kappa * s)
            x.append(sig[-1] * z[0, t])
            s = max(m + beta * (s - m) + q * u[0, t], sarv.FLOOR * m)
        x, sig = np.array(x), np.array(sig)
        p = sarv.fit(x, NU)
        h = sarv.variance_forecasts(x, p)
        self.assertEqual(len(h), T + 1)
        self.assertTrue((h > 0).all())
        self.assertGreater(np.corrcoef(np.sqrt(h[:-1]), sig)[0, 1], 0.5)

    def test_the_variance_adds_the_state_uncertainty_in_the_p_variant(self):
        z, u = shocks(1, 1000, 4)
        x = sarv.simulate({"m": 0.8, "beta": 0.95, "q": 0.12, "c": 0.01}, z, u)[0]
        p = sarv.fit(x, NU)
        self.assertTrue((sarv.variance_forecasts(x, p, True) > sarv.variance_forecasts(x, p, False)).all())

    def test_variance_targeting_makes_the_simulated_variance_match_the_sample(self):
        z, u = shocks(400, 1500, 5)
        p = {"m": 0.9, "beta": 0.95, "q": 0.2, "c": 0.01, "b": sarv.abs_z_mean(NU)}
        v = float(sarv.simulate(p, z, u, True).var())
        self.assertAlmostEqual(v, 0.01 ** 2, delta=0.01 ** 2 * 0.1)

    def test_the_floor_keeps_volatility_positive_even_with_huge_state_noise(self):
        z, u = shocks(50, 800, 6)
        out = sarv.simulate({"m": 1.0, "beta": 0.5, "q": 3.0, "c": 0.01}, z, u, False)
        self.assertTrue(np.isfinite(out).all())

    def test_standardised_residuals_have_unit_scale_on_matching_data(self):
        z, u = shocks(1, 4000, 7)
        x = sarv.simulate({"m": 0.8, "beta": 0.95, "q": 0.12, "c": 0.01}, z, u)[0]
        zz = sarv.standardised_residuals(x, sarv.fit(x, NU))
        self.assertTrue(0.7 < float(zz.std()) < 1.4)

    def test_sr_sarv_fits_and_forecasts_positive_variances_and_the_normal_constants_option_works(self):
        z, u = shocks(1, 2500, 8)
        x = sarv.simulate({"m": 0.8, "beta": 0.95, "q": 0.12, "c": 0.01}, z, u)[0]
        pr = sarv.fit_sr(x)
        self.assertTrue(0.0 < pr["beta"] < 1.0 and pr["m"] > 0 and pr["q"] > 0)
        h = sarv.variance_forecasts_sr(x, pr)
        self.assertEqual(len(h), len(x) + 1)
        self.assertTrue((h > 0).all())
        pn = sarv.fit(x, None)                                           # the paper's normal constants
        self.assertAlmostEqual(pn["b"], math.sqrt(2 / math.pi), places=12)


if __name__ == "__main__":
    unittest.main()
