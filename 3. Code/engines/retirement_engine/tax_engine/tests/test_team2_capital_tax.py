from decimal import Decimal as D
import unittest

from annual_tax.capital_tax import carryover_worksheet


class CapitalCarryoverWorksheetTests(unittest.TestCase):
    def test_short_loss_cross_nets_then_uses_deduction(self):
        # ST loss 5000 - LT gain 1000 - deduction 3000 = ST carryover 1000.
        result = carryover_worksheet(D('-5000'), D('1000'), D('3000'), D('10000'),
                                    adjustments_final=True, loss_limit=D('3000'))
        self.assertEqual(result['short_term'], D('1000'))
        self.assertEqual(result['long_term'], D('0'))

    def test_negative_taxable_income_retains_unused_loss(self):
        # Worksheet line 4: min(3000, max(0, -2000 + 3000)) = 1000.
        # ST loss 5000 - LT gain 1000 - used loss 1000 = 3000.
        result = carryover_worksheet(D('-5000'), D('1000'), D('3000'), D('-2000'),
                                    adjustments_final=True, loss_limit=D('3000'))
        self.assertEqual(result['short_term'], D('3000'))

    def test_both_loss_characters_use_short_first(self):
        # Short loss 2000 consumes 2000 of 3000; long loss 4000 uses 1000.
        result = carryover_worksheet(D('-2000'), D('-4000'), D('3000'), D('10000'),
                                    adjustments_final=True, loss_limit=D('3000'))
        self.assertEqual((result['short_term'], result['long_term']), (D('0'), D('3000')))

    def test_pending_adjustments_refuse_final_result(self):
        with self.assertRaises(ValueError):
            carryover_worksheet(D('-5000'), D('1000'), D('3000'), D('10000'),
                                adjustments_final=False, loss_limit=D('3000'))

    def test_inconsistent_loss_deduction_rejected(self):
        with self.assertRaises(ValueError):
            carryover_worksheet(D('-100'), D('0'), D('3000'), D('0'),
                                adjustments_final=True, loss_limit=D('3000'))

    def test_rejects_deduction_over_selected_policy_limit(self):
        with self.assertRaises(ValueError):
            carryover_worksheet(D('-5000'), D('0'), D('4000'), D('10000'),
                                adjustments_final=True, loss_limit=D('3000'))

    def test_rejects_wrong_zero_deduction_for_loss(self):
        with self.assertRaises(ValueError):
            carryover_worksheet(D('-5000'), D('0'), D('0'), D('10000'),
                                adjustments_final=True, loss_limit=D('3000'))

    def test_selected_policy_limit_drives_result(self):
        # Synthetic parameter: min(5000, 2000) = 2000; 5000 - 2000 = 3000.
        result = carryover_worksheet(-5000, 0, 2000, 10000,
                                     adjustments_final=True, loss_limit=2000)
        self.assertEqual(result['short_term'], D('3000'))

    def test_missing_policy_and_float_are_rejected(self):
        with self.assertRaises(ValueError):
            carryover_worksheet(D('-5000'), D('0'), D('3000'), D('10000'), adjustments_final=True)
        with self.assertRaises(ValueError):
            carryover_worksheet(-5000.0, 0, 3000, 10000, adjustments_final=True, loss_limit=3000)

    def test_extreme_precision_does_not_silently_round(self):
        with self.assertRaises(ArithmeticError):
            carryover_worksheet(D('-1e50'), D('1'), D('3000'), D('10000'),
                                adjustments_final=True, loss_limit=D('3000'))

    def test_synthetic_policy_limit_and_net_loss_boundaries(self):
        # Synthetic limits: deduction = min(net loss, limit); carryover is the rest.
        for net_loss, limit, deduction, carryover in (
            (1000, 2000, 1000, 0),
            (2000, 2000, 2000, 0),
            (5000, 2000, 2000, 3000),
            (5000, 0, 0, 5000),
            (0, 2000, 0, 0),
        ):
            with self.subTest(net_loss=net_loss, limit=limit):
                result = carryover_worksheet(-net_loss, 0, deduction, 10000,
                                             adjustments_final=True, loss_limit=limit)
                self.assertEqual(result, {'short_term': D(carryover), 'long_term': D(0)})

    def test_zero_deduction_is_rejected_when_policy_requires_one(self):
        for net_loss, limit in ((1, 1), (1000, 2000), (5000, 2000)):
            with self.subTest(net_loss=net_loss, limit=limit):
                with self.assertRaisesRegex(ValueError, 'line 21 loss'):
                    carryover_worksheet(-net_loss, 0, 0, 10000,
                                        adjustments_final=True, loss_limit=limit)

    def test_exact_integer_and_decimal_inputs(self):
        # Synthetic limit 2.25: 5.50 loss - 2.25 deduction = 3.25 carryover.
        result = carryover_worksheet(D('-5.50'), 0, D('2.25'), 100,
                                     adjustments_final=True, loss_limit=D('2.25'))
        self.assertEqual(result, {'short_term': D('3.25'), 'long_term': D('0')})
        self.assertTrue(all(isinstance(value, D) for value in result.values()))

    def test_float_and_nonfinite_values_rejected_in_every_amount(self):
        valid = [-5, 0, 2, 10, 2]
        for position in range(len(valid)):
            for invalid in (1.0, D('NaN'), D('sNaN'), D('Infinity'), D('-Infinity')):
                values = valid.copy()
                values[position] = invalid
                with self.subTest(position=position, invalid=str(invalid)):
                    with self.assertRaises(ValueError):
                        carryover_worksheet(*values[:4], adjustments_final=True,
                                            loss_limit=values[4])

    def test_precision_boundary_is_exact_or_raises(self):
        # 10**39 - 1 has 39 digits, so it is exact in the 40-digit context.
        exact = carryover_worksheet(D('-1e39'), 0, 1, D('1e39'),
                                    adjustments_final=True, loss_limit=1)
        self.assertEqual(exact['short_term'], D('9' * 39))
        # 10**40 - 1 requires 40 digits but the intermediate sum 10**40 + 1
        # needs 41 significant digits and must raise instead of rounding.
        with self.assertRaises(ArithmeticError):
            carryover_worksheet(D('-1e40'), D('-1'), 1, 100,
                                adjustments_final=True, loss_limit=1)
