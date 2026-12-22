""" (TRIAL, D174): the follow-through check (options.min_completion) and the required-withdrawal rule of placement=follow_record.

The record-reader parts are checked on hand-made figures. The gateway parts use hand-made SYNTHETIC records on CLIENTS_100 records (CL050; CL054, who owes an RMD) and are skipped when the client set is not
there (OPTENGINE_CLIENTS_100)."""
import copy
import json
import os
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ENGINE / "src"), str(ENGINE)]
from transition.gateway import price  # noqa: E402
from transition.pireader import completion, place_required_withdrawals  # noqa: E402

CLIENTS = Path(os.environ.get("OPTENGINE_CLIENTS_100") or "-")


def doc(**accounts):
    """{account id: {ticker: $}} -> the parts of a CI-schema record that `completion` reads"""
    return {"accounts": [{"account_id": a, "value": sum(h.values()), "holdings": [{"product_type": "etf", "product_ref": {"ticker": t, "catalog_id": None}, "market_value": v} for t, v in h.items()]}
                         for a, h in accounts.items()]}


def post(**accounts):
    return {"%s/%s" % (a, t): v for a, h in accounts.items() for t, v in h.items()}


class TheFollowThroughMeasure(unittest.TestCase):
    def check(self, ci, pi, after, plans=None, minimum=0.9):
        return completion(ci, ci, pi, after, plans, minimum)

    def test_all_made_and_half_made(self):
        ci, pi = doc(A={"X": 1000, "Y": 1000}), doc(A={"X": 600, "Y": 1400})
        full = self.check(ci, pi, post(A={"X": 600, "Y": 1400}))
        self.assertEqual((full["share"], full["met"]), (1.0, True))
        half = self.check(ci, pi, post(A={"X": 800, "Y": 1200}))
        self.assertEqual((half["share"], half["met"], half["asked_usd"], half["made_usd"]), (0.5, False, 800.0, 400.0))

    def test_a_trade_in_the_wrong_direction_counts_as_not_made(self):
        r = self.check(doc(A={"X": 1000, "Y": 1000}), doc(A={"X": 900, "Y": 1100}), post(A={"X": 1100, "Y": 900}))
        self.assertEqual((r["share"], r["met"]), (0.0, False))

    def test_changes_under_one_dollar_are_ignored_and_nothing_asked_is_met(self):
        ci = doc(A={"X": 1000, "Y": 1000})
        r = self.check(ci, doc(A={"X": 999.5, "Y": 1000.5}), post(A={"X": 1000, "Y": 1000}))
        self.assertEqual((r["share"], r["met"], r["asked_usd"]), (None, True, 0.0))

    def test_the_adjusted_accounts_are_pooled_by_product(self):
        ci, pi = doc(A={"X": 500, "Y": 500}, B={"X": 500, "Y": 500}), doc(A={"X": 700, "Y": 300}, B={"X": 500, "Y": 500})
        self.assertEqual(self.check(ci, pi, post(A={"X": 500, "Y": 500}, B={"X": 700, "Y": 300}))["share"], 1.0)

    def test_tickers_are_matched_without_case(self):
        r = self.check(doc(A={"VTI": 1000, "AGG": 1000}), doc(A={"vti": 600, "agg": 1400}), post(A={"VTI": 600, "AGG": 1400}))
        self.assertEqual((r["share"], r["met"], r["asked_usd"]), (1.0, True, 800.0))

    def test_a_workplace_plan_stands_alone(self):
        ci, pi = doc(A={"X": 1000}, P={"X": 500, "Z": 500}), doc(A={"X": 1000}, P={"X": 100, "Z": 900})
        plans = {"accounts": [{"account_id": "P", "holdings_before": {"X": 500, "Z": 500}, "holdings_after": {"X": 400, "Z": 600}}]}
        r = self.check(ci, pi, post(A={"X": 1000}), plans)
        self.assertEqual((r["share"], r["met"]), (0.25, False))
        self.assertEqual(r["largest_not_made"][0]["where"], "P")


