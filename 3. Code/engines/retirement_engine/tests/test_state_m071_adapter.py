"""Retirement engine  (22 Nov 2026, round M-071): what the projection hands to the state calculation.  New file.
  * Rhode Island: each person's Social Security of the year (`ss_people`) reaches `state_social_security.decide` as `benefits_by_person`, in the order of the filers' ages;
  * Vermont / Minnesota: a government pension that the client says earned no Social Security credit (persona 0.14.0 `covered_by_social_security` false) switches the statement on for the year;
  * Utah: the federal tax-exempt interest reaches the state calculation as `attested['tax_exempt_interest']`.
The adapter is spied on, so the arguments are checked exactly, whatever the tax tables say."""
import copy
import pathlib
import sys
import unittest
from decimal import Decimal as D

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import retirement  # noqa: E402
from retirement import engine as E  # noqa: E402
from retirement import state_social_security as SSS  # noqa: E402
from retirement import tax_real  # noqa: E402
from test_engine import load  # noqa: E402
from test_state_social_security import facts  # noqa: E402

CASE2 = ROOT / "test_cases" / "case_2_working_couple" / "persona.json"


def couple_rt(state, born_primary="1961-05-01", born_spouse="1971-05-01", **settings):
    persona = E.load_json(CASE2)
    hh = persona["household"]
    hh["state"] = state
    hh["primary"]["date_of_birth"], hh["spouse"]["date_of_birth"] = born_primary, born_spouse
    base = {"tax_part": "real", "last_age": 100, "state_social_security": "subtract"}
    base.update(settings)
    return tax_real.RealTax(persona, E.load_settings(base))


class RhodeIslandByPerson(unittest.TestCase):
    def test_the_benefits_of_each_filer_reach_the_worksheet_in_the_order_of_the_ages(self):
        seen = []
        orig = SSS.decide

        def spy(*a, **k):
            seen.append((list(a[4]), k.get("benefits_by_person")))
            return orig(*a, **k)

        SSS.decide = spy
        try:
            rt = couple_rt("RI")
            rt._compute(facts(year=2031, ss=40000.0, ss_people={"primary": 30000.0, "spouse": 10000.0}))
        finally:
            SSS.decide = orig
        self.assertTrue(seen, "the state Social Security rule was not asked")
        ages, benefits = seen[-1]
        self.assertEqual(ages, [70, 60])
        self.assertEqual(benefits, [D("30000.0"), D("10000.0")])

    def test_the_person_at_full_retirement_age_holding_more_of_the_benefits_lowers_the_state_tax(self):
        taxes = {}
        for name, split in (("heavy", {"primary": 30000.0, "spouse": 10000.0}), ("equal", {"primary": 20000.0, "spouse": 20000.0}), ("light", {"primary": 10000.0, "spouse": 30000.0})):
            rt = couple_rt("RI")
            taxes[name] = rt._compute(facts(year=2031, ss=40000.0, ss_people=split))["state_tax"]
        self.assertTrue(all(t is not None for t in taxes.values()), taxes)
        self.assertLess(taxes["heavy"], taxes["equal"])
        self.assertLess(taxes["equal"], taxes["light"])

    def test_without_the_split_the_old_equal_share_stands(self):
        a = couple_rt("RI")._compute(facts(year=2031, ss=40000.0))["state_tax"]
        b = couple_rt("RI")._compute(facts(year=2031, ss=40000.0, ss_people={"primary": 20000.0, "spouse": 20000.0}))["state_tax"]
        self.assertAlmostEqual(a, b, places=2)


