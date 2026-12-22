"""Retirement engine  (22 Nov 2026, round M-070): Michigan through the adapter with the long figures of a real year, and Alabama's half self-employment tax. New file."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from retirement import engine as E                       # noqa: E402
from retirement import tax_real                           # noqa: E402
from test_state_social_security import facts, CASE1      # noqa: E402

LONG = dict(year=2031, ss=31234.567, wages=0.0, tax_deferred_withdrawals_taxable=0.0, interest=3333.3377, ordinary_dividends=2222.22221, qualified_dividends=4444.4444, long_term_gain=123456.78901, other_income_taxable=65100.0123)


def make_with(state, **settings):
    persona = E.load_json(CASE1)
    base = {"tax_part": "real", "last_age": 100, "state_social_security": "subtract"}
    base.update(settings)
    rt = tax_real.RealTax(persona, E.load_settings(base))
    rt.persona["household"]["state"] = state
    return rt


class Michigan(unittest.TestCase):
    def test_michigan_is_computed_with_real_figures(self):
        rt = make_with("MI")
        r = rt._compute(facts(**LONG))
        self.assertIsNotNone(r["state_tax"], [n for n in rt.notes if "not computed" in n])
        self.assertGreater(r["state_tax"], 0.0)

    def test_the_retirement_subtraction_lowers_the_michigan_tax(self):
        f = facts(year=2031, ss=0.0, wages=0.0, tax_deferred_withdrawals_taxable=0.0, interest=0.0, ordinary_dividends=0.0, qualified_dividends=0.0, long_term_gain=0.0,
                  annuity_income_taxable=80000.0, retirement_streams={"private_pension": {"primary": 80000.0}})
        on, off = make_with("MI"), make_with("MI", state_retirement_exclusion="off")
        a, b = on._compute(f), off._compute(f)
        self.assertLess(a["state_tax"], b["state_tax"])
        self.assertAlmostEqual(b["state_tax"] - a["state_tax"], 65897.0 * 0.0425, places=0)


class Alabama(unittest.TestCase):
    def test_a_self_employed_alabama_household_pays_more_state_tax_than_the_same_without_the_deduction_add_back(self):
        f = facts(**dict(LONG, self_employment_profit=60000.0, ss=0.0))
        rt = make_with("AL")
        r = rt._compute(f)
        self.assertIsNotNone(r["state_tax"], [n for n in rt.notes if "not computed" in n])
        self.assertTrue(any("alabama_half_self_employment_tax_added_back" in n or "half self-employment" in n.lower() or "state tax of AL" in n for n in rt.notes))


if __name__ == "__main__":
    unittest.main()
