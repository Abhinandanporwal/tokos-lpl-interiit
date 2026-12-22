"""Section 72(q) on the events path. The 10% rate is in the supplied tables (law_text_verbatim ANN-FED-IRC72.Q); the exceptions are not, so the
caller states per annuity event whether one applies (household["additional_taxes"]["annuity_exceptions"]). Age is never used.
Hand figures: the $700K scenario: regular tax 73,804 + NIIT 7,600 = 81,404; 72(q) = 10% x 50,000 annuity gain = 5,000 -> 86,404."""
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from annual_tax.event_adapter import context_for_engine, run_annual_federal
from tests.test_review_fixes import hh, lot, sale

EVS = [sale('s', 'SPX', 1000, 400000, '2026-03-01'),
       {'event_id': 'a', 'event_type': 'annuity_surrender', 'owner_id': 'owner-a', 'account_id': 'ANN', 'effective_date': '2026-03-02',
        'amount_received': '200000', 'investment_in_contract_before': '150000'},
       {'event_id': 'r', 'event_type': 'ira_distribution', 'owner_id': 'owner-a', 'account_id': 'IRA', 'effective_date': '2026-03-03',
        'distributions': '0', 'conversions': '50000', 'year_end_value': '50000', 'basis': '0'}]


class AnnuityAdditionalTax(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.ctx = context_for_engine(cls.engine, 2026, law_year=2026, dollar_basis='nominal_usd')

    def run_case(self, additional=None, other_post='0'):
        h = hh(self.engine, noncap='150000')
        h['coverage']['accounts'] = ['acct-a', 'ANN', 'IRA']
        h['niit'] = {'applicability': 'computed', 'magi': None, 'investment_income': '0', 'source_id': 'n'}
        h['wash_status'].update(coverage_start='2026-01-01', coverage_end='2027-01-31')
        h['other_taxes']['post_credit_excluding_niit'] = other_post
        if additional is not None:
            h['additional_taxes'] = additional
        return run_annual_federal({'lots': [lot('SP', 'SPX', 1000, 250000, '2018-01-01')]}, EVS, self.ctx, h, self.engine)

    def test_no_exception_the_ten_percent_is_added(self):
        r = self.run_case({'annuity_exceptions': {'a': {'exception_applies': False}}})
        self.assertEqual(r['status'], 'provisional', [i for i in r['issues'] if i['blocking']])
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 86404)
        self.assertEqual(D(r['event_derived']['annuity_additional_tax_72q']), 5000)
        self.assertIn('annuity_additional_tax_72q_added_by_engine', [i['code'] for i in r['issues']])

    def test_an_asserted_exception_adds_nothing(self):
        r = self.run_case({'annuity_exceptions': {'a': {'exception_applies': True, 'exception_code': '72(q)(2)(A) age 59 1/2'}}})
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 81404)

    def test_a_missing_statement_is_a_blocking_issue_not_a_zero(self):
        r = self.run_case({'annuity_exceptions': {}})
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('annuity_age_or_exception_statement_required', [i['code'] for i in r['issues'] if i['blocking']])

    def test_without_the_group_the_old_disclosure_stays(self):
        r = self.run_case(None)
        self.assertEqual(r['status'], 'provisional')
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 81404)
        self.assertIn('annuity_additional_tax_72q_not_computed', [i['code'] for i in r['issues']])

    def test_the_age_59_and_a_half_exception_comes_from_the_birth_date(self):
        # surrender on 2026-03-02: born 1960-01-01 (66) -> no 72(q) tax; born 1990-01-01 (36) -> 10% x 50,000 = 5,000
        old = self.run_case({'birth_dates': {'owner-a': '1960-01-01'}})
        self.assertEqual(D(old['annual_federal']['bounded_federal_tax']), 81404)
        young = self.run_case({'birth_dates': {'owner-a': '1990-01-01'}})
        self.assertEqual(D(young['annual_federal']['bounded_federal_tax']), 86404)
        self.assertIn('annuity_additional_tax_72q_added_by_engine', [i['code'] for i in young['issues']])

    def test_the_day_before_and_the_day_of_59_and_a_half(self):
        # born 1966-09-02: 59 1/2 reached 2026-03-02 (the surrender date) -> no tax; born 1966-09-03: reached 2026-03-03 -> taxed
        self.assertEqual(D(self.run_case({'birth_dates': {'owner-a': '1966-09-02'}})['annual_federal']['bounded_federal_tax']), 81404)
        self.assertEqual(D(self.run_case({'birth_dates': {'owner-a': '1966-09-03'}})['annual_federal']['bounded_federal_tax']), 86404)

    def test_age_unknown_and_nothing_stated_is_blocking(self):
        r = self.run_case({'birth_dates': {}})
        self.assertEqual(r['status'], 'needs_input')

    def test_it_is_added_to_a_caller_supplied_other_tax(self):
        r = self.run_case({'annuity_exceptions': {'a': {'exception_applies': False}}}, other_post='1000')
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 87404)


if __name__ == '__main__':
    unittest.main()
