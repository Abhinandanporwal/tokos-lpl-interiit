import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cmpengine import candidates, metrics, run_backtest, run_retirement, suitability
from cmpengine.persona import client_facts


class V33(unittest.TestCase):
    def test_missing_loss_and_direction_are_marked_for_current_portfolio_derivation(self):
        persona = {"household": {"primary": {"date_of_birth": "1970-01-01"}, "filing_status": "single"},
                   "retirement": {}, "risk": {}, "valuation_date": "2026-12-02"}
        facts = client_facts(persona, None)
        self.assertIsNone(facts["loss_limit"])
        self.assertEqual(facts["loss_limit_source"], "derived_from_current_portfolio")
        self.assertIsNone(facts["risk_direction"])
        self.assertIn("current portfolio", facts["notes"][0])

    def test_illustrative_advisor_uses_derived_limit_without_more_risk_adjustment(self):
        persona = {"household": {"primary": {"date_of_birth": "1970-01-01"}}, "retirement": {}, "risk": {"change_vs_current": "more"}, "valuation_date": "2026-12-02"}
        facts = {"loss_limit": 0.31, "loss_limit_source": "derived_from_current_portfolio", "age": 56.9, "risk_direction": "more"}
        _, rule = candidates.advisor_model_weights(persona, facts)
        self.assertEqual(rule["loss_limit"], 0.31)
        self.assertEqual(rule["loss_limit_source"], "derived_from_current_portfolio")
        self.assertIn("derived from the current portfolio", rule["text"])
        self.assertNotIn("adjusted for the risk-direction answer", rule["text"])

    def test_derived_loss_limit_disables_projection_loss_stop(self):
        settings = {"loss_limit_source": "derived_from_current_portfolio", "rebalancing": {"enabled": True, "loss_stop": True}}
        self.assertEqual(run_retirement.with_loss_stop(settings, {"risk": {}}, {}), settings)

    def test_projection_echoes_fee_and_explicit_existing_inflation_case(self):
        self.assertEqual(run_retirement.projection_settings({"fee_for_unstated": 0.01}, 103),
                         {"last_age": 103, "rebalancing": {"enabled": True}, "fee_for_unstated": 0.01, "inflation_case": "default"})
        self.assertIsNone(run_retirement.projection_settings({"fee_for_unstated": None}, 100)["fee_for_unstated"])
        self.assertEqual(run_retirement.INFLATION_CASE, "default")

    def test_terminal_age_is_sent_only_when_the_backtest_supports_it(self):
        self.assertNotIn("terminal_age", run_backtest.run_settings({"last_age": 101}, False))
        self.assertEqual(run_backtest.run_settings({"last_age": 101}, True)["terminal_age"], 101)

    def test_candidate_refused_by_gateway_fails_g4_but_remains_explained(self):
        c = {"kind": "proposal", "trusted": False, "status": "ok",
             "bt": {"status": "ok", "max_drawdown": -0.1}, "rt": {"status": "ok"}}
        result = suitability.gates(c, {"loss_limit": 0.2})
        g4 = result["gates"]["G4_evidence"]
        self.assertFalse(g4["pass"])
        self.assertEqual(g4["text"], "priced as sent after a refusal: not trusted")

    def test_missing_direction_requires_no_more_risk_than_today(self):
        c = {"kind": "proposal", "status": "ok", "trusted": True,
             "bt": {"status": "ok", "max_drawdown": -0.1, "vs_ci": {"risk_direction_ok": None, "volatility_ratio": 1.01}},
             "rt": {"status": "ok"}}
        gates = suitability.gates(c, {"loss_limit": 0.2, "risk_direction": None})["gates"]
        self.assertFalse(gates["G2_risk_direction"]["pass"])

    def test_more_risk_without_a_loss_limit_is_still_capped_at_today(self):
        c = {"kind": "proposal", "status": "ok", "trusted": True,
             "bt": {"status": "ok", "max_drawdown": -0.1, "vs_ci": {"risk_direction_ok": True, "volatility_ratio": 1.01}},
             "rt": {"status": "ok"}}
        gates = suitability.gates(c, {"loss_limit": 0.2, "loss_limit_source": "derived_from_current_portfolio", "risk_direction": "more"})["gates"]
        self.assertFalse(gates["G2_risk_direction"]["pass"])

    def test_a_proposal_without_a_saved_plan_is_labelled(self):
        ci = {"total_value": 100.0, "accounts": []}
        rec = {"total_value": 99.0, "accounts": []}
        cands = candidates.build({}, ci, [{"label": "Optimiser PI", "kind": "optimiser", "record": rec, "plan": None},
                                          {"label": "Optimiser PI 2", "kind": "optimiser", "record": rec, "plan": {"ledger": [{"category": "spread", "amount_usd": 1.0}]}}])
        by = {c["label"]: c for c in cands}
        self.assertTrue(by["Optimiser PI"]["priced_without_plan"])
        self.assertTrue(any("no saved exact transition plan" in n for n in by["Optimiser PI"]["notes"]))
        self.assertNotIn("priced_without_plan", by["Optimiser PI 2"])
        self.assertEqual(by["Optimiser PI"]["day0_cost"]["amount"], 1.0)                                  # the number is unchanged: only labelled

    def test_shortfall_share_uses_fifty_cents(self):
        self.assertEqual(metrics.share_short([{"shortfall": 0.50}, {"shortfall": 0.51}]), 0.5)

    def test_state_tax_fields_report_missing_years_and_approximation(self):
        flags = ["state tax is not computed for this state", "state tax approximation: federal AGI was used as the start"]
        out = metrics.state_tax_fields([{"year": 2030, "tax_state": None}, {"year": 2031, "tax_state": 2.0}], flags)
        self.assertFalse(out["state_tax_complete"])
        self.assertEqual(out["state_tax_missing_years"], [2030])
        self.assertEqual(out["state_tax_missing_share"], 0.5)
        self.assertIn("is not computed", out["state_tax_missing_reason"])
        self.assertTrue(out["state_tax_approximated"])
        self.assertIn("federal AGI was used as the start", out["state_tax_approximation"])
        self.assertFalse(out["wash_sales_modelled"])


if __name__ == "__main__":
    unittest.main()
