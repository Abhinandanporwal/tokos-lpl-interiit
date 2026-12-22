"""User-authorized synthetic fixtures in the supplied CI 0.1.0 contract.

These are invented test choices, not supplied client records or observed tax
results. Persona facts live in the self-contained current synthetic fixture.
Every generated CI field is covered by synthetic provenance. No source
validator, generator or archived engine is imported or executed.
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

from annual_tax.core import D, ZERO
from annual_tax.new_ci import BUCKET, FACT_BLOCK, TAXABLE

PERSONA_FIXTURE = Path(__file__).resolve().parent/'fixtures/persona_current.json'


def make_holding(holding_id: str = 'H_NEW', value: Any = 100000, taxable: bool = True) -> dict[str, Any]:
    return {
        'holding_id': holding_id, 'holding_name': 'Authorized synthetic holding',
        'product_type': 'etf', 'exposure_class': 'us_large_cap', 'data_domain': 'etfs_and_mutual_funds',
        'product_ref': {'ticker': None, 'cusip': None, 'catalog_id': None},
        'market_value': value, 'units': D('100'),
        'performance_source': {'kind': 'labelled_proxy', 'series_ref': None, 'first_date': None, 'proxy_label': 'SYNTHETIC_TEST_PROXY', 'proxy_reason': 'Test-only placeholder; no market data or return calculation claimed.', 'distribution_data_tier': None, 'data_tier_label': 'C'},
        'costs': {'expense_ratio_gross': 0, 'expense_ratio_net': 0, 'fee_12b1': 0, 'front_load': 0, 'cost_to_sell_per_trade': 0, 'cost_to_sell_pct': 0, 'expense_source': 'team_assumption'},
        'exit_terms': {'kind': 'none', 'applies_to': None, 'anchor_date': None, 'end_date': None, 'schedule': [], 'free_withdrawal_pct': None, 'market_value_adjustment': None},
        'income': {'trailing_yield': 0, 'ordinary_interest': 0, 'ordinary_dividend': 0, 'qualified_dividend': 0, 'tax_exempt_interest': 0, 'tax_exempt_issuer_state': None, 'treasury_interest': 0, 'reit_dividend': 0, 'capital_gain_distribution': 0, 'return_of_capital': 0, 'character_source': 'assumption'},
        'liquidity': {'sellable': True, 'days_to_sell': 0, 'lockup_end_date': None, 'redemption_frequency': 'daily'},
        # `qof` is a CI 0.1.0 field added on 15 Nov: the gain a qualified
        # opportunity fund investment deferred, and the date it was invested
        # (federal topic CAP-05). Nothing is deferred in this fixture.
        'tax_flags': {'qsbs': {'flag': False, 'issue_date': None, 'issuer_gross_assets_at_issue': None}, 'qof': {'flag': False, 'deferred_gain': None, 'investment_date': None}, 'k1_reporting': False, 'collectible': False, 'foreign_tax_paid': 0, 'purchased_within_30_days': False},
        'lots': [{'lot_id': holding_id + '_L1', 'acquisition_date': '2020-01-02' if taxable else None, 'units': D('100'), 'market_value': value, 'basis_total': value if taxable else None, 'basis_status': 'known' if taxable else 'not_applicable', 'how_acquired': 'purchase', 'donor_basis': None, 'gift_date_value': None, 'date_of_death_value': None}],
    }


def make_account(account_type: str = 'taxable_brokerage', account_id: str = 'A_NEW', value: Any = 100000, owner: str = 'primary', scope: str = 'in_scope') -> dict[str, Any]:
    facts = {key: None for key in ['retirement', 'roth', 'annuity', 'bank', 'hsa', 'education_or_custodial', 'inherited_ira', 'equity_compensation']}
    block = FACT_BLOCK.get(account_type)
    if block == 'retirement':
        facts[block] = {'after_tax_basis': 0, 'prior_year_end_balance': value, 'separation_date': None, 'simple_first_participation_date': '2020-01-02' if account_type == 'simple_ira' else None, 'employer_stock': None, 'amounts_rolled_into_457b': 0, 'qlac_purchased': 0, 'distributions_taken_this_year': 0, 'rmd_taken_this_year': 0}
    elif block == 'roth':
        facts[block] = {'first_contribution_year': 2015, 'conversions': [], 'distributions_this_year': {'amount': 0, 'taxable_part': 0}}
    elif block == 'annuity':
        # The 15 Nov CI additions describe the income an annuity pays and the
        # terms of an indexed contract. This fixture's contract is a plain
        # deferred fixed annuity that is not annuitised, so every income field
        # is null and `indexed_terms` must be null for a non-indexed type.
        facts[block] = {'annuity_type': 'fixed', 'qualified': account_type == 'annuity_qualified', 'investment_in_contract': value, 'issue_date': '2020-01-02', 'annuitised': False, 'income_start_date': None, 'exclusion_ratio_expected_return': None, 'guaranteed_payout_rate': None, 'income_rider_value': None, 'bonus_recapture': False, 'guarantee_period_years': 5, 'crediting_rate': 0, 'guaranteed_minimum_crediting_rate': None, 'premium_bonus_rate': None, 'annuitant': None, 'income_start_age': None, 'annual_income_amount': None, 'payout_option': None, 'period_certain_years': None, 'survivor_percent': None, 'income_cola': {'kind': None, 'fixed_rate': None}, 'rider_rollup_rate': None, 'rider_rollup_end_age': None, 'payout_rate_by_age': [], 'indexed_terms': None, 'annual_charges': {'mortality_and_expense': 0, 'administrative': 0, 'rider': 0, 'subaccount': 0}, 'owner_annuitant_beneficiary_differ': False, 'spousal_continuation': False, 'state_of_issue': 'TX', 'earlier_1035_exchange_date': None, 'partial_1035_dates': [], 'death_benefit': value}
    elif block == 'bank':
        facts[block] = {'rate': 0, 'maturity_date': None, 'early_withdrawal_penalty_months': 0, 'fdic_insured': True}
    elif block == 'hsa':
        facts[block] = {'distributions_this_year': {'qualified_medical': 0, 'other': 0}}
    elif block == 'education_or_custodial':
        facts[block] = {'beneficiary_relationship': 'child', 'open_date': '2020-01-02', 'contributions_total': value, 'custodial': account_type == 'utma_ugma'}
    elif block == 'inherited_ira':
        facts[block] = {'owner_death_date': '2020-01-02', 'beneficiary_relationship': 'other_individual', 'owner_reached_required_beginning_date': True}
    elif block == 'equity_compensation':
        facts[block] = {'grant_type': 'rsu', 'grant_date': '2020-01-02', 'vest_date': '2021-01-02', 'exercise_date': None, 'strike_price': 0, 'shares': D('100'), 'fair_market_value': value}
    holding = make_holding(account_id + '_H1', value, account_type in TAXABLE)
    if account_type in ['annuity_qualified', 'annuity_nonqualified']:
        holding.update(product_type='fixed_annuity', exposure_class='annuity', data_domain='annuities')
        holding['performance_source']['kind'] = 'crediting_rate'
    if account_type == 'bank_deposit':
        holding.update(product_type='bank_deposit', exposure_class='bank_deposit_cd', data_domain='cash_and_t_bills')
        holding['performance_source'].update(kind='deposit_rate', series_ref='Savings | National Rate')
    return {'account_id': account_id, 'account_type': account_type, 'tax_bucket': BUCKET[account_type], 'owner': owner, 'registration': 'trust' if owner == 'trust' else 'joint' if owner == 'joint' else 'individual', 'scope': scope, 'custodian_other_firm': False, 'transferable_in_kind': True, 'advisory_fee': {'rate': 0, 'paid_from_account_id': account_id}, 'plan_fee': {'annual_amount': None, 'rate': None}, 'value': value, 'account_facts': facts, 'holdings': [holding]}


def reconcile(persona: dict[str, Any], ci: dict[str, Any]) -> None:
    """Set synthetic accounting identities after test mutations, not engine inputs."""
    ci['total_value'] = sum((D(str(account['value'])) for account in ci['accounts']), ZERO)
    excluded = D(str(ci['wealth_reconciliation']['excluded_value']))
    persona['wealth']['investable_wealth'] = ci['total_value'] + excluded
    ci['wealth_reconciliation'].update(persona_investable_wealth=persona['wealth']['investable_wealth'], difference=0, tolerance=0, **{'pass': True})
    ci['value_by_scope'] = {scope: sum((D(str(account['value'])) for account in ci['accounts'] if account['scope'] == scope), ZERO) for scope in ['in_scope', 'held_away', 'restricted']}
    ci['aggregates']['prior_year_end_traditional_balance'] = {owner: sum((D(str(account['account_facts']['retirement']['prior_year_end_balance'])) for account in ci['accounts'] if account['owner'] == owner and account['account_type'] in ['traditional_ira', 'rollover_ira', 'sep_ira', 'simple_ira']), ZERO) if owner == 'primary' or persona['household']['spouse'] is not None else None for owner in ['primary', 'spouse']}


def make_case() -> tuple[dict[str, Any], dict[str, Any]]:
    persona = json.loads(PERSONA_FIXTURE.read_text(encoding='utf-8'), parse_float=D)
    ci = {'schema_version': '0.1.0', 'ci_id': 'CI_SYNTH_NESTED_001', 'persona_id': persona['persona_id'], 'persona_schema_version': persona['schema_version'], 'variant_id': 'synthetic_contract_test', 'origin': 'boundary', 'generation': {'tier': 'hand_specified', 'seed': 20261112, 'generator_version': 'test-fixture-only', 'plausibility_score': None, 'plausibility_percentile': None, 'coverage_cell': None}, 'valuation_date': persona['valuation_date'], 'tax_year': persona['tax_year'], 'dollar_basis': '2026_usd', 'total_value': 100000, 'wealth_reconciliation': {'persona_investable_wealth': 100000, 'excluded_value': 0, 'difference': 0, 'tolerance': 0, 'pass': True}, 'value_by_scope': {'in_scope': 100000, 'held_away': 0, 'restricted': 0}, 'aggregates': {'prior_year_end_traditional_balance': {'primary': 0, 'spouse': None}}, 'accounts': [make_account()], 'derived': {key: None for key in ['after_tax_liquidation_value', 'embedded_gain_short_term', 'embedded_gain_long_term', 'exit_charges_total', 'max_position_share', 'blended_expense_ratio', 'effective_fee_drag', 'equity_share', 'income_yield', 'guaranteed_income_at_start_age', 'annualised_volatility', 'worst_backtest_fall', 'tax_bucket_shares']}, 'provenance': [{'field': '/accounts', 'source_type': 'synthetic', 'confidence': 'low', 'source': 'User-authorized synthetic CI contract test', 'note': 'All account, holding, lot, cost and income facts are invented test choices; not actual client records.'}, {'field': '/wealth_reconciliation', 'source_type': 'synthetic', 'confidence': 'low', 'source': 'User-authorized synthetic CI contract test', 'note': 'Test-only arithmetic values; no excluded assets asserted.'}], 'unknown_fields': []}
    reconcile(persona, ci)
    return persona, ci
