"""Input policy of 4 Dec 2026: spot gold and spot crypto are SET ASIDE (not investable wealth); ETFs on gold, silver or bitcoin stay investable.
Checks: what leaves the CI, the persona moves, the reconciliation still passes, accounts that held only spot assets leave, ETFs stay, the call is idempotent and never changes its inputs,
and an advisor's proposal is stripped and conformed to the trimmed CI (same account values).
Run: python -B -m unittest test_input_policy   (from the pipeline folder)"""
import copy
import unittest

import input_policy as P


def lot(hid, v, basis=None):
    return {"lot_id": "L" + hid, "units": round(v / 10.0, 4), "market_value": v, "basis_total": basis}


def hold(hid, ticker, v, ptype="etf", basis=None):
    return {"holding_id": hid, "product_type": ptype, "product_ref": {"ticker": ticker}, "market_value": v, "units": round(v / 10.0, 4), "lots": [lot(hid, v, basis)]}


def make_ci():
    accts = [
        {"account_id": "A1", "account_type": "taxable_brokerage", "scope": "in_scope", "tax_bucket": "taxable",
         "holdings": [hold("H1", "VTI", 60000.0, basis=40000.0), hold("H2", "BTC", 25000.0, "crypto_spot", 10000.0), hold("H3", "IBIT", 5000.0, basis=4000.0)], "value": 90000.0},
        {"account_id": "A2", "account_type": "roth_ira", "scope": "in_scope", "tax_bucket": "roth",
         "holdings": [hold("H4", "BND", 40000.0)], "value": 40000.0},
        {"account_id": "A3", "account_type": "taxable_brokerage", "scope": "held_away", "tax_bucket": "taxable",
         "holdings": [hold("H5", "ETH", 8000.0, "crypto_spot", 2000.0)], "value": 8000.0},
        {"account_id": "A4", "account_type": "taxable_brokerage", "scope": "held_away", "tax_bucket": "taxable",
         "holdings": [hold("H6", "GLD", 12000.0, basis=9000.0), hold("H7", "GOLD_PRICE", 3000.0, "gold_spot", 2500.0)], "value": 15000.0},
    ]
    return {"total_value": 153000.0, "value_by_scope": {"in_scope": 130000.0, "held_away": 23000.0, "restricted": 0.0},
            "wealth_reconciliation": {"persona_investable_wealth": 153000.0, "excluded_value": 0.0, "difference": 0.0, "tolerance": 100.0, "pass": True},
            "accounts": accts, "provenance": []}


def make_persona():
    return {"wealth": {"investable_wealth": 153000.0, "other_assets": 1000.0}, "household": {"filing_status": "single"}, "provenance": []}


