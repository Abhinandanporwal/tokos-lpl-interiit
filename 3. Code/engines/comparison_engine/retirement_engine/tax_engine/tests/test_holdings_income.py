"""Dividends, interest and capital-gain distributions of the taxable holdings (annual_tax/holdings_income.py, 18 Nov 2026, D-025). Hand-worked on a controlled payment table.

Product TST, tax year 2026, payments of 2025 (the latest complete year) per share:
    ex 2025-03-20  total 0.50  ordinary share 1.0  long-term gain share 0.0  return of capital 0.0  qualified 0.40
    ex 2025-09-20  total 0.30  ordinary share 0.8  long-term gain share 0.2  return of capital 0.0  qualified 0.20
  ordinary income per share = 0.50 x 1.0 + 0.30 x 0.8 = 0.74;  qualified = 0.40 + 0.20 = 0.60;  capital-gain distribution = 0.30 x 0.2 = 0.06
  a payment of 2024 (total 9.99) must be ignored (not the latest complete year); a payment of 2026 too (not complete / not before the year)
  with 1,000 units: ordinary 740, qualified 600, capital-gain distributions 60, investment income 800
"""
from __future__ import annotations

import unittest
from decimal import Decimal as D

from annual_tax import holdings_income as H

STATED = {'source': 'latest_complete_year_payments_x_units', 'tax_exempt_interest_not_separated': True, 'income_is_not_in_the_persona_streams': True, 'source_id': 'test'}


def row(ex, total, ordinary, gain, roc, qualified):
    return {'product_id': 'TST', 'ex_date': ex, 'total_per_share_in_our_table': str(total), 'ordinary_fraction': str(ordinary), 'long_term_gain_fraction': str(gain),
            'return_of_capital_fraction': str(roc), 'qualified_per_share': str(qualified)}


TABLE = {'TST': [row('2024-12-20', 9.99, 1.0, 0.0, 0.0, 9.0), row('2025-03-20', 0.50, 1.0, 0.0, 0.0, 0.40), row('2025-09-20', 0.30, 0.8, 0.2, 0.0, 0.20), row('2026-03-20', 7.0, 1.0, 0.0, 0.0, 7.0)]}


def holding(units=1000, ticker='TST', hid='H1', ptype='etf'):
    return {'holding_id': hid, 'product_type': ptype, 'product_ref': {'ticker': ticker}, 'units': units, 'lots': [], 'market_value': 50000}


def account(holdings, bucket='taxable', owner='primary', aid='A1'):
    return {'account_id': aid, 'tax_bucket': bucket, 'owner': owner, 'holdings': holdings}


class WithAControlledTable(unittest.TestCase):
    def setUp(self):
        self._saved = H._CACHE.get('rows')
        H._CACHE['rows'] = TABLE

    def tearDown(self):
        if self._saved is None:
            H._CACHE.pop('rows', None)
        else:
            H._CACHE['rows'] = self._saved

    def run_it(self, accounts, stated=STATED, year=2026):
        return H.compute({'accounts': accounts}, stated, year)

    def test_the_last_complete_year_times_the_units(self):
        r = self.run_it([account([holding()])])
        self.assertEqual(r['ordinary'], D('740.0000'))
        self.assertEqual(r['qualified'], D('600'))
        self.assertEqual(r['capital_gain_distributions'], D('60.000'))
        self.assertEqual(r['investment_income'], D('800.000'))
        self.assertEqual(r['ledger'][0]['payment_year_used'], 2025)
        self.assertEqual(r['ledger'][0]['payments'], 2)

    def test_two_units_of_one_holding_scale_linearly(self):
        self.assertEqual(self.run_it([account([holding(units=2000)])])['ordinary'], D('1480'))

    def test_units_can_come_from_the_lots(self):
        h = holding(units=None)
        h['lots'] = [{'units': 400}, {'units': 600}]
        self.assertEqual(self.run_it([account([h])])['ordinary'], D('740'))

    def test_a_holding_without_units_is_left_out_and_said(self):
        r = self.run_it([account([holding(units=None)])])
        self.assertEqual(r['ordinary'], D('0'))
        self.assertEqual(r['left_out'][0]['why'], 'the CI gives no units and no price on or before the valuation date was found')
        self.assertIn('holdings_income_left_out_for_some_holdings', [i['code'] for i in r['issues']])

    def test_a_product_not_in_the_table_is_left_out_and_said(self):
        r = self.run_it([account([holding(ticker='ZZZ')])])
        self.assertFalse(r['used'])
        self.assertEqual(r['left_out'][0]['ticker'], 'ZZZ')

    def test_only_taxable_accounts_count(self):
        self.assertFalse(self.run_it([account([holding()], bucket='tax_deferred')])['used'])
        self.assertFalse(self.run_it([account([holding()], bucket='tax_free')])['used'])

    def test_cash_deposits_are_not_funds(self):
        self.assertFalse(self.run_it([account([holding(ptype='bank_deposit')])])['used'])

    def test_the_year_before_the_tax_year_is_chosen_by_the_tax_year(self):
        r = self.run_it([account([holding()])], year=2025)                       # the 2024 payment (9.99 per share) is the latest complete year before 2025
        self.assertEqual(r['ledger'][0]['payment_year_used'], 2024)
        self.assertEqual(r['ordinary'], D('9990'))

    def test_nothing_without_the_full_statement(self):
        for bad in (None, {}, dict(STATED, tax_exempt_interest_not_separated=False), dict(STATED, source='guess')):
            r = self.run_it([account([holding()])], stated=bad)
            self.assertFalse(r['used'])
            self.assertEqual(r['ordinary'], D('0'))
        self.assertIn('holdings_income_statement_incomplete', [i['code'] for i in self.run_it([account([holding()])], stated={})['issues']])

    def test_the_assumptions_are_disclosed(self):
        codes = [a['code'] for a in self.run_it([account([holding()])])['assumptions']]
        self.assertEqual(codes, ['holdings_income_uses_last_complete_year_payments', 'holdings_tax_exempt_interest_only_for_the_listed_funds', 'holdings_capital_gain_distributions_in_the_preferential_bucket'])


@unittest.skipUnless(H.ASSET.is_dir(), 'ASSET_DATA_V2 is local-only runtime data (its distribution permissions are unresolved: ASSET_DATA_V2/LIMITATIONS_AND_CONSTRAINTS.md) and is not provisioned here; with the release staged the test passes')
class WithTheRealTable(unittest.TestCase):
    def test_the_asset_data_table_is_found_and_a_real_fund_yields_something(self):
        H._CACHE.pop('rows', None)
        table = H._per_product()
        self.assertGreater(len(table), 200)
        ticker = next(t for t in ('AGG', 'VTI', 'IJH', 'SPY') if t in table)
        r = H.compute({'accounts': [account([holding(units=100, ticker=ticker)])]}, STATED, 2026)
        self.assertTrue(r['used'])
        self.assertGreater(r['ordinary'], D('0'))
        self.assertLessEqual(r['qualified'], r['ordinary'])


if __name__ == '__main__':
    unittest.main()
