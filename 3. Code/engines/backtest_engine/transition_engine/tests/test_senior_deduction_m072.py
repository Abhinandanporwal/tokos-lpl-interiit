"""D169 (23 Nov 2026, round M-072): the federal enhanced deduction for seniors and the persona's federal tax-exempt interest in the transition model.
Senior deduction (26 USC 151(d)(5)(C), Pub. L. 119-21 s.70103): 6,000 for each person aged 65 or over, each reduced by 6 percent of the AGI above 75,000 (single, head of household) or 150,000 (joint); none married separate.
Hand figures: single, AGI 85,000: 6,000 - 0.06 x 10,000 = 5,400; joint, two seniors, AGI 160,000: 2 x (6,000 - 0.06 x 10,000) = 10,800.
Social Security: single, benefits 20,000, other income 15,000: provisional income 25,000 -> nothing taxed; with 10,000 of tax-exempt interest 35,000 -> 0.85 x (35,000 - 34,000) + 4,500 = 5,350."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

from transition import gateway as G  # noqa: E402
from transition import statetax  # noqa: E402
from transition.taxmodel import Events, TaxParams, baseline_from_persona, tax  # noqa: E402
from test_state_m071 import pension  # noqa: E402

CI = {"valuation_date": "2026-11-07", "persona_id": "X", "total_value": 1000000.0}
TP = TaxParams()


def base(fs="single", ages=(70,), state="TX", ordinary=0.0, ss=None, exempt=0.0):
    prof = {"state": state, "filing_status": fs, "age": ages[0], "earned_income": 0.0}
    if len(ages) > 1:
        prof["spouse"] = {"age": ages[1], "earned_income": 0.0}
    if ss:
        prof["social_security"] = {"annual_benefit": ss, "claim_age": 62}
    p, probs = G.profile_persona(prof, CI)
    assert not probs, probs
    p["retirement"]["other_income"] = [pension(None, ordinary, state)] if ordinary else []
    if exempt:
        p.setdefault("tax_inputs", {})["tax_exempt_interest"] = exempt
    return baseline_from_persona(TP, p)


def ded(b, extra=0.0):
    return tax(TP, b, Events(ordinary=extra))["senior_deduction"]


class SeniorDeduction(unittest.TestCase):
    def test_the_parameters_are_the_final_data_rows(self):
        self.assertEqual((TP.const[("senior_deduction", "all")], TP.const[("senior_deduction_phaseout_rate", "all")]), (6000.0, 0.06))
        self.assertEqual([TP.const[("senior_phaseout_threshold", f)] for f in ("single", "hoh", "mfj")], [75000.0, 75000.0, 150000.0])

    def test_single(self):
        b = base(ordinary=50000.0)
        self.assertEqual(ded(b), 6000.0)
        self.assertEqual(ded(b, 25000.0), 6000.0)                       # AGI 75,000: at the threshold
        self.assertAlmostEqual(ded(b, 35000.0), 5400.0, places=6)       # AGI 85,000
        self.assertEqual(ded(b, 200000.0), 0.0)

    def test_joint_two_seniors_and_one(self):
        b2 = base("married_joint", (70, 68), ordinary=100000.0)
        self.assertEqual(ded(b2), 12000.0)
        self.assertAlmostEqual(ded(b2, 60000.0), 10800.0, places=6)
        b1 = base("married_joint", (70, 60), ordinary=100000.0)
        self.assertEqual(ded(b1), 6000.0)

    def test_nobody_aged_65_and_married_separate_get_nothing(self):
        self.assertEqual(ded(base(ages=(64,), ordinary=50000.0)), 0.0)
        self.assertEqual(ded(base("married_separate", (70,), ordinary=50000.0)), 0.0)

    def test_the_federal_tax_falls_by_the_tax_on_the_deduction(self):
        b = base(ordinary=50000.0)
        with_ = tax(TP, b, Events())
        tp0 = copy.copy(TP)
        tp0.senior_ok = False
        without = tax(tp0, b, Events())
        self.assertEqual(without["senior_deduction"], 0.0)
        self.assertLess(with_["fed_ordinary"], without["fed_ordinary"])
        self.assertAlmostEqual(without["fed_ordinary"] - with_["fed_ordinary"], 6000.0 * 0.12, places=2)       # the 12 percent bracket: 50,000 less the 16,100 + 2,050 deduction is inside it


class TaxExemptInterest(unittest.TestCase):
    def test_it_is_in_the_provisional_income(self):
        no = tax(TP, base(ordinary=15000.0, ss=20000.0), Events())["ss_taxable"]
        yes = tax(TP, base(ordinary=15000.0, ss=20000.0, exempt=10000.0), Events())["ss_taxable"]
        self.assertEqual(no, 0.0)
        self.assertAlmostEqual(yes, 5350.0, places=6)

    def test_the_baseline_holds_it_and_the_federal_agi_does_not(self):
        b = base(ordinary=15000.0, exempt=10000.0)
        self.assertEqual(b.tax_exempt, 10000.0)
        self.assertEqual(tax(TP, b, Events())["agi"], 15000.0)


class Utah(unittest.TestCase):
    SPEC = statetax.rules().special["UT"] if statetax.rules().special else None

    def setUp(self):
        if self.SPEC is None:
            self.skipTest("state_special_rules_2026.json is not loaded")

    def test_the_senior_deduction_raises_the_qualified_exempt_limit(self):
        ex = float(self.SPEC["qualified_exempt_standard_deduction"]["single"]["value"])
        ctx = {"federal_deduction": 16100.0, "federal_agi": ex + 1000.0, "ss_taxable": 0.0, "ages": [70], "tax_year": 2026}
        self.assertFalse(statetax._ut_credits(self.SPEC, "single", ex + 1000.0, ctx, 0)[3])
        self.assertTrue(statetax._ut_credits(self.SPEC, "single", ex + 1000.0, dict(ctx, senior_deduction=6000.0), 0)[3])

    def test_the_tax_exempt_interest_cuts_the_retirement_credit(self):
        ctx = {"federal_deduction": 16100.0, "federal_agi": 80000.0, "ss_taxable": 0.0, "ages": [75], "tax_year": 2026}
        a = statetax._ut_credits(self.SPEC, "single", 60000.0, ctx, 0)[1]
        b = statetax._ut_credits(self.SPEC, "single", 60000.0, dict(ctx, tax_exempt_interest=30000.0), 0)[1]
        self.assertLessEqual(b, a)

    def test_the_state_tax_flag_no_longer_says_zero(self):
        r = tax(TP, base("married_joint", (70, 68), state="UT", ordinary=60000.0, exempt=5000.0), Events(ordinary=1000.0))
        self.assertIn("senior deduction are applied", r["flag"] or "")
        self.assertNotIn("taken as zero", r["flag"] or "")


if __name__ == "__main__":
    unittest.main()