class SetAside(unittest.TestCase):
    def test_a_client_without_spot_assets_is_unchanged(self):
        ci, p = make_ci(), make_persona()
        ci["accounts"] = [a for a in ci["accounts"] if a["account_id"] in ("A2",)]
        ci["total_value"], ci["value_by_scope"] = 40000.0, {"in_scope": 40000.0, "held_away": 0.0, "restricted": 0.0}
        ci["wealth_reconciliation"]["persona_investable_wealth"] = 40000.0
        p["wealth"]["investable_wealth"] = 40000.0
        p2, c2, rep = P.set_aside(p, ci)
        self.assertEqual((p2, c2), (p, ci))
        self.assertEqual(rep["set_aside_usd"], 0.0)
        self.assertEqual(rep["items"], [])

    def test_spot_leaves_the_ci_and_the_numbers_follow(self):
        p2, c2, rep = P.set_aside(make_persona(), make_ci())
        self.assertEqual(rep["set_aside_usd"], 36000.0)                                  # BTC 25,000 + ETH 8,000 + GOLD_PRICE 3,000
        self.assertEqual(sorted(i["ticker"] for i in rep["items"]), ["BTC", "ETH", "GOLD_PRICE"])
        ids = [h["holding_id"] for a in c2["accounts"] for h in a["holdings"]]
        self.assertEqual(ids, ["H1", "H3", "H4", "H6"])                                  # VTI, IBIT (ETF), BND, GLD (ETF) stay
        self.assertEqual([a["account_id"] for a in c2["accounts"]], ["A1", "A2", "A4"])  # A3 held only ether: it leaves
        self.assertEqual({a["account_id"]: a["value"] for a in c2["accounts"]}, {"A1": 65000.0, "A2": 40000.0, "A4": 12000.0})
        self.assertEqual(c2["total_value"], 117000.0)
        self.assertEqual(c2["value_by_scope"], {"in_scope": 105000.0, "held_away": 12000.0, "restricted": 0.0})
        wr = c2["wealth_reconciliation"]
        self.assertEqual((wr["persona_investable_wealth"], wr["difference"], wr["pass"]), (117000.0, 0.0, True))
        self.assertEqual(p2["wealth"]["investable_wealth"], 117000.0)
        self.assertEqual(p2["wealth"]["other_assets"], 37000.0)                          # 1,000 outside the review before + 36,000 set aside
        self.assertTrue(any("input policy" in x["note"] for x in c2["provenance"]) and any("input policy" in x["note"] for x in p2["provenance"]))

    def test_the_excluded_value_pool_is_never_used(self):
        _, c2, _ = P.set_aside(make_persona(), make_ci())
        self.assertEqual(c2["wealth_reconciliation"]["excluded_value"], 0.0)             # the retirement engine would spend it as cash and tax it as ordinary income

    def test_etfs_on_gold_and_bitcoin_stay_investable(self):
        for t in ("GLD", "IAU", "SGOL", "SIVR", "IBIT", "FBTC"):
            self.assertFalse(P.is_spot(hold("X", t, 1.0)), t)
        for t in ("BTC", "ETH", "BTCUSDT", "ETHUSDT", "USDT", "GOLD_PRICE"):
            self.assertTrue(P.is_spot(hold("X", t, 1.0)), t)
        self.assertTrue(P.is_spot(hold("X", "ANYTHING", 1.0, "gold_spot")))
        self.assertTrue(P.is_spot(hold("X", "ANYTHING", 1.0, "crypto_spot")))

    def test_idempotent_and_inputs_untouched(self):
        ci, p = make_ci(), make_persona()
        ci0, p0 = copy.deepcopy(ci), copy.deepcopy(p)
        p2, c2, rep = P.set_aside(p, ci)
        self.assertEqual((ci, p), (ci0, p0))
        p3, c3, rep3 = P.set_aside(p2, c2)
        self.assertEqual((p3, c3), (p2, c2))
        self.assertEqual(rep3["set_aside_usd"], 0.0)

    def test_the_only_account_being_spot_leaves_an_empty_portfolio(self):
        ci = make_ci()
        ci["accounts"] = [ci["accounts"][2]]
        ci["total_value"], ci["wealth_reconciliation"]["persona_investable_wealth"] = 8000.0, 8000.0
        _, c2, rep = P.set_aside(make_persona(), ci)
        self.assertEqual((c2["accounts"], c2["total_value"], rep["set_aside_usd"]), ([], 0.0, 8000.0))


class Advisor(unittest.TestCase):
    def pi(self):
        # an advisor proposal over the ORIGINAL client: it keeps the bitcoin, adds more, keeps the ether account, and has a new account of its own
        return {"total_value": 153000.0, "value_by_scope": {"in_scope": 130000.0, "held_away": 23000.0, "restricted": 0.0},
                "wealth_reconciliation": {"persona_investable_wealth": 153000.0, "excluded_value": 0.0, "difference": 0.0, "tolerance": 100.0, "pass": True},
                "accounts": [
                    {"account_id": "A1", "account_type": "taxable_brokerage", "scope": "in_scope", "holdings": [hold("P1", "VTI", 50000.0), hold("P2", "BTC", 40000.0, "crypto_spot", 40000.0)], "value": 90000.0},
                    {"account_id": "A2", "account_type": "roth_ira", "scope": "in_scope", "holdings": [hold("P3", "BND", 40000.0)], "value": 40000.0},
                    {"account_id": "A3", "account_type": "taxable_brokerage", "scope": "held_away", "holdings": [hold("P4", "ETH", 8000.0, "crypto_spot", 8000.0)], "value": 8000.0},
                    {"account_id": "A4", "account_type": "taxable_brokerage", "scope": "held_away", "holdings": [hold("P5", "GLD", 15000.0, basis=15000.0)], "value": 15000.0},
                ]}

    def test_the_proposal_is_stripped_and_conformed_to_the_trimmed_ci(self):
        ci0 = make_ci()
        _, ci1, _ = P.set_aside(make_persona(), ci0)
        rec, rep = P.set_aside_pi(self.pi(), ci0, ci1)
        self.assertEqual(sorted(i["ticker"] for i in rep["items"]), ["BTC", "ETH"])
        self.assertEqual(rep["proposal_set_aside_usd"], 48000.0)
        self.assertEqual(rep["accounts_dropped"], ["A3"])                                # the ether-only account is gone from the client and from the proposal
        self.assertEqual(sorted(rep["accounts_scaled"]), ["A1", "A4"])                   # A1 had spot; A4 is smaller in the trimmed CI (its gold price series was set aside)
        by = {a["account_id"]: a for a in rec["accounts"]}
        self.assertEqual(by["A1"]["value"], 65000.0)                                     # the trimmed CI's value, fully invested in what is left of the proposal
        self.assertEqual(by["A1"]["holdings"][0]["market_value"], 65000.0)
        self.assertEqual(by["A2"]["value"], 40000.0)
        self.assertEqual(by["A4"]["value"], 12000.0)
        self.assertEqual(rec["total_value"], ci1["total_value"])
        self.assertEqual(rec["wealth_reconciliation"]["difference"], 0.0)
        for a in rec["accounts"]:
            for h in a["holdings"]:
                self.assertFalse(P.is_spot(h))
                self.assertAlmostEqual(sum(l["market_value"] for l in h["lots"]), h["market_value"], places=2)
            self.assertAlmostEqual(sum(h["market_value"] for h in a["holdings"]), a["value"], places=2)

    def test_a_proposal_without_spot_for_a_client_without_spot_is_unchanged(self):
        ci0 = make_ci()
        ci0["accounts"] = [ci0["accounts"][1]]
        rec = {"total_value": 40000.0, "accounts": [copy.deepcopy(ci0["accounts"][0])]}
        out, rep = P.set_aside_pi(rec, ci0, copy.deepcopy(ci0))
        self.assertEqual(out, rec)
        self.assertEqual(rep["note"], "")

    def test_a_new_account_of_the_proposal_is_left_alone(self):
        ci0 = make_ci()
        _, ci1, _ = P.set_aside(make_persona(), ci0)
        pi = self.pi()
        pi["accounts"].append({"account_id": "NEW1", "account_type": "taxable_brokerage", "scope": "in_scope", "holdings": [hold("N1", "VTI", 5000.0)], "value": 5000.0})
        rec, _ = P.set_aside_pi(pi, ci0, ci1)
        self.assertEqual(next(a for a in rec["accounts"] if a["account_id"] == "NEW1")["value"], 5000.0)


