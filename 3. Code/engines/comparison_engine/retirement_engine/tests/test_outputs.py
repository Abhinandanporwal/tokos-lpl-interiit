""": the output parameters of OUTPUT_PARAMETERS.md (retirement/outputs.py), checked by hand on two made-up paths."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import retirement  # noqa: E402
from retirement import outputs  # noqa: E402
from test_engine import ManyPaths, load  # noqa: E402

OLD_KEYS = ("share_of_paths_with_money_left_by_age", "depletion_age_by_path", "share_of_paths_with_any_shortfall", "wealth_at_last_age",
            "wealth_net_of_unfunded", "lifetime_unfunded_spending", "lifetime_tax", "lifetime_costs", "years_of_shortfall", "rebalancing", "report_ages", "horizon")


class Outputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p, c = load("case_1_single_retiree", income=False)
        cls.persona = p
        cls.r = retirement.project(p, c, {"tax_part": "none", "last_age": 110}, ManyPaths.two_paths(40))
        cls.s = cls.r["summary"]

    def test_old_keys_are_all_still_there(self):
        for k in OLD_KEYS:
            self.assertIn(k, self.s)

    def test_success_and_the_age_it_runs_out(self):
        # path 0 runs out at 104 (the  hand test), path 1 never does
        self.assertEqual(self.s["success_probability"]["value"], 0.5)
        self.assertAlmostEqual(self.s["success_probability"]["standard_error"], 0.5 * 0.5 ** 0.5, places=9)    # sqrt(0.25 / 2)
        self.assertEqual(self.s["success_by_age"][103], 1.0)
        self.assertEqual(self.s["success_by_age"][104], 0.5)
        self.assertEqual(self.s["success_by_age"], self.s["share_of_paths_with_money_left_by_age"])          # one rule, two names
        self.assertEqual(self.s["if_it_runs_out_age"]["middle"], 104)
        self.assertEqual(self.s["if_it_runs_out_age"]["paths"], 1)

    def test_wealth_fan_is_the_tenths_of_wealth_at_every_age(self):
        fan = self.s["wealth_fan"]
        rows = self.r["path"]
        self.assertEqual(fan["ages"], sorted({x["age_primary"] for x in rows}))
        for i, a in enumerate(fan["ages"]):
            w0 = next(x["wealth_end"] for x in rows if x["path"] == 0 and x["age_primary"] == a)
            w1 = next(x["wealth_end"] for x in rows if x["path"] == 1 and x["age_primary"] == a)
            lo, hi = min(w0, w1), max(w0, w1)
            self.assertAlmostEqual(fan["lowest_tenth"][i], lo + 0.1 * (hi - lo), places=6)
            self.assertAlmostEqual(fan["middle"][i], lo + 0.5 * (hi - lo), places=6)
            self.assertAlmostEqual(fan["highest_tenth"][i], lo + 0.9 * (hi - lo), places=6)
        # the last age of the fan is wealth at the last age
        self.assertAlmostEqual(fan["middle"][-1], self.s["wealth_at_last_age"]["middle"], places=6)

    def test_after_tax_wealth_without_tax_is_wealth(self):
        # tax switched off: the average tax rate is 0, so nothing is netted
        self.assertAlmostEqual(self.s["wealth_at_last_age_after_tax"]["middle"], self.s["wealth_at_last_age"]["middle"], places=6)
        self.assertEqual(self.s["wealth_fan_after_tax"]["middle"], self.s["wealth_fan"]["middle"])

    def test_unfunded_share_and_yearly_amount(self):
        pp = outputs.per_path(self.r["path"], self.persona["retirement"]["withdrawal_start_age"], 0.025)
        self.assertEqual(pp[1]["unfunded_share"], 0.0)
        self.assertGreater(pp[0]["unfunded_share"], 0.0)
        self.assertAlmostEqual(self.s["unfunded_share"], pp[0]["unfunded_share"] / 2, places=12)
        self.assertEqual(self.s["yearly_amount"]["middle"], self.s["yearly_amount"]["lowest_tenth"])    # both paths start from the same wealth

    def test_cashflow_by_age_has_the_income_lines(self):
        row = self.s["cashflow_by_age"][-1]
        for k in ("social_security", "annuity_income", "other_income", "withdrawn_from_portfolio_net", "net_spendable_after_tax",
                  "tax_total", "share_of_paths_short", "wealth_end"):
            self.assertIn(k, row)
        self.assertEqual(row["share_of_paths_short"], 0.5)

    def test_essential_spending_is_left_out_when_the_share_is_not_given(self):
        self.assertIsNone(self.s["essential_spending_met"])

    def test_costs_are_not_counted_twice(self):
        rows = [{"path": 0, "year": 2027, "age_primary": 70, "phase": "withdrawing", "costs": 10.0, "rebalance_costs": 4.0, "wealth_end": 1.0}]
        self.assertEqual(outputs.per_path(rows, 65, 0.025)[0]["lifetime_costs"], 10.0)


if __name__ == "__main__":
    unittest.main()
