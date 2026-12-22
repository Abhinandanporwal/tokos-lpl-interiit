"""Independent distribution arithmetic vectors; supplied IRC 301(c) records.

L-B0027-V00011: nondividend distribution reduces established stock basis.
L-B0027-V00012: eligible excess is sale/exchange gain. Character and account
eligibility remain caller prerequisites, not inferred from these vectors.
"""
from decimal import Decimal as D, Inexact, ROUND_DOWN, localcontext
import unittest

from annual_tax.distributions import reported_income, return_of_capital


class DistributionTests(unittest.TestCase):
    def test_distribution_reduces_basis(self):
        self.assertEqual(return_of_capital(D('1000'), D('100')), {
            'basis_before': D('1000'), 'basis_after': D('900'),
            'basis_reduction': D('100'), 'capital_gain': D('0')})

    def test_distribution_exhausts_basis_without_negative_basis(self):
        self.assertEqual(return_of_capital(100, 150), {
            'basis_before': D('100'), 'basis_after': D('0'),
            'basis_reduction': D('100'), 'capital_gain': D('50')})

    def test_at_basis_boundary(self):
        result = return_of_capital(100, 100)
        self.assertEqual(result['basis_after'], D(0))
        self.assertEqual(result['capital_gain'], D(0))

    def test_zero_basis_and_zero_distribution(self):
        self.assertEqual(return_of_capital(0, 7)['capital_gain'], D(7))
        self.assertEqual(return_of_capital(7, 0)['basis_after'], D(7))
        self.assertEqual(return_of_capital(0, 0)['capital_gain'], D(0))

    def test_no_presentation_rounding(self):
        result = return_of_capital(D('1.001'), D('.0005'))
        self.assertEqual(result['basis_after'], D('1.0005'))
        self.assertEqual(result['basis_reduction'], D('.0005'))

    def test_invalid_amounts_are_rejected(self):
        for value in [None, True, False, 0.1, '100', D('-1'),
                      D('NaN'), D('sNaN'), D('Infinity'), D('-Infinity')]:
            for arguments in [(value, 1), (1, value)]:
                with self.subTest(arguments=arguments):
                    with self.assertRaises(ValueError):
                        return_of_capital(*arguments)
            with self.subTest(reported=value):
                with self.assertRaises(ValueError):
                    reported_income(value, 'ordinary_interest')

    def test_caller_context_is_not_inherited_or_changed(self):
        with localcontext() as caller:
            caller.prec = 2
            caller.rounding = ROUND_DOWN
            caller.traps[Inexact] = True
            caller.Emax = 2
            original = caller.copy()
            result = return_of_capital(D('1234.56789'), D('.12345'))
            self.assertEqual(result['basis_after'], D('1234.44444'))
            self.assertEqual(caller.prec, original.prec)
            self.assertEqual(caller.rounding, original.rounding)
            self.assertEqual(caller.Emax, original.Emax)
            self.assertEqual(caller.traps, original.traps)
            self.assertEqual(caller.flags, original.flags)

    def test_reported_character_is_preserved_not_certified(self):
        for character in ('ordinary_interest', 'ordinary_dividend',
                          'qualified_dividend', 'capital_gain_distribution',
                          'tax_exempt_interest'):
            self.assertEqual(reported_income(100, character), {
                'amount': D(100), 'character': character,
                'verification': 'caller_reported_not_independently_verified'})

    def test_unsupported_character_is_rejected(self):
        for character in ('return_of_capital', 'reit_dividend', 'unknown',
                          '', None, True, ['ordinary_interest']):
            with self.subTest(character=character):
                with self.assertRaises(ValueError):
                    reported_income(100, character)

    def test_return_objects_do_not_share_mutable_state(self):
        first = reported_income(100, 'ordinary_interest')
        first['amount'] = D(999)
        self.assertEqual(reported_income(100, 'ordinary_interest')['amount'], D(100))
        first_roc = return_of_capital(1000, 100)
        first_roc['basis_after'] = D(0)
        self.assertEqual(return_of_capital(1000, 100)['basis_after'], D(900))


if __name__ == '__main__':
    unittest.main()
