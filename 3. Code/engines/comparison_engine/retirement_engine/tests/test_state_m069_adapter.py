"""Retirement engine  (21 Nov 2026, round M-069): the adapter with the tax engine.
Rhode Island's Social Security rule, Utah's credit action, Alabama through the own-base approximation with its chart and the federal tax deduction, Utah's state tax with its credits,
and the statement setting for Minnesota's public pension. New file; the two Social Security test files only changed their silent-state stand-in."""
import pathlib
import sys
import unittest
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from retirement import engine as E                       # noqa: E402
from retirement import state_social_security as SSS      # noqa: E402
from retirement import tax_real                           # noqa: E402
from test_state_social_security import facts, CASE1      # noqa: E402

D = Decimal


def make_with(state, **settings):
    persona = E.load_json(CASE1)
    base = {"tax_part": "real", "last_age": 100, "state_social_security": "subtract"}
    base.update(settings)
    rt = tax_real.RealTax(persona, E.load_settings(base))
    rt.persona["household"]["state"] = state
    return rt


class RhodeIsland(unittest.TestCase):
    def test_the_rule_is_built_from_the_table(self):
        info = SSS.treatment("RI")
        self.assertEqual(info["action"], "ri_fra_cliff")
        self.assertEqual({k: int(v) for k, v in info["limits"].items()}, {"single": 107000, "hoh": 107000, "mfs": 107000, "mfj": 133750, "qss": 133750})

    def test_decide(self):
        info = SSS.treatment("RI")
        self.assertEqual(SSS.decide(info, "single", D(20000), D(100000), [68]), (D(20000), "subtracted"))
        self.assertEqual(SSS.decide(info, "single", D(20000), D(107000), [68]), (D(0), "agi_above_limit"))
        self.assertEqual(SSS.decide(info, "single", D(20000), D(100000), [66]), (D(0), "age_condition_not_met"))
        self.assertEqual(SSS.decide(info, "mfj", D(30000), D(120000), [68, 60]), (D(15000), "partial"))

    def test_utah_credit_action(self):
        self.assertEqual(SSS.treatment("UT")["action"], "credit_in_state_calculator")
        self.assertEqual(SSS.decide(SSS.treatment("UT"), "single", D(20000), D(60000), [70]), (D(0), "credit_in_state_calculator"))

    def test_the_adapter_subtracts_for_a_retiree_at_full_retirement_age(self):
        rt = make_with("RI")
        r = rt._compute(facts(tax_deferred_withdrawals_taxable=0.0, interest=0.0, ordinary_dividends=0.0, qualified_dividends=0.0, long_term_gain=0.0, ss=52000.0))
        self.assertEqual(r["detail"]["state_social_security_outcome"], "subtracted")


class AlabamaAndUtah(unittest.TestCase):
    def test_alabama_is_computed_with_the_federal_tax_deduction(self):
        rt = make_with("AL")
        r = rt._compute(facts())
        self.assertIsNotNone(r["state_tax"])
        self.assertTrue(any("federal" in n and "Alabama" in n or "state tax of AL" in n for n in rt.notes))
        off = make_with("AL", state_own_base_approximation="off")._compute(facts())
        self.assertIsNone(off["state_tax"])

    def test_alabama_with_the_long_figures_of_a_real_year_is_computed(self):
        """M-069 regression: Alabama was refused ('supplied amounts exceed the exact arithmetic') with figures that have many digits, and the projection then had no state tax"""
        rt = make_with("AL")
        r = rt._compute(facts(year=2031, ss=31234.567, tax_deferred_withdrawals_taxable=0.0, interest=3333.3377, ordinary_dividends=2222.22221, qualified_dividends=4444.4444,
                              long_term_gain=123456.78901, other_income_taxable=65100.0123))
        self.assertIsNotNone(r["state_tax"], [n for n in rt.notes if "not computed" in n])

    def test_utah_is_computed_with_its_credits(self):
        rt = make_with("UT")
        r = rt._compute(facts())
        self.assertIsNotNone(r["state_tax"])
        self.assertGreaterEqual(r["state_tax"], 0.0)
        self.assertTrue(any("Social Security is not subtracted; the state gives a credit" in n for n in rt.notes))


class PublicPensionStatement(unittest.TestCase):
    def test_the_setting_is_validated_and_defaults_off(self):
        self.assertEqual(make_with("MN").pp_statement, "off")
        with self.assertRaises(ValueError):
            make_with("MN", state_public_pension_without_social_security="maybe")

    def test_minnesota_public_pension_applies_only_on_the_statement(self):
        f = facts(tax_deferred_withdrawals_taxable=0.0, interest=0.0, ordinary_dividends=0.0, qualified_dividends=0.0, long_term_gain=0.0, ss=0.0,
                  retirement_streams={"government_pension": {"primary": 60000.0}}, annuity_income_taxable=60000.0)
        off, on = make_with("MN"), make_with("MN", state_public_pension_without_social_security="on")
        a, b = off._compute(f), on._compute(f)
        self.assertEqual(D(str(a["detail"].get("state_retirement_exclusion") or 0)), D(0))
        self.assertGreater(D(str(b["detail"]["state_retirement_exclusion"])), D(0))
        self.assertLess(b["state_tax"], a["state_tax"])


if __name__ == "__main__":
    unittest.main()
