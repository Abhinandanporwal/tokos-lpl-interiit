"""Person 1: how the updated asset data (data/ASSET_DATA_V2) maps to ledger distribution events, checked on real rows.

TEST-ONLY mapper: the production adapter belongs to the integration owner. Skipped when the data folder is absent.
Expected amounts are literals worked out from the CSV figures (1,000 units held), not produced by the engine.
Mapping (see docs/team1/event_mapping.md, "Asset data  mapping"):
  qualified_per_share x units               -> qualified_dividend
  total x ordinary_fraction - qualified     -> ordinary_dividend
  total x long_term_gain_fraction           -> capital_gain_distribution
  total x return_of_capital_fraction        -> DROPPED (return of capital is written off, ASSUMPTIONS T1-6)
  character unknown (empty fractions)       -> the whole payment as ordinary_dividend (default; ASSUMPTIONS T1-28)
"""
import csv
import unittest
from decimal import Decimal
from pathlib import Path
from annual_tax.transactions import process_events
from annual_tax.lot_ledger import HOLDING_RULES
from annual_tax.wash_sales import WASH_RULES
from annual_tax.distributions import CAP_GAIN_DIVIDEND_RULES

D = Decimal
FILE = Path(__file__).resolve().parents[1] / 'ASSET_DATA_V2' / 'other_tables' / 'fund_tax_character' / 'fund_payment_character.csv'
CTX = {'event_year': 2026, 'law_year': 2026}


class Rules:
    ids = set(HOLDING_RULES + WASH_RULES + CAP_GAIN_DIVIDEND_RULES)

    def find(self, **kw):
        return [{'fact_id': kw['fact_id'], 'tax_year': 'undated'}] if kw.get('fact_id') in self.ids else []


def rows():
    with open(FILE, encoding='utf-8', newline='') as f:
        return {(r['product_id'], r['ex_date']): r for r in csv.DictReader(f)}


def to_event(row, units):
    """Test-only mapping of one payment row to a ledger distribution event."""
    u = D(units)
    total = D(row['total_per_share_in_our_table']) * u
    if row['character_status'] == 'unknown' or not row['ordinary_fraction']:
        comps = [('ordinary_dividend', total)]
    else:
        q = D(row['qualified_per_share']) * u if row['qualified_per_share'] else D(0)
        comps = [('qualified_dividend', q), ('ordinary_dividend', total * D(row['ordinary_fraction']) - q),
                 ('capital_gain_distribution', total * D(row['long_term_gain_fraction']))]
    comps = [{'character': c, 'amount': a} for c, a in comps if a > 0]
    return {'event_id': 'D1', 'event_type': 'distribution', 'owner_id': 'O1', 'account_id': 'A1', 'asset_id': row['product_id'],
            'effective_date': row['ex_date'], 'tax_bucket': 'taxable', 'components': comps}


@unittest.skipUnless(FILE.exists(), 'ASSET_DATA_V2 not present in the project directory')
class AssetDataMapping(unittest.TestCase):
    def run_row(self, key, basis='100000'):
        row = rows()[key]
        lot = {'lot_id': 'L1', 'owner_id': 'O1', 'account_id': 'A1', 'asset_id': key[0], 'units': '1000', 'basis': basis,
               'acquisition_date': '2015-01-02', 'how_acquired': 'purchase'}
        return process_events({'lots': [lot]}, [to_event(row, '1000')], CTX, Rules())

    def test_reit_payment_with_qualified_ordinary_and_return_of_capital(self):
        """VNQ 2019-06-27: total 827 = qualified 15.297 + ordinary 606.5243 + ROC 205.1787. The ROC part is written off (dropped): basis stays 100000."""
        res = self.run_row(('VNQ', '2019-06-27'))
        self.assertEqual(res.status, 'processed', res.issues)
        got = {r['character']: r['amount'] for r in res.characterized_income}
        self.assertEqual(got, {'qualified_dividend': D('15.297'), 'ordinary_dividend': D('606.5243')})
        self.assertEqual(res.remaining_lots[0].basis, D('100000'))
        self.assertEqual(res.cash_flows[0]['gross_amount'], D('621.8213'))        # 827 less the dropped ROC part

    def test_fund_payment_with_long_term_gain_part(self):
        """AOK 2017-12-04: total 362.28 = qualified 31.058 + ordinary 86.9438416 + long-term gain 244.2781584."""
        res = self.run_row(('AOK', '2017-12-04'))
        got = {r['character']: (r['amount'], r['term']) for r in res.characterized_income}
        self.assertEqual(got, {'qualified_dividend': (D('31.058'), None), 'ordinary_dividend': (D('86.9438416'), None),
                               'capital_gain_distribution': (D('244.2781584'), 'long_term')})

    def test_fully_qualified_and_unknown_character_payments(self):
        """QQQM 2025-09-22: all 302.45 qualified. QQQM 2026-03-23 has no character (empty fractions): default, the whole 327.69 as ordinary."""
        res = self.run_row(('QQQM', '2025-09-22'))
        self.assertEqual([(r['character'], r['amount']) for r in res.characterized_income], [('qualified_dividend', D('302.45'))])
        res = self.run_row(('QQQM', '2026-03-23'))
        self.assertEqual([(r['character'], r['amount']) for r in res.characterized_income], [('ordinary_dividend', D('327.69'))])


if __name__ == '__main__':
    unittest.main()
