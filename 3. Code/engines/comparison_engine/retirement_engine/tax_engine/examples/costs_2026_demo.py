"""Synthetic cost/tax demonstration, not a client record or complete return.

Run from the project root: python -B examples/costs_2026_demo.py
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from annual_tax.engine import AnnualTaxEngine
from tests.new_ci_fixture import make_case


def main():
    engine = AnnualTaxEngine()
    persona, portfolio = make_case()
    account = portfolio['accounts'][0]
    account['holdings'][0].update(product_type='stock', data_domain='equities_and_indices')
    account['holdings'][0]['product_ref']['ticker'] = 'AAPL'
    annual = {
        'schema_version': 'annual_federal_facts', 'event_year': 2010,
        'selected_policy_id': engine.policy.selected_federal_bundle.identity,
        'return_scope_id': persona['persona_id'], 'filing_status': 'single',
        'coverage': {'start_date': '2010-01-01', 'end_date': '2010-12-31', 'owners': ['primary'],
                     'accounts': [account['account_id']], 'income_sources': ['earnings', 'capital'],
                     'complete': True, 'source_id': 'synthetic-completeness'},
        'wash_status': {'final': True, 'pending': False, 'coverage_start': '2010-05-02',
                        'coverage_end': '2010-07-01', 'source_id': 'synthetic-wash-review'},
        'capital_events': [{'event_id': 'SALE', 'scope_id': persona['persona_id'],
                            'owner_id': 'primary', 'account_id': account['account_id'], 'date': '2010-06-01',
                            'character': 'short_term', 'adjusted_gain': '5000', 'source_id': 'synthetic-sale'}],
        'prior_carryovers': {'short': '0', 'long': '0', 'source_id': 'synthetic-prior-return'},
        'income': {'noncapital_income': '50000', 'adjustments': '0', 'qualified_dividends': '0',
                   'scope_supported': True, 'source_id': 'synthetic-income'},
        'deduction': {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None,
                      'source_id': 'synthetic-deduction'},
        'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True,
                            'source_id': 'synthetic-computation'},
        'niit': {'applicability': 'not_applicable', 'magi': '55000', 'investment_income': '5000',
                 'source_id': 'synthetic-niit'},
        'credits': {'nonrefundable_eligible': '0', 'source_id': 'synthetic-credits'},
        'other_taxes': {'pre_credit': '0', 'post_credit_excluding_niit': '0', 'complete': True,
                        'source_id': 'synthetic-other-tax'}
    }
    costs = {
        'schema_version': 'portfolio_cost_facts_v1', 'event_year': 2010, 'complete': True,
        'trades': [{'id': 'COST-SALE', 'date': '2010-06-01', 'account_id': account['account_id'],
                    'holding_id': account['holdings'][0]['holding_id'], 'product_id': 'AAPL',
                    'side': 'sell', 'notional': '10000', 'route': 'sam', 'quote_basis': 'execution',
                    'commission_included': False, 'erisa': False, 'load_class': False,
                    'source_id': 'synthetic-cost-action', 'capital_event_id': 'SALE',
                    'tax_cost_convention': 'before_fees', 'tax_eligible': True}],
        'recurring': [], 'account_events': [], 'exit_events': [],
        'tax_reconciliation': {'wash_after_costs': True, 'niit_bases_after_costs': True}
    }
    result = engine.calculate_portfolio_scenario_v1(persona, portfolio, annual, costs)
    path = ROOT / 'outputs/cost_and_tax_2026_demo.json'
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({'synthetic': True, 'annual_facts': annual, 'cost_facts': costs,
                                'result': result}, indent=2) + '\n', encoding='utf-8')
    print('Synthetic example:', path)
    print('Event year:', result['event_year'], 'Law year:', result['law_year'])
    print('Base modeled incremental costs:', result['portfolio']['portfolio_costs']['cases']['base']['modeled_cost_total'])
    print('Provisional federal diagnostic:', result['annual_federal']['bounded_federal_tax'])
    print('Complete all-cost/all-tax total:', result['complete_cost_and_tax_total'])


if __name__ == '__main__':
    main()
