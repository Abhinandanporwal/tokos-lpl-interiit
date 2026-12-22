""" (1 Dec 2026): an advisor RECORD is priced through the transition gateway as a record (`accounts`), not taken at "CI value - PI value".

The end-to-end dry run of 1 Dec 2026 sent the advisor's typed record as one {ticker: share} map over every account: the 401(k) changes were
dropped and the plans' funds leaked into the IRAs. The wiring tests replace the gateway with a stub; the last test prices a real record
(a 401(k) held away, whose funds the advisor changes) with the bundled transition engine."""
import copy
import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cmpengine import candidates as K  # noqa: E402

CI = {"total_value": 1000.0, "accounts": [{"account_id": "A1", "holdings": []}]}
PI = {"total_value": 1000.0, "accounts": [{"account_id": "A1", "holdings": [{"product_ref": {"ticker": "AGG"}, "market_value": 1000.0}]}]}


def answer(status="ok", cost=12.5, warnings=()):
    r = {"status": status, "trusted": status == "ok", "warnings": list(warnings), "pi_record_fidelity": {"placement_gap_usd": 0.0},
         "result": {"grand_total_cost": cost, "by_category": {"spread": cost}, "post_transition_record": {"total_value": 1000.0 - cost, "accounts": []}} if status == "ok" else None,
         "error": None if status == "ok" else {"code": "pi_invalid", "message": "plan account X is out of scope"}}
    return {"status": "ok" if status == "ok" else "error", "results": [r]}


class Route(unittest.TestCase):
    def build(self, proposal, ans=None):
        gw = mock.Mock()
        gw.price.return_value = ans or answer()
        with mock.patch.object(K, "_gateway", return_value=gw):
            out = K.build({}, CI, [proposal])
        return out[1], gw

    def test_an_advisor_record_goes_through_the_gateway_as_accounts(self):
        c, gw = self.build({"label": "Advisor PI", "kind": "advisor", "record": PI})
        sent = gw.price.call_args[0][0]["pi"]
        self.assertEqual(set(sent), {"accounts"})
        self.assertEqual(c["day0_cost"]["amount"], 12.5)
        self.assertEqual(c["record"]["total_value"], 987.5)
        self.assertIn("gateway", c["priced_as"])

    def test_an_advisor_record_is_followed_to_the_dollar(self):
        c, gw = self.build({"label": "Advisor PI", "kind": "advisor", "record": PI})
        cfg = gw.price.call_args[0][0]["options"]["config"]
        self.assertEqual(cfg["placement"], "follow_record")
        self.assertEqual((cfg["pi_tolerance_usd"], cfg["pi_tolerance_weight"]), (5.0, 0.0))

    def test_the_tolerance_is_widened_when_no_plan_is_found(self):
        gw = mock.Mock()
        gw.price.side_effect = [answer(status="error"), answer(status="error"), answer()]
        with mock.patch.object(K, "_gateway", return_value=gw):
            out = K.build({}, CI, [{"label": "Advisor PI", "kind": "advisor", "record": PI}])
        cfgs = [call[0][0]["options"]["config"] for call in gw.price.call_args_list]
        self.assertEqual([c.get("pi_tolerance_usd") for c in cfgs], [5.0, 25.0, None])
        self.assertEqual(out[1]["status"], "ok")
        self.assertTrue(any("priced within" in n for n in out[1]["notes"]))

    def test_a_record_that_drops_an_annuity_is_priced_as_weights_plus_the_surrender(self):
        ci = {"total_value": 1000.0, "accounts": [{"account_id": "A1", "scope": "in_scope", "account_type": "taxable_brokerage", "holdings": []},
                                                  {"account_id": "A2", "scope": "in_scope", "account_type": "annuity_nonqualified", "holdings": [{"holding_id": "H9"}]}]}
        rec = {"total_value": 1000.0, "accounts": [{"account_id": "A1", "scope": "in_scope", "account_type": "taxable_brokerage",
                                                    "holdings": [{"product_ref": {"ticker": "AGG"}, "market_value": 600.0}, {"product_ref": {"ticker": "VTI"}, "market_value": 400.0}]}]}
        gw = mock.Mock()
        gw.price.return_value = answer()
        with mock.patch.object(K, "_gateway", return_value=gw):
            out = K.build({}, ci, [{"label": "Advisor PI", "kind": "advisor", "record": rec}])
        sent = gw.price.call_args[0][0]
        self.assertEqual(set(sent["pi"]), {"weights"})
        self.assertEqual(sent["pi"]["weights"], {"AGG": 0.6, "VTI": 0.4})
        self.assertEqual(sent["annuity"], ["H9"])
        self.assertNotIn("config", sent["options"])
        self.assertIn("surrender", out[1]["priced_as"])

    def test_a_record_that_keeps_its_annuity_goes_as_accounts(self):
        ci = {"total_value": 1000.0, "accounts": [{"account_id": "A1", "scope": "in_scope", "account_type": "annuity_nonqualified", "holdings": [{"holding_id": "H9"}]}]}
        rec = {"total_value": 1000.0, "accounts": [{"account_id": "A1", "scope": "in_scope", "account_type": "annuity_nonqualified", "holdings": []}]}
        gw = mock.Mock()
        gw.price.return_value = answer()
        with mock.patch.object(K, "_gateway", return_value=gw):
            K.build({}, ci, [{"label": "Advisor PI", "kind": "advisor", "record": rec}])
        sent = gw.price.call_args[0][0]
        self.assertEqual(set(sent["pi"]), {"accounts"})
        self.assertNotIn("annuity", sent)

    def test_the_label_alone_marks_an_advisor_record(self):
        c, gw = self.build({"label": "Advisor PI", "record": PI})
        self.assertTrue(gw.price.called)

    def test_an_optimiser_record_keeps_the_v24_rule(self):
        c, gw = self.build({"label": "A5 glide", "kind": "optimiser", "record": PI})
        self.assertFalse(gw.price.called)
        self.assertIn("CI value minus PI value", c["day0_cost"]["source"])

    def test_a_record_with_its_plan_keeps_the_plan_ledger(self):
        c, gw = self.build({"label": "Advisor PI", "kind": "advisor", "record": PI, "plan": {"ledger": [{"category": "tax", "amount_usd": 7.0}]}})
        self.assertFalse(gw.price.called)
        self.assertEqual(c["day0_cost"]["amount"], 7.0)

    def test_price_record_overrides_and_price_gateway_forces(self):
        c, gw = self.build({"label": "Advisor PI", "kind": "advisor", "record": PI, "price": "record"})
        self.assertFalse(gw.price.called)
        c, gw = self.build({"label": "Any", "kind": "optimiser", "record": PI, "price": "gateway"})
        self.assertTrue(gw.price.called)

    def test_a_wrong_price_value_fails_the_candidate_with_its_reason(self):
        c, gw = self.build({"label": "Advisor PI", "record": PI, "price": "cheap"})
        self.assertEqual(c["status"], "failed")
        self.assertIn("price", c["error"])

    def test_a_refused_record_is_still_compared_on_the_v24_rule_and_says_so(self):
        c, gw = self.build({"label": "Advisor PI", "kind": "advisor", "record": PI}, ans=answer(status="refused"))
        self.assertEqual(c["status"], "ok")
        self.assertFalse(c["trusted"])
        self.assertEqual(c["transition_warnings"], ["record_not_priced"])
        self.assertIn("out of scope", c["day0_cost"]["source"])
        self.assertEqual(c["day0_cost"]["amount"], 0.0)

    def test_refused_weights_still_fail_with_the_engine_message(self):
        c, gw = self.build({"label": "Advisor PI", "kind": "advisor", "weights": {"AGG": 1}}, ans=answer(status="refused"))
        self.assertEqual(c["status"], "failed")
        self.assertIn("out of scope", c["error"])

    def test_warning_codes_are_kept_beside_the_notes(self):
        c, gw = self.build({"label": "Advisor PI", "kind": "advisor", "record": PI},
                           ans=answer(warnings=[{"code": "in_plan_priced", "message": "m1"}, {"code": "persona_schema_other", "message": "x"}]))
        self.assertEqual(c["transition_warnings"], ["in_plan_priced"])
        self.assertIn("m1", c["notes"])


