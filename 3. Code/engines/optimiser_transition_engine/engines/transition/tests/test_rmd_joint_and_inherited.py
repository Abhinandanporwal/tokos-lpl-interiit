"""D148 (17 Nov 2026, the user): the joint-life RMD and the inherited-IRA RMD. Tables: reference/rmd_single_life.csv and rmd_joint_life.csv (tier-1 rows of RET-02, 26 CFR 1.401(a)(9)-9).
HAND-WORKED (valuation year 2026; ages are 2026 minus the birth year):
  JOINT LIFE. Owner born 1951 (age 75 at the end of 2026; the RMD age is 73), spouse born 1966 (60; more than 10 years younger), balance $283,000.
     Uniform Lifetime Table at 75 = 24.6 -> $283,000 / 24.6 = $11,504.07.   Joint and Last Survivor Table at 75 and 60 = 28.3 -> $283,000 / 28.3 = $10,000.00.
  INHERITED, child, the owner died in 2023 AFTER the required beginning date, the client (born 1976) is 48 at the end of 2024 (the year after death). Single Life Table at 48 is read from the
     table in the test; year 2026 is year n = 3 after the year of death, so the divisor is SLE(48) - 2; balance $100,000.
  INHERITED, child, the owner died in 2023 BEFORE the required beginning date: no annual RMD in years 1 to 9; in year 10 (death in 2016) the whole balance is due."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import gateway as G, rmd  # noqa: E402

CI = {"valuation_date": "2026-11-07", "persona_id": "X", "total_value": 1000000.0}


def persona(owner_age=75, spouse_age=60, sole=None, spouse=True):
    tp = {"state": "TX", "filing_status": "married_joint" if spouse else "single", "age": owner_age, "earned_income": 0.0}
    if spouse:
        tp["spouse"] = {"age": spouse_age, "earned_income": 0.0}
    if sole is not None:
        tp["spouse_is_sole_beneficiary"] = sole
    p, probs = G.profile_persona(tp, CI)
    assert not probs, probs
    return p


def ira(aid="A2", value=283000.0, typ="traditional_ira", prior=None, inherited=None):
    ret = {"after_tax_basis": 0.0, "prior_year_end_balance": prior, "separation_date": None, "simple_first_participation_date": None, "employer_stock": None, "amounts_rolled_into_457b": None,
           "qlac_purchased": None, "distributions_taken_this_year": 0.0, "rmd_taken_this_year": None}
    facts = {k: None for k in ["retirement", "roth", "annuity", "hsa", "bank", "education_or_custodial", "inherited_ira", "equity_compensation"]}
    facts["retirement"] = ret
    facts["inherited_ira"] = inherited
    return {"account_id": aid, "account_type": typ, "tax_bucket": "tax_deferred", "owner": "primary", "scope": "restricted" if inherited else "in_scope", "value": value, "account_facts": facts,
            "holdings": [], "transferable_in_kind": True}


class JointLife(unittest.TestCase):
    def test_the_tables_are_the_package_values(self):
        self.assertEqual(rmd.joint_life()[(75, 60)], 28.3)
        self.assertEqual(rmd.joint_life()[(60, 75)], 28.3)
        self.assertEqual(rmd.divisors()[75], 24.6)

    def test_spouse_sole_beneficiary_and_more_than_10_years_younger_uses_the_joint_table(self):
        items, flags = rmd.compute({"accounts": [ira(prior=283000.0)]}, persona(sole=True), "2026-11-07")
        self.assertEqual(len(items), 1)
        self.assertAlmostEqual(items[0]["divisor"], 28.3)
        self.assertAlmostEqual(items[0]["due"], 10000.0, places=2)
        self.assertTrue(any(f.startswith("info:Joint and Last Survivor Table used") for f in flags), flags)

    def test_not_stated_or_false_uses_the_uniform_table_as_before(self):
        for sole in (None, False):
            items, flags = rmd.compute({"accounts": [ira(prior=283000.0)]}, persona(sole=sole), "2026-11-07")
            self.assertAlmostEqual(items[0]["divisor"], 24.6)
            self.assertAlmostEqual(items[0]["due"], 283000.0 / 24.6, places=2)
        self.assertTrue(any("not stated" in f for f in rmd.compute({"accounts": [ira(prior=283000.0)]}, persona(sole=None), "2026-11-07")[1]))

    def test_a_spouse_only_9_years_younger_does_not_qualify(self):
        items, _ = rmd.compute({"accounts": [ira(prior=283000.0)]}, persona(spouse_age=66, sole=True), "2026-11-07")
        self.assertAlmostEqual(items[0]["divisor"], 24.6)

    def test_no_spouse_no_joint_table(self):
        items, _ = rmd.compute({"accounts": [ira(prior=283000.0)]}, persona(spouse=False, sole=True), "2026-11-07")
        self.assertAlmostEqual(items[0]["divisor"], 24.6)


class Inherited(unittest.TestCase):
    def inh(self, death, rel="child", rbd=True, typ="inherited_ira", prior=100000.0):
        return ira(typ=typ, prior=prior, value=prior, inherited={"owner_death_date": death, "beneficiary_relationship": rel, "owner_reached_required_beginning_date": rbd})

    def test_ten_year_rule_with_annual_amounts_after_the_required_beginning_date(self):
        p = persona(owner_age=50, spouse=False)                      # born 1976: 48 at the end of 2024, the year after a death in 2023
        items, flags = rmd.compute({"accounts": [self.inh("2023-03-01")]}, p, "2026-11-07")
        self.assertEqual(len(items), 1)
        sle = rmd.single_life()[2024 - 1976]
        self.assertAlmostEqual(items[0]["divisor"], sle - 2)         # year 2026 is year 3 after the year of death: reduced by 1 twice
        self.assertAlmostEqual(items[0]["due"], 100000.0 / (sle - 2), places=2)
        self.assertFalse(items[0]["base_candidate"])
        self.assertTrue(any("assumed: the beneficiary is not a minor child" in f for f in flags))

    def test_before_the_required_beginning_date_there_is_no_annual_amount(self):
        items, flags = rmd.compute({"accounts": [self.inh("2023-03-01", rbd=False)]}, persona(owner_age=50, spouse=False), "2026-11-07")
        self.assertEqual(items, [])
        self.assertTrue(any("no annual RMD" in f for f in flags), flags)

    def test_in_year_10_the_whole_balance_is_due(self):
        items, _ = rmd.compute({"accounts": [self.inh("2016-05-01", rbd=False)]}, persona(owner_age=50, spouse=False), "2026-11-07")
        self.assertEqual(len(items), 1)
        self.assertAlmostEqual(items[0]["due"], 100000.0)

    def test_a_spouse_beneficiary_uses_the_single_life_table_at_her_own_age_each_year(self):
        items, _ = rmd.compute({"accounts": [self.inh("2023-03-01", rel="spouse")]}, persona(owner_age=60, spouse=False), "2026-11-07")
        self.assertAlmostEqual(items[0]["divisor"], rmd.single_life()[60])

    def test_an_inherited_roth_has_no_taxable_amount(self):
        items, _ = rmd.compute({"accounts": [self.inh("2023-03-01", typ="inherited_roth_ira")]}, persona(owner_age=50, spouse=False), "2026-11-07")
        self.assertTrue(items[0]["tax_free"])

    def test_missing_facts_compute_nothing_and_say_which(self):
        blk = {"owner_death_date": None, "beneficiary_relationship": "child", "owner_reached_required_beginning_date": True}
        items, flags = rmd.compute({"accounts": [ira(typ="inherited_ira", inherited=blk)]}, persona(owner_age=50, spouse=False), "2026-11-07")
        self.assertEqual(items, [])
        self.assertTrue(any("lacks owner_death_date" in f for f in flags), flags)

    def test_estate_charity_trust_are_not_modelled(self):
        for rel in ("estate", "charity", "trust", "none_designated"):
            items, flags = rmd.compute({"accounts": [self.inh("2023-03-01", rel=rel)]}, persona(owner_age=50, spouse=False), "2026-11-07")
            self.assertEqual(items, [], rel)
            self.assertTrue(any("not_modelled" in f for f in flags), (rel, flags))


if __name__ == "__main__":
    unittest.main()
