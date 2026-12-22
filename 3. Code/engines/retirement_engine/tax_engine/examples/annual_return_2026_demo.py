"""End-to-end 2026 annual federal return, from the repository's own tax tables.

Run from the project root:

    python -B examples/annual_return_2026_demo.py

Every parameter comes from `TAX_DATA_STANDARD/tables/` through the engine's
policy layer. Nothing is fetched and nothing is hardcoded here except the
taxpayer's own facts, which is what a caller supplies.

Each case prints the arithmetic so the figures can be checked by hand against
the schedules rather than against the engine.
"""
from __future__ import annotations

import sys
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from annual_tax.annual_return import calculate_annual_return_v1  # noqa: E402
from annual_tax.engine import AnnualTaxEngine  # noqa: E402

RULE = '=' * 74


def annual_facts(engine, **over):
    """A complete annual federal facts record for a single filer."""
    facts = {
        'schema_version': 'annual_federal_facts', 'event_year': 2026,
        'selected_policy_id': engine.policy.selected_federal_bundle.identity,
        'return_scope_id': 'demo-2026', 'filing_status': 'single',
        'coverage': {'start_date': '2026-01-01', 'end_date': '2026-12-31',
                     'owners': ['primary'], 'accounts': ['A1'],
                     'income_sources': ['all'], 'complete': True, 'source_id': 'coverage-note'},
        'wash_status': {'final': True, 'pending': False, 'coverage_start': '2026-01-01',
                        'coverage_end': '2027-01-30', 'source_id': 'wash-review'},
        'capital_events': [],
        'prior_carryovers': {'short': '0', 'long': '0', 'source_id': 'carryover-note'},
        'income': {'noncapital_income': '150000', 'adjustments': '0',
                   'qualified_dividends': '0', 'scope_supported': True,
                   'source_id': 'income-note'},
        'deduction': {'method': 'basic_standard', 'eligible': True,
                      'itemized_amount': None, 'source_id': 'deduction-note'},
        'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True,
                            'source_id': 'computation-note'},
        'niit': {'applicability': 'not_applicable', 'magi': None,
                 'investment_income': None, 'source_id': 'niit-note'},
        'credits': {'nonrefundable_eligible': '0', 'source_id': 'credit-note'},
        'other_taxes': {'pre_credit': '0', 'post_credit_excluding_niit': '0',
                        'complete': True, 'source_id': 'other-tax-note'},
    }
    facts.update(over)
    return facts


def income(amount):
    return {'noncapital_income': amount, 'adjustments': '0', 'qualified_dividends': '0',
            'scope_supported': True, 'source_id': 'income-note'}


def credits(amount):
    return {'nonrefundable_eligible': amount, 'source_id': 'credit-note'}


SELF_EMPLOYMENT = {
    'schema_version': 'self_employment_tax_facts_v1', 'tax_year': 2026,
    'taxpayer_id': 'primary',
    'businesses': [{'business_id': 'consulting', 'net_profit_or_loss': '150000',
                    'profit_is_net_of_expenses': True, 'subject_to_se_tax': True,
                    'is_farm': False, 'source_id': 'schedule-c'}],
    'social_security_wages_already_taxed': '0',
    'net_earnings_meet_filing_threshold': True, 'church_employee_income': '0',
    'optional_method_elected': 'none', 'exempt_from_se_tax': False,
}

EARLY_DISTRIBUTION = {
    'schema_version': 'early_distribution_facts_v1', 'tax_year': 2026,
    'return_scope_id': 'demo-2026',
    'distributions': [{'event_id': 'ira-withdrawal-1', 'kind': 'ira_distribution',
                       'additional_tax_base': '20000', 'birth_date': '1975-04-10',
                       'distribution_date': '2026-06-01', 'exception_applies': False}],
}

SEPP = {
    'schema_version': 'sepp_recapture_facts_v1', 'tax_year': 2026,
    'return_scope_id': 'demo-2026',
    'series': {'series_id': 'sepp-1', 'plan_kind': 'ira', 'modification_reason': 'other',
               'sheltered_payments': ['12000', '12000', '12000'],
               'first_payment_date': '2024-03-01', 'modification_date': '2026-09-01',
               'birth_date': '1975-04-10'},
}

AMT = {
    'schema_version': 'alternative_minimum_tax_facts_v1', 'tax_year': 2026,
    'filing_status': 'single', 'alternative_minimum_taxable_income': '700000',
    'regular_tax_for_comparison': None, 'amti_complete': True,
    'amt_foreign_tax_credit': None,
}


def show(title, explanation, result):
    print(RULE)
    print(title)
    print(RULE)
    for line in explanation:
        print('  ' + line)
    print()
    print(f"  regular tax (first pass)          {result['regular_tax_first_pass']}")
    if result['self_employment_deduction']:
        print(f"  self-employment deduction         {result['self_employment_deduction']}")
    for name, component in sorted(result['components'].items()):
        amount = next((component[k] for k in
                       ('self_employment_tax', 'alternative_minimum_tax',
                        'total_additional_tax', 'recapture_tax')
                       if component.get(k) is not None), None)
        print(f"  {name:<34}{amount}   [{result['placement'][name]}]")
    print(f"  other taxes, pre-credit            {result['other_taxes_pre_credit']}")
    print(f"  other taxes, post-credit           {result['other_taxes_post_credit_excluding_niit']}")
    print(f"  TOTAL FEDERAL TAX                 {result['total_tax']}")
    print(f"  status                            {result['status']}")
    print()


