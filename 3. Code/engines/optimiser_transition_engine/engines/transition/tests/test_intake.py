"""R1: intake validation. An ILLEGAL client record is rejected with reasons by prepare; every LEGAL null passes (it is handled later: default + band + flag)."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_annuity_branches import PI, case  # noqa: E402
from test_moves import TABLES  # noqa: E402
from transition import intake  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402
from transition.model import Config  # noqa: E402


def annuity(ci):
    a = [x for x in ci["accounts"] if x["account_id"] == "AN1"][0]
    return a, a["holdings"][0]


class IntakeRejectsIllegalRecords(unittest.TestCase):
    def setUp(self):
        self.p, self.ci = case()

    def test_legal_record_passes_and_prices(self):
        prep = prepare(self.ci, self.p, [], tables=TABLES)
        self.assertIsNone(prep.error)
        self.assertEqual(cost(prep, PI, bands=False)["status"], "ok")

    def test_unknown_key_is_rejected_with_the_schema_reason(self):                    # Q36 case M
        ci = copy.deepcopy(self.ci)
        annuity(ci)[0]["account_facts"]["annuity"]["rider"] = 0.012
        prep = prepare(ci, self.p, [], tables=TABLES)
        self.assertEqual(prep.error["status"], "infeasible")
        self.assertIn("illegal client record rejected at intake", prep.error["infeasible_reason"])
        self.assertIn("rider", prep.error["infeasible_reason"])
        self.assertTrue(prep.error["intake_errors"][0].startswith("schema /accounts/"))
        r = cost(prep, PI)                                                              # cost on a rejected prepare returns the same status, never a result
        self.assertEqual(r["status"], "infeasible")
        self.assertIn("intake_errors", r)

    def test_arithmetic_and_cross_field_rules_are_enforced(self):
        ci = copy.deepcopy(self.ci)
        ci["accounts"][0]["value"] += 500.0                                              # holdings no longer sum to the account value
        prep = prepare(ci, self.p, [], tables=TABLES)
        self.assertTrue(any(e.startswith("rules:") and "holdings sum" in e for e in prep.error["intake_errors"]), prep.error)
        ci = copy.deepcopy(self.ci)
        ci["accounts"][1]["holdings"][0]["holding_id"] = ci["accounts"][0]["holdings"][0]["holding_id"]
        self.assertTrue(any("duplicate holding_id" in e for e in prepare(ci, self.p, [], tables=TABLES).error["intake_errors"]))
        p2 = copy.deepcopy(self.p)                                                       # a persona the CI was not built for
        p2["wealth"]["investable_wealth"] += 1000.0
        self.assertTrue(any("different persona wealth" in e for e in prepare(self.ci, p2, [], tables=TABLES).error["intake_errors"]))

    def test_rules_are_not_run_on_a_record_the_schema_rejected_and_a_crash_is_a_rejection(self):
        ci = copy.deepcopy(self.ci)
        del ci["accounts"][0]["value"]                                                   # rules.check would raise KeyError here: the schema must stop it first
        errs, _ = intake.validate_ci(ci, self.p)
        self.assertTrue(errs and all(e.startswith("schema") for e in errs))
        real = intake._load()["rules"].check
        try:
            intake._load()["rules"].check = lambda ci_, p_: (_ for _ in ()).throw(RuntimeError("boom"))
            errs, _ = intake.validate_ci(self.ci, self.p)
        finally:
            intake._load()["rules"].check = real
        self.assertEqual(len(errs), 1)
        self.assertIn("raised RuntimeError", errs[0])

    def test_a_missing_jsonschema_is_reported_not_silent(self):
        s = intake._load()
        v = s["validator"]
        try:
            s["validator"] = None
            prep = prepare(self.ci, self.p, [], tables=TABLES)
            self.assertIsNone(prep.error)
            r = cost(prep, PI, bands=False)
            self.assertTrue(any("jsonschema is not installed" in f for f in r["flags"]), r["flags"])
        finally:
            s["validator"] = v

    def test_the_switch_skips_validation_only_when_asked(self):
        ci = copy.deepcopy(self.ci)
        annuity(ci)[0]["account_facts"]["annuity"]["rider"] = 0.012
        self.assertIsNone(prepare(ci, self.p, [], Config(validate_intake=False), tables=TABLES).error)
        self.assertIsNotNone(prepare(ci, self.p, [], tables=TABLES).error)

    def test_the_post_transition_record_is_a_legal_input(self):
        prep = prepare(self.ci, self.p, [], tables=TABLES)
        rec = cost(prep, PI, bands=False, annuity="surrender_all", record=True)["post_transition_record"]
        self.assertIsNone(prepare(rec, self.p, [], tables=TABLES).error)


LEGAL_NULLS = {                                                                           # the Q36 cases whose null is legal under the schema and rules
    "A free_withdrawal_pct": lambda a, h: h["exit_terms"].update(free_withdrawal_pct=None),
    "B investment_in_contract": lambda a, h: a["account_facts"]["annuity"].update(investment_in_contract=None),
    "C anchor_date": lambda a, h: h["exit_terms"].update(anchor_date=None),
    "D schedule empty": lambda a, h: h["exit_terms"].update(schedule=[]),
    "E kind none": lambda a, h: h.__setitem__("exit_terms", gen.exit_none()),
    "F market_value_adjustment": lambda a, h: h["exit_terms"].update(market_value_adjustment=True),
    "G annuitised": lambda a, h: a["account_facts"]["annuity"].update(annuitised=None),
    "H issue_date": lambda a, h: a["account_facts"]["annuity"].update(issue_date=None),
    "L bonus_recapture": lambda a, h: a["account_facts"]["annuity"].update(bonus_recapture=True),
}


class EveryLegalNullPasses(unittest.TestCase):
    def test_each_legal_null_is_accepted_at_intake(self):
        for label, fn in LEGAL_NULLS.items():
            p, ci = case()
            fn(*annuity(ci))
            errs, _ = intake.validate_ci(ci, p)
            self.assertEqual(errs, [], label)
            self.assertIsNone(prepare(ci, p, [], tables=TABLES).error, label)

    def test_a_qualified_contract_with_a_null_basis_passes(self):                        # Q36 case J
        p, ci = case(qualified=True)
        annuity(ci)[0]["account_facts"]["annuity"]["investment_in_contract"] = None
        self.assertEqual(intake.validate_ci(ci, p)[0], [])

    def test_every_generator_ci_of_the_standard_batch_is_legal(self):                  # the batch must not change by turning rejection on (seeds 1000-1049 here; 1000-1299 checked in the batch)
        for seed in range(1000, 1050):
            ci, _, p = gen.random_case(seed)
            self.assertEqual(intake.validate_ci(ci, p)[0], [], seed)


if __name__ == "__main__":
    unittest.main()
