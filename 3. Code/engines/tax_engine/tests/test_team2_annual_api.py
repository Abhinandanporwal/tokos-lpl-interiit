"""Versioned annual-facts adapter: independent arithmetic, no filed-return claim."""
from copy import deepcopy
import unittest

from annual_tax.engine import AnnualTaxEngine
from tests.new_ci_fixture import make_case


def annual_facts(engine):
    return {
        'schema_version': 'annual_federal_facts', 'event_year': 2010,
        'selected_policy_id': engine.policy.selected_federal_bundle.identity,
        'return_scope_id': 'return-a', 'filing_status': 'single',
        'coverage': {'start_date': '2010-01-01', 'end_date': '2010-12-31',
                     'owners': ['owner-a'], 'accounts': ['account-a'],
                     'income_sources': ['earnings', 'capital'], 'complete': True,
                     'source_id': 'coverage-attestation'},
        'wash_status': {'final': True, 'pending': False, 'coverage_start': '2010-05-02',
                        'coverage_end': '2010-07-31', 'source_id': 'wash-review'},
        'capital_events': [
            {'event_id': 'sale-a', 'scope_id': 'return-a', 'owner_id': 'owner-a',
             'account_id': 'account-a', 'date': '2010-06-01',
             'character': 'short_term', 'adjusted_gain': '-5000', 'source_id': 'sale-a'},
            {'event_id': 'sale-b', 'scope_id': 'return-a', 'owner_id': 'owner-a',
             'account_id': 'account-a', 'date': '2010-07-01',
             'character': 'long_term', 'adjusted_gain': '1000', 'source_id': 'sale-b'}],
        'prior_carryovers': {'short': '0', 'long': '0', 'source_id': 'prior-return'},
        'income': {'noncapital_income': '136000', 'adjustments': '0',
                   'qualified_dividends': '0', 'scope_supported': True, 'source_id': 'annual-income'},
        'deduction': {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None,
                      'source_id': 'deduction-review'},
        'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True,
                            'source_id': 'worksheet-review'},
        'niit': {'applicability': 'applies', 'magi': '210000', 'investment_income': '20000',
                 'source_id': 'niit-review'},
        'credits': {'nonrefundable_eligible': '200', 'source_id': 'credits-review'},
        'other_taxes': {'pre_credit': '100', 'post_credit_excluding_niit': '1000',
                        'complete': True, 'source_id': 'other-taxes-review'},
    }