class RealGateway(unittest.TestCase):
    """the bundled transition engine: a 401(k) held away whose funds the advisor changes is priced in-plan, not refused """

    def test_held_away_plan_change_is_priced(self):
        te_tests = ROOT.parent / "transition_engine" / "tests"
        sys.path.insert(0, str(te_tests))
        try:
            import catalogue as C  # noqa: E402
            import gateway_cases as G  # noqa: E402
        except Exception as e:                                       # the bundle without the transition tests
            self.skipTest("transition tests not importable: %s" % e)
        p = G.std_persona()
        pl = C.plan("A4", [("VTI", 80000.0), ("AGG", 20000.0)], separated=False)
        pl["scope"] = "held_away"
        ci = C.ci_of(p, [C.taxable("A1", [("VTI", [(60000.0, 0.7, 900)]), ("AGG", [(40000.0, 0.95, 900)])]), pl])
        pi = copy.deepcopy(ci)
        pa = [a for a in pi["accounts"] if a["account_id"] == "A4"][0]
        h = copy.deepcopy(pa["holdings"][1])
        h["market_value"] = sum(x["market_value"] for x in pa["holdings"])
        pa["holdings"] = [h]
        c = K.build(p, ci, [{"label": "Advisor PI", "kind": "advisor", "record": pi}])[1]
        self.assertEqual(c["status"], "ok", c.get("error"))
        self.assertIn("held_away_plan_client_executes", c["transition_warnings"])
        plan_after = [a for a in c["record"]["accounts"] if a["account_id"] == "A4"][0]
        self.assertEqual({(x.get("product_ref") or {}).get("ticker") for x in plan_after["holdings"]}, {"AGG"})
        self.assertGreater(c["day0_cost"]["amount"], 0.0)


if __name__ == "__main__":
    unittest.main()
