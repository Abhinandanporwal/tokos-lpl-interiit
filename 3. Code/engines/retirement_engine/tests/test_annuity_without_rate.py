""" (21 Nov 2026, M-068): an annuity account without a crediting rate (the screenshot 'The projection did not run: annuity account A-7741 has no crediting rate'), and the employer_plan stream kind. New file."""
import copy
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import retirement  # noqa: E402
from retirement import engine as E  # noqa: E402
from test_engine import flat_market  # noqa: E402

CASE = ROOT / "test_cases" / "case_3_early_retired_couple_with_annuity"


def run(mutate, last_age=80):
    p, ci = retirement.load_json(CASE / "persona.json"), retirement.load_json(CASE / "ci.json")
    ci = copy.deepcopy(ci)
    for a in ci["accounts"]:
        an = (a.get("account_facts") or {}).get("annuity")
        if an:
            mutate(a, an)
    return retirement.project(p, ci, {"tax_part": "none", "last_age": last_age}, flat_market())


def no_rates(a, an):
    an["crediting_rate"] = None
    an["guaranteed_minimum_crediting_rate"] = None


class WithoutARate(unittest.TestCase):
    def test_the_original_contract_runs(self):
        self.assertEqual(run(lambda a, an: None)["status"], "ok")

    def test_a_fixed_contract_without_any_rate_stops_with_a_message_that_says_what_to_give(self):
        r = run(no_rates)
        from retirement import synth_link
        if synth_link.available():                  #: with the synthetic package the missing rate is FILLED (renewal rule), labelled
            self.assertEqual(r["status"], "ok")
            self.assertTrue(any("fixed annuity A3: crediting rate from synthetic" in f for f in r["run_record"]["flags"]))
            return
        self.assertEqual(r["status"], "stopped")
        self.assertIn("annuity account A3 (type fixed)", r["reason"])
        self.assertIn("crediting_rate or guaranteed_minimum_crediting_rate", r["reason"])

    def test_a_variable_annuity_grows_with_the_classes_of_its_holdings(self):
        def variable(a, an):
            no_rates(a, an)
            an["annuity_type"] = "variable"
            for h in a["holdings"]:
                h["exposure_class"] = "bonds_nominal"
        r = run(variable)
        self.assertEqual(r["status"], "ok")
        self.assertTrue(any("variable annuity A3" in f for f in r["run_record"]["flags"]))

    def test_an_income_contract_does_not_grow_and_is_flagged(self):
        for kind in ("immediate_income", "deferred_income"):
            def income(a, an, kind=kind):
                no_rates(a, an)
                an["annuity_type"] = kind
            r = run(income)
            self.assertEqual(r["status"], "ok", kind)
            self.assertTrue(any("income annuity contract A3" in f for f in r["run_record"]["flags"]), kind)

    def test_a_rate_still_wins_over_the_type(self):
        def variable_with_rate(a, an):
            an["annuity_type"] = "variable"
        r = run(variable_with_rate)
        self.assertEqual(r["status"], "ok")
        self.assertFalse(any("variable annuity A3" in f for f in r["run_record"]["flags"]))


class EmployerPlanKind(unittest.TestCase):
    def draw(self, account_type):
        import datetime
        from test_engine import load
        p, c = load("case_1_single_retiree", income=False)
        st = E.build_state(p, c)
        acc = next(a for a in st["accounts"] if a["kind"] == "tax_deferred" and not a["annuity_scheduled"])
        acc["type"] = account_type
        f = E._blank_facts(p, {"primary": 79}, (0.0, 0.0), 2027)
        ctx = {"facts": f, "jan1": datetime.date(2027, 1, 1), "state": st, "steer_targets": None, "year": 2027, "flags": set(), "costs": 0.0, "withdrawal_lot_order": "oldest_first"}
        E._take_from_account(acc, 1000.0, ctx)
        return f["retirement_streams"]

    def test_an_ira_draw_is_ira_and_a_401k_draw_is_employer_plan(self):
        for t in ("traditional_ira", "sep_ira", "simple_ira", "rollover_ira"):
            self.assertEqual(list(self.draw(t)), ["ira"], t)
        for t in ("plan_401k_traditional", "plan_403b", "plan_457b"):
            self.assertEqual(list(self.draw(t)), ["employer_plan"], t)


if __name__ == "__main__":
    unittest.main()
