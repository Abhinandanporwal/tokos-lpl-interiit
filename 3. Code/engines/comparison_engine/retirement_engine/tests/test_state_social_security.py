""" (RE-159): the federally taxed Social Security is subtracted from the state base where the project's data says the state exempts it.
New file; no older test was edited."""
import copy
import csv
import hashlib
import json
import pathlib
import sys
import unittest
import unittest.mock
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retirement import engine as E                       # noqa: E402
from retirement import state_social_security as SSS      # noqa: E402
from retirement import tax_real                           # noqa: E402

CASE1 = ROOT / "test_cases" / "case_1_single_retiree" / "persona.json"       # Oregon, 52,000 a year of Social Security


def facts(year=2027, ss=52000.0, **over):
    f = {"year": year, "wages": 0.0, "pre_tax_contributions": 0.0, "interest": 3000.0, "ordinary_dividends": 2000.0, "qualified_dividends": 4000.0, "other_income_taxable": 0.0,
         "tax_deferred_withdrawals_taxable": 20000.0, "roth_withdrawals_taxable": 0.0, "annuity_income_taxable": 0.0, "excluded_wealth_withdrawals": 0.0, "social_security": ss,
         "tax_exempt_interest": 0.0, "short_term_gain": 0.0, "long_term_gain": 3000.0, "capital_gain_distributions": 0.0, "carry_short_loss": 0.0, "carry_long_loss": 0.0,
         "early_events": [], "self_employment_profit": 0.0, "price_level": 1.0}
    f.update(over)
    return f


def _silent_treatment(state, provisions=()):
    """a state with no Social Security statement in the data (: every state has one now; the tests that exercise the silent path use this stand-in)"""
    return {"action": "not_in_data", "source": "none", "row_ids": [], "data_codes": [], "engine_description": None}


def make(state_ss="subtract", state=None):
    persona = E.load_json(CASE1)
    rt = tax_real.RealTax(persona, E.load_settings({"tax_part": "real", "last_age": 100, "state_social_security": state_ss}))
    if state is not None:
        rt.persona["household"]["state"] = state
    return rt


class Spy:
    """records what the adapter hands to the state pipeline"""
    def __init__(self, rt):
        self.rt, self.calls = rt, []
        self.orig = rt._state.calculate_state

    def __enter__(self):
        def spy(engine, group, filing, annual, attested=None, **kw):                    #: the adapter also passes light=... (tax_engine_10x)
            out = self.orig(engine, group, filing, annual, attested, **kw)
            self.calls.append({"state": group.get("state"), "attested": attested, "annual": annual, "out": out})
            return out
        self.rt._state.calculate_state = spy
        return self

    def __exit__(self, *a):
        self.rt._state.calculate_state = self.orig


class Lookup(unittest.TestCase):
    def test_states_from_the_data(self):
        for st in ("OR", "CA", "IL", "NY", "PA", "MI", "OH", "VA", "DC"):
            self.assertEqual(SSS.treatment(st)["action"], "subtract", st)
        self.assertEqual(SSS.treatment("TX")["action"], "no_tax")
        self.assertEqual(SSS.treatment("FL")["action"], "no_tax")
        self.assertIn("final tax table", SSS.treatment("OR")["source"])
        self.assertTrue(SSS.treatment("OR")["row_ids"])

    def test_states_without_a_statement_get_nothing(self):
        for st in ():                                                      # M-069: Rhode Island has its rule now; every state has a statement                                          #: the other nine states of the  list now have a statement in the data (RE-161); UT too since 21 Nov
            self.assertEqual(SSS.treatment(st)["action"], "not_in_data", st)
        self.assertEqual(SSS.treatment("ZZ")["action"], "not_in_data")

    def test_the_engine_record_decides_where_the_table_is_silent(self):
        prov = [{"code": "social_security_treatment", "description": "fully_exempt", "represented_in_calculation": False}]
        ks = SSS.treatment("KS", prov)
        self.assertEqual((ks["action"], ks["source"]), ("subtract", "the tax engine's state record"))
        il = SSS.treatment("IL", prov)
        self.assertEqual(il["action"], "subtract")
        self.assertIn("tax engine's state record", il["source"])
        self.assertEqual(SSS.treatment("OR", [{"code": "social_security_treatment", "description": "some free text"}])["action"], "subtract")        # free text is not a rule

    def test_contradictions_give_nothing(self):
        prov = [{"code": "social_security_treatment", "description": "fully_exempt"}]
        self.assertEqual(SSS.treatment("TX", prov)["action"], "conflict")

    def test_real_engine_records_agree_with_the_table(self):
        sys.path.insert(0, str(ROOT / "tax_engine"))
        from annual_tax.engine import AnnualTaxEngine
        rules = AnnualTaxEngine().state_rules().rules
        self.assertEqual(SSS.treatment("KS", rules["KS"].provisions)["action"], "subtract")
        for st in ("IL", "LA"):
            self.assertEqual(SSS.treatment(st, rules[st].provisions)["action"], "subtract", st)
        for st, rule in rules.items():                          # no state may be a conflict
            self.assertNotEqual(SSS.treatment(st, rule.provisions)["action"], "conflict", st)

    def test_the_two_copies_of_the_table_are_the_same_file(self):
        a = ROOT / "inputs" / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv"
        b = ROOT / "tax_engine" / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv"
        self.assertEqual(hashlib.sha256(a.read_bytes()).hexdigest(), hashlib.sha256(b.read_bytes()).hexdigest())

    def test_every_recommended_row_is_a_known_code_or_free_text_and_no_state_has_two_codes(self):
        rows = [x for x in csv.DictReader(open(SSS.TABLE, encoding="utf-8-sig", newline="")) if x["param"] == SSS.PARAM and x["recommended"] == "1" and len(x["jurisdiction"]) == 2]
        by = {}
        for x in rows:
            if x["value"] in (SSS.SUBTRACT_CODES | SSS.NO_TAX_CODES):
                by.setdefault(x["jurisdiction"], set()).add(x["value"])
        self.assertTrue(by)
        self.assertEqual([s for s, v in by.items() if len(v) > 1], [])


