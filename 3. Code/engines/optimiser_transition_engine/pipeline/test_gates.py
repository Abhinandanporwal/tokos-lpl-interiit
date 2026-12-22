import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gates as G


class T(unittest.TestCase):
    def test_identical_passes(self):
        d = [None, 92, None, 85, 99, None, 88, None]
        r = G.relative_longevity_gate(d, list(d), [80, 90, 95])
        self.assertTrue(r["passed"])
        self.assertTrue(all(x["delta"] == 0 and x["se"] == 0 for x in r["by_age"]))

    def test_underfunded_client_is_not_failed_for_being_low(self):
        ci = [70, 72, 75, 78, 80, 82, 90, None]                     # most paths run out: the CI itself is far below any floor
        r = G.relative_longevity_gate(ci, list(ci), [90])
        self.assertTrue(r["passed"])

    def test_clearly_worse_fails(self):
        ci = [None] * 100
        pi = [None] * 70 + [88] * 30                                # 30 paths now run out before 90
        r = G.relative_longevity_gate(ci, pi, [90])
        self.assertFalse(r["passed"])
        self.assertAlmostEqual(r["by_age"][0]["delta"], -0.30)

    def test_clearly_better_passes(self):
        ci = [85] * 40 + [None] * 60
        pi = [None] * 100
        self.assertTrue(G.relative_longevity_gate(ci, pi, [90])["passed"])

    def test_noise_level_loss_passes_and_more_paths_resolve_it(self):
        # the same net 2-point loss (20% of the paths differ, 9: 11 at 100 paths): inside the noise with 100 paths, resolved with 5,000
        def mk(n):
            m = n // 5                                              # discordant paths
            b, c = int(round(0.45 * m)), int(round(0.55 * m))
            ci = [None] * c + [85] * b + [None] * (n - m)           # CI lasts on c paths where PI does not; PI lasts on b paths where CI does not
            pi = [85] * c + [None] * b + [None] * (n - m)
            return ci, pi
        ci, pi = mk(100)
        self.assertTrue(G.relative_longevity_gate(ci, pi, [90])["passed"])
        ci, pi = mk(5000)
        self.assertFalse(G.relative_longevity_gate(ci, pi, [90])["passed"])

    def test_unequal_paths_refused(self):
        with self.assertRaises(ValueError):
            G.relative_longevity_gate([None], [None, None], [90])


if __name__ == "__main__":
    unittest.main()
