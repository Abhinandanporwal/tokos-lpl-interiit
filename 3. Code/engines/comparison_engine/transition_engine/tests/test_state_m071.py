"""D166 (22 Nov 2026, round M-071): the household baseline carries each person's Social Security and the client's statement about a government pension, and the state rules use them.
  * Rhode Island (RI-1040 Schedule M line 1s, steps 8 to 12): married joint, ages 70 and 60 (full retirement age 67: only the 70-year-old counts), taxable benefits 20,000, federal AGI 100,000:
      equal split 10,000;  benefits 30,000 / 10,000 -> 0.75 x 20,000 = 15,000;  benefits 10,000 / 30,000 -> 0.25 x 20,000 = 5,000
  * Vermont: a government pension that earned no Social Security credit (persona 0.14.0 `covered_by_social_security` false) switches the statement on; true or not stated leaves it off."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import gateway as G  # noqa: E402
from transition import retirement_exclusion as RX  # noqa: E402
from transition import statetax  # noqa: E402
from transition.taxmodel import Events, TaxParams, baseline_from_persona, tax  # noqa: E402

CI = {"valuation_date": "2026-11-07", "persona_id": "X", "total_value": 1000000.0}
TP = TaxParams()


def persona(state="RI", ben_primary=30000.0, ben_spouse=10000.0, pension=None, other=None):
    prof = {"state": state, "filing_status": "married_joint", "age": 70, "earned_income": 0.0,
            "spouse": {"age": 60, "earned_income": 0.0, "social_security": {"annual_benefit": ben_spouse, "claim_age": 60}},
            "social_security": {"annual_benefit": ben_primary, "claim_age": 67}}
    p, probs = G.profile_persona(prof, CI)
    assert not probs, probs
    p["retirement"]["other_income"] = ([pension] if pension else []) + list(other or [])
    return p


def pension(covered, amt=40000.0, state="VT"):
    s = {"type": "pension", "owner": "primary", "annual_amount": amt, "start_age": 20.0, "end_age": None, "inflation_indexed": True, "taxable_fraction": 1.0, "after_tax_basis": None,
         "source_state": state, "foreign_source_country": None, "sponsor_type": "state_local_government", "material_participation": None, "personal_use_days": None, "qualified": True,
         "state_exempt": None, "withholding": 0.0}
    if covered is not None:
        s["covered_by_social_security"] = covered
    return s


def interest_income(amt=50000.0, state="RI"):
    s = pension(None, amt, state)
    s.update({"type": "interest", "sponsor_type": None})
    return s


class RhodeIsland(unittest.TestCase):
    ENTRY = statetax.ss_rules()["RI"]

    def test_the_worksheet_function(self):
        f = lambda ben: RX.rhode_island(self.ENTRY, "mfj", 20000.0, 100000.0, [70, 60], benefits_by_person=ben)       # noqa: E731
        self.assertEqual(f(None), (10000.0, "partial"))
        self.assertEqual(f([30000.0, 10000.0]), (15000.0, "partial"))
        self.assertEqual(f([10000.0, 30000.0]), (5000.0, "partial"))
        self.assertEqual(f([0.0, 30000.0]), (0.0, "age_condition_not_met"))
        self.assertEqual(RX.rhode_island(self.ENTRY, "mfj", 20000.0, 100000.0, [70, 69], benefits_by_person=[1.0, 9.0]), (20000.0, "subtracted"))

    def test_the_baseline_holds_each_persons_benefit_in_the_order_of_the_ages(self):
        b = baseline_from_persona(TP, persona())
        self.assertEqual([int(a) for a in b.ages], [70, 60])
        self.assertEqual(b.ss_people, (30000.0, 10000.0))
        self.assertAlmostEqual(sum(b.ss_people), b.ss, places=6)

    def test_the_state_tax_follows_who_holds_the_benefits(self):
        # taxable benefits 28,100 (the provisional-income formula with 50,000 of interest): 0.75 -> 21,075;  equal split 14,050;  0.25 -> 7,025
        taxes, subtracted = {}, {}
        for name, (a, s) in (("heavy", (30000.0, 10000.0)), ("equal", (20000.0, 20000.0)), ("light", (10000.0, 30000.0))):
            b = baseline_from_persona(TP, persona(ben_primary=a, ben_spouse=s, other=[interest_income()]))
            r = tax(TP, b, Events())
            taxes[name], subtracted[name] = r["state"], r["state_ss"]["subtracted"]
        self.assertEqual(subtracted, {"heavy": 21075.0, "equal": 14050.0, "light": 7025.0})
        self.assertLess(taxes["heavy"], taxes["equal"])
        self.assertLess(taxes["equal"], taxes["light"])


class VermontStatement(unittest.TestCase):
    def test_the_statement_comes_from_a_pension_that_earned_no_credit(self):
        # M-072 (D168): the statement is carried by the STREAM (a tagged key), no longer by the household
        tag = "government_pension:service_without_social_security"
        self.assertIn(tag, baseline_from_persona(TP, persona("VT", pension=pension(False))).ret_streams)
        self.assertNotIn(tag, baseline_from_persona(TP, persona("VT", pension=pension(True))).ret_streams)
        self.assertNotIn(tag, baseline_from_persona(TP, persona("VT", pension=pension(None))).ret_streams)
        self.assertEqual(baseline_from_persona(TP, persona("VT", pension=pension(False))).statements, ())

    def test_the_statement_lowers_the_vermont_tax(self):
        # no Social Security here: Vermont's pension exemption is an ALTERNATIVE to its Social Security exemption (only what exceeds the exemption already taken is added)
        on = tax(TP, baseline_from_persona(TP, persona("VT", 0.0, 0.0, pension=pension(False))), Events())["state"]
        off = tax(TP, baseline_from_persona(TP, persona("VT", 0.0, 0.0, pension=pension(True))), Events())["state"]
        self.assertLess(on, off)


class TypedEventIncome(unittest.TestCase):
    """D166 part 2: the income the transition creates is typed IRA income where it is one (a conversion, an RMD, the pre-tax distribution that pays the tax), so the state's exclusion of retirement income sees it.
    Georgia, single, age 70, no other income: a 20,000 ordinary event is excluded (the exclusion for age 65 and over is far above it) when typed `ira`, taxed in full when untyped."""
    def base(self):
        prof = {"state": "GA", "filing_status": "single", "age": 70, "earned_income": 0.0}
        p, probs = G.profile_persona(prof, CI)
        assert not probs, probs
        return baseline_from_persona(TP, p)

    def test_typed_ira_income_is_excluded_untyped_is_not(self):
        b = self.base()
        typed = tax(TP, b, Events(ordinary=20000.0, ret_kinds={"ira": 20000.0}))
        untyped = tax(TP, b, Events(ordinary=20000.0))
        self.assertEqual(typed["state_retirement"]["excluded"], 20000.0)
        self.assertEqual(untyped["state_retirement"]["excluded"], 0.0)
        self.assertLess(typed["state"], untyped["state"])

    def test_the_federal_figures_do_not_change(self):
        b = self.base()
        self.assertEqual(tax(TP, b, Events(ordinary=20000.0, ret_kinds={"ira": 20000.0}))["agi"], tax(TP, b, Events(ordinary=20000.0))["agi"])

    def test_a_baseline_stream_and_an_event_stream_are_added(self):
        b = self.base()
        b.ret_streams = {"ira": {"household": 5000.0}}
        r = tax(TP, b, Events(ordinary=20000.0, ret_kinds={"ira": 20000.0}))
        self.assertEqual(r["state_retirement"]["excluded"], 20000.0 + 5000.0)


class StateExemptInterest(unittest.TestCase):
    """D167: interest the client says the state exempts (US obligations) is subtracted from the state base"""
    def test_the_baseline_takes_it_and_the_state_tax_falls(self):
        prof = {"state": "GA", "filing_status": "single", "age": 50, "earned_income": 60000.0}
        p, probs = G.profile_persona(prof, CI)
        assert not probs, probs
        item = interest_income(30000.0, "GA")
        item["state_exempt"] = True
        p["retirement"]["other_income"] = [item]
        b1 = baseline_from_persona(TP, p)
        item2 = dict(item, state_exempt=None)
        p["retirement"]["other_income"] = [item2]
        b0 = baseline_from_persona(TP, p)
        self.assertEqual(b1.state_exempt, 30000.0)
        self.assertEqual(b0.state_exempt, 0.0)
        t1, t0 = tax(TP, b1, Events()), tax(TP, b0, Events())
        self.assertEqual(t1["agi"], t0["agi"])
        self.assertLess(t1["state"], t0["state"])


if __name__ == "__main__":
    unittest.main()
