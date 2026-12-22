"""LOOP D-026 (25 Nov 2026): one money outcome = end wealth after the tax embedded in tax-deferred money; tax+costs is report-only; narrow risk-only route for a client who asked for less risk."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cmpengine import dominance as D  # noqa: E402
from test_dominance_m072 import F, cand, paths, returns  # noqa: E402

FW = dict(F, investable_wealth=1e6, risk_direction="same")


def run(ci, pi, facts=FW, rpi=None):
    return D.decide([cand("CI", "current", ci), cand("PI", "pi", pi)], facts, D.backtest_noise({"CI": returns(), "PI": rpi if rpi is not None else returns()}), 95.0)


def with_tax(pp, tax=None, costs=None):
    for i in pp:
        if tax is not None:
            pp[i]["lifetime_tax"] = tax + 1000.0 * (i % 5)
        if costs is not None:
            pp[i]["lifetime_costs"] = costs
    return pp


class MoneyOutcome(unittest.TestCase):
    def test_more_wealth_with_more_tax_is_a_switch(self):                     # the C13 / C03 shape: wealth up, tax paid up
        d = run(paths(), with_tax(paths(wealth=1.06e6), tax=2.4e5))
        self.assertEqual((d["verdict"], d["winner"]), ("switch", "PI"))
        rows = {r["crit"]: r for r in d["per_pi"]["PI"]["rows"]}
        self.assertEqual(rows["tax_costs"]["status"], "worse")                  # still reported
        self.assertEqual(d["per_pi"]["PI"]["class"], "dominates")

    def test_a_tax_only_improvement_is_no_reason_to_switch(self):
        d = run(paths(), with_tax(paths(), tax=1.5e5))
        self.assertEqual(d["verdict"], "keep")
        self.assertNotEqual(d["per_pi"]["PI"]["class"], "dominates")

    def test_wealth_that_is_only_deferred_tax_is_not_a_gain(self):
        ci = paths()
        pi = paths(wealth=1.06e6)
        for i in ci:
            ci[i]["terminal_after_tax"] = 1.0e6
        for i in pi:
            pi[i]["terminal_after_tax"] = 0.99e6                                # +6% gross, but a bigger tax bill is embedded in it
        d = run(ci, pi)
        self.assertNotEqual(d["verdict"], "switch")


class RiskOnly(unittest.TestCase):
    def tamed(self):
        r = returns()
        return np.where(r < -0.03, r * 0.3, r)

    def test_a_lower_worst_fall_counts_for_a_client_who_asked_for_less_risk(self):
        d = run(paths(), paths(wealth=1.0e6), facts=dict(FW, risk_direction="less"), rpi=self.tamed())
        rows = {r["crit"]: r for r in d["per_pi"]["PI"]["rows"]}
        self.assertIn(rows["maxdd"]["status"], ("better",))
        self.assertEqual((d["verdict"], d["winner"]), ("switch", "PI"))

    def test_the_same_improvement_is_immaterial_for_a_client_who_asked_for_the_same_risk(self):
        d = run(paths(), paths(wealth=1.0e6), facts=dict(FW, risk_direction="same"), rpi=self.tamed())
        self.assertEqual((d["verdict"], d["keep_basis"]), ("keep", "immaterial"))


if __name__ == "__main__":
    unittest.main()
