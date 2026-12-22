"""The calculation-verification stage (src/transition/verify.py): it passes on honest results and CATCHES each kind of wrong number. Hand-built records only."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_moves import TABLES, persona_tx, taxable_acct  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402
from transition.verify import verify  # noqa: E402

PI = {"weights": {"FXAIX": 0.5, "AGG": 0.5}}


def case():
    p = persona_tx(earned=200000.0)
    p["liquidity"]["cash_available_for_taxes"] = 0.0
    lots = [gen.mk_lot("L1", 60000.0, 20000.0, "2019-01-01"), gen.mk_lot("L2", 40000.0, 41000.0, "2021-03-01")]
    acct = gen.mk_account("A1", "taxable_brokerage", "taxable", [gen.mk_holding("A1H1", "FXAIX", 100000.0, lots)], gen.blocks())
    ann = gen.hand_annuity_account("AN1", 50000.0, "2023-06-01")
    return p, gen.assemble_ci(p, [acct, ann])


class Verification(unittest.TestCase):
    def setUp(self):
        self.p, self.ci = case()
        self.prep = prepare(self.ci, self.p, [], tables=TABLES)
        self.r = cost(self.prep, PI, bands=False, record=True)
        self.assertEqual(self.r["status"], "ok", self.r.get("infeasible_reason"))

    def test_an_honest_result_passes_every_check(self):
        v = verify(self.prep, PI, self.r, baselines=True)
        self.assertTrue(v["ok"], [(c["id"], c["rows"]) for c in v["checks"] if not c["ok"]])
        ids = {c["id"] for c in v["checks"]}
        self.assertTrue({"V1", "V2", "V3", "V5", "V6", "V7", "V8"} <= ids, ids)

    def test_the_surrender_branch_is_verified_too(self):
        r = cost(self.prep, PI, bands=False, record=True, annuity="surrender_all")
        v = verify(self.prep, PI, r, annuity="surrender_all")
        self.assertTrue(v["ok"], [(c["id"], c["rows"]) for c in v["checks"] if not c["ok"]])
        self.assertIn("V4", {c["id"] for c in v["checks"]})                                                  # the charge is re-derived from the schedule

    def caught(self, mutate, expect):
        r = copy.deepcopy(self.r)
        mutate(r)
        v = verify(self.prep, PI, r)
        failed = {c["id"] for c in v["checks"] if not c["ok"]}
        self.assertFalse(v["ok"])
        self.assertTrue(expect & failed, (expect, failed))

    def test_a_wrong_spread_is_caught(self):
        def f(r):
            next(x for x in r["ledger"] if x["category"] == "spread")["amount_usd"] += 3.0
        self.caught(f, {"V2"})

    def test_a_wrong_trade_charge_is_caught(self):
        def f(r):
            next(x for x in r["ledger"] if x["category"] == "trade_charge")["amount_usd"] = 99.0
        self.caught(f, {"V2"})

    def test_a_wrong_federal_tax_is_caught(self):
        def f(r):
            for x in r["ledger"]:
                if x["category"] == "tax_federal_capital_gain":
                    x["amount_usd"] += 40.0
                    return
            r["ledger"].append({"category": "tax_federal_capital_gain", "amount_usd": 40.0, "rule_id": "x", "basis": "x", "scope": "persona", "scenario": "base", "flag": None})
        self.caught(f, {"V5"})

    def test_an_oversold_lot_is_caught(self):
        def f(r):
            k = next(iter(r["plan"]["sells"]))
            r["plan"]["sells"][k] = 1e9
        self.caught(f, {"V1"})

    def test_money_that_appears_or_vanishes_is_caught(self):
        def f(r):
            k = next(iter(r["post_positions"]))
            r["post_positions"][k] += 5000.0
        self.caught(f, {"V6", "V7"})

    def test_a_ledger_that_does_not_add_up_is_caught(self):
        def f(r):
            r["total_one_off_cost"] += 7.0
        self.caught(f, {"V8"})


if __name__ == "__main__":
    unittest.main()
