"""Holdings income, 19 Nov 2026 (D-031): units filled from value / price, single stocks, the tax-exempt fund list. Hand-worked on controlled tables.

Fund TST: 2025 payments 0.50 (ordinary 1.0, qualified 0.40) and 0.30 (ordinary 0.8, gain 0.2, qualified 0.20): ordinary 0.74, qualified 0.60, gains 0.06 per share (see test_holdings_income.py).
  value 50,000 and a closing price of 25.00 on 2026-11-06: units 2,000 -> ordinary 1,480, qualified 1,200, capital-gain distributions 120
Stock STK: 2025 dividends 0.25 + 0.25 per share, 400 shares: ordinary 200, assumed qualified 200; a REIT stock: ordinary 200, qualified 0
Tax-exempt fund MUB (the short list): 2025 payments 0.30 and 0.30 per share (ordinary share 1.0), 1,000 units: 600 of EXEMPT interest, nothing in ordinary income.
"""
import unittest
from decimal import Decimal as D

from annual_tax import holdings_income as H
from tests.test_holdings_income import STATED, TABLE, account, holding, row


def stock_rows(total, year, n=2, ticker='STK'):
    return [{'product_id': ticker, 'ex_date': '%d-%02d-15' % (year, 3 + 6 * i), 'total_per_share': str(total)} for i in range(n)]


class Controlled(unittest.TestCase):
    def setUp(self):
        self._saved = {k: H._CACHE.get(k) for k in ('rows', 'stocks', 'prices')}
        H._CACHE['rows'] = dict(TABLE, MUB=[row('2025-03-20', 0.30, 1.0, 0.0, 0.0, 0.0), row('2025-09-20', 0.30, 1.0, 0.0, 0.0, 0.0)])
        H._CACHE['stocks'] = {'STK': stock_rows(0.25, 2025), 'RET': stock_rows(0.25, 2025, ticker='RET')}
        H._CACHE['prices'] = {'TST': [('2026-11-05', D('24.00')), ('2026-11-06', D('25.00')), ('2026-11-09', D('99.00'))], 'STK': [('2026-11-06', D('50.00'))]}

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                H._CACHE.pop(k, None)
            else:
                H._CACHE[k] = v

    def run_it(self, hs, **kw):
        a = account(hs)
        for h in hs:
            h.setdefault('market_value', 50000)
        return H.compute({'accounts': [a]}, STATED, 2026, as_of='2026-11-06', **kw)

    def test_units_come_from_value_over_the_price_on_or_before_the_valuation_date(self):
        r = self.run_it([holding(units=None)])
        self.assertEqual(r['ledger'][0]['units_source'], 'value_over_price')
        self.assertEqual(D(r['ledger'][0]['units']), D('2000'))                           # 50,000 / 25.00 (the 2026-11-09 price is after the valuation date)
        self.assertEqual(r['ordinary'], D('1480'))
        self.assertEqual(r['qualified'], D('1200'))
        self.assertEqual(r['capital_gain_distributions'], D('120'))
        self.assertIn('units_are_value_over_price', [a['code'] for a in r['assumptions']])

    def test_the_ci_units_win_over_the_price(self):
        r = self.run_it([holding(units=1000)])
        self.assertEqual(r['ledger'][0]['units_source'], 'ci')
        self.assertEqual(r['ordinary'], D('740'))

    def test_no_price_means_left_out(self):
        h = holding(units=None, ticker='TST')
        r = H.compute({'accounts': [account([h])]}, STATED, 2026, as_of='2025-01-01')       # no price on or before this date
        self.assertFalse(r['used'])
        self.assertIn('no units and no price', r['left_out'][0]['why'])

    def test_a_single_stock_is_ordinary_and_assumed_qualified(self):
        r = self.run_it([holding(units=400, ticker='STK')])
        self.assertEqual(r['ordinary'], D('200.00'))
        self.assertEqual(r['qualified'], D('200.00'))
        self.assertEqual(r['ledger'][0]['source'], 'stock_dividend_character_not_assessed')
        self.assertIn('stock_dividends_assumed_qualified', [a['code'] for a in r['assumptions']])

    def test_a_reit_stock_is_ordinary_only(self):
        r = self.run_it([holding(units=400, ticker='RET', ptype='reit_stock')])
        self.assertEqual(r['ordinary'], D('200.00'))
        self.assertEqual(r['qualified'], D('0'))

    def test_a_stock_gets_its_units_from_the_price_too(self):
        r = self.run_it([holding(units=None, ticker='STK')])                               # 50,000 / 50.00 = 1,000 shares
        self.assertEqual(r['ordinary'], D('500.00'))

    def test_the_listed_tax_exempt_fund_is_reported_apart_and_not_in_income(self):
        r = self.run_it([holding(units=1000, ticker='MUB')])
        self.assertEqual(r['tax_exempt_interest'], D('600.00'))
        self.assertEqual(r['ordinary'], D('0'))
        self.assertEqual(r['qualified'], D('0'))
        self.assertEqual(r['investment_income'], D('0'))


@unittest.skipUnless(H.ASSET.is_dir(), 'ASSET_DATA_V2 is local-only runtime data (its distribution permissions are unresolved: ASSET_DATA_V2/LIMITATIONS_AND_CONSTRAINTS.md) and is not provisioned here; with the release staged the test passes')
class WithTheRealData(unittest.TestCase):
    def test_a_real_stock_and_a_real_price_are_found(self):
        for k in ('stocks', 'prices'):
            H._CACHE.pop(k, None)
        stocks = H._stock_payments()
        self.assertGreater(len(stocks), 100)
        ticker = next(t for t in ('AAPL', 'MSFT', 'JNJ', 'KO') if t in stocks)
        prices = H._prices({ticker})[ticker]
        self.assertTrue(prices)
        r = H.compute({'accounts': [account([dict(holding(units=None, ticker=ticker), market_value=10000)])]}, STATED, 2026, as_of=prices[-1][0])
        self.assertTrue(r['used'], r['left_out'])
        self.assertGreater(r['ordinary'], D('0'))
        self.assertEqual(r['ledger'][0]['units_source'], 'value_over_price')


if __name__ == '__main__':
    unittest.main()