def main():
    engine = AnnualTaxEngine()
    print()
    print('2026 annual federal return, computed from TAX_DATA_STANDARD')
    print(f'policy bundle {engine.policy.selected_federal_bundle.identity[:16]}  '
          f'state dataset {engine.state_rules().identity[:16]}')
    print()

    show('A. Employee, wages only',
         ['150,000 of wages, less the 16,100 standard deduction, is 133,900 taxable.',
          'The 2026 single schedule gives 24,734.00 and nothing else arises.'],
         calculate_annual_return_v1(annual_facts(engine), engine))

    show('B. Sole proprietor: self-employment tax and its deduction',
         ['150,000 of net profit. 150,000 x 0.9235 = 138,525 of net earnings.',
          '138,525 x 0.124 = 17,177.10 old age, x 0.029 = 4,017.225 Medicare.',
          'Self-employment tax 21,194.325; half of it reduces adjusted gross income,',
          'which is why the regular tax falls from 24,734.00 to 22,190.681.',
          'The tax itself is Schedule 2 Part II, so credits cannot reach it.'],
         calculate_annual_return_v1({**annual_facts(engine), 'self_employment': SELF_EMPLOYMENT},
                                    engine))

    show('C. Early IRA withdrawal before 59 1/2',
         ['A 20,000 includible distribution, taken at 51, with no exception asserted.',
          'Section 72(t) adds 10% = 2,000 after credits: 24,734.00 + 2,000.',
          'Age is derived from the date of birth and the distribution date.'],
         calculate_annual_return_v1({**annual_facts(engine),
                                     'early_distributions': EARLY_DISTRIBUTION}, engine))

    show('D. Alternative minimum tax, where preferences lift AMTI above income',
         ['300,000 of ordinary income but 700,000 of AMTI, and 5,000 of credits.',
          'AMTI is past the 680,200 complete phase-out, so the exemption is 0.',
          '244,500 x 26% + 455,500 x 28% = 191,110 tentative minimum tax.',
          'Regular tax is 68,134.25, so the AMT is 122,975.75.',
          'The AMT is Schedule 2 Part I, BEFORE credits, so the total is the',
          'tentative minimum tax less the credits: 191,110 - 5,000 = 186,110.'],
         calculate_annual_return_v1({**annual_facts(engine, income=income('300000'),
                                                    credits=credits('5000')),
                                     'alternative_minimum_tax': AMT}, engine))

    show('E. All of them at once',
         ['The self-employment deduction lowers the regular tax, which raises the',
          'AMT by exactly the same amount, since the AMT is the excess of a fixed',
          'tentative minimum over the regular tax. Regular + AMT stays 191,110.',
          'Less 5,000 of credits, plus 21,194.325 of self-employment tax and',
          '2,000 of section 72(t) tax after credits: 186,110 + 23,194.325.'],
         calculate_annual_return_v1({**annual_facts(engine, income=income('300000'),
                                                    credits=credits('5000')),
                                     'self_employment': SELF_EMPLOYMENT,
                                     'early_distributions': EARLY_DISTRIBUTION,
                                     'alternative_minimum_tax': AMT}, engine))

    show('F. SEPP series modified before five years and before 59 1/2',
         ['Three sheltered payments of 12,000 each; the series began in March 2024',
          'and was modified in September 2026, before five years had run and',
          'before the taxpayer reached 59 1/2. Section 72(t)(4) recaptures the',
          '10% the exception had sheltered: 36,000 x 10% = 3,600.',
          'The statute also charges interest, and the section 6621 rate is not in',
          'the supplied tables, so the total says so rather than omitting it.'],
         calculate_annual_return_v1({**annual_facts(engine), 'sepp_recapture': SEPP}, engine))

    print(RULE)
    print('G. A component that cannot be resolved blocks the total')
    print(RULE)
    unresolved = {**EARLY_DISTRIBUTION,
                  'distributions': [{'event_id': 'ira-withdrawal-1', 'kind': 'ira_distribution',
                                     'additional_tax_base': '20000',
                                     'reached_age_59_and_a_half': False}]}
    blocked = calculate_annual_return_v1({**annual_facts(engine),
                                          'early_distributions': unresolved}, engine)
    print('  The caller has not established whether a statutory exception applies.')
    print('  The supplied tables enumerate no exception but the age one, so the')
    print('  engine will not assume none applies.')
    print()
    print(f"  TOTAL FEDERAL TAX                 {blocked['total_tax']}")
    print(f"  status                            {blocked['status']}")
    print(f"  issues                        {blocked['issues']}")
    print()
    print(RULE)
    print('State tax is a separate residence-state calculation; see docs/STATE_TAX.md')
    print('and AnnualTaxEngine.calculate_state_resident_v1.')
    print(RULE)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