class AnnualFederalPublicV1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_complete_explicit_facts_get_scoped_provisional_result(self):
        # -5000 + 1000 = -4000; deduction 3000; AGI 136000-3000=133000.
        # Taxable 116900, rate-schedule tax 20654; +100-200+380+1000 = 21934.
        result = self.engine.calculate_annual_federal_v1(annual_facts(self.engine))
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['event_year'], 2010)
        self.assertEqual(result['law_year'], 2026)
        self.assertEqual(result['bounded_federal_tax'], '21934.000')
        self.assertIsNone(result['federal_total'])
        self.assertEqual(result['capital']['carryovers']['short_term'], '1000')
        self.assertEqual(result['capital']['status'], 'provisional')
        self.assertEqual(result['calculation']['status'], 'provisional')
        self.assertTrue(any('irs.gov' in source for source in result['policy_source_authorities']))
        self.assertEqual(result['provenance']['income'], 'annual-income')
        self.assertEqual(result['provenance']['capital_events']['sale-a'], 'sale-a')

    def test_incomplete_coverage_or_wash_cannot_compute(self):
        for group, key, value in [('coverage', 'complete', False), ('wash_status', 'pending', True),
                                  ('wash_status', 'final', None), ('coverage', 'source_id', None),
                                  ('tax_computation', 'worksheet_applicable', None),
                                  ('other_taxes', 'complete', None)]:
            facts = annual_facts(self.engine)
            facts[group][key] = value
            with self.subTest(group=group, key=key):
                result = self.engine.calculate_annual_federal_v1(facts)
                self.assertEqual(result['status'], 'needs_input')
                self.assertIsNone(result['federal_total'])
                self.assertIsNone(result['bounded_federal_tax'])

    def test_unknown_bases_and_source_never_default_to_zero(self):
        for group, key in [('niit', 'magi'), ('credits', 'nonrefundable_eligible'),
                           ('income', 'noncapital_income'), ('prior_carryovers', 'short')]:
            facts = annual_facts(self.engine)
            facts[group][key] = None
            with self.subTest(group=group, key=key):
                result = self.engine.calculate_annual_federal_v1(facts)
                self.assertEqual(result['status'], 'needs_input')
                self.assertIsNone(result['bounded_federal_tax'])

    def test_invalid_schema_policy_events_and_floats_rejected(self):
        for change in ('schema', 'policy', 'duplicate', 'date', 'float', 'unknown_field', 'owner', 'account'):
            facts = annual_facts(self.engine)
            if change == 'schema': facts['schema_version'] = 'other'
            if change == 'policy': facts['selected_policy_id'] = 'wrong'
            if change == 'duplicate': facts['capital_events'].append(deepcopy(facts['capital_events'][0]))
            if change == 'date': facts['capital_events'][0]['date'] = '2009-01-01'
            if change == 'float': facts['income']['adjustments'] = 0.0
            if change == 'unknown_field': facts['income']['extra'] = 0
            if change == 'owner': facts['capital_events'][0]['owner_id'] = 'outside-coverage'
            if change == 'account': facts['capital_events'][0]['account_id'] = 'outside-coverage'
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    self.engine.calculate_annual_federal_v1(facts)

    def test_empty_events_need_explicit_coverage(self):
        facts = annual_facts(self.engine)
        facts['capital_events'] = []
        facts['coverage']['complete'] = None
        result = self.engine.calculate_annual_federal_v1(facts)
        self.assertEqual(result['status'], 'needs_input')
        self.assertIsNone(result['bounded_federal_tax'])

    def test_replacement_window_must_cover_both_sides(self):
        # Earliest event June 1 and latest July 1: inclusive 30-day coverage
        # must begin by May 2 and extend through July 31.
        for key, value in [('coverage_start', '2010-05-03'), ('coverage_end', '2010-07-30')]:
            facts = annual_facts(self.engine)
            facts['wash_status'][key] = value
            with self.subTest(key=key):
                result = self.engine.calculate_annual_federal_v1(facts)
                self.assertEqual(result['status'], 'needs_input')
                self.assertIsNone(result['bounded_federal_tax'])

    def test_year_end_event_requires_window_into_next_year(self):
        facts = annual_facts(self.engine)
        facts['capital_events'][1]['date'] = '2010-12-31'
        facts['wash_status']['coverage_end'] = '2011-01-29'
        self.assertEqual(self.engine.calculate_annual_federal_v1(facts)['status'], 'needs_input')
        facts['wash_status']['coverage_end'] = '2011-01-30'
        self.assertEqual(self.engine.calculate_annual_federal_v1(facts)['status'], 'provisional')

    def test_existing_public_api_remains_available(self):
        persona, portfolio = make_case()
        result = self.engine.calculate(persona, portfolio)
        self.assertIsNone(result['annual_income_tax_total'])
        self.assertEqual(result['policy_snapshot']['target_year'], 2026)

    def test_repeated_calls_are_deterministic_and_do_not_mutate_input(self):
        facts = annual_facts(self.engine)
        original = deepcopy(facts)
        first = self.engine.calculate_annual_federal_v1(facts)
        second = self.engine.calculate_annual_federal_v1(facts)
        self.assertEqual(first, second)
        self.assertEqual(facts, original)

    def test_explicit_not_applicable_niit_and_credit_cap(self):
        facts = annual_facts(self.engine)
        facts['niit'].update(applicability='not_applicable', magi=None, investment_income=None)
        facts['credits']['nonrefundable_eligible'] = '30000'
        # 20654 + 100 of pre-credit tax is fully offset; no NIIT; 1000 remains.
        result = self.engine.calculate_annual_federal_v1(facts)
        self.assertEqual(result['bounded_federal_tax'], '1000.00')
        self.assertIsNone(result['federal_total'])

    def test_public_annual_api_accepts_established_section_1256_gain(self):
        facts = annual_facts(self.engine)
        facts['capital_events'] = [dict(facts['capital_events'][0], character='section_1256_gain',
                                        adjusted_gain='1000')]
        result = self.engine.calculate_annual_federal_v1(facts)
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['capital']['short_net'], '400.0')
        self.assertEqual(result['capital']['long_net'], '600.0')
        self.assertIsNone(result['federal_total'])

    def test_dependent_standard_deduction_flows_into_federal_calculation(self):
        facts = annual_facts(self.engine)
        facts['deduction']['method'] = 'standard_detailed'
        facts['deduction']['standard_details'] = {
            'dependent': True, 'earned_income': '20000',
            'eligible_age_blind_count': 2, 'spouse_itemizes': None}
        result = self.engine.calculate_annual_federal_v1(facts)
        # Standard = min(16100,max(1350,20000+450))+2*2050 = 20200.
        # AGI 133000 - 20200 = 112800; regular=17966+7100*.24=19670.
        # 19670+100-200+380+1000 = 20950.
        self.assertEqual(result['standard_deduction']['deduction'], '20200')
        self.assertEqual(result['bounded_federal_tax'], '20950.000')
        self.assertEqual(result['status'], 'provisional')

    def test_unknown_detailed_standard_eligibility_blocks_result(self):
        facts = annual_facts(self.engine)
        facts['deduction']['method'] = 'standard_detailed'
        facts['deduction']['standard_details'] = {
            'dependent': True, 'earned_income': None,
            'eligible_age_blind_count': 0, 'spouse_itemizes': None}
        result = self.engine.calculate_annual_federal_v1(facts)
        self.assertIsNone(result['bounded_federal_tax'])
        self.assertIn('dependent_earned_income_unknown', result['issues'])