class Stages(unittest.TestCase):
    def test_stage_b_inputs_are_trimmed_and_the_selection_says_so(self):
        import json
        import tempfile
        from pathlib import Path

        import e2e_select
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "persona.json").write_text(json.dumps(make_persona() | {"household": {"state": "TX", "filing_status": "single"}}))
            (d / "ci.json").write_text(json.dumps(make_ci()))
            (d / "list.json").write_text(json.dumps([{"id": "C1", "persona_path": str(d / "persona.json"), "ci_path": str(d / "ci.json")}]))
            (d / "rows.jsonl").write_text("")
            (d / "adv").mkdir()
            (d / "adv" / "C1.advisor_pi_a.json").write_text(json.dumps(Advisor().pi()))
            e2e_select.main(["--rows", str(d / "rows.jsonl"), "--list", str(d / "list.json"), "--ids", "C1", "--out", str(d / "out"), "--advisor-dir", str(d / "adv")])
            inp = d / "out" / "inputs"
            ci = json.loads((inp / "C1.ci.json").read_text())
            per = json.loads((inp / "C1.persona.json").read_text())
            pi = json.loads((inp / "C1.advisor_pi1.json").read_text())
            sel = json.loads((d / "out" / "selection.json").read_text())[0]
            self.assertEqual(ci["total_value"], 117000.0)
            self.assertEqual(per["wealth"]["investable_wealth"], 117000.0)
            self.assertEqual(pi["total_value"], 117000.0)
            self.assertFalse(any(P.is_spot(h) for a in pi["accounts"] for h in a["holdings"]))
            self.assertEqual(sel["set_aside"]["set_aside_usd"], 36000.0)
            self.assertEqual(sel["set_aside"]["advisor_pis"]["C1.advisor_pi1.json"]["proposal_set_aside_usd"], 48000.0)

    def test_the_output_file_has_an_input_policy_block_always(self):
        import final_output as FO
        zero = FO.input_policy_block(None, None)
        self.assertEqual((zero["set_aside_usd"], zero["items"], zero["note"]), (0.0, [], ""))
        sa = {"set_aside_usd": 36000.0, "items": [{"ticker": "BTC"}], "advisor_pis": {"x": {"proposal_set_aside_usd": 1.0}}}
        b = FO.input_policy_block({}, {"set_aside": sa})
        self.assertEqual(b["set_aside_usd"], 36000.0)
        self.assertIn("$36,000", b["note"])
        self.assertIn("advisor proposal", b["note"])
        self.assertEqual(FO.SCHEMA_VERSION, "1.2.0")


if __name__ == "__main__":
    unittest.main()
