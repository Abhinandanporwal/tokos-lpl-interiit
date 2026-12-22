"""Covariance strategies on simulated data with a known answer (seeded)."""
import pathlib
import sys
import unittest

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import covariance as C  # noqa: E402


def sim(n, p, rho, seed):
    rng = np.random.default_rng(seed)
    R = np.full((p, p), rho)
    np.fill_diagonal(R, 1.0)
    return rng.multivariate_normal(np.zeros(p), R * 0.0016, n)


class Covariance(unittest.TestCase):
    def test_shrinkage_is_strong_when_truth_is_constant_correlation_and_data_short(self):
        _, k = C.shrunk_corr(sim(60, 8, 0.5, 1))
        self.assertGreater(k, 0.5)

    def test_shrinkage_is_weaker_with_lots_of_data(self):
        self.assertLess(C.shrunk_corr(sim(3000, 8, 0.5, 2))[1], C.shrunk_corr(sim(60, 8, 0.5, 2))[1])

    def test_all_strategies_run_and_are_finite_and_shrunk_beats_sample_on_short_data(self):
        X = sim(110, 8, 0.5, 3)
        r = C.walk_forward_cov(X, 60, refit=10)
        for n, v in r.items():
            self.assertTrue(np.all(np.isfinite(v)), n)
        self.assertGreater(np.mean(r["lw_constcorr"]), np.mean(r["sample"]))

    def test_correlation_matrices_are_valid(self):
        Z = sim(80, 6, 0.4, 4)
        R, _ = C.shrunk_corr(Z / Z.std(axis=0))
        self.assertTrue(np.all(np.linalg.eigvalsh(R) > 0))
        self.assertTrue(np.allclose(np.diag(R), 1.0))


if __name__ == "__main__":
    unittest.main()
