"""D146 (17 Nov 2026, the user): a married-separate client's own statement 'we lived apart all year' is used; when it is not stated the spouses are assumed to have lived together.
HAND-WORKED: $20,000 of Social Security benefits and $30,000 of other income, married filing separately.
  provisional income = 30,000 + 0.5 x 20,000 = 40,000
  lived together  (base 0, adjusted base 0):        taxable = min(85% x 20,000, 85% x 40,000 + 0) = min(17,000, 34,000)            = 17,000
  lived apart all year (base 25,000, adjusted 34,000): taxable = min(17,000, 85% x (40,000 - 34,000) + min(50% x 20,000, 50% x (34,000 - 25,000)))
                                                                = min(17,000, 5,100 + min(10,000, 4,500))                        =  9,600"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import gateway as G, verify  # noqa: E402
from transition.taxmodel import Baseline, Events, TaxParams, baseline_from_persona, ss_taxable, tax  # noqa: E402

CI = {"valuation_date": "2026-11-07", "persona_id": "X", "total_value": 1000000.0}


def profile(**kw):
    tp = {"state": "TX", "filing_status": "married_separate", "age": 66, "earned_income": 30000.0, "spouse": {"age": 64, "earned_income": 0.0},
          "social_security": {"annual_benefit": 20000.0, "claim_age": 62}}          # claim age below the client's age: an age given as 66 is 65.9986 years on the valuation date
    tp.update(kw)
    persona, probs = G.profile_persona(tp, CI)
    assert not probs, probs
    return persona


class HandWorked(unittest.TestCase):
    tp = TaxParams()

    def test_lived_together_is_the_default_base_amounts_are_zero(self):
        self.assertAlmostEqual(ss_taxable(self.tp, "mfs", 20000.0, 30000.0), 17000.0, places=6)

    def test_lived_apart_all_year_uses_25000_and_34000(self):
        self.assertAlmostEqual(ss_taxable(self.tp, "mfs", 20000.0, 30000.0, lived_apart=True), 9600.0, places=6)

    def test_the_fact_changes_only_married_separate_filers(self):
        for fs in ("single", "mfj", "hoh", "qss"):
            self.assertEqual(ss_taxable(self.tp, fs, 20000.0, 30000.0), ss_taxable(self.tp, fs, 20000.0, 30000.0, lived_apart=True), fs)

    def test_the_independent_check_agrees_with_the_hand_work(self):
        a = verify._fed_tax("mfs", 30000.0, 0.0, 0.0, 0.0, 20000.0, 0.0, 0.0, 0.0, 0.0)["ss_taxable"]
        b = verify._fed_tax("mfs", 30000.0, 0.0, 0.0, 0.0, 20000.0, 0.0, 0.0, 0.0, 0.0, lived_apart=True)["ss_taxable"]
        self.assertAlmostEqual(a, 17000.0, places=6)
        self.assertAlmostEqual(b, 9600.0, places=6)

    def test_the_tax_follows_the_fact(self):
        ded = self.tp.std["mfs"]
        t_together = tax(self.tp, Baseline(fs="mfs", state="TX", age=66.0, ordinary=30000.0, ss=20000.0, deduction=ded), Events())
        t_apart = tax(self.tp, Baseline(fs="mfs", state="TX", age=66.0, ordinary=30000.0, ss=20000.0, deduction=ded, mfs_lived_apart=True), Events())
        self.assertAlmostEqual(t_together["ss_taxable"], 17000.0, places=6)
        self.assertAlmostEqual(t_apart["ss_taxable"], 9600.0, places=6)
        self.assertGreater(t_together["fed_ordinary"], t_apart["fed_ordinary"])


class TheClientsStatementWins(unittest.TestCase):
    tp = TaxParams()

    def test_not_stated_means_lived_together_and_the_flag_says_so(self):
        b = baseline_from_persona(self.tp, profile())
        self.assertFalse(b.mfs_lived_apart)
        self.assertTrue(any(f.startswith("assumed:mfs_lived_with_spouse") for f in b.flags), b.flags)

    def test_stated_lived_with_spouse_is_used_and_not_called_an_assumption(self):
        b = baseline_from_persona(self.tp, profile(mfs_lived_with_spouse=True))
        self.assertFalse(b.mfs_lived_apart)
        self.assertTrue(any(f.startswith("mfs_lived_with_spouse:stated") for f in b.flags), b.flags)
        self.assertFalse(any(f.startswith("assumed:mfs_lived_with_spouse") for f in b.flags))

    def test_stated_lived_apart_is_used(self):
        b = baseline_from_persona(self.tp, profile(mfs_lived_with_spouse=False))
        self.assertTrue(b.mfs_lived_apart)
        self.assertTrue(any(f.startswith("mfs_lived_apart_all_year:stated") for f in b.flags), b.flags)

    def test_a_persona_record_with_mfs_facts_is_read_the_same_way(self):
        p = profile()
        p["household"]["mfs_facts"] = {"lived_apart_all_year": True, "spouse_itemizes": False}
        self.assertTrue(baseline_from_persona(self.tp, p).mfs_lived_apart)

    def test_no_flag_without_social_security_and_nothing_for_other_filing_statuses(self):
        b = baseline_from_persona(self.tp, profile(social_security=None))
        self.assertFalse(any("mfs_lived" in f for f in b.flags))
        b2 = baseline_from_persona(self.tp, profile(filing_status="single", mfs_lived_with_spouse=False))
        self.assertFalse(b2.mfs_lived_apart)

    def test_a_wrong_type_is_refused(self):
        persona, probs = G.profile_persona({"state": "TX", "filing_status": "married_separate", "age": 66, "earned_income": 0.0, "mfs_lived_with_spouse": "no"}, CI)
        self.assertIsNone(persona)
        self.assertTrue(any("mfs_lived_with_spouse" in p for p in probs), probs)


if __name__ == "__main__":
    unittest.main()
