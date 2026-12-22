"""Tests for ci/schema/ci.schema.json (schema 0.1.0) and ci/validators/rules.py.

The fixture below is a TEST FIXTURE ONLY: made-up numbers in the record shape of a CI. It is not a showcase portfolio,
not a persona, and not the PS example client.

Run from the ci/ folder:  python -m unittest discover -s tests -v
Needs the `jsonschema` package (run with plain `python`, not `python -I`).
"""
import copy
import json
import pathlib
import re
import sys
import unittest

from jsonschema import Draft202012Validator

CI = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CI / "validators"))
import rules  # noqa: E402

SCHEMA_PATH = CI / "schema" / "ci.schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)


def errors(d):
    return sorted(VALIDATOR.iter_errors(d), key=lambda e: list(e.path))


def exit_none():
    return {"kind": "none", "applies_to": None, "anchor_date": None, "end_date": None, "schedule": [], "free_withdrawal_pct": None, "market_value_adjustment": None}


def lot(lot_id, mv, basis, acquired, status="known", how="purchase"):
    return {"lot_id": lot_id, "acquisition_date": acquired, "units": None, "market_value": mv, "basis_total": basis, "basis_status": status, "how_acquired": how,
            "donor_basis": None, "gift_date_value": None, "date_of_death_value": None}


