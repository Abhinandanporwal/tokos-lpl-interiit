"""NIIT sees interest/dividend/annuity income from events; the senior deduction and section 199A are refused together.
Owners: Person 3 (event_adapter.py), Person 2 (annual_federal_v1.py). Expected values by hand from the 2026 tables, written before the engine was run on these cases (not before the code existed)."""
import unittest

from annual_tax.engine import AnnualTaxEngine
from tests.test_review_fixes import Base, lot
from tests.test_review_senior import annual_facts


def dividend(character, amount):
    return {'event_id': 'd', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': 'SSS',
            'effective_date': '2026-06-15', 'tax_bucket': 'taxable', 'components': [{'character': character, 'amount': amount}]}


class NiitSeesEventInvestmentIncome(Base):
    def test_ordinary_dividends_from_events_count_as_known_investment_income(self):
        r = self.run_year([lot('L', 'SSS', 100, 1000, '2020-01-01')], [dividend('ordinary_dividend', '5000')], noncap='250000')
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('niit_not_applicable_contradicts_agi_over_threshold', [i['code'] for i in r['issues'] if i['blocking']])

    def test_interest_counts_too(self):
        r = self.run_year([lot('L', 'SSS', 100, 1000, '2020-01-01')], [dividend('ordinary_interest', '5000')], noncap='250000')
        self.assertEqual(r['status'], 'needs_input')

    def test_below_the_threshold_the_same_dividend_is_fine(self):
        r = self.run_year([lot('L', 'SSS', 100, 1000, '2020-01-01')], [dividend('ordinary_dividend', '5000')], noncap='150000')
        self.assertEqual(r['status'], 'provisional')

    def test_tax_exempt_interest_is_not_investment_income_for_this_check(self):
        r = self.run_year([lot('L', 'SSS', 100, 1000, '2020-01-01')], [dividend('tax_exempt_interest', '5000')], noncap='250000')
        self.assertEqual(r['status'], 'provisional')


class SeniorWithReit199a(unittest.TestCase):
    def test_the_pair_is_refused_because_the_ordering_is_not_in_the_tables(self):
        e = AnnualTaxEngine()
        f = annual_facts(e, 'single', '50000', senior={'qualified_count': 1, 'eligibility_established': True})
        f['income']['reit_199a'] = {'qualified_dividends': '1000', 'prior_reit_ptp_loss': '0', 'eligibility_established': True,
                                    'other_qbi_absent': True, 'source_id': 'r'}
        r = e.calculate_annual_federal_v1(f)
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('senior_deduction_with_reit_199a_ordering_unsourced', r['issues'])

    def test_reit_alone_is_unchanged(self):
        e = AnnualTaxEngine()
        f = annual_facts(e, 'single', '50000')
        f['income']['reit_199a'] = {'qualified_dividends': '1000', 'prior_reit_ptp_loss': '0', 'eligibility_established': True,
                                    'other_qbi_absent': True, 'source_id': 'r'}
        self.assertEqual(e.calculate_annual_federal_v1(f)['status'], 'provisional')


if __name__ == '__main__':
    unittest.main()
