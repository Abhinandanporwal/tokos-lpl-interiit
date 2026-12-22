"""LOOP D-019 (25 Nov 2026): a switch must be worth making: money gain of at least 1% of the investable wealth, or the plan funded on at least one more path in a hundred."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cmpengine import dominance as D  # noqa: E402
from test_dominance_m072 import F, cand, paths, returns  # noqa: E402

FW = dict(F, investable_wealth=1e6)


def run(ci, pi, facts=FW):
    return D.decide([cand("CI", "current", ci), cand("PI", "pi", pi)], facts, D.backtest_noise({"CI": returns(), "PI": returns()}), 95.0)


class Floor(unittest.TestCase):
    def test_a_gain_of_six_percent_is_a_switch(self):
        d = run(paths(), paths(wealth=1.06e6))
        self.assertEqual((d["verdict"], d["winner"]), ("switch", "PI"))

    def test_a_gain_of_a_few_tenths_of_a_percent_is_kept_as_immaterial(self):
        d = run(paths(), paths(wealth=1.004e6))
        self.assertEqual((d["verdict"], d["keep_basis"]), ("keep", "immaterial"))
        self.assertEqual(d["per_pi"]["PI"]["class"], "immaterial")
        self.assertIn("less than 1% of your investments", d["flips"][0]["sentence"])
        self.assertEqual(D.confidence(d)["grade"], "MEDIUM")

    def test_more_funded_paths_count_as_material_without_a_wealth_gain(self):
        d = run(paths(fail_first=30), paths())
        self.assertEqual((d["verdict"], d["winner"]), ("switch", "PI"))

    def test_without_the_investable_wealth_the_floor_is_off(self):
        d = run(paths(), paths(wealth=1.004e6), facts=F)
        self.assertEqual((d["verdict"], d["winner"]), ("switch", "PI"))

    def test_a_tax_and_cost_only_worsening_is_no_longer_a_veto_LOOP_D026(self):
        pi = paths(wealth=1.004e6)                       # +0.4% wealth: immaterial, and tax+costs worse is report-only now, so it is NOT a trade-off
        for i in pi:
            pi[i]["lifetime_costs"] = 8e4
        d = run(paths(), pi)
        self.assertEqual((d["verdict"], d["keep_basis"]), ("keep", "immaterial"))

if __name__ == "__main__":
    unittest.main()