def holding(hid, ptype, expo, domain, mv, lots, ticker=None, kind="price_series"):
    return {
        "holding_id": hid, "holding_name": "test holding " + hid, "product_type": ptype, "exposure_class": expo, "data_domain": domain,
        "product_ref": {"ticker": ticker, "cusip": None, "catalog_id": None}, "market_value": mv, "units": None,
        "performance_source": {"kind": kind, "series_ref": ticker, "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None},
        "costs": {"expense_ratio_gross": 0.001, "expense_ratio_net": None, "fee_12b1": None, "front_load": None, "cost_to_sell_per_trade": None,
                  "cost_to_sell_pct": None, "expense_source": "team_assumption"},
        "exit_terms": exit_none(),
        "income": {"trailing_yield": None, "ordinary_interest": None, "ordinary_dividend": None, "qualified_dividend": None, "tax_exempt_interest": None,
                   "tax_exempt_issuer_state": None, "treasury_interest": None, "reit_dividend": None, "capital_gain_distribution": None,
                   "return_of_capital": None, "character_source": "unknown"},
        "liquidity": {"sellable": True, "days_to_sell": None, "lockup_end_date": None, "redemption_frequency": "daily"},
        "tax_flags": {"qsbs": {"flag": None, "issue_date": None, "issuer_gross_assets_at_issue": None}, "qof": {"flag": None, "deferred_gain": None, "investment_date": None}, "k1_reporting": None, "collectible": None,
                      "foreign_tax_paid": None, "purchased_within_30_days": None},
        "lots": lots,
    }


def blocks(**kw):
    b = {k: None for k in ["retirement", "roth", "annuity", "hsa", "bank", "education_or_custodial", "inherited_ira", "equity_compensation"]}
    b.update(kw)
    return b


def account(aid, atype, bucket, value, holdings, facts, owner="primary", scope="in_scope"):
    return {"account_id": aid, "account_type": atype, "tax_bucket": bucket, "owner": owner, "registration": "individual", "scope": scope,
            "custodian_other_firm": None, "transferable_in_kind": None, "advisory_fee": {"rate": None, "paid_from_account_id": None}, "plan_fee": {"annual_amount": None, "rate": None},
            "value": value, "account_facts": facts, "holdings": holdings}


def ann_problems(d):
    """Only the annuity-income rule messages (the fixture is a taxable account, so the other rules would also complain once its type is changed)."""
    keys = ("period_certain", "survivor_percent", "income_cola", "payout_rate_by_age", "guaranteed_payout_rate", "annuitised")
    return [x for x in rules.check(d) if any(k in x for k in keys)]


def annuity_block():
    return {"annuity_type": "fixed", "qualified": False, "investment_in_contract": None, "issue_date": None, "annuitised": None,
            "income_start_date": None, "exclusion_ratio_expected_return": None, "guaranteed_payout_rate": None, "income_rider_value": None,
            "bonus_recapture": None, "guarantee_period_years": None, "crediting_rate": None, "guaranteed_minimum_crediting_rate": None, "premium_bonus_rate": None, "indexed_terms": None,
            "annuitant": None, "income_start_age": None, "annual_income_amount": None, "payout_option": None, "period_certain_years": None, "survivor_percent": None,
            "income_cola": {"kind": None, "fixed_rate": None}, "rider_rollup_rate": None, "rider_rollup_end_age": None, "payout_rate_by_age": [],
            "annual_charges": {"mortality_and_expense": None, "administrative": None, "rider": None, "subaccount": None},
            "owner_annuitant_beneficiary_differ": None, "spousal_continuation": None, "state_of_issue": None,
            "earlier_1035_exchange_date": None, "partial_1035_dates": [], "death_benefit": None}


def fixture():
    a1 = account("A1", "taxable_brokerage", "taxable", 70000.0, [
        holding("H1", "etf", "us_total_mid_small", "etfs_and_mutual_funds", 60000.0,
                [lot("L1", 35000.0, 20000.0, "2019-03-01"), lot("L2", 25000.0, 24000.0, "2024-05-01")], ticker="TST1"),
        holding("H2", "money_market_fund", "cash_and_t_bills", "cash_and_t_bills", 10000.0, [lot("L3", 10000.0, 10000.0, "2025-01-15")], ticker="TST2"),
    ], blocks())
    a2 = account("A2", "traditional_ira", "tax_deferred", 120000.0, [
        holding("H3", "mutual_fund", "balanced_target_date", "etfs_and_mutual_funds", 120000.0, [lot("L4", 120000.0, None, None, "not_applicable")], ticker="TST3"),
    ], blocks(retirement={"after_tax_basis": 0.0, "prior_year_end_balance": 110000.0, "separation_date": None, "simple_first_participation_date": None,
                          "employer_stock": None, "amounts_rolled_into_457b": None, "qlac_purchased": None, "distributions_taken_this_year": 0.0, "rmd_taken_this_year": None}))
    a3 = account("A3", "roth_ira", "tax_free", 20000.0, [
        holding("H4", "mutual_fund", "us_large_cap", "etfs_and_mutual_funds", 20000.0, [lot("L5", 20000.0, None, None, "not_applicable")], ticker="TST4"),
    ], blocks(roth={"first_contribution_year": 2015, "conversions": [], "distributions_this_year": {"amount": None, "taxable_part": None}}))
    return {
        "schema_version": "0.1.0", "ci_id": "CI-TEST-v1", "persona_id": "PTEST", "persona_schema_version": "0.5.0", "variant_id": "v1", "origin": "curated",
        "generation": {"tier": "hand_specified", "seed": None, "generator_version": None, "plausibility_score": None, "plausibility_percentile": None, "coverage_cell": None},
        "valuation_date": "2026-11-07", "tax_year": 2026, "dollar_basis": "2026_usd", "total_value": 210000.0,
        "wealth_reconciliation": {"persona_investable_wealth": 210000.0, "excluded_value": 0.0, "difference": 0.0, "tolerance": 0.0, "pass": True},
        "value_by_scope": {"in_scope": 210000.0, "held_away": 0.0, "restricted": 0.0},
        "aggregates": {"prior_year_end_traditional_balance": {"primary": 110000.0, "spouse": None}},
        "accounts": [a1, a2, a3],
        "derived": {**{k: None for k in ["after_tax_liquidation_value", "embedded_gain_short_term", "embedded_gain_long_term", "exit_charges_total", "max_position_share",
                                         "blended_expense_ratio", "effective_fee_drag", "equity_share", "income_yield", "guaranteed_income_at_start_age",
                                         "annualised_volatility", "worst_backtest_fall"]},
                    "tax_bucket_shares": None},
        "provenance": [{"field": "/accounts/0/holdings/0/lots/0/basis_total", "source_type": "synthetic", "confidence": "low", "source": "test fixture", "note": "made up"}],
        "unknown_fields": ["/accounts/2/account_facts/roth/first_contribution_year"],
    }


def persona_stub(filing="single", spouse=None, wealth=210000.0):
    return {"persona_id": "PTEST", "tax_year": 2026, "valuation_date": "2026-11-07", "wealth": {"investable_wealth": wealth},
            "household": {"filing_status": filing, "spouse": spouse, "primary": {"date_of_birth": "1960-06-01"}}}


class SchemaTests(unittest.TestCase):
    def test_schema_is_valid(self):
        Draft202012Validator.check_schema(SCHEMA)

    def test_fixture_validates_and_passes_rules(self):
        d = fixture()
        self.assertEqual(errors(d), [])
        self.assertEqual(rules.check(d, persona_stub()), [])

    def test_missing_and_extra_keys_rejected(self):
        d = fixture(); del d["derived"]; self.assertTrue(errors(d))
        d = fixture(); d["surprise"] = 1; self.assertTrue(errors(d))
        d = fixture(); d["accounts"][0]["holdings"][0]["costs"]["new_field"] = 1; self.assertTrue(errors(d))
        d = fixture(); del d["accounts"][0]["holdings"][0]["income"]["character_source"]; self.assertTrue(errors(d))

    def test_version_is_fixed(self):
        d = fixture(); d["schema_version"] = "0.0.9"; self.assertTrue(errors(d))
        d = fixture(); d["schema_version"] = "0.1.1"; self.assertFalse(errors(d))                       # 0.1.1 (30 Nov 2026) is valid, 0.1.0 stays valid
        d = fixture(); d["schema_version"] = "0.1.2"; self.assertFalse(errors(d))                       # 0.1.2 (1 Dec 2026) is valid too
        d = fixture(); d["schema_version"] = "0.2.0"; self.assertTrue(errors(d))

    def test_interim_surrender_value_is_optional_and_checked(self):
        """0.1.2 (1 Dec 2026): the insurer's quoted cash surrender value and its date are OPTIONAL (every 0.1.0 and 0.1.1 record stays valid)."""
        d, an = self._annuity_ci()
        self.assertNotIn("interim_surrender_value", an)                                                   # absent: valid
        self.assertEqual(errors(d), [])
        d["schema_version"] = "0.1.2"; an["interim_surrender_value"] = 93500.0; an["interim_value_date"] = d["valuation_date"]
        self.assertEqual(errors(d), [])
        an["interim_surrender_value"] = None; an["interim_value_date"] = None; self.assertEqual(errors(d), [])
        an["interim_surrender_value"] = "ninety"; self.assertTrue(errors(d))
        an["interim_surrender_value"] = 93500.0; an["interim_value_date"] = "last week"; self.assertTrue(errors(d))

    def test_interim_surrender_value_rules(self):
        d, an = self._annuity_ci(); d["schema_version"] = "0.1.2"
        an["interim_surrender_value"] = 0.0; an["interim_value_date"] = d["valuation_date"]
        self.assertTrue(rules.check(d, persona_stub()))                                                   # a zero quote is refused
        an["interim_surrender_value"] = 90000.0; an["interim_value_date"] = "2999-01-01"
        self.assertTrue(rules.check(d, persona_stub()))                                                   # dated after the valuation date

    def test_enums_reject_unknown_values(self):
        for path, bad in [(("accounts", 0, "account_type"), "direct_real_estate"), (("accounts", 0, "scope"), "kept"), (("accounts", 0, "tax_bucket"), "tax_exempt"),
                          (("origin",), "random_test"), (("accounts", 0, "holdings", 0, "product_type"), "real_estate_fof"),
                          (("accounts", 0, "holdings", 0, "exposure_class"), "alternatives_mix"), (("accounts", 0, "holdings", 0, "product_type"), "structured_note"), (("accounts", 0, "holdings", 0, "data_domain"), "real_estate_direct")]:
            d = fixture(); t = d
            for k in path[:-1]:
                t = t[k]
            t[path[-1]] = bad
            self.assertTrue(errors(d), path)

    def test_numbers_and_dates_are_checked(self):
        d = fixture(); d["accounts"][0]["holdings"][0]["market_value"] = -1; self.assertTrue(errors(d))
        d = fixture(); d["accounts"][0]["holdings"][0]["costs"]["expense_ratio_gross"] = 1.5; self.assertTrue(errors(d))
        d = fixture(); d["valuation_date"] = "07/11/2026"; self.assertTrue(errors(d))
        d = fixture(); d["accounts"][0]["holdings"][0]["lots"][0]["acquisition_date"] = "2019-13-01"; self.assertTrue(errors(d))
        d = fixture(); d["accounts"][0]["holdings"] = []; self.assertTrue(errors(d))
        d = fixture(); d["accounts"][0]["holdings"][0]["lots"] = []; self.assertTrue(errors(d))
        d = fixture(); d["accounts"] = []; self.assertTrue(errors(d))

    def test_no_exit_charge_means_empty_schedule(self):
        d = fixture(); d["accounts"][0]["holdings"][0]["exit_terms"]["schedule"] = [{"from_year": 1, "rate": 0.01}]; self.assertTrue(errors(d))
        d = fixture(); h = d["accounts"][0]["holdings"][0]
        h["exit_terms"].update(kind="redemption_fee", applies_to="sale", anchor_date="2026-10-01", end_date="2026-12-01", schedule=[{"from_year": 1, "rate": 0.01}])
        self.assertEqual(errors(d), [])

    def test_account_blocks_follow_account_type(self):
        d = fixture(); d["accounts"][1]["account_facts"]["retirement"] = None; self.assertTrue(errors(d))     # IRA without its block
        d = fixture(); d["accounts"][2]["account_facts"]["roth"] = None; self.assertTrue(errors(d))           # Roth account without its block
        d = fixture(); a = d["accounts"][1]; a["account_type"] = "roth_ira"; a["tax_bucket"] = "tax_free"
        self.assertTrue(errors(d))                                                                           # a Roth needs the roth block, not the retirement block
        a["account_facts"]["roth"] = {"first_contribution_year": 2015, "conversions": [{"year": 2020, "amount": 5000.0}],
                                      "distributions_this_year": {"amount": None, "taxable_part": None}}
        self.assertEqual(errors(d), [])

    def test_bank_deposit_has_a_rate_series_and_needs_its_block(self):
        d = fixture(); a = d["accounts"][2]; a["account_type"] = "bank_deposit"; a["tax_bucket"] = "taxable"; a["account_facts"]["roth"] = None
        h = a["holdings"][0]; h.update(product_type="bank_deposit", exposure_class="bank_deposit_cd", data_domain="cash_and_t_bills")
        h["performance_source"].update(kind="deposit_rate", series_ref="Savings | National Rate")
        h["lots"] = [lot("L5", 20000.0, 20000.0, None)]
        self.assertTrue(errors(d))                                         # a bank account needs the bank block
        a["account_facts"]["bank"] = {"rate": None, "maturity_date": None, "early_withdrawal_penalty_months": None, "fdic_insured": True}
        self.assertEqual(errors(d), [])
        self.assertEqual(rules.check(d, persona_stub()), [])

    def test_deposit_cannot_use_the_fdic_rate_cap_series(self):
        d = fixture(); a = d["accounts"][2]; a["account_type"] = "bank_deposit"; a["tax_bucket"] = "taxable"; a["account_facts"]["roth"] = None
        a["account_facts"]["bank"] = {"rate": None, "maturity_date": None, "early_withdrawal_penalty_months": None, "fdic_insured": True}
        h = a["holdings"][0]; h.update(product_type="bank_deposit", exposure_class="bank_deposit_cd", data_domain="cash_and_t_bills")
        h["performance_source"].update(kind="deposit_rate", series_ref="Savings | National Rate Cap")
        h["lots"] = [lot("L5", 20000.0, 20000.0, None)]
        self.assertTrue(any("rate cap" in x for x in rules.check(d, persona_stub())))
        h["performance_source"]["series_ref"] = "Savings | National Rate"
        self.assertEqual(rules.check(d, persona_stub()), [])

    def test_inherited_roth_is_tax_free_and_restricted(self):
        d = fixture(); a = d["accounts"][1]; a["account_type"] = "inherited_roth_ira"; a["tax_bucket"] = "tax_free"; a["scope"] = "restricted"
        a["account_facts"]["inherited_ira"] = {"owner_death_date": None, "beneficiary_relationship": None, "owner_reached_required_beginning_date": None}
        a["account_facts"]["retirement"] = None
        d["value_by_scope"].update(in_scope=90000.0, restricted=120000.0)
        self.assertEqual(errors(d), [])
        self.assertEqual(rules.check(d, persona_stub()), [])
        a["tax_bucket"] = "tax_deferred"                                   # an inherited Roth is not tax-deferred
        self.assertTrue(rules.check(d))

    def test_annuity_account_needs_annuity_block(self):
        d = fixture(); a = d["accounts"][0]; a["account_type"] = "annuity_nonqualified"; a["tax_bucket"] = "after_tax_deferred_growth"
        self.assertTrue(errors(d))
        a["account_facts"]["annuity"] = annuity_block()
        self.assertEqual(errors(d), [])

    def _annuity_ci(self):
        d = fixture(); a = d["accounts"][0]; a["account_type"] = "annuity_nonqualified"; a["tax_bucket"] = "after_tax_deferred_growth"
        a["account_facts"]["annuity"] = annuity_block(); return d, a["account_facts"]["annuity"]

    def test_annuity_income_fields_validate_and_are_required(self):
        d, an = self._annuity_ci()
        an.update({"annuitant": "primary", "income_start_age": 65, "annual_income_amount": 1000.0, "payout_option": "life_with_period_certain", "period_certain_years": 10,
                   "income_cola": {"kind": "fixed_rate", "fixed_rate": 0.02}, "rider_rollup_rate": 0.05, "rider_rollup_end_age": 70, "guaranteed_minimum_crediting_rate": 0.01,
                   "premium_bonus_rate": 0.0, "payout_rate_by_age": [{"from_age": 60, "rate": 0.04}, {"from_age": 65, "rate": 0.05}], "guaranteed_payout_rate": 0.05})
        self.assertEqual(errors(d), [])
        for k in ("annuitant", "income_start_age", "annual_income_amount", "payout_option", "income_cola", "payout_rate_by_age", "guaranteed_minimum_crediting_rate"):
            d2, an2 = self._annuity_ci(); del an2[k]; self.assertTrue(errors(d2), k)
        d3, an3 = self._annuity_ci(); an3["payout_option"] = "lump"; self.assertTrue(errors(d3))
        d4, an4 = self._annuity_ci(); an4["income_start_age"] = 121; self.assertTrue(errors(d4))

    def test_annuity_income_rules(self):
        d, an = self._annuity_ci(); an["payout_option"] = "life_only"; an["period_certain_years"] = 10; self.assertTrue(ann_problems(d))
        d, an = self._annuity_ci(); an["payout_option"] = "life_only"; an["survivor_percent"] = 0.5; self.assertTrue(ann_problems(d))
        d, an = self._annuity_ci(); an["income_cola"] = {"kind": "none", "fixed_rate": 0.02}; self.assertTrue(ann_problems(d))
        d, an = self._annuity_ci(); an["payout_rate_by_age"] = [{"from_age": 65, "rate": 0.05}, {"from_age": 60, "rate": 0.04}]; self.assertTrue(ann_problems(d))
        d, an = self._annuity_ci(); an.update({"payout_rate_by_age": [{"from_age": 60, "rate": 0.04}, {"from_age": 65, "rate": 0.05}], "income_start_age": 66, "guaranteed_payout_rate": 0.04}); self.assertTrue(ann_problems(d))
        d, an = self._annuity_ci(); an.update({"payout_rate_by_age": [{"from_age": 60, "rate": 0.04}, {"from_age": 65, "rate": 0.05}], "income_start_age": 66, "guaranteed_payout_rate": 0.05}); self.assertEqual(ann_problems(d), [])
        d, an = self._annuity_ci(); an["annuitised"] = True; self.assertTrue(ann_problems(d))
        an["annual_income_amount"] = 1000.0; self.assertEqual(ann_problems(d), [])

    def test_qof_flag_is_in_the_tax_flags(self):
        d = fixture(); h = d["accounts"][0]["holdings"][0]
        h["tax_flags"]["qof"] = {"flag": True, "deferred_gain": 5000.0, "investment_date": "2024-03-01"}; self.assertEqual(errors(d), [])
        del h["tax_flags"]["qof"]; self.assertTrue(errors(d))
    def test_plan_fee_is_optional_and_checked(self):
        d = fixture(); d["accounts"][0]["plan_fee"]["rate"] = 1.5; self.assertTrue(errors(d))            # a rate above 100% is rejected
        d = fixture(); d["accounts"][0]["plan_fee"]["annual_amount"] = -5.0; self.assertTrue(errors(d))     # a negative amount is rejected
        d = fixture(); del d["accounts"][0]["plan_fee"]; self.assertTrue(errors(d))                        # the key is required; its values may be null

    def test_unknown_fields_must_be_pointers(self):
        d = fixture(); d["unknown_fields"] = ["accounts/0"]; self.assertTrue(errors(d))
        d = fixture(); d["unknown_fields"] = ["/a", "/a"]; self.assertTrue(errors(d))

    def test_schema_file_equals_markdown_block(self):
        md = (CI / "schema" / "CI_SCHEMA.md").read_text(encoding="utf-8")
        m = re.search(r"<!-- SCHEMA:BEGIN -->\s*```json\n(.*?)```\s*<!-- SCHEMA:END -->", md, re.S)
        self.assertIsNotNone(m, "schema block not found in CI_SCHEMA.md")
        self.assertEqual(json.loads(m.group(1)), SCHEMA)


class RuleTests(unittest.TestCase):
    def test_account_holding_and_lot_sums(self):
        d = fixture(); d["accounts"][0]["value"] = 71000.0; self.assertTrue(rules.check(d))
        d = fixture(); d["accounts"][0]["holdings"][0]["lots"][0]["market_value"] = 1.0; self.assertTrue(rules.check(d))
        d = fixture(); d["total_value"] = 200000.0; self.assertTrue(rules.check(d))
        d = fixture(); d["value_by_scope"]["held_away"] = 5.0; self.assertTrue(rules.check(d))

    def test_wealth_matching_is_strict(self):
        d = fixture(); self.assertEqual(rules.check(d, persona_stub(wealth=210000.0)), [])
        out = rules.check(d, persona_stub(wealth=210500.0))
        self.assertTrue(any("wealth" in x for x in out))
        d2 = fixture(); d2["wealth_reconciliation"].update(persona_investable_wealth=210500.0, difference=-500.0, tolerance=0.0, **{"pass": False})
        self.assertTrue(any("does not match" in x for x in rules.check(d2)))
        d2["wealth_reconciliation"]["tolerance"] = 1000.0; d2["wealth_reconciliation"]["pass"] = True
        self.assertEqual(rules.check(d2), [])           # a later decision may loosen the tolerance; the default is 0

    def test_excluded_value_closes_the_gap_to_persona_wealth(self):
        d = fixture()
        d["wealth_reconciliation"].update(persona_investable_wealth=300000.0, excluded_value=90000.0, difference=0.0, tolerance=0.0, **{"pass": True})
        self.assertEqual(errors(d), [])
        self.assertEqual(rules.check(d, persona_stub(wealth=300000.0)), [])
        d["wealth_reconciliation"]["excluded_value"] = 80000.0                       # the stated exclusion no longer closes the gap
        self.assertTrue(rules.check(d, persona_stub(wealth=300000.0)))

    def test_no_data_assets_are_not_in_the_ci(self):
        for path, bad in [(("accounts", 0, "account_type"), "life_policy_cash_value"), (("accounts", 0, "account_type"), "trust_account"),
                          (("accounts", 0, "account_type"), "pension_lump_sum"), (("accounts", 0, "holdings", 0, "product_type"), "whole_life_cash_value"),
                          (("accounts", 0, "holdings", 0, "data_domain"), "no_data"), (("accounts", 0, "holdings", 0, "performance_source", "kind"), "none")]:
            d = fixture(); t = d
            for k in path[:-1]:
                t = t[k]
            t[path[-1]] = bad
            self.assertTrue(errors(d), path)

    def test_plan_fee_only_on_workplace_plan_accounts(self):
        d = fixture(); d["accounts"][0]["plan_fee"]["annual_amount"] = 120.0
        self.assertTrue(any("plan fee" in x for x in rules.check(d)))                                      # a taxable brokerage account has no plan fee

    def test_owner_needs_a_spouse(self):
        d = fixture(); d["accounts"][0]["owner"] = "spouse"
        self.assertTrue(any("no spouse" in x for x in rules.check(d, persona_stub("single"))))
        self.assertEqual(rules.check(d, persona_stub("married_joint", spouse={"date_of_birth": "1980-01-01"})), [])

    def test_tax_bucket_matches_account_type(self):
        d = fixture(); d["accounts"][1]["tax_bucket"] = "tax_free"; self.assertTrue(rules.check(d))

    def test_basis_rules(self):
        d = fixture(); d["accounts"][1]["holdings"][0]["lots"][0]["basis_status"] = "known"; d["accounts"][1]["holdings"][0]["lots"][0]["basis_total"] = 5.0
        self.assertTrue(rules.check(d))                                    # basis inside an IRA is an account fact
        d = fixture(); d["accounts"][0]["holdings"][0]["lots"][0]["basis_status"] = "not_applicable"; self.assertTrue(rules.check(d))
        d = fixture(); d["accounts"][0]["holdings"][0]["lots"][0]["basis_total"] = None; self.assertTrue(rules.check(d))   # known but empty
        d = fixture(); d["accounts"][0]["holdings"][0]["lots"][0]["acquisition_date"] = "2026-12-01"; self.assertTrue(rules.check(d))

    def test_dates_and_schedules(self):
        d = fixture(); h = d["accounts"][0]["holdings"][0]
        h["exit_terms"].update(kind="surrender_charge", anchor_date="2026-01-01", end_date="2025-01-01", schedule=[{"from_year": 1, "rate": 0.05}])
        self.assertTrue(rules.check(d))
        h["exit_terms"].update(end_date="2030-01-01", schedule=[{"from_year": 2, "rate": 0.05}, {"from_year": 1, "rate": 0.06}])
        self.assertTrue(rules.check(d))
        h["exit_terms"].update(schedule=[{"from_year": 1, "rate": 0.06}, {"from_year": 2, "rate": 0.05}])
        self.assertEqual(rules.check(d), [])

    def test_income_shares_and_performance_source(self):
        d = fixture(); d["accounts"][0]["holdings"][0]["income"].update(qualified_dividend=0.7, ordinary_interest=0.5); self.assertTrue(rules.check(d))
        d = fixture(); d["accounts"][0]["holdings"][0]["performance_source"]["series_ref"] = None; self.assertTrue(rules.check(d))

    def test_a_proxy_needs_a_label_and_a_reason(self):
        d = fixture(); ps = d["accounts"][0]["holdings"][0]["performance_source"]
        ps.update(kind="labelled_proxy", series_ref="TST9", proxy_label="test proxy")
        self.assertTrue(any("reason" in x for x in rules.check(d)))
        ps["proxy_reason"] = "same interest-rate risk (duration) as the holding"
        self.assertEqual(rules.check(d), [])

    def test_annuity_product_needs_annuity_account(self):
        d = fixture(); d["accounts"][0]["holdings"][0]["product_type"] = "fixed_annuity"; self.assertTrue(rules.check(d))

    def test_annuity_start_age_and_date_agree_with_the_annuitant(self):
        d = fixture(); a0 = d["accounts"][0]; a0["account_type"] = "annuity_nonqualified"; a0["tax_bucket"] = "after_tax_deferred_growth"
        an = a0["account_facts"]["annuity"] = annuity_block(); an.update({"annuitant": "primary", "income_start_age": 65, "income_start_date": "2025-06-01"})
        p = persona_stub()
        self.assertFalse([x for x in rules.check(d, p) if "income_start" in x])
        an["income_start_age"] = 70; self.assertTrue([x for x in rules.check(d, p) if "income_start" in x])
        an.update({"annuitant": "spouse", "income_start_age": 65}); self.assertTrue([x for x in rules.check(d, p) if "no such person" in x])
        an.update({"annuitant": "other"}); self.assertFalse([x for x in rules.check(d, p) if "income_start" in x or "no such person" in x])

    def _indexed_ci(self, atype="fixed_indexed"):
        d = fixture(); a = d["accounts"][0]; a["account_type"] = "annuity_nonqualified"; a["tax_bucket"] = "after_tax_deferred_growth"
        an = a["account_facts"]["annuity"] = annuity_block(); an["annuity_type"] = atype
        an["indexed_terms"] = {"index_name": "test index", "crediting_term_years": 1, "cap": 0.06, "participation_rate": 1.0, "spread": None, "buffer": None, "floor": 0.0,
                               "return_basis": "not_modelled", "return_modelled_from_data": False}
        h = a["holdings"][0]; h.update(product_type="indexed_annuity", exposure_class="annuity", data_domain="annuities")
        h["performance_source"].update(kind="labelled_proxy", proxy_label="client-stated crediting rate", proxy_reason="indexed annuity: return not modelled from data")
        return d, an, h

    def test_indexed_annuity_validates_and_follows_rules(self):
        d, an, h = self._indexed_ci()
        self.assertEqual(errors(d), [])
        keys = ("indexed", "return_basis", "buffer", "not modelled")
        flt = lambda dd: [x for x in rules.check(dd) if any(k in x for k in keys)]
        self.assertEqual(flt(d), [])
        an["indexed_terms"]["return_modelled_from_data"] = True; self.assertTrue(flt(d)); an["indexed_terms"]["return_modelled_from_data"] = False        # D1 (30 Nov 2026): true only with the synthetic index model
        an["indexed_terms"]["return_basis"] = "synthetic_index_model"; an["indexed_terms"]["return_modelled_from_data"] = True
        self.assertEqual(errors(d), [])                                                                          # the schema accepts the basis and the boolean
        h["performance_source"]["proxy_reason"] = "synthetic index model: return from annuity_synth.indexed"; self.assertEqual(flt(d), [])
        an["indexed_terms"]["return_basis"] = "not_modelled"; self.assertTrue(flt(d))                            # true without the synthetic basis is refused
        an["indexed_terms"]["return_basis"] = "not_modelled"; an["indexed_terms"]["return_modelled_from_data"] = False
        h["performance_source"]["proxy_reason"] = "indexed annuity: return not modelled from data"
        an["indexed_terms"]["return_basis"] = "client_stated_crediting_rate"; self.assertTrue(flt(d)); an["crediting_rate"] = 0.03; self.assertEqual(flt(d), [])
        an["indexed_terms"]["return_basis"] = "contract_guaranteed_floor"; self.assertTrue(flt(d)); an["guaranteed_minimum_crediting_rate"] = 0.01; self.assertEqual(flt(d), [])
        an["indexed_terms"]["buffer"] = 0.10; self.assertTrue(flt(d)); an["annuity_type"] = "index_linked"; self.assertEqual(flt(d), [])
        an["annuity_type"] = "fixed"; self.assertTrue(flt(d))
        d, an, h = self._indexed_ci(); an["indexed_terms"] = None; self.assertTrue(flt(d))
        d, an, h = self._indexed_ci(); h["performance_source"]["proxy_reason"] = "chosen by the client"; self.assertTrue(flt(d))
        d, an, h = self._indexed_ci(); h["performance_source"]["kind"] = "crediting_rate"; self.assertTrue(flt(d))
        d, an, h = self._indexed_ci(); an["annuity_type"] = "fixed"; an["indexed_terms"] = None; self.assertTrue(flt(d))

    def test_persona_link(self):

        d = fixture(); p = persona_stub(); p["persona_id"] = "OTHER"; self.assertTrue(rules.check(d, p))


if __name__ == "__main__":
    unittest.main()
