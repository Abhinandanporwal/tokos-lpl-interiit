"""Regressions for the bugs the stress loop found on 17 Nov 2026 (about 8 million random clients on the lab cluster).

Each test is the smallest case of one failure class seen in `stress/runs_cluster/examples.jsonl`. They fail on the engine of
17 Nov before the fix (branch tax_person2 b897b4f) and pass after it.
"""
from __future__ import annotations

import copy
import unittest
from decimal import Decimal

from annual_tax.annual_return import AnnualReturnError, calculate_annual_return_v1
from annual_tax.engine import AnnualTaxEngine

ENGINE = AnnualTaxEngine()


def facts(**over):
    base = {
        'schema_version': 'annual_federal_facts', 'event_year': 2026,
        'selected_policy_id': ENGINE.policy.selected_federal_bundle.identity,
        'return_scope_id': 'regression', 'filing_status': 'mfj',
        'coverage': {'start_date': '2026-01-01', 'end_date': '2026-12-31', 'owners': ['primary'], 'accounts': ['A1'],
                     'income_sources': ['all'], 'complete': True, 'source_id': 'c'},
        'wash_status': {'final': True, 'pending': False, 'coverage_start': '2026-01-01', 'coverage_end': '2027-01-30', 'source_id': 'w'},
        'capital_events': [],
        'prior_carryovers': {'short': '0', 'long': '0', 'source_id': 'p'},
        'income': {'noncapital_income': '100000', 'adjustments': '0', 'qualified_dividends': '0', 'scope_supported': True, 'source_id': 'i'},
        'deduction': {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 'd'},
        'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True, 'source_id': 't'},
        'niit': {'applicability': 'not_applicable', 'magi': None, 'investment_income': None, 'source_id': 'n'},
        'credits': {'nonrefundable_eligible': '0', 'source_id': 'cr'},
        'other_taxes': {'pre_credit': '0', 'post_credit_excluding_niit': '0', 'complete': True, 'source_id': 'o'},
    }
    base.update(over)
    return base


class WideValueTests(unittest.TestCase):
    def test_a_value_too_wide_to_be_exact_is_refused_not_leaked_as_a_decimal_exception(self):
        # Class federal|decimal_exception_leaked: income 1E+30 with a 30-digit investment income leaked decimal.Inexact.
        f = facts()
        f['income']['noncapital_income'] = '1E+30'
        f['deduction'] = {'method': 'itemized', 'eligible': True, 'itemized_amount': '1e3', 'source_id': 'd'}
        f['niit'] = {'applicability': 'applies', 'magi': '1E+30', 'investment_income': '123456.789012345678901234567890', 'source_id': 'n'}
        with self.assertRaises(ValueError):
            calculate_annual_return_v1(f, ENGINE)

    def test_a_wide_value_is_never_silently_rounded(self):
        # Class federal_more_credits_raised_tax: at 1E+30 the default 28-digit context rounded the tax to the dollar, so one more
        # dollar of credit could raise the tax. Now the result is exact or refused.
        f = facts(filing_status='hoh')
        f['income']['noncapital_income'] = '1E+30'
        try:
            more = copy.deepcopy(f)
            more['credits']['nonrefundable_eligible'] = '1000'
            base, bigger = calculate_annual_return_v1(f, ENGINE), calculate_annual_return_v1(more, ENGINE)
        except ValueError:
            return                                         # refused: acceptable (exact or refused)
        self.assertLessEqual(Decimal(bigger['total_tax']), Decimal(base['total_tax']))

    def test_the_public_federal_methods_refuse_instead_of_leaking(self):
        f = facts()
        f['income']['noncapital_income'] = '1E+60'
        with self.assertRaises(ValueError):
            ENGINE.calculate_annual_federal_v1(f)
        with self.assertRaises(ValueError):
            calculate_annual_return_v1(f, ENGINE)

    def test_ordinary_values_still_compute_exactly(self):
        result = calculate_annual_return_v1(facts(filing_status='single', income={
            'noncapital_income': '150000', 'adjustments': '0', 'qualified_dividends': '0', 'scope_supported': True, 'source_id': 'i'}), ENGINE)
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(Decimal(result['total_tax']), Decimal('24734.00'))       # worked by hand in examples/annual_return_2026_demo.py


class MissingKeyTests(unittest.TestCase):
    def test_a_missing_group_is_a_value_error_not_a_key_error(self):
        # Class federal|unexpected_exception:KeyError: a record without other_taxes raised KeyError('other_taxes').
        for key in ('coverage', 'wash_status', 'capital_events', 'prior_carryovers', 'income', 'deduction', 'tax_computation',
                    'niit', 'credits', 'other_taxes', 'filing_status', 'event_year'):
            f = facts()
            del f[key]
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    calculate_annual_return_v1(f, ENGINE)

    def test_a_group_that_is_not_an_object_is_a_value_error(self):
        for key in ('income', 'other_taxes', 'credits'):
            f = facts()
            f[key] = [1, 2]
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    calculate_annual_return_v1(f, ENGINE)

    def test_the_error_type_is_the_engines_own(self):
        f = facts()
        del f['other_taxes']
        with self.assertRaises(AnnualReturnError):
            calculate_annual_return_v1(f, ENGINE)


class WrongYearTests(unittest.TestCase):
    def test_an_event_year_the_law_does_not_cover_is_refused_with_a_named_reason(self):
        # Class federal|accepted_invalid_input:wrong_year: event year 2027 came back needs_input with an EMPTY issue list.
        for year in (1999, 2027):
            f = facts(event_year=year)
            with self.subTest(year=year):
                result = calculate_annual_return_v1(f, ENGINE)
                self.assertNotEqual(result['status'], 'provisional')
                self.assertIsNone(result['total_tax'])
                self.assertTrue(result['issues'], 'a refusal must say why')
                self.assertIn('annual_coverage_period_incomplete', result['issues'])

    def test_a_year_that_is_not_an_integer_is_a_value_error(self):
        for year in (None, '2026', 2026.0):
            with self.subTest(year=year):
                with self.assertRaises(ValueError):
                    calculate_annual_return_v1(facts(event_year=year), ENGINE)


if __name__ == '__main__':
    unittest.main()
