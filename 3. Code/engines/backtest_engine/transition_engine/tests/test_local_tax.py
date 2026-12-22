"""D150 (17 Nov 2026, the user): the optional locality input and the local taxes that apply to a transition's income. HAND-WORKED from reference/local_tax_2026.csv (LOC-01 of our final tax package):
  Indiana, Adams County: 1.6% of the Indiana tax base:                100,000 x 0.016                                        = 1,600.00
  Maryland, Calvert County: 3.2%:                                      50,000 x 0.032                                         = 1,600.00
  New York City, single, taxable income 10,000 (first bracket 3.078%):                                                           307.80
  New York City, single, 80,000 (top bracket: base tax 1,813 + 3.876% above 50,000):  1,813 + 0.03876 x 30,000                = 2,975.80
  New York City, married joint, 120,000 (base tax 3,264 above 90,000):                 3,264 + 0.03876 x 30,000                = 4,426.80
  New York City, single, 31,000 (between 12,000 and 50,000 the middle bracket's rate is not in the data: interpolated):  369 + (1,813 - 369) x (31,000 - 12,000) / (50,000 - 12,000) = 1,091.00
  Yonkers: 16.75% of the New York State tax:                           5,000 x 0.1675                                         =   837.50"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import gateway as G, localtax, statetax  # noqa: E402
from transition.taxmodel import Baseline, Events, TaxParams, marginal, tax  # noqa: E402

R = localtax.rules()


class HandWorked(unittest.TestCase):
    def test_indiana_county(self):
        amt, fl = R.tax("IN:Adams", "IN", "single", 100000.0, 3000.0)
        self.assertAlmostEqual(amt, 1600.0, places=6)
        self.assertEqual(fl, [])

    def test_maryland_county_with_a_flat_rate_in_the_data(self):
        amt, fl = R.tax("MD:Calvert", "MD", "single", 50000.0, 0.0)
        self.assertAlmostEqual(amt, 1600.0, places=6)

    def test_new_york_city_brackets(self):
        self.assertAlmostEqual(R.tax("NY:New York City", "NY", "single", 10000.0, 0.0)[0], 307.80, places=6)
        self.assertAlmostEqual(R.tax("NY:New York City", "NY", "single", 80000.0, 0.0)[0], 2975.80, places=6)
        self.assertAlmostEqual(R.tax("NY:New York City", "NY", "mfj", 120000.0, 0.0)[0], 4426.80, places=6)
        self.assertAlmostEqual(R.tax("NY:New York City", "NY", "mfs", 80000.0, 0.0)[0], 2975.80, places=6)           # single and married separate share the schedule

    def test_new_york_city_middle_band_is_interpolated_and_says_so(self):
        amt, fl = R.tax("NY:New York City", "NY", "single", 31000.0, 0.0)
        self.assertAlmostEqual(amt, 1091.0, places=6)
        self.assertTrue(any(f.startswith("approx:New York City") for f in fl), fl)

    def test_yonkers_is_a_share_of_the_state_tax(self):
        self.assertAlmostEqual(R.tax("NY:Yonkers", "NY", "single", 90000.0, 5000.0)[0], 837.5, places=6)

    def test_the_persona_style_id_is_understood(self):
        self.assertEqual(R.resolve("US-NY-NYC", "NY")[0], "NY:New York City")
        self.assertEqual(R.resolve("US-IN-ADAMS", "IN")[0], "IN:Adams")
        self.assertEqual(R.resolve("in:adams", "IN")[0], "IN:Adams")


class WhenItIsNotCharged(unittest.TestCase):
    def test_no_locality_charges_nothing_and_flags_the_states_that_have_one(self):
        for st in ("IN", "MD", "NY"):
            amt, fl = R.tax(None, st, "single", 100000.0, 3000.0)
            self.assertEqual(amt, 0.0)
            self.assertTrue(any("local_income_tax_not_charged:%s" % st in f for f in fl), (st, fl))
        self.assertEqual(R.tax(None, "TX", "single", 100000.0, 0.0), (0.0, []))

    def test_an_earned_income_only_locality_is_flagged_not_charged(self):
        amt, fl = R.tax("US-OH-COLUMBUS", "OH", "single", 100000.0, 0.0)
        self.assertEqual(amt, 0.0)
        self.assertTrue(any("earned income only" in f for f in fl), fl)

    def test_a_locality_that_taxes_investment_income_without_a_rule_is_flagged(self):
        amt, fl = R.tax("US-OR-MULTNOMAH", "OR", "single", 100000.0, 0.0)
        self.assertEqual(amt, 0.0)
        self.assertTrue(any("local_tax_not_modelled" in f for f in fl), fl)

    def test_a_maryland_county_without_a_flat_rate_in_the_data_is_flagged(self):
        amt, fl = R.tax("MD:Anne Arundel", "MD", "single", 100000.0, 0.0)
        self.assertEqual(amt, 0.0)
        self.assertTrue(any("local_tax_not_in_the_data" in f for f in fl), fl)

    def test_a_locality_in_another_state_is_not_charged(self):
        amt, fl = R.tax("IN:Adams", "TX", "single", 100000.0, 0.0)
        self.assertEqual(amt, 0.0)
        self.assertTrue(any("the household's state is TX" in f for f in fl), fl)


class InTheTaxModel(unittest.TestCase):
    tp = TaxParams()

    def test_the_local_tax_follows_the_state_base_and_enters_the_total(self):
        b = Baseline(fs="single", state="IN", age=45.0, ordinary=60000.0, deduction=self.tp.std["single"], locality="IN:Adams")
        t = tax(self.tp, b, Events(lt=50000.0))
        self.assertGreater(t["local"], 0.0)
        self.assertAlmostEqual(t["local"], 0.016 * statetax.rules().last_base, places=6)
        self.assertAlmostEqual(t["total"], t["fed_ordinary"] + t["fed_preferential"] + t["niit"] + t["state"] + t["local"] + t["early_penalty"], places=6)
        m = marginal(self.tp, b, Events(lt=50000.0))
        self.assertGreater(m["local"], 0.0)

    def test_without_a_locality_the_total_is_what_it_was(self):
        b = Baseline(fs="single", state="IN", age=45.0, ordinary=60000.0, deduction=self.tp.std["single"])
        t = tax(self.tp, b, Events(lt=50000.0))
        self.assertEqual(t["local"], 0.0)
        self.assertTrue(t["flag"] and "local_income_tax_not_charged:IN" in t["flag"])

    def test_a_tax_profile_carries_the_locality_into_the_persona(self):
        ci = {"valuation_date": "2026-11-07", "persona_id": "X", "total_value": 1000000.0}
        p, probs = G.profile_persona({"state": "IN", "filing_status": "single", "age": 50, "earned_income": 80000.0, "locality": "IN:Adams"}, ci)
        self.assertFalse(probs)
        self.assertEqual(p["household"]["local_jurisdiction"], "IN:Adams")
        p2, probs2 = G.profile_persona({"state": "IN", "filing_status": "single", "age": 50, "earned_income": 80000.0, "locality": 5}, ci)
        self.assertIsNone(p2)
        self.assertTrue(any("locality" in x for x in probs2), probs2)


if __name__ == "__main__":
    unittest.main()
