"""Synthetic arithmetic goldens with established basis, not annual tax cases.

Ordinary calendar holding-period examples refer to supplied
L-B0025-V00011/V00013/V00024; special acquisition cases remain unclassified.
"""
from dataclasses import FrozenInstanceError, replace
from datetime import date, datetime
from decimal import Decimal, Inexact, ROUND_DOWN, localcontext
import unittest

from annual_tax.lot_ledger import Lot, sell_lot, split_lot

D = Decimal


class LotLedgerTests(unittest.TestCase):
    def setUp(self):
        self.lot = Lot('L1', 'primary', 'A1', 'stock', D(100), D(1000), date(2024, 1, 2))

    def test_partial_sale_independent_arithmetic_and_no_mutation(self):
        remaining, sale = sell_lot(self.lot, D(40), D(800), date(2026, 1, 3))
        self.assertEqual((remaining.quantity, remaining.basis), (D(60), D(600)))
        self.assertEqual((sale['basis_sold'], sale['gain']), (D(400), D(400)))
        self.assertEqual((self.lot.quantity, self.lot.basis), (D(100), D(1000)))

    def test_full_sale_fees_counted_once(self):
        lot = replace(self.lot, basis=D(1010))
        remaining, sale = sell_lot(lot, D(100), D(1200), date(2026, 1, 3), D(10))
        self.assertIsNone(remaining)
        self.assertEqual((sale['net_proceeds'], sale['basis_sold'], sale['gain']),
                         (D(1190), D(1010), D(180)))

    def test_repeated_partial_sale_consumes_all_residual_basis(self):
        lot = replace(self.lot, quantity=D(3), basis=D(100))
        with localcontext() as ctx:
            ctx.prec = 40
            amounts = []
            for _ in range(3):
                lot, sale = sell_lot(lot, D(1), D(50), date(2026, 1, 3))
                amounts.append(sale['basis_sold'])
            self.assertIsNone(lot)
            self.assertEqual(sum(amounts), D(100))

    def test_same_day_and_anniversary_boundaries(self):
        for when, expected in [(date(2024, 1, 2), 'short_term'),
                               (date(2025, 1, 2), 'short_term'),
                               (date(2025, 1, 3), 'long_term')]:
            with self.subTest(when=when):
                _, sale = sell_lot(self.lot, D(1), D(20), when)
                self.assertEqual(sale['holding_period'], expected)

    def test_special_acquisition_is_not_assumed_purchase_term(self):
        for how in ('gift', 'inheritance', 'unknown', 'transfer'):
            with self.subTest(how=how):
                _, sale = sell_lot(replace(self.lot, acquisition_type=how),
                                   D(1), D(20), date(2026, 1, 3))
                self.assertIsNone(sale['holding_period'])

    def test_split_conserves_total_basis(self):
        changed = split_lot(self.lot, 2, 1)
        self.assertEqual((changed.quantity, changed.basis), (D(200), D(1000)))
        self.assertEqual(split_lot(changed, 1, 2), self.lot)

    def test_fractional_split_excludes_cash_in_lieu(self):
        changed = split_lot(replace(self.lot, quantity=D(5)), 1, 2)
        self.assertEqual(changed.quantity, D('2.5'))
        self.assertEqual(changed.basis, D(1000))

    def test_independent_caller_precision_rounding_and_traps(self):
        lot = replace(self.lot, quantity=D(3), basis=D(100))
        expected = sell_lot(lot, 1, 50, date(2026, 1, 3))
        with localcontext() as ctx:
            ctx.prec = 2
            ctx.rounding = ROUND_DOWN
            ctx.traps[Inexact] = True
            self.assertEqual(sell_lot(lot, 1, 50, date(2026, 1, 3)), expected)
            self.assertEqual((ctx.prec, ctx.rounding, ctx.traps[Inexact]), (2, ROUND_DOWN, True))

    def test_lot_is_immutable_and_normalizes_ints(self):
        lot = replace(self.lot, quantity=100, basis=1000)
        self.assertIsInstance(lot.quantity, D)
        with self.assertRaises(FrozenInstanceError):
            lot.quantity = D(0)

    def test_invalid_numbers_fail_before_state_changes(self):
        for invalid in (0, -1, True, 1.0, '1', None, D('NaN'), D('sNaN'), D('Infinity')):
            with self.subTest(invalid=repr(invalid)):
                with self.assertRaises(ValueError):
                    sell_lot(self.lot, invalid, 800, date(2026, 1, 3))
        self.assertEqual(self.lot.quantity, D(100))

    def test_sale_before_acquisition_and_oversell_rejected(self):
        with self.assertRaises(ValueError):
            sell_lot(self.lot, 1, 800, date(2024, 1, 1))
        with self.assertRaises(ValueError):
            sell_lot(self.lot, 101, 800, date(2026, 1, 3))

    def test_costs_proceeds_and_dates_validated(self):
        for kwargs in ({'gross_proceeds': -1}, {'selling_costs': -1},
                       {'selling_costs': 801}, {'gross_proceeds': float('inf')},
                       {'sale_date': datetime(2026, 1, 3)}, {'sale_date': '2026-01-03'}):
            args = dict(quantity=1, gross_proceeds=800, sale_date=date(2026, 1, 3))
            args.update(kwargs)
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                sell_lot(self.lot, **args)

    def test_invalid_lot_facts_rejected(self):
        for changes in ({'lot_id': ''}, {'owner_id': ' primary '}, {'basis': -1},
                        {'quantity': 0}, {'basis': None}, {'acquired': '2024-01-02'},
                        {'acquired': datetime(2024, 1, 2)}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.lot, **changes)

    def test_split_requires_positive_exact_ratio(self):
        for numerator, denominator in ((0, 1), (1, 0), (-1, 1), (True, 1), (1.5, 1)):
            with self.subTest(ratio=(numerator, denominator)), self.assertRaises(ValueError):
                split_lot(self.lot, numerator, denominator)

    def test_zero_basis_and_zero_proceeds_are_known(self):
        remaining, sale = sell_lot(replace(self.lot, basis=D(0)), 100, 0, date(2026, 1, 3))
        self.assertIsNone(remaining)
        self.assertEqual(sale['gain'], D(0))

    def test_unrepresentable_quantity_subtraction_is_not_silently_lost(self):
        with self.assertRaises(ValueError):
            sell_lot(self.lot, D('1e-60'), 1, date(2026, 1, 3))


if __name__ == '__main__':
    unittest.main()
