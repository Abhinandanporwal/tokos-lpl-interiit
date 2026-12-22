""" regression tests for collectibles, RMDs, advisory fee parity and additive approximation fields."""
import copy
import datetime
import os
import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import retirement  # noqa: E402
from retirement import engine, fast_federal, taxdata, price_models, rebalance  # noqa: E402
from retirement.tax_real import RealTax  # noqa: E402


class V27Additions(unittest.TestCase):
    def test_version_and_additive_rmd_summary_are_present(self):
        self.assertEqual(engine.ENGINE_VERSION, "retirement-engine (3 Dec 2026)")
        base = ROOT / "test_cases" / "case_1_single_retiree"
        persona = retirement.load_json(base / "persona.json")
        ci = retirement.load_json(base / "ci.json")
        classes = ("us_large_cap", "us_growth_nasdaq", "us_total_mid_small", "international_equity", "individual_stock", "real_estate_listed", "bonds_nominal", "tips", "cash_and_t_bills", "bank_deposit_cd", "balanced_target_date", "gold_and_commodities", "crypto")
        scenario = price_models.fixed_rate(2, real_return={c: 0.0 for c in classes}, inflation=0.0, income_yield={})
        result = retirement.project(persona, ci, {"tax_part": "none", "last_age": 80, "rebalancing": "none"}, scenario_set=scenario)
        self.assertEqual(result["run_record"]["engine_version"], "retirement-engine (3 Dec 2026)")
        self.assertEqual(result["summary"]["rmd_rule"]["primary"]["age"], 72)

    def test_shared_rmd_birth_date_boundaries_and_first_years(self):
        dates = ["1949-06-30", "1949-07-01", "1950-12-31", "1951-01-01", "1958-12-31", "1959-01-01", "1959-12-31", "1960-01-01"]
        self.assertEqual([taxdata.rmd_start_age(d) for d in dates], [72, 72, 72, 73, 73, 73, 73, 75])
        for birth, year in [(1951, 2024), (1958, 2031), (1959, 2032), (1960, 2035)]:
            self.assertEqual(taxdata.rmd_rule(f"{birth}-06-15")["first_rmd_year"], year)
        self.assertTrue(taxdata.rmd_rule("1959-06-15")["assumption"])

    def test_joint_life_divisor_requires_more_than_ten_years_and_sole_beneficiary(self):
        joint = taxdata.joint_rmd_factor("1940-01-01", "1952-01-01", 2026)
        uniform = taxdata.rmd_factor(86)
        self.assertIsNotNone(joint)
        self.assertGreater(joint, uniform)
        self.assertLess(100000 / joint, 100000 / uniform)
        persona = {"household": {"primary": {"date_of_birth": "1940-01-01"}, "spouse": {"date_of_birth": "1952-01-01"}},
                   "estate_and_giving": {"spouse_is_sole_beneficiary": True}}
        self.assertEqual(taxdata.joint_rmd_factor_for_household(persona, "primary", 2026), joint)
        persona["household"]["spouse"]["date_of_birth"] = "1950-01-01"
        self.assertIsNone(taxdata.joint_rmd_factor_for_household(persona, "primary", 2026))

    def test_collectible_gain_is_separated_and_fast_path_falls_back(self):
        h = {"lots": [{"value": 150.0, "basis": 100.0, "basis_known": True, "acquired": datetime.date(2020, 1, 1)}], "collectible": True}
        facts = {"collectibles_gain": 0.0, "long_term_gain": 0.0, "short_term_gain": 0.0}
        engine._sell_lots(h, 150.0, {"facts": facts, "flags": set()}, True, datetime.date(2026, 1, 1))
        self.assertEqual(facts, {"collectibles_gain": 50.0, "long_term_gain": 0.0, "short_term_gain": 0.0})
        before = fast_federal.STATS["fallback"]
        self.assertIsNone(fast_federal.direct(None, {"collectibles_gain": 50.0}, "policy", {}))
        self.assertEqual(fast_federal.STATS["fallback"], before + 1)

    def test_rebalancing_collectible_sale_matches_a_withdrawal_sale(self):
        def holding(hid, cls, value, basis, collectible=False):
            return {"id": hid, "cls": cls, "value": float(value), "ticker": "GLD" if collectible else None,
                    "cost_to_sell_per_trade": None, "cost_to_sell_pct": None, "collectible": collectible,
                    "lots": [{"value": float(value), "basis": float(basis), "basis_known": True, "acquired": datetime.date(2020, 1, 1)}]}
        st = {"accounts": [{"id": "taxable", "type": "taxable_brokerage", "kind": "taxable", "scope": "in_scope",
                            "holdings": [holding("gold", "us_large_cap", 70000, 40000, True), holding("bond", "bonds_nominal", 30000, 30000)]}], "excluded": 0.0}
        f = {"short_term_gain": 0.0, "long_term_gain": 0.0, "collectibles_gain": 0.0}
        ctx = {"state": st, "facts": f, "flags": set(), "costs": 0.0}
        cfg = rebalance.config({"rebalancing": {"enabled": True, "calendar_months": 3, "band_relative": 0.10,
                                                   "band_group_absolute": None, "loss_stop": False,
                                                   "min_trade": {"share_of_portfolio": None, "max_cost_share_of_trade": None}}})
        target = {"us_large_cap": 0.6, "bonds_nominal": 0.4}
        report = rebalance.run_step(st, ctx, cfg, target, datetime.date(2027, 3, 31), engine._sell_lots)
        self.assertIsNotNone(report)
        self.assertGreater(f["collectibles_gain"], 0.0)
        self.assertEqual(f["long_term_gain"], 0.0)
        withdrawal = {"facts": {"short_term_gain": 0.0, "long_term_gain": 0.0, "collectibles_gain": 0.0}, "flags": set()}
        engine._sell_lots(holding("gold", "us_large_cap", 70000, 40000, True), 10000, withdrawal, True, datetime.date(2027, 3, 31))
        self.assertAlmostEqual(f["collectibles_gain"], withdrawal["facts"]["collectibles_gain"], places=8)

    def test_collectible_tax_matches_a_direct_reference_engine_call_to_the_cent(self):
        base = ROOT / "test_cases" / "case_1_single_retiree"
        persona = retirement.load_json(base / "persona.json")
        persona["household"]["primary"]["date_of_birth"] = "1990-01-01"
        rt = RealTax(persona, {"tax_thresholds": "indexed_by_law"})
        facts = {"filing_status": "single", "state": None, "ages": [36], "year": 2026, "early_events": [],
                 "wages": 50000.0, "pre_tax_contributions": 0.0, "social_security": 0.0, "other_income_taxable": 0.0,
                 "interest": 0.0, "ordinary_dividends": 0.0, "qualified_dividends": 0.0, "tax_exempt_interest": 0.0,
                 "capital_gain_distributions": 0.0, "short_term_gain": 0.0, "long_term_gain": 0.0, "collectibles_gain": 15000.0,
                 "tax_deferred_withdrawals_taxable": 0.0, "roth_withdrawals_taxable": 0.0, "annuity_income_taxable": 0.0,
                 "excluded_wealth_withdrawals": 0.0, "early_withdrawal_base": 0.0, "carry_short_loss": 0.0,
                 "carry_long_loss": 0.0, "self_employment_profit": 0.0}
        original = rt.engine.calculate_annual_return_v1
        seen = []
        def capture(record):
            seen.append(record)
            return original(record)
        with mock.patch.object(rt.engine, "calculate_annual_return_v1", side_effect=capture):
            projected = rt(facts)
        flagged = [e for e in seen[0]["capital_events"] if e.get("collectible") is True]
        self.assertEqual(len(flagged), 1)
        self.assertEqual(flagged[0]["adjusted_gain"], "15000.00")
        direct = original(seen[0])
        self.assertEqual(projected["federal_income_tax"], float(direct["total_tax"]))

    def test_fee_eligibility_matches_backtest_and_stated_rates_win(self):
        base = ROOT / "test_cases" / "case_1_single_retiree"
        persona, ci = retirement.load_json(base / "persona.json"), retirement.load_json(base / "ci.json")
        eligible = next(a for a in ci["accounts"] if a["account_type"] == "taxable_brokerage" and a["scope"] == "in_scope")
        eligible["advisory_fee"]["rate"] = None
        stated = next(a for a in ci["accounts"] if a["account_type"] == "traditional_ira" and a["scope"] == "in_scope")
        stated["advisory_fee"]["rate"] = 0.004
        for account in ci["accounts"]:
            if account not in (eligible, stated) and account["account_type"] in {"taxable_brokerage", "traditional_ira", "rollover_ira", "sep_ira", "simple_ira", "roth_ira", "inherited_ira", "inherited_roth_ira", "utma_ugma"}:
                account["advisory_fee"]["rate"] = 0.005
        state = engine.build_state(persona, ci, 0.01)
        byid = {a["id"]: a for a in state["accounts"]}
        self.assertEqual(byid[eligible["account_id"]]["advisory_rate"], 0.01)
        self.assertEqual(byid[stated["account_id"]]["advisory_rate"], 0.004)
        classes = ("us_large_cap", "us_growth_nasdaq", "us_total_mid_small", "international_equity", "individual_stock", "real_estate_listed", "bonds_nominal", "tips", "cash_and_t_bills", "bank_deposit_cd", "balanced_target_date", "gold_and_commodities", "crypto")
        scenario = price_models.fixed_rate(3, real_return={c: 0.0 for c in classes}, inflation=0.0, income_yield={})
        no_fee = retirement.project(persona, ci, {"tax_part": "none", "last_age": 80, "rebalancing": "none"}, scenario_set=scenario)
        charged = retirement.project(persona, ci, {"tax_part": "none", "last_age": 80, "rebalancing": "none", "fee_for_unstated": 0.01}, scenario_set=scenario)
        self.assertEqual(charged["summary"]["advisory_fee_policy"]["accounts_charged"], 1)
        self.assertLess(charged["path"][0]["wealth_end"], no_fee["path"][0]["wealth_end"])
        ineligible = copy.deepcopy(eligible)
        ineligible["account_id"] = "TEST-BANK"
        ineligible["account_type"] = "bank_deposit"
        ineligible["tax_bucket"] = "taxable"
        ineligible["scope"] = "in_scope"
        ineligible["advisory_fee"]["rate"] = None
        held_away = copy.deepcopy(eligible)
        held_away["account_id"] = "TEST-HELD-AWAY"
        held_away["scope"] = "held_away"
        held_away["advisory_fee"]["rate"] = None
        ci["accounts"].extend((ineligible, held_away))
        state = engine.build_state(persona, ci, 0.01)
        for aid in ("TEST-BANK", "TEST-HELD-AWAY"):
            self.assertIsNone(next(a for a in state["accounts"] if a["id"] == aid)["advisory_rate"])

    def test_first_year_rmd_uses_valuation_balance_when_prior_year_end_is_missing(self):
        base = ROOT / "test_cases" / "case_1_single_retiree"
        persona = retirement.load_json(base / "persona.json")
        ci = retirement.load_json(base / "ci.json")
        for account in ci["accounts"]:
            if account["account_type"] in {"traditional_ira", "rollover_ira", "sep_ira", "simple_ira"}:
                account["account_facts"]["retirement"]["prior_year_end_balance"] = None
        classes = ("us_large_cap", "us_growth_nasdaq", "us_total_mid_small", "international_equity", "individual_stock", "real_estate_listed", "bonds_nominal", "tips", "cash_and_t_bills", "bank_deposit_cd", "balanced_target_date", "gold_and_commodities", "crypto")
        scenario = price_models.fixed_rate(2, real_return={c: 0.0 for c in classes}, inflation=0.0, income_yield={})
        result = retirement.project(persona, ci, {"tax_part": "none", "last_age": 80, "rebalancing": "none"}, scenario_set=scenario)
        self.assertTrue(any("valuation-date account balance" in f for f in result["run_record"]["flags"]))

    def test_pennsylvania_clients_report_the_own_base_approximation(self):
        clients = os.environ.get("RETIREMENT_CLIENTS_100_ROOT")
        if not clients:
            self.skipTest("RETIREMENT_CLIENTS_100_ROOT is not set")
        classes = ("us_large_cap", "us_growth_nasdaq", "us_total_mid_small", "international_equity", "individual_stock", "real_estate_listed", "bonds_nominal", "tips", "cash_and_t_bills", "bank_deposit_cd", "balanced_target_date", "gold_and_commodities", "crypto")
        scenario = price_models.fixed_rate(2, real_return={c: 0.0 for c in classes}, inflation=0.0, income_yield={})
        for client_id in ("CL016", "CL058"):
            with self.subTest(client=client_id):
                persona = retirement.load_json(pathlib.Path(clients) / "personas" / f"{client_id}.json")
                ci = retirement.load_json(pathlib.Path(clients) / "ci" / f"{client_id}_ci.json")
                self.assertEqual(persona["household"].get("state"), "PA")
                age = 2027 - int(persona["household"]["primary"]["date_of_birth"][:4])
                result = retirement.project(persona, ci, {"tax_part": "real", "last_age": age, "rebalancing": "none"}, scenario_set=scenario)
                self.assertEqual(result["status"], "ok", result.get("reason"))
                self.assertIs(result["summary"]["state_tax_approximated"], True)
                self.assertIn("federal AGI was used as the start", result["summary"]["state_tax_approximation"])


if __name__ == "__main__":
    unittest.main()

