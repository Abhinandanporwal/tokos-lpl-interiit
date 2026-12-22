""": the trades INSIDE workplace plans (transition result["in_plan"]) must survive into row["best_plan"] / <client>.plan.json, the route report and the merge check.

The first three classes use SYNTHETIC stand-ins shaped like the transition engine's answer (no engine needed).
`WithTheEngine` runs the real transition engine on hand-made SYNTHETIC proposals of two CLIENTS_100 records; it is skipped when the engine folder or the client set is not there
(engine: LPL_ENGINES or../engines; clients: OPTENGINE_CLIENTS_100)."""
from __future__ import annotations

import copy
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import integrated  # noqa: E402
import merge_check  # noqa: E402
from route_report import route_report  # noqa: E402

CI = {"accounts": [{"account_id": "A1", "account_type": "traditional_ira", "tax_bucket": "tax_deferred",
                    "holdings": [{"holding_id": "H1", "ticker": "AAA", "lots": [{"lot_id": "L1", "market_value": 1000.0, "basis_total": 900.0}]}]},
                   {"account_id": "P1", "account_type": "plan_401k_traditional", "tax_bucket": "tax_deferred", "holdings": []}]}


def in_plan(by="firm", ok=True):
    return {"cost": 19.0, "tax": 0.0, "scenario": "base", "flags": [], "ledger": [], "checks": {"P1": {"money_stays_in_plan": ok, "tax_zero": True}},
            "accounts": [{"account_id": "P1", "account_type": "plan_401k_traditional", "unchanged": False, "executed_by": by, "cost": 19.0,
                          "trades": [{"side": "sell", "product": "OLD", "amount_usd": 5000.0, "cost": 9.5}, {"side": "buy", "product": "NEW", "amount_usd": 4981.0, "cost": 9.5}]},
                         {"account_id": "P2", "account_type": "plan_401k_roth", "unchanged": True, "trades": []}]}


PLAN_ROWS = [{"category": "trade_charge", "amount_usd": 9.5, "scope": "P1/OLD", "in_plan": True}, {"category": "trade_charge", "amount_usd": 9.5, "scope": "P1/NEW", "in_plan": True}]


def plan_only(**kw):
    """the answer's `result` when every movable dollar is inside a workplace plan: empty trade lists, no lot-level checks"""
    return {"plan": {"sells": {}, "buys": {}}, "ledger": list(PLAN_ROWS), "checks": None, "flags": [], "in_plan": in_plan(**kw)}


def mixed(**kw):
    return {"plan": {"sells": {"L1": 500.0}, "buys": {"A1/BBB": 492.0}}, "ledger": [{"category": "trade_charge", "amount_usd": 8.0, "scope": "A1/L1"}] + PLAN_ROWS,
            "checks": {"conservation_ok": True, "pi_reached": True}, "flags": [], "in_plan": in_plan(**kw)}


class Saved(unittest.TestCase):
    def test_in_plan_is_kept_in_both_forms(self):
        for res in (plan_only(), mixed()):
            saved = integrated.best_plan_record(res)
            self.assertEqual(saved["in_plan"], res["in_plan"])
            self.assertEqual(sorted(saved), ["checks", "flags", "in_plan", "ledger", "plan"])
            self.assertEqual(json.loads(json.dumps(saved))["in_plan"]["accounts"][0]["trades"], res["in_plan"]["accounts"][0]["trades"])     # it is what e2e_select writes to plan.json

    def test_no_workplace_swap_gives_none(self):
        res = mixed()
        del res["in_plan"]
        self.assertIsNone(integrated.best_plan_record(res)["in_plan"])

    def test_the_pipeline_saves_through_this_function(self):
        self.assertIn('row["best_plan"] = best_plan_record(res)', (HERE / "integrated.py").read_text(encoding="utf-8"))


class Route(unittest.TestCase):
    def report(self, res):
        return route_report(CI, {"best_plan": integrated.best_plan_record(res), "choice": {"best": "X"}})

    def test_plan_only_shows_the_trades_and_counts_the_cost_once(self):
        r = self.report(plan_only())
        self.assertEqual((r["status"], r["sell"], r["buy"]), ("ok", [], []))
        self.assertEqual([a["account"] for a in r["in_plan"]], ["P1"])                       # the unchanged plan is not listed
        self.assertEqual([(t["holding"], t["dollars"]) for t in r["in_plan"][0]["sell"] + r["in_plan"][0]["buy"]], [("OLD", 5000.0), ("NEW", 4981.0)])
        self.assertEqual(r["total_cost_usd"], 19.0)                                           # the ledger already holds the in-plan 19.00: in_plan["cost"] is NOT added again
        self.assertIn("no search", r["why_minimum"]["method"])

    def test_mixed_shows_both_and_says_who_places(self):
        r = self.report(mixed(by="client"))
        self.assertEqual((len(r["sell"]), len(r["buy"]), len(r["in_plan"])), (1, 1, 1))
        self.assertIn("CLIENT", r["in_plan"][0]["who_places"])
        self.assertEqual(r["total_cost_usd"], 27.0)
        self.assertIn("does not cover the trades inside workplace plans", r["why_minimum"]["reading"])

    def test_old_row_with_costs_but_no_trades_is_called_incomplete(self):
        old = integrated.best_plan_record(plan_only())
        del old["in_plan"]
        r = route_report(CI, {"best_plan": old, "choice": {"best": "X"}})
        self.assertEqual(r["status"], "incomplete")
        self.assertIn("before V16", r["incomplete_reason"])

    def test_nothing_stored_is_still_no_plan(self):
        self.assertEqual(route_report(CI, {"choice": {"best": "CI (keep)"}})["status"], "no_plan")