class StatementFromThePersona(unittest.TestCase):
    PENSION = {"type": "pension", "owner": "primary", "annual_amount": 40000.0, "start_age": 30, "end_age": None, "inflation_indexed": True, "taxable_fraction": 1.0, "after_tax_basis": None,
               "source_state": "VT", "foreign_source_country": None, "sponsor_type": "state_local_government", "material_participation": None, "personal_use_days": None, "qualified": True,
               "state_exempt": None, "withholding": 0.0}

    def captured(self, covered, state="VT"):
        seen = []
        orig = tax_real.RealTax.__call__

        def spy(self, f):
            seen.append((int(f["year"]), "government_pension:service_without_social_security" in (f.get("retirement_streams") or {}), dict(f.get("ss_people") or {})))      # M-072: a tagged stream
            return orig(self, f)

        p, c = load("case_2_working_couple")
        p = copy.deepcopy(p)
        p["household"]["state"] = state
        item = dict(self.PENSION, source_state=state)
        if covered is not None:
            item["covered_by_social_security"] = covered
        p["retirement"]["other_income"] = [item]
        tax_real.RealTax.__call__ = spy
        try:
            r = retirement.project(p, c, {"tax_part": "real", "last_age": 74, "state_social_security": "subtract"}, check_inputs=False)
        finally:
            tax_real.RealTax.__call__ = orig
        self.assertEqual(r["status"], "ok", r.get("problems") or r.get("missing"))
        return seen

    def test_a_government_pension_that_earned_no_credit_switches_the_statement_on(self):
        seen = self.captured(False)
        self.assertTrue(seen and all(flag for _, flag, _ in seen), seen[:3])

    def test_covered_or_not_stated_leaves_it_off(self):
        for covered in (True, None):
            seen = self.captured(covered)
            self.assertTrue(seen and not any(flag for _, flag, _ in seen), (covered, seen[:3]))

    def test_the_projection_keeps_each_persons_social_security(self):
        seen = self.captured(None)
        later = [d for y, _, d in seen if d]
        self.assertTrue(later, "no year paid Social Security in the window")
        self.assertTrue(all(set(d) <= {"primary", "spouse"} and all(v > 0 for v in d.values()) for d in later))


class UtahInterest(unittest.TestCase):
    def test_the_tax_exempt_interest_reaches_the_state_calculation(self):
        rt = couple_rt("UT", born_primary="1950-03-01", born_spouse="1952-03-01")
        seen = []
        orig = rt._state.calculate_state

        def spy(engine, group, filing, inner, attested, **kw):                          #: the adapter also passes light=... (tax_engine_10x)
            seen.append(dict(attested or {}))
            return orig(engine, group, filing, inner, attested, **kw)

        rt._state.calculate_state = spy
        rt._compute(facts(year=2031, ss=30000.0, tax_exempt_interest=12345.678))
        self.assertTrue(seen)
        self.assertEqual(seen[-1].get("tax_exempt_interest"), "12345.68")


class StateExemptInterest(unittest.TestCase):
    """persona other_income interest with state_exempt true (US obligations): subtracted from the state base (M-071)"""
    def test_the_subtraction_reaches_the_state_calculation(self):
        rt = couple_rt("GA")
        seen = []
        orig = rt._state.calculate_state

        def spy(engine, group, filing, inner, attested, **kw):                          #: the adapter also passes light=... (tax_engine_10x)
            seen.append(dict(attested or {}))
            return orig(engine, group, filing, inner, attested, **kw)

        rt._state.calculate_state = spy
        r1 = rt._compute(facts(year=2031, ss=0.0, state_exempt_income=7000.0))
        self.assertEqual(D(seen[-1]["subtractions"]), D("7000.00"))
        r0 = couple_rt("GA")._compute(facts(year=2031, ss=0.0))
        self.assertLess(r1["state_tax"], r0["state_tax"])

    def test_it_lowers_the_tax_whatever_the_starting_point_of_the_state_base(self):
        """22 Nov 2026 probe over all 43 taxing jurisdictions: the tax falls in every one whose tax is above zero at this income.  Here one of each starting point: federal AGI (GA), federal taxable income (CO),
        the state's own base (NJ, PA, MA)"""
        for st in ("GA", "CO", "NJ", "PA", "MA"):
            tax = {}
            for x in (0.0, 7000.0):
                tax[x] = couple_rt(st)._compute(facts(year=2031, ss=0.0, other_income_taxable=90000.0, state_exempt_income=x))["state_tax"]
            self.assertTrue(tax[0.0] is not None and tax[7000.0] is not None, (st, tax))
            self.assertLess(tax[7000.0], tax[0.0], st)

    def test_the_projection_collects_it_from_the_persona(self):
        seen = []
        orig = tax_real.RealTax.__call__

        def spy(self, f):
            seen.append(float(f.get("state_exempt_income") or 0.0))
            return orig(self, f)

        p, c = load("case_2_working_couple")
        p = copy.deepcopy(p)
        item = dict(StatementFromThePersona.PENSION, type="interest", sponsor_type=None, annual_amount=9000.0, inflation_indexed=False, state_exempt=True)
        p["retirement"]["other_income"] = [item]
        tax_real.RealTax.__call__ = spy
        try:
            r = retirement.project(p, c, {"tax_part": "real", "last_age": 74, "state_social_security": "subtract"}, check_inputs=False)
        finally:
            tax_real.RealTax.__call__ = orig
        self.assertEqual(r["status"], "ok", r.get("problems") or r.get("missing"))
        self.assertTrue(seen and all(x > 0 for x in seen), seen[:3])


if __name__ == "__main__":
    unittest.main()