class TheRequiredWithdrawalInTheRecord(unittest.TestCase):
    record = {"IRA": {"X": 7500.0, "Y": 2500.0}}
    rmd = [{"type": "rmd", "account_id": "IRA", "amount": 1000.0, "to": "IRA-RMD"}]

    def test_a_new_cash_account_gets_the_source_accounts_mix(self):
        out, moved = place_required_withdrawals(self.record, self.rmd, {"IRA", "IRA-RMD"})
        self.assertEqual(out["IRA"], {"X": 6750.0, "Y": 2250.0})
        self.assertEqual(out["IRA-RMD"], {"X": 750.0, "Y": 250.0})
        self.assertEqual(moved, [{"from": "IRA", "to": "IRA-RMD", "amount_usd": 1000.0, "mix_of": "IRA"}])
        self.assertEqual(self.record["IRA"]["X"], 7500.0)                      # the record sent is not changed

    def test_an_existing_account_keeps_its_own_proposed_mix(self):
        record = dict(self.record, TAX={"Z": 4000.0})
        out, moved = place_required_withdrawals(record, [dict(self.rmd[0], to="TAX")], {"IRA", "TAX"})
        self.assertEqual((out["TAX"], moved[0]["mix_of"]), ({"Z": 5000.0}, "TAX"))
        self.assertAlmostEqual(sum(sum(d.values()) for d in out.values()), 14000.0)

    def test_a_wholly_distributed_account_moves_all_its_record_money(self):
        out, _ = place_required_withdrawals(self.record, self.rmd, {"IRA-RMD"})
        self.assertNotIn("IRA", out)
        self.assertEqual(out["IRA-RMD"], {"X": 7500.0, "Y": 2500.0})

    def test_a_record_without_the_source_account_is_left_alone(self):
        out, moved = place_required_withdrawals({"OTHER": {"X": 100.0}}, self.rmd, {"OTHER", "IRA-RMD"})
        self.assertEqual((out, moved), ({"OTHER": {"X": 100.0}}, []))


def load(cid):
    return (json.loads((CLIENTS / "ci" / (cid + "_ci.json")).read_text(encoding="utf-8")), json.loads((CLIENTS / "personas" / (cid + ".json")).read_text(encoding="utf-8")))


def run(cid, pi, config=None, **extra):
    ci, persona = load(cid)
    options = {"mode": "exact", "detail": "full", "record": False, **extra}
    if config is not None:
        options["config"] = config
    answer = price({"request_id": cid, "ci": ci, "persona": persona, "pi": pi, "options": options})
    return answer, (answer.get("results") or [None])[0]


def within_one_account(usd):
    """CL050: move `usd` from one fund to another inside the traditional IRA ACC02"""
    pi = load("CL050")[0]
    acct = next(a for a in pi["accounts"] if a["account_id"] == "ACC02")
    big, second = sorted(acct["holdings"], key=lambda h: -h["market_value"])[:2]          # its two largest holdings
    big["market_value"] -= usd
    second["market_value"] += usd
    return pi


def codes(r):
    return [w["code"] for w in r["warnings"]]


@unittest.skipUnless((CLIENTS / "ci" / "CL054_ci.json").exists(), "CLIENTS_100 not available (set OPTENGINE_CLIENTS_100)")
class ThroughTheGateway(unittest.TestCase):
    def test_a_proposal_smaller_than_the_allowance_is_not_trusted_with_the_check(self):
        _, plain = run("CL050", within_one_account(80))
        self.assertTrue(plain["trusted"])                                       #: no trade, and trusted
        self.assertNotIn("pi_completion", plain)
        _, r = run("CL050", within_one_account(80), min_completion=0.9)
        self.assertEqual((r["status"], r["trusted"], r["pi_completion"]["share"]), ("ok", False, 0.0))
        self.assertIn("pi_partly_carried_out", codes(r))
        self.assertEqual((r["result"]["plan"]["sells"], r["result"]["ledger"]), (plain["result"]["plan"]["sells"], plain["result"]["ledger"]))          # no trade added, no cost changed

    def test_a_proposal_that_is_carried_out_stays_trusted(self):
        _, r = run("CL050", within_one_account(20000), {"placement": "follow_record"}, min_completion=0.9)
        self.assertTrue(r["trusted"], r["warnings"])
        self.assertTrue(r["pi_completion"]["met"])
        self.assertEqual(r["summary"]["completion_share"], r["pi_completion"]["share"])

    def test_a_wrong_minimum_is_refused(self):
        for bad in (0, 1.5, "0.9", True):
            answer, _ = run("CL050", within_one_account(80), min_completion=bad)
            self.assertEqual(answer["error"]["code"], "bad_request", bad)

    def test_an_rmd_the_record_does_not_show_is_placed_and_said(self):
        pi = load("CL054")[0]                                                   # the proposal keeps what is held: it does not show the RMD
        _, r = run("CL054", pi, {"placement": "follow_record"})
        self.assertEqual(r["status"], "ok", r.get("error"))
        self.assertIn("pi_rmd_cash_placed", codes(r))
        self.assertTrue(r["trusted"], r["warnings"])
        self.assertTrue(r["verification"]["ok"])
        self.assertTrue(any(k.startswith("ACC03-RMD/") for k in r["result"]["plan"]["buys"]))

    def test_without_follow_record_the_rmd_rule_does_nothing(self):
        _, r = run("CL054", load("CL054")[0])
        self.assertNotIn("pi_rmd_cash_placed", codes(r))


if __name__ == "__main__":
    unittest.main()
