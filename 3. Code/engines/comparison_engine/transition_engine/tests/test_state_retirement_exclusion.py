"""D161 (21 Nov 2026): the state's exclusion of pension and retirement income and the Connecticut / Minnesota / Colorado Social Security worksheets in the transition engine (float port of the annual tax engine).
The hand figures are the ones of the tax engine's tests (tests/test_retirement_exclusion.py, tests/test_state_ss_worksheets.py), worked there from the official instructions."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import retirement_exclusion as RX  # noqa: E402
from transition import statetax  # noqa: E402
from transition.taxmodel import Baseline, Events, TaxParams, tax  # noqa: E402

TP = TaxParams()
SS = statetax.ss_rules()


def ex(state, fs, ages, streams, agi, **kw):
    return RX.retirement_exclusion(state, fs, ages, streams, agi, **kw)["amount"]


class TheFile(unittest.TestCase):
    def test_the_rules_file_has_every_jurisdiction(self):
        self.assertEqual(len(RX.rules()), 51)

    def test_the_file_equals_the_tax_engines_file_when_it_is_next_to_this_engine(self):
        tax_file = os.path.join(HERE, "..", "..", "..", "tax_engine", "annual_tax", "state_tax", "data", "state_retirement_rules_2026.json")
        if not os.path.exists(tax_file):
            self.skipTest("the annual tax engine copy is not next to this engine")
        with open(tax_file, encoding="utf-8") as a, open(RX.FILE, encoding="utf-8") as b:
            self.assertEqual(json.load(a), json.load(b))


class HandFigures(unittest.TestCase):
    def test_new_york(self):
        self.assertEqual(ex("NY", "single", [70], {"private_pension": {"primary": 15000.0}}, 50000.0), 15000.0)
        self.assertEqual(ex("NY", "single", [70], {"private_pension": {"primary": 30000.0}}, 50000.0), 20000.0)
        self.assertEqual(ex("NY", "mfj", [70, 68], {"ira": {"primary": 30000.0, "spouse": 5000.0}}, 80000.0), 25000.0)
        self.assertEqual(ex("NY", "single", [58], {"ira": {"primary": 30000.0}}, 50000.0), 0.0)
        self.assertEqual(ex("NY", "single", [58], {"government_pension": {"primary": 30000.0}}, 50000.0), 30000.0)

    def test_georgia_south_carolina_arizona_alabama_delaware_wisconsin(self):
        s = {"private_pension": {"primary": 90000.0}}
        self.assertEqual([ex("GA", "single", [a], s, 100000.0) for a in (61, 63, 65)], [0.0, 35000.0, 65000.0])
        s = {"private_pension": {"primary": 50000.0}}
        self.assertEqual([ex("SC", "single", [a], s, 80000.0) for a in (64, 65)], [3000.0, 10000.0])
        self.assertEqual(ex("AZ", "mfj", [66, 64], {"government_pension": {"primary": 9000.0, "spouse": 1000.0}}, 90000.0), 3500.0)
        self.assertEqual(ex("AL", "single", [65], {"private_pension": {"primary": 30000.0}, "ira": {"primary": 20000.0}}, 90000.0), 36000.0)
        self.assertEqual(ex("DE", "single", [60], {"private_pension": {"primary": 30000.0}}, 60000.0), 12500.0)
        self.assertEqual(ex("WI", "single", [66], {"ira": {"primary": 30000.0}}, 14999.0), 5000.0)
        self.assertEqual(ex("WI", "single", [66], {"ira": {"primary": 30000.0}}, 15000.0), 0.0)

    def test_income_tests(self):
        s = {"private_pension": {"primary": 20000.0}, "ira": {"primary": 40000.0}}
        self.assertEqual(ex("CT", "single", [66], s, 99999.0), 50000.0)
        self.assertEqual(ex("CT", "single", [66], s, 100000.0), 0.0)
        m = {"private_pension": {"primary": 20000.0}}
        self.assertEqual([ex("MO", "single", [66], m, a) for a in (25000.0, 30000.0, 31000.0)], [6000.0, 1000.0, 0.0])
        n = {"private_pension": {"primary": 90000.0}}
        self.assertEqual([ex("NJ", "single", [63], n, a) for a in (100000.0, 110000.0, 140000.0, 150001.0)], [75000.0, 37500.0, 18750.0, 0.0])
        self.assertEqual(ex("RI", "single", [67], {"private_pension": {"primary": 70000.0}}, 107000.0), 50000.0)             # D164: an IRA does not qualify (the 2025 guide)
        self.assertEqual(ex("RI", "single", [67], {"private_pension": {"primary": 70000.0}}, 107001.0), 0.0)

    def test_shared_with_social_security(self):
        s = {"private_pension": {"primary": 40000.0}}
        self.assertEqual(ex("CO", "single", [66], s, 80000.0, ss_subtracted=10000.0), 14000.0)
        self.assertEqual(ex("CO", "single", [66], {"private_pension": {"primary": 5000.0}}, 80000.0, ss_subtracted=10000.0), 5000.0)
        self.assertEqual(ex("MD", "single", [66], {"private_pension": {"primary": 60000.0}}, 90000.0, ss_gross=20000.0), 21200.0)
        self.assertEqual(ex("ID", "single", [66], {"government_pension": {"primary": 60000.0}}, 90000.0, ss_gross=20000.0), 28216.0)

    def test_households_with_an_unknown_owner_are_pooled_and_flagged(self):
        r = RX.retirement_exclusion("AZ", "mfj", [66, 64], {"government_pension": {"household": 9000.0}}, 90000.0)
        self.assertEqual(r["amount"], 5000.0)
        self.assertIn("retirement_owner_unknown_pooled", r["assumptions"])


class Worksheets(unittest.TestCase):
    def test_connecticut(self):
        self.assertEqual(SS["CT"]["action"], "worksheet_ct")
        self.assertEqual(statetax.ss_subtraction("CT", "single", 25500.0, 74999.0, 1, 1, benefits=30000.0, provisional=99500.0, first_base=25000.0), (25500.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("CT", "single", 25500.0, 110000.0, 1, 1, benefits=30000.0, provisional=99500.0, first_base=25000.0), (18000.0, "partial"))
        self.assertEqual(statetax.ss_subtraction("CT", "single", 25500.0, 110000.0, 1, 1, benefits=30000.0, provisional=29000.0, first_base=25000.0), (24500.0, "partial"))
        self.assertEqual(statetax.ss_subtraction("CT", "single", 25500.0, 110000.0, 1, 1), (0.0, "worksheet_inputs_missing"))

    def test_minnesota(self):
        self.assertEqual(statetax.ss_subtraction("MN", "single", 25500.0, 86409.0, 1, 1, provisional=89500.0), (25500.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("MN", "single", 25500.0, 100000.0, 1, 1, provisional=89500.0), (15300.0, "partial"))
        self.assertEqual(statetax.ss_subtraction("MN", "single", 1000.0, 87000.0, 1, 1, provisional=86600.0), (1000.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("MN", "mfs", 10000.0, 60000.0, 1, 1, provisional=56000.0), (7000.0, "partial"))

    def test_colorado(self):
        self.assertEqual(statetax.ss_subtraction("CO", "single", 30000.0, 500000.0, 1, 1, ages=[66]), (30000.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("CO", "single", 30000.0, 75000.0, 1, 0, ages=[60]), (30000.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("CO", "single", 30000.0, 75001.0, 1, 0, ages=[60]), (20000.0, "partial"))
        self.assertEqual(statetax.ss_subtraction("CO", "single", 30000.0, 50000.0, 1, 0, ages=[54]), (0.0, "age_condition_not_met"))
        self.assertEqual(statetax.ss_subtraction("CO", "mfj", 30000.0, 90000.0, 2, 1, ages=[70, 60]), (0.0, "age_condition_not_met"))
        self.assertEqual(statetax.ss_subtraction("CO", "single", 5000.0, 90000.0, 1, 0), (0.0, "age_condition_not_met"))      # without ages the count decides: nobody is known to be 65 or older


class ThroughTheTaxModel(unittest.TestCase):
    @staticmethod
    def run_tax(state, streams, ordinary=20000.0, age=70.0):
        b = Baseline(fs="single", state=state, age=age, ordinary=ordinary, deduction=TP.std["single"], n65=1 if age >= 65 else 0, ages=(age,), ret_streams=streams)
        return tax(TP, b, Events())

    def test_illinois_excludes_a_private_pension_at_its_flat_rate(self):
        with_ex = self.run_tax("IL", {"private_pension": {"primary": 20000.0}})
        without = self.run_tax("IL", {})
        # without the exclusion the base is 20,000 - 2,925 (exemption) - 1,000 (age 65 exemption) = 16,075 at 4.95 percent; with it the base is 0
        self.assertAlmostEqual(without["state"] - with_ex["state"], 16075.0 * 0.0495, places=2)
        self.assertEqual(with_ex["state_retirement"]["excluded"], 20000.0)
        self.assertEqual(without["state_retirement"]["excluded"], 0.0)

    def test_the_federal_tax_does_not_change(self):
        a, b = self.run_tax("IL", {"private_pension": {"primary": 20000.0}}), self.run_tax("IL", {})
        self.assertEqual(a["fed_ordinary"], b["fed_ordinary"])

    def test_a_state_without_a_rule_for_the_kind_excludes_nothing(self):
        a, b = self.run_tax("MA", {"private_pension": {"primary": 20000.0}}), self.run_tax("MA", {})
        self.assertEqual(a["state"], b["state"])

    def test_the_baseline_builder_types_the_persona_streams(self):
        from transition.taxmodel import _stream_kind
        self.assertEqual(_stream_kind({"type": "pension", "sponsor_type": "federal"}), "government_pension")
        self.assertEqual(_stream_kind({"type": "pension", "sponsor_type": "military"}), "military_pension")
        self.assertEqual(_stream_kind({"type": "pension", "sponsor_type": None}), "private_pension")
        self.assertIsNone(_stream_kind({"type": "pension", "sponsor_type": "railroad"}))
        self.assertIsNone(_stream_kind({"type": "annuity"}))
        self.assertIsNone(_stream_kind({"type": "rental"}))


if __name__ == "__main__":
    unittest.main()
