"""Person 1: selling out a position after pro-rata partial sales must work (rounding dust must not cause a refusal).

Two lots bought on the same day are sold pro rata (T1-4). The split of a quantity like 10 across lots of 7 and 22 units is not a finite
decimal, so after several partial sales the units left added up to the exact remainder only to about 1e-57. Selling exactly that
remainder was refused with insufficient_units (found by a 6,000-case property fuzz, 1 in 6,000 dense batches).

Hand answer: lots A (7 units, basis 70) and B (22 units, basis 220), same date, so basis is 10 per unit.
Any way of selling all 29 units in steps uses 29 x 10 = 290 of basis in total and leaves no lot.
"""
import unittest
from datetime import date, timedelta
from decimal import Decimal

from annual_tax.distributions import CAP_GAIN_DIVIDEND_RULES
from annual_tax.lot_ledger import HOLDING_RULES
from annual_tax.transactions import process_events
from annual_tax.wash_sales import WASH_RULES

D = Decimal
CTX = {'event_year': 2026, 'law_year': 2026}


class Rules:
    ids = set(HOLDING_RULES + WASH_RULES + CAP_GAIN_DIVIDEND_RULES)

    def find(self, **kw):
        return [{'fact_id': kw['fact_id'], 'tax_year': 'undated'}] if kw.get('fact_id') in self.ids else []


def lot(lot_id, units, basis):
    return {'lot_id': lot_id, 'owner_id': 'o', 'account_id': 'a', 'asset_id': 'X', 'units': units, 'basis': basis,
            'acquisition_date': '2025-03-10', 'how_acquired': 'purchase'}


def sales(plan):
    return [{'event_id': f'S{i}', 'event_type': 'sale', 'owner_id': 'o', 'account_id': 'a', 'asset_id': 'X',
             'effective_date': (date(2026, 3, 18) + timedelta(days=i)).isoformat(), 'units': str(u), 'gross_proceeds': '1000'} for i, u in enumerate(plan)]


OPENING = {'lots': [lot('A', '7', '70'), lot('B', '22', '220')]}


class SellOutTests(unittest.TestCase):
    def test_selling_everything_in_steps_is_accepted_and_uses_all_the_basis(self):
        for plan in ((23, 2, 4), (10, 10, 9), (3, 3, 3, 3, 3, 3, 3, 3, 5), (1,) * 29):
            with self.subTest(plan=plan):
                result = process_events(OPENING, sales(plan), CTX, Rules())
                self.assertEqual(result.status, 'processed', result.issues)
                basis = sum(a['allocated_basis'] for s in result.realized_sales for a in s['lot_allocations'])
                self.assertLess(abs(basis - 290), D('1e-30'))                  # 29 units x 10 per unit
                self.assertEqual(result.remaining_lots, [])                    # no lot and no dust lot is left behind

    def test_selling_more_than_is_held_is_still_refused(self):
        result = process_events(OPENING, sales((10, 10, 10)), CTX, Rules())      # 30 > 29
        self.assertEqual(result.status, 'invalid')
        self.assertEqual([i.code for i in result.issues if i.status == 'invalid'], ['insufficient_units'])

    def test_a_real_remainder_is_not_swallowed(self):
        result = process_events(OPENING, sales((10, 10, 8)), CTX, Rules())       # 1 unit really remains
        self.assertEqual(result.status, 'processed')
        self.assertLess(abs(sum(l.units for l in result.remaining_lots) - 1), D('1e-30'))
        self.assertLess(abs(sum(l.basis for l in result.remaining_lots) - 10), D('1e-30'))

    def test_a_single_lot_sell_out_is_unchanged(self):
        result = process_events({'lots': [lot('A', '7', '70')]}, sales((3, 4)), CTX, Rules())
        self.assertEqual((result.status, result.remaining_lots), ('processed', []))


if __name__ == '__main__':
    unittest.main()
