""" (2 Dec 2026): outputs only. R2 of the retirement fixes note: when the tax engine refuses a state, the summary says so in structured fields and the total is unchanged (state tax counts as zero, the product side's decision).
R4: wash sales are not modelled: one flag and one output. Run: python -m unittest discover -s tests -p test_state_tax_missing.py"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import retirement  # noqa: E402
from retirement import price_models  # noqa: E402

sys.path.insert(0, str(ROOT / "tax_engine"))
from annual_tax import state_pipeline  # noqa: E402  (the tax engine's own module, as tax_real imports it)

CLASSES = ["us_large_cap", "us_growth_nasdaq", "us_total_mid_small", "international_equity", "individual_stock", "real_estate_listed",
           "bonds_nominal", "tips", "cash_and_t_bills", "bank_deposit_cd", "balanced_target_date", "gold_and_commodities", "crypto"]
NEW_KEYS = ("state_tax_complete", "state_tax_missing_years", "state_tax_missing_share", "state_tax_missing_reason", "wash_sales_modelled")


def refusal(*a, **k):
    return {"state": "XX", "status": "refused", "issues": ["no usable standard deduction"], "income_tax": None}


def zero(*a, **k):
    return {"state": "XX", "status": "resolved", "issues": [], "income_tax": 0.0}


class StateTaxMissing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = ROOT / "test_cases" / "case_1_single_retiree"
        cls.persona, cls.ci = retirement.load_json(base / "persona.json"), retirement.load_json(base / "ci.json")
        cls.scen = price_models.fixed_rate(60, real_return={c: 0.03 for c in CLASSES}, inflation=0.02, income_yield={}, monthly=True)

    def run_it(self, tax_part="real"):
        return retirement.project(self.persona, self.ci, {"tax_part": tax_part, "last_age": 83, "rebalancing": "none"}, scenario_set=self.scen)

    def test_a_refused_state_is_reported_and_the_total_is_unchanged(self):
        with mock.patch.object(state_pipeline, "calculate_state", refusal):
            r = self.run_it()
        with mock.patch.object(state_pipeline, "calculate_state", zero):
            z = self.run_it()
        s = r["summary"]
        self.assertIs(s["state_tax_complete"], False)
        self.assertEqual(s["state_tax_missing_years"], sorted({x["year"] for x in r["path"]}))
        self.assertEqual(s["state_tax_missing_share"], 1.0)
        self.assertIn("is not computed", s["state_tax_missing_reason"])
        self.assertIn("no usable standard deduction", s["state_tax_missing_reason"])
        self.assertTrue(any("state tax is missing from this year's tax" in f for f in r["run_record"]["flags"]))      # the old flag stays
        self.assertEqual(s["lifetime_tax"], z["summary"]["lifetime_tax"])                                              # state tax counted as zero: nothing else changed
        self.assertEqual([x["wealth_end"] for x in r["path"]], [x["wealth_end"] for x in z["path"]])
        self.assertIs(z["summary"]["state_tax_complete"], True)
        self.assertEqual(z["summary"]["state_tax_missing_years"], [])
        self.assertEqual(z["summary"]["state_tax_missing_share"], 0.0)
        self.assertIsNone(z["summary"]["state_tax_missing_reason"])

    def test_tax_switched_off_says_nothing_about_state_tax(self):
        s = self.run_it("none")["summary"]
        self.assertIsNone(s["state_tax_complete"])
        self.assertEqual(s["state_tax_missing_years"], [])
        self.assertEqual(s["state_tax_missing_share"], 0.0)

    def test_wash_sales_are_said_not_to_be_modelled(self):
        for part in ("real", "none"):
            r = self.run_it(part)
            self.assertIs(r["summary"]["wash_sales_modelled"], False)
            self.assertTrue(any("wash sales are not modelled" in f for f in r["run_record"]["flags"]))

    def test_the_new_keys_are_added_not_replacing_anything(self):
        s = self.run_it("none")["summary"]
        for k in NEW_KEYS + ("lifetime_tax", "wealth_at_last_age", "success_probability"):
            self.assertIn(k, s)


if __name__ == "__main__":
    unittest.main()