class Adapter(unittest.TestCase):
    def test_default_is_subtract_and_a_bad_value_is_refused(self):
        self.assertEqual(E.load_settings({})["state_social_security"], "subtract")
        with self.assertRaises(ValueError):
            make(state_ss="maybe")

    def test_oregon_the_subtraction_is_what_the_federal_return_taxed(self):
        rt = make()
        with Spy(rt) as spy:
            r = rt._compute(facts())
        c = spy.calls[0]
        taxable = Decimal(str(c["annual"]["social_security"]["taxable_benefits"]))
        self.assertGreater(taxable, 0)
        self.assertEqual(c["attested"], {"subtractions": str(taxable)})
        self.assertEqual(r["detail"]["state_social_security"], {"mode": "subtract", "action": "subtract", "subtracted": float(taxable)})
        agi = Decimal(str(c["annual"]["calculation"]["adjusted_gross_income"]))
        self.assertEqual(c["out"]["starting_point"], "federal_agi")
        self.assertEqual(Decimal(str(c["out"]["detail"]["state_agi"])), max(Decimal(0), agi - taxable))      # the calculator's own state AGI = the starting figure minus the subtraction
        self.assertFalse(c["out"]["before_state_adjustments"])
        self.assertTrue(any("federally taxed Social Security was subtracted" in n for n in rt.notes))
        self.assertIn("state additions and subtractions other than Social Security", r["not_covered"])

    def test_off_gives_what_v4_gave(self):
        rt_off, rt_on = make("off"), make("subtract")
        with Spy(rt_off) as spy:
            off = rt_off._compute(facts())
        self.assertIsNone(spy.calls[0]["attested"])
        on = rt_on._compute(facts())
        self.assertEqual(off["federal_income_tax"], on["federal_income_tax"])               # the federal tax is not touched
        self.assertGreater(off["state_tax"], on["state_tax"])                                # Oregon exempts Social Security:  overstated it
        self.assertIn("state additions and subtractions", off["not_covered"])
        self.assertEqual(off["detail"]["state_social_security"], {"mode": "off", "action": None, "subtracted": 0.0})

    def test_no_social_security_nothing_changes(self):
        rt_off, rt_on = make("off"), make("subtract")
        a, b = rt_off._compute(facts(ss=0.0)), rt_on._compute(facts(ss=0.0))
        self.assertEqual(a["state_tax"], b["state_tax"])
        self.assertEqual(a["federal_income_tax"], b["federal_income_tax"])
        self.assertFalse([n for n in rt_on.notes if "RE-159" in n])                          # no note of this change ('s own generic note about state adjustments may still be there)

    @unittest.mock.patch.object(SSS, "treatment", new=_silent_treatment)
    def test_a_state_without_a_rule_in_the_data_is_left_as_it_was_with_a_note(self):
        tax_real._SHARED["ss"].clear(); self.addCleanup(tax_real._SHARED["ss"].clear)    #: the Social Security rule cache is shared by the process; this test replaces the rule lookup, so no earlier (or later) entry may be used
        rt_off, rt_on = make("off", "RI"), make("subtract", "RI")                  #: Colorado and Utah have a statement now, Vermont has none
        with Spy(rt_on) as spy:
            b = rt_on._compute(facts())
        a = rt_off._compute(facts())
        self.assertIsNone(spy.calls[0]["attested"])
        self.assertEqual(a["state_tax"], b["state_tax"])
        self.assertTrue(any("is not in our tax data" in n for n in rt_on.notes))

    def test_a_state_without_income_tax_is_untouched(self):
        rt = make("subtract", "TX")
        r = rt._compute(facts())
        self.assertEqual(r["state_tax"], 0.0)
        self.assertEqual(r["detail"]["state_social_security"]["action"], "no_tax")
        self.assertFalse([n for n in rt.notes if "RE-159" in n])

    def test_a_missing_taxable_figure_is_an_error_never_a_silent_skip(self):
        rt = make()
        orig = rt.engine.calculate_annual_return_v1

        def without(facts_):
            res = orig(facts_)
            res["federal_return"] = {k: v for k, v in res["federal_return"].items() if k != "social_security"}
            return res
        #: the engine is shared by every RealTax of the process, so the replacement must be undone (it used to be the instance's own engine), and the fault is injected into the REFERENCE
        # call: the exact fast path computes the federal return itself and never calls calculate_annual_return_v1 (it always has its own taxable Social Security figure)
        with unittest.mock.patch.object(rt.engine, "calculate_annual_return_v1", without), unittest.mock.patch.object(tax_real, "USE_FAST", False):
            with self.assertRaises(ValueError) as cm:
                rt._compute(facts())
        self.assertIn("taxable Social Security figure", str(cm.exception))

    def test_a_larger_benefit_never_raises_the_state_tax_in_an_exempting_state(self):
        rt = make()
        t = [rt._compute(facts(ss=s))["state_tax"] for s in (0.0, 20000.0, 52000.0)]
        self.assertEqual(t[0], t[1])                       # low benefits: the base is the same without Social Security (the part taxed federally is subtracted)
        self.assertEqual(t[1], t[2])


if __name__ == "__main__":
    unittest.main()
