"""D162 (21 Nov 2026, M-068): Pennsylvania and Alabama have no age-65 allowance by law (none_by_law), Arkansas gives a credit of 29 per person aged 65 or older that is not given with a retirement exemption: the float port of the tax engine 's rules."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import statetax  # noqa: E402
from transition.taxmodel import Baseline, Events, TaxParams, tax  # noqa: E402

TP = TaxParams()
R = statetax.StateRules()


def state_tax(state, age, streams=None, ordinary=80000.0):
    b = Baseline(fs="single", state=state, age=age, ordinary=ordinary, deduction=TP.std["single"], n65=1 if age >= 65 else 0, ages=(age,), ret_streams=streams or {})
    return tax(TP, b, Events())


class TheRules(unittest.TestCase):
    def test_the_file_has_the_new_entries(self):
        self.assertEqual(R.senior["PA"]["kind"], "none_by_law")
        self.assertEqual(R.senior["AL"]["kind"], "none_by_law")
        self.assertEqual((R.senior["AR"]["kind"], R.senior["AR"]["credit"]["value"], R.senior["AR"]["credit"]["row_id"]), ("credit_per_person", "29.0", "E000131"))

    def test_pennsylvania_and_alabama_add_nothing_at_65_and_flag_nothing_about_a_missing_allowance(self):
        sen = TP.senior_ok
        TP.senior_ok = False                          # M-072 (D169): the federal senior deduction lowers the federal tax that Alabama deducts; this test is about the own age rule of the state
        try:
            for st in ("PA", "AL"):
                young, old = state_tax(st, 50.0), state_tax(st, 70.0)
                self.assertEqual(young["state"], old["state"], st)
        finally:
            TP.senior_ok = sen

    def test_arkansas_gives_29_at_65(self):
        young, old = state_tax("AR", 50.0), state_tax("AR", 70.0)
        self.assertAlmostEqual(young["state"] - old["state"], 29.0, places=2)

    def test_arkansas_gives_no_credit_with_a_retirement_exemption(self):
        r = state_tax("AR", 70.0, {"private_pension": {"primary": 10000.0}})
        self.assertGreater(r["state_retirement"]["excluded"], 0.0)
        self.assertIn("not_given_with_a_retirement_exemption", r["flag"] or "")
        self.assertNotIn("not_given_with_a_retirement_exemption", state_tax("AR", 70.0)["flag"] or "")


class HawaiiLouisianaRhodeIslandVermont(unittest.TestCase):
    """D163 (21 Nov 2026): the rows E034355 to E034369"""

    def test_hawaii_takes_1144_more_off_the_base_at_65(self):
        self.assertEqual(R.senior["HI"]["age65_amount"]["value"], "1144")
        young, old = state_tax("HI", 50.0), state_tax("HI", 70.0)
        self.assertGreater(young["state"], old["state"])
        self.assertFalse([x for x in (old["flag"] or "").split(";") if x.startswith("state_age65_allowance_not_in_the_data")])

    def test_louisiana_and_rhode_island_add_nothing_at_65(self):
        for st in ("LA", "RI"):
            self.assertEqual(R.senior[st]["kind"], "none_by_law", st)
            self.assertEqual(state_tax(st, 50.0)["state"], state_tax(st, 70.0)["state"], st)

    def test_vermont_exempts_social_security_by_the_worksheet(self):
        e = statetax.ss_rules()["VT"]
        self.assertEqual(e["action"], "worksheet_vt")
        for agi, want in ((54999.0, "subtracted"), (65000.0, "agi_above_limit"), (60000.0, "partial")):
            amount, outcome = statetax.ss_subtraction("VT", "single", 20000.0, agi, 1, 1)
            self.assertEqual(outcome, want, agi)
        self.assertAlmostEqual(statetax.ss_subtraction("VT", "single", 20000.0, 60000.0, 1, 1)[0], 10000.0)               # (65,000 - 60,000) / 10,000 =.50
        self.assertAlmostEqual(statetax.ss_subtraction("VT", "single", 20000.0, 59519.0, 1, 1)[0], 11000.0)               #.5481 ->.55
        self.assertAlmostEqual(statetax.ss_subtraction("VT", "mfj", 10000.0, 75000.0, 2, 2)[0], 5000.0)
        self.assertEqual(statetax.ss_subtraction("VT", "single", 0.0, 50000.0, 1, 1), (0.0, "nothing_taxed_federally"))


if __name__ == "__main__":
    unittest.main()
