"""D-034 (19 Nov 2026): self-employment tax, its half deduction, the 20% qualified business income deduction, and the client's own net amounts (persona schema 0.13.0:
earned_income.annual_net_profit, other_income[].net_annual_amount). Every expected number is WORKED BY HAND from the 2026 rows of our final tax data (copied into reference/tax_params_2026_selfemp.csv):
  net earnings = 92.35% of the profit;  SE tax = 12.4% of min(net earnings, 184,500) + 2.9% of net earnings;  half of it is deducted;  QBI = profit - half the SE tax.
Single, Texas (no state tax), standard deduction 16,100 (2026).
  profit 100,000:  net earnings 92,350;  SE tax = 0.124 x 92,350 + 0.029 x 92,350 = 11,451.40 + 2,678.15 = 14,129.55;  half = 7,064.775;  ordinary income = 92,935.225
                   taxable income before QBI = 92,935.225 - 16,100 = 76,835.225;  QBI = 92,935.225;  20% of QBI = 18,587.045;  20% of taxable income (no gains) = 15,367.045  -> the cap binds: deduction 15,367.045
  profit 300,000:  net earnings 277,050 > 184,500:  SE tax = 0.124 x 184,500 + 0.029 x 277,050 = 22,878 + 8,034.45 = 30,912.45."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import gateway as G  # noqa: E402
from transition.taxmodel import Events, TaxParams, baseline_from_persona, marginal, tax  # noqa: E402

CI = {"valuation_date": "2026-11-07", "persona_id": "X", "total_value": 1000000.0}
TP = TaxParams()


def persona(profit=None, gross=100000.0, se=True, qbi=True, other=None, state="TX"):
    p, probs = G.profile_persona({"state": state, "filing_status": "single", "age": 50, "earned_income": gross}, CI)
    assert not probs, probs
    ei = p["household"]["primary"]["earned_income"]
    ei["self_employed"] = se
    if profit is not None:
        ei["annual_net_profit"] = profit
    p["household"]["primary"]["qbi_eligible"] = qbi
    p["retirement"]["other_income"] = other or []
    return p


class SelfEmployment(unittest.TestCase):
    def test_se_tax_and_half_deduction_hand_worked(self):
        b = baseline_from_persona(TP, persona(profit=100000.0))
        self.assertAlmostEqual(b.se_tax, 14129.55, places=6)
        self.assertAlmostEqual(b.ordinary, 92935.225, places=6)

    def test_qbi_deduction_is_capped_at_20_percent_of_taxable_income(self):
        b = baseline_from_persona(TP, persona(profit=100000.0))
        t = tax(TP, b, Events())
        self.assertAlmostEqual(t["qbi_deduction"], 15367.045, places=6)
        self.assertAlmostEqual(t["total"] - t["se_tax"], TP.fed_ordinary(76835.225 - 15367.045, "single"), places=6)

    def test_qbi_deduction_is_20_percent_of_qbi_when_that_is_smaller(self):
        b = baseline_from_persona(TP, persona(profit=100000.0))
        b.deduction = 0.0                                                     # taxable income 92,935.225: 20% of it (18,587.045) equals 20% of QBI: take a deduction large enough that the cap is not hit
        b.deduction = 5000.0                                                  # taxable income 87,935.225: cap 17,587.045 < 18,587.045 -> still the cap; use a profit with other income below
        b2 = baseline_from_persona(TP, persona(profit=100000.0))
        b2.ordinary += 50000.0                                                # more ordinary income: taxable income 126,835.225, cap 25,367.045 > 20% of QBI 18,587.045 -> the QBI limit binds
        self.assertAlmostEqual(tax(TP, b2, Events())["qbi_deduction"], 18587.045, places=6)

    def test_wage_base_limits_only_the_social_security_part(self):
        b = baseline_from_persona(TP, persona(profit=300000.0))
        self.assertAlmostEqual(b.se_tax, 30912.45, places=6)

    def test_no_net_profit_stated_gives_an_upper_bound_with_the_gross(self):
        b = baseline_from_persona(TP, persona(profit=None, gross=100000.0))
        self.assertAlmostEqual(b.se_tax, 14129.55, places=6)
        self.assertTrue(any(f.startswith("upper_bound:") for f in b.flags), b.flags)
        c = baseline_from_persona(TP, persona(profit=100000.0))
        self.assertFalse(any(f.startswith("upper_bound:") for f in c.flags))
        self.assertTrue(any(f.startswith("stated:") for f in c.flags))

    def test_a_stated_profit_below_the_gross_lowers_the_tax(self):
        hi = tax(TP, baseline_from_persona(TP, persona(profit=None, gross=100000.0)), Events())["total"]
        lo = tax(TP, baseline_from_persona(TP, persona(profit=60000.0, gross=100000.0)), Events())["total"]
        self.assertLess(lo, hi)

    def test_qbi_is_not_taken_unless_the_person_says_it_is_eligible(self):
        for q in (None, False):
            b = baseline_from_persona(TP, persona(profit=100000.0, qbi=q))
            self.assertEqual(b.qbi, 0.0)
            self.assertEqual(tax(TP, b, Events())["qbi_deduction"], 0.0)
            self.assertTrue(any(f.startswith("assumed:") and "qbi_eligible" in f for f in b.flags))

    def test_above_the_threshold_no_deduction_is_taken_and_it_is_flagged(self):
        b = baseline_from_persona(TP, persona(profit=400000.0))
        t = tax(TP, b, Events())
        self.assertEqual(t["qbi_deduction"], 0.0)
        self.assertIn("qbi_deduction_not_computed_above_the_threshold", t["flag"])

    def test_the_marginal_cost_of_a_sale_does_not_contain_the_se_tax(self):
        b = baseline_from_persona(TP, persona(profit=100000.0))
        ev = Events(lt=20000.0)
        m1 = marginal(TP, b, ev)["total"]
        b.se_tax = 0.0
        m0 = marginal(TP, b, ev)["total"]
        self.assertAlmostEqual(m1, m0, places=9)

    def test_an_employee_is_unchanged(self):
        e = persona(profit=None, gross=100000.0, se=False, qbi=None)
        b = baseline_from_persona(TP, e)
        self.assertEqual(b.se_tax, 0.0)
        self.assertEqual(b.qbi, 0.0)
        self.assertAlmostEqual(b.ordinary, 100000.0, places=6)

    def test_a_net_profit_for_a_person_who_is_not_self_employed_is_ignored_and_flagged(self):
        e = persona(profit=50000.0, gross=100000.0, se=False, qbi=None)
        b = baseline_from_persona(TP, e)
        self.assertAlmostEqual(b.ordinary, 100000.0, places=6)
        self.assertTrue(any(f.startswith("ignored:") for f in b.flags))


class RentalNet(unittest.TestCase):
    def stream(self, **kw):
        s = {"type": "rental", "owner": "primary", "annual_amount": 20000.0, "start_age": 40.0, "end_age": None, "inflation_indexed": True, "taxable_fraction": None, "after_tax_basis": None, "source_state": "TX",
             "foreign_source_country": None, "sponsor_type": None, "material_participation": False, "personal_use_days": 0, "qualified": None, "state_exempt": None, "withholding": 0.0}
        s.update(kw)
        return s

    def test_the_stated_net_replaces_the_amount(self):
        p = persona(se=False, qbi=None, other=[self.stream(net_annual_amount=12000.0)])
        b = baseline_from_persona(TP, p)
        self.assertAlmostEqual(b.ordinary, 100000.0 + 12000.0, places=6)
        self.assertAlmostEqual(b.nii, 12000.0, places=6)
        self.assertTrue(any(f.startswith("stated:other_income[0]") for f in b.flags))

    def test_no_net_stated_keeps_the_amount_and_says_so(self):
        p = persona(se=False, qbi=None, other=[self.stream()])
        b = baseline_from_persona(TP, p)
        self.assertAlmostEqual(b.ordinary, 100000.0 + 20000.0, places=6)
        self.assertTrue(any(f.startswith("assumed_net:other_income[0]") for f in b.flags))

    def test_a_stated_net_of_zero_is_a_statement_not_a_missing_value(self):
        p = persona(se=False, qbi=None, other=[self.stream(net_annual_amount=0.0)])
        b = baseline_from_persona(TP, p)
        self.assertAlmostEqual(b.ordinary, 100000.0, places=6)

    def test_a_pension_is_not_affected_by_the_net_field(self):
        p = persona(se=False, qbi=None, other=[self.stream(type="pension", net_annual_amount=5.0)])
        b = baseline_from_persona(TP, p)
        self.assertAlmostEqual(b.ordinary, 100000.0 + 20000.0, places=6)


if __name__ == "__main__":
    unittest.main()
