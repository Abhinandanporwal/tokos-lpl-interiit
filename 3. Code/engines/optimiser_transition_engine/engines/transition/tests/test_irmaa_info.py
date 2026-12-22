"""D151 (17 Nov 2026, the user): IRMAA as an INFORMATION line outside the total. HAND-WORKED from reference/irmaa_2026.csv (HLT-01, 2026, tier 1):
  single: Part B + Part D monthly adjustment by MAGI band: <=109,000: 0 | >109,000: 81.2 + 14.5 | >137,000: 202.9 + 37.5 | >171,000: 324.6 + 60.4 | >205,000: 446.3 + 83.3 | >=500,000: 487.0 + 91.0
  married joint: >218,000: 81.2 + 14.5 | >274,000: 202.9 + 37.5 | >342,000: 324.6 + 60.4 | >410,000: 446.3 + 83.3 | >=750,000: 487.0 + 91.0
  one person, single, MAGI 100,000 -> 120,000:   12 x (81.2 + 14.5)                      = 1,148.40 a year
  two persons, joint, MAGI 200,000 -> 300,000:   12 x 2 x (202.9 + 37.5)                 = 5,769.60 a year
  exactly 205,000 single is band 4 (the bound is 'greater than'); exactly 500,000 is band 6 (the top bound is 'greater than or equal')."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

from transition import gateway as G, irmaa  # noqa: E402


class Bands(unittest.TestCase):
    def test_single_bands_and_the_edges(self):
        self.assertEqual(irmaa.band("B", "single", False, 100000.0), (1, 0.0))
        self.assertEqual(irmaa.band("B", "single", False, 109000.0), (1, 0.0))
        self.assertEqual(irmaa.band("B", "single", False, 109000.01), (2, 81.2))
        self.assertEqual(irmaa.band("B", "single", False, 205000.0), (4, 324.6))
        self.assertEqual(irmaa.band("B", "single", False, 205000.01), (5, 446.3))
        self.assertEqual(irmaa.band("B", "single", False, 499999.99), (5, 446.3))
        self.assertEqual(irmaa.band("B", "single", False, 500000.0), (6, 487.0))
        self.assertEqual(irmaa.band("D", "single", False, 500000.0), (6, 91.0))

    def test_the_table_follows_the_filing_status(self):
        self.assertEqual(irmaa.band("B", "mfj", False, 200000.0), (1, 0.0))
        self.assertEqual(irmaa.band("B", "mfj", False, 300000.0), (3, 202.9))
        self.assertEqual(irmaa.band("B", "hoh", False, 120000.0), (2, 81.2))                # head of household uses the single table
        self.assertEqual(irmaa.band("B", "mfs", False, 120000.0), (2, 446.3))               # married separate, lived together: its own table
        self.assertEqual(irmaa.band("B", "mfs", True, 120000.0), (2, 81.2))                 # lived apart all year: the single table


class Exposure(unittest.TestCase):
    def test_one_person_single(self):
        i = irmaa.info(1, "single", False, 100000.0, 120000.0, 2026)
        self.assertAlmostEqual(i["extra_annual_premium_usd"], 1148.40, places=2)
        self.assertFalse(i["included_in_total"])
        self.assertEqual(i["applies_in_year"], 2028)

    def test_two_persons_joint(self):
        i = irmaa.info(2, "mfj", False, 200000.0, 300000.0, 2026)
        self.assertAlmostEqual(i["extra_annual_premium_usd"], 5769.60, places=2)

    def test_nobody_on_medicare_means_nothing(self):
        i = irmaa.info(0, "single", False, 100000.0, 900000.0, 2026)
        self.assertEqual(i["extra_annual_premium_usd"], 0.0)

    def test_who_counts(self):
        ci = {"valuation_date": "2026-11-07", "persona_id": "X", "total_value": 1e6}
        def n(age, fs="single", spouse=None):
            tp = {"state": "TX", "filing_status": fs, "age": age, "earned_income": 0.0}
            if spouse is not None:
                tp["spouse"] = {"age": spouse, "earned_income": 0.0}
            p, probs = G.profile_persona(tp, ci)
            assert not probs, probs
            return irmaa.persons_on_medicare(p, {"single": "single", "married_joint": "mfj"}[fs])
        self.assertEqual(n(62), 0)
        self.assertEqual(n(64), 1)
        self.assertEqual(n(70, "married_joint", 60), 1)
        self.assertEqual(n(70, "married_joint", 66), 2)


class InTheAnswer(unittest.TestCase):
    def test_the_line_is_in_the_summary_and_not_in_the_total(self):
        import random_universe as RU
        req = RU.make(5)["request"]
        req["tax_profile"] = {"state": "TX", "filing_status": "single", "age": 70, "earned_income": 0.0}
        o = G.price(dict(req, options={"mode": "exact"}))
        r = o["results"][0]
        self.assertIn(r["status"], ("ok", "infeasible", "move_refused"))
        if r["status"] == "ok":
            info = r["summary"]["irmaa_info"]
            self.assertFalse(info["included_in_total"])
            self.assertEqual(info["persons_on_medicare"], 1)
            self.assertGreaterEqual(info["extra_annual_premium_usd"], 0.0)
            cats = r["summary"]["cost_by_category"]
            self.assertFalse(any("irmaa" in k.lower() for k in cats), cats)


if __name__ == "__main__":
    unittest.main()
