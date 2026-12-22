"""Stage 3 strategies on simulated data with a known answer (seeded): each must be a proper distribution, and the leverage and skew models
must win where the data have leverage or skew."""
import pathlib
import sys
import unittest

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import strategies as S  # noqa: E402
import strategies_ext as X  # noqa: E402,F401

N, T0 = 700, 400


def scores(x, names, refit=60):
    r = S.walk_forward(x, names, T0, refit)
    return {n: float(np.mean(r[n]["ls"])) for n in names}


class Ext(unittest.TestCase):
    def test_every_new_strategy_is_a_proper_distribution(self):
        x = np.random.default_rng(1).standard_t(5, 300) * 0.01
        grid = np.linspace(-0.2, 0.2, 8001)
        for n in X.EXT_NAMES:
            st = S.STRATEGIES[n]
            p = st.predict(st.fit(x, x.mean()), x, x.mean())
            self.assertAlmostEqual(p.cdf(-5.0), 0.0, places=2, msg=n)
            self.assertAlmostEqual(p.cdf(5.0), 1.0, places=2, msg=n)
            self.assertAlmostEqual(float(np.trapezoid(np.exp([p.logpdf(g) for g in grid]), grid)), 1.0, delta=0.03, msg=n)

    def test_leverage_data_favour_gjr_and_egarch_over_symmetric_garch(self):
        rng, x, h = np.random.default_rng(2), np.zeros(N), 0.0001
        for i in range(N):
            z = rng.standard_normal()
            x[i] = np.sqrt(h) * z
            h = 0.00001 + (0.02 + 0.20 * (x[i] < 0)) * x[i] ** 2 + 0.85 * h
        s = scores(x, ["garch11_t", "gjr_garch_t", "egarch_t"])
        self.assertGreater(s["gjr_garch_t"], s["garch11_t"])
        self.assertGreater(s["egarch_t"], s["garch11_t"])

    def test_skewed_data_favour_skewt_over_symmetric_t(self):
        rng = np.random.default_rng(3)
        z = rng.standard_t(6, N * 2)
        x = 0.01 * np.where(z < 0, z * 1.6, z * 0.6)      # strongly left-skewed
        s = scores(x, ["garch_skewt", "garch11_t"])
        self.assertGreater(s["garch_skewt"], s["garch11_t"])

    def test_ewma_and_har_run_on_clustered_data_and_beat_constant_swing(self):
        rng, x, h = np.random.default_rng(4), np.zeros(N), 0.0004
        for i in range(N):
            x[i] = np.sqrt(h) * rng.standard_normal()
            h = 0.00002 + 0.12 * x[i] ** 2 + 0.85 * h
        s = scores(x, ["normal", "ewma94_t", "har_t", "fhs_garch"])
        for n in ("ewma94_t", "har_t", "fhs_garch"):
            self.assertGreater(s[n], s["normal"], n)


if __name__ == "__main__":
    unittest.main()