class Check(unittest.TestCase):
    def judge(self, saved, warned=True):
        row = {"ok": True, "errors": [], "choice": {"best": "X"}, "best_plan": saved,
               "pis": [{"label": "X", "feasible": True, "trusted": True, "status": "ok", "warnings": ["in_plan_priced"] if warned else []}]}
        return merge_check.judge(row, False)

    def test_good_saved_records_pass(self):
        for res in (plan_only(), mixed()):
            self.assertEqual(self.judge(integrated.best_plan_record(res))["fails"], [])

    def test_a_false_in_plan_check_fails(self):
        for res in (plan_only(ok=False), mixed(ok=False)):
            self.assertEqual(self.judge(integrated.best_plan_record(res))["fails"], ["verify: in-plan checks false: P1:money_stays_in_plan"])

    def test_priced_but_lost_trades_fail(self):
        saved = integrated.best_plan_record(plan_only())
        saved["in_plan"] = None
        self.assertEqual(self.judge(saved)["fails"], ["verify: trades inside a workplace plan were priced but best_plan does not hold them with their checks"])

    def test_a_row_saved_before_v12_1_is_noted_not_failed(self):
        saved = integrated.best_plan_record(plan_only())
        del saved["in_plan"]
        j = self.judge(saved)
        self.assertEqual(j["fails"], [])
        self.assertTrue(any("before V16" in n for n in j["notes"]))


ENGINE = Path(os.environ.get("LPL_ENGINES") or HERE.parent / "engines") / "transition" / "src"
CLIENTS = Path(os.environ.get("OPTENGINE_CLIENTS_100") or "-")


@unittest.skipUnless((ENGINE / "transition" / "gateway.py").exists() and (CLIENTS / "ci" / "CL041_ci.json").exists(), "transition engine or CLIENTS_100 not available")
class WithTheEngine(unittest.TestCase):
    @staticmethod
    def priced(client, edits):
        sys.path.insert(0, str(ENGINE))
        from transition.gateway import price
        ci = json.loads((CLIENTS / "ci" / (client + "_ci.json")).read_text(encoding="utf-8"))
        persona = json.loads((CLIENTS / "personas" / (client + ".json")).read_text(encoding="utf-8"))
        pi = copy.deepcopy(ci)                                                          # SYNTHETIC test proposal: the current holdings with dollars moved between two holdings of one account
        for aid, sell, buy, usd in edits:
            held = {h["product_ref"]["ticker"]: h for a in pi["accounts"] if a["account_id"] == aid for h in a["holdings"]}
            held[sell]["market_value"] -= usd
            held[buy]["market_value"] += usd
        r0 = price({"request_id": client, "ci": ci, "persona": persona, "pi": pi, "options": {"mode": "exact", "detail": "full", "record": False}})["results"][0]
        return ci, r0

    def check(self, client, edits, plan_accounts, outside_accounts):
        ci, r0 = self.priced(client, edits)
        self.assertEqual(r0["status"], "ok", r0.get("error"))
        saved = json.loads(json.dumps(integrated.best_plan_record(r0["result"])))
        self.assertEqual(sorted(a["account_id"] for a in saved["in_plan"]["accounts"] if not a["unchanged"]), plan_accounts)
        self.assertEqual(sorted({k.split("/")[0] for k in saved["plan"]["buys"]}), outside_accounts)
        rep = route_report(ci, {"best_plan": saved, "choice": {"best": "X"}})
        self.assertEqual((rep["status"], sorted(a["account"] for a in rep["in_plan"])), ("ok", plan_accounts))
        self.assertTrue(all(a["buy"] for a in rep["in_plan"]))
        ledger = sum(x["amount_usd"] for x in saved["ledger"] if x["category"] != "flag")
        self.assertAlmostEqual(rep["total_cost_usd"], ledger, delta=0.05)                # the in-plan cost is counted once
        self.assertAlmostEqual(ledger, r0["summary"]["grand_total_cost"], delta=0.05)    # and is the engine's own grand total

    def test_plan_only(self):
        self.check("CL041", [("ACC02", "ITOT", "BND", 50000.0)], ["ACC02"], [])

    def test_plan_and_other_accounts(self):
        self.check("CL010", [("ACC05", "ITOT", "LQD", 20000.0), ("ACC06", "ITOT", "SWAGX", 10000.0)], ["ACC05"], ["ACC06"])


if __name__ == "__main__":
    unittest.main()
