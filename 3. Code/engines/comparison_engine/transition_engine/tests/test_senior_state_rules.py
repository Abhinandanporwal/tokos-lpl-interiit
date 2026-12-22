"""The age-65 / blindness rule of AZ, MT, NM, OH, SC, WV and KY in the transition engine's own state model (statetax.py, 18 Nov 2026, D158). Hand-worked as DIFFERENCES between the same client with and without
the claim (the base the schedule is applied to, or the tax for a credit), so no other part of the state record matters:
  AZ  2,100 per person 65+ and 1,500 per blind person off the base         MT  5,660 per person 65+ off the base (no blindness amount in the data)
  NM  8,000 down to 1,000 per person (65 or blind) by federal-AGI band: 28,500 -> 1,000, 28,501 -> 0
  SC  15,000 per person 65+ (the retirement deduction is not modelled: the full amount stands in for both)     WV  up to 8,000 per person 65+, never more than the income
  OH  a credit of 50 per return while income less exemptions is within 100,000                                KY  a credit of 40 per person 65+
The data file is a COPY of the annual tax engine's: a test fails if they differ."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import statetax  # noqa: E402

R = statetax.StateRules()


def base_of(state, fs="single", agi=100000.0, **kw):
    t, flags = R.tax(state, fs, agi, **kw)
    return R.last_base, t, flags


class BaseReductions(unittest.TestCase):
    def diff(self, state, n=1, nb=0, fs="single", agi=100000.0):
        b0, _, _ = base_of(state, fs, agi)
        b1, _, f = base_of(state, fs, agi, n65=n, n_blind=nb)
        return b0 - b1, f

    def test_arizona_age_and_blind_amounts(self):
        self.assertAlmostEqual(self.diff("AZ")[0], 2100.0)
        self.assertAlmostEqual(self.diff("AZ", n=0, nb=1)[0], 1500.0)
        self.assertAlmostEqual(self.diff("AZ", n=1, nb=1)[0], 3600.0)
        self.assertAlmostEqual(self.diff("AZ", n=2, fs="mfj")[0], 4200.0)

    def test_montana_age_subtraction(self):
        self.assertAlmostEqual(self.diff("MT")[0], 5660.0)

    def test_new_mexico_bands(self):
        self.assertAlmostEqual(self.diff("NM", agi=28500.0)[0], 1000.0)
        self.assertAlmostEqual(self.diff("NM", agi=28501.0)[0], 0.0)
        b0, _, _ = base_of("NM", agi=18000.0)                                              # the band gives 8,000 but only the base above the standard deduction can be reduced
        self.assertAlmostEqual(self.diff("NM", agi=18000.0)[0], min(8000.0, b0))
        self.assertAlmostEqual(self.diff("NM", n=2, fs="mfj", agi=51000.0)[0], 2000.0)      # joint column, 1,000 each at the last band
        self.assertAlmostEqual(self.diff("NM", n=2, fs="mfj", agi=51001.0)[0], 0.0)

    def test_south_carolina_and_the_flag_about_the_retirement_deduction(self):
        d, flags = self.diff("SC")
        self.assertAlmostEqual(d, 15000.0)
        self.assertIn("state_sc_age_deduction_full_amount_stands_for_the_retirement_deduction", flags)

    def test_west_virginia_cap_and_income(self):
        self.assertAlmostEqual(self.diff("WV")[0], 8000.0)
        b0, _, _ = base_of("WV", agi=5000.0)
        b1, _, _ = base_of("WV", agi=5000.0, n65=1)
        self.assertAlmostEqual(b1, 0.0)                                                    # income 5,000 is all there is to deduct from: the base goes to zero

    def test_a_blind_person_in_a_state_with_no_blindness_amount_is_flagged_not_valued(self):
        d, flags = self.diff("MT", n=0, nb=1)
        self.assertAlmostEqual(d, 0.0)
        self.assertIn("state_blindness_allowance_not_in_the_data", flags)


class Credits(unittest.TestCase):
    def test_kentucky_40_per_person(self):
        _, t0, _ = base_of("KY")
        _, t1, _ = base_of("KY", n65=1)
        _, t2, _ = base_of("KY", fs="mfj", n65=2)
        _, t2b, _ = base_of("KY", fs="mfj")
        self.assertAlmostEqual(t0 - t1, 40.0)
        self.assertAlmostEqual(t2b - t2, 80.0)

    def test_ohio_50_per_return_within_the_limit(self):
        _, t0, _ = base_of("OH")
        _, t1, _ = base_of("OH", n65=1)
        _, t2, _ = base_of("OH", fs="mfj", n65=2)
        _, t2b, _ = base_of("OH", fs="mfj")
        self.assertAlmostEqual(t0 - t1, 50.0)
        self.assertAlmostEqual(t2b - t2, 50.0)                                              # one credit per return
        _, hi0, _ = base_of("OH", agi=500000.0)
        _, hi1, _ = base_of("OH", agi=500000.0, n65=1)
        self.assertAlmostEqual(hi0 - hi1, 0.0)                                              # over the limit: none


class NothingChangesWithoutAClaim(unittest.TestCase):
    def test_no_claim_no_difference_and_no_new_flags(self):
        for st in ("AZ", "MT", "NM", "OH", "SC", "WV", "KY", "CA", "TX"):
            a = R.tax(st, "single", 100000.0)
            b = R.tax(st, "single", 100000.0, n65=0, n_blind=0)
            self.assertEqual(a, b)

    def test_the_old_generic_flag_is_gone_for_the_seven_and_kept_for_the_others(self):
        _, _, f = base_of("AZ", n65=1)
        self.assertFalse([x for x in f if x.startswith("state_age65_allowance_not_in_the_data")])
        for st in ("HI", "RI", "LA"):                                          # D163 (21 Nov 2026): HI has its additional exemption, LA and RI none_by_law: no state of the three carries the flag any more
            if st in R.rules and R.rules[st]["taxed"]:
                _, _, f = base_of(st, n65=1)
                self.assertFalse([x for x in f if x.startswith("state_age65_allowance_not_in_the_data")], st)


class OneSourceOfTruth(unittest.TestCase):
    TAX_FILE = os.path.join(HERE, "..", "..", "..", "tax_engine", "annual_tax_engine_v2", "annual_tax", "state_tax", "data", "state_senior_rules_2026.json")

    def test_the_file_equals_the_annual_tax_engines_file(self):
        if not os.path.exists(self.TAX_FILE):
            self.skipTest("the annual tax engine copy is not next to this engine")
        with open(self.TAX_FILE, encoding="utf-8") as a, open(statetax.SENIOR_FILE, encoding="utf-8") as b:
            self.assertEqual(json.load(a), json.load(b))


class ThroughTheBaseline(unittest.TestCase):
    def test_the_taxmodel_passes_the_counts(self):
        from transition.taxmodel import Baseline, Events, TaxParams, tax
        tp = TaxParams()
        mk = lambda n65: Baseline(fs="single", state="KY", age=70.0, ordinary=100000.0, deduction=tp.std["single"], n65=n65)
        self.assertAlmostEqual(tax(tp, mk(0), Events())["state"] - tax(tp, mk(1), Events())["state"], 40.0)


if __name__ == "__main__":
    unittest.main()
