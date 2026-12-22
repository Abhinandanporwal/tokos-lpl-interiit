"""Expense-ratio diagnostics use snapshot values, not tax deductions."""
from copy import deepcopy
from decimal import Decimal as D
import unittest

from annual_tax.engine import AnnualTaxEngine
from annual_tax.fund_expenses import snapshot_expense_ratios
from annual_tax.reporting import summarize
from tests.new_ci_fixture import make_case, make_holding, reconcile


class FundExpenseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_weighted_portfolio_and_no_double_counting(self):
        persona, ci = make_case()
        account = ci['accounts'][0]
        first = make_holding('H1', 40000)
        second = make_holding('H2', 60000)
        first['costs'].update(expense_ratio_net=D('.01'), expense_ratio_gross=D('.02'), fee_12b1=D('.002'))
        second['costs'].update(expense_ratio_net=D('.005'), expense_ratio_gross=D('.006'), fee_12b1=D('.001'))
        account['holdings'] = [first, second]
        reconcile(persona, ci)
        saved = deepcopy(ci)
        result = self.engine.calculate(persona, ci)
        self.assertTrue(result['components']['validation']['values']['structural_valid'])
        cost = result['expense_ratio_diagnostic']
        # 40000 *.01 + 60000 *.005 = 700, weighted rate 700/100000 =.007.
        # 12b-1 and gross amounts are already part of the selected ratio, not extra costs.
        self.assertEqual(D(cost['indicative_annualized_expense']), D('700'))
        self.assertEqual(D(cost['blended_expense_ratio']), D('.007'))
        self.assertFalse(cost['gross_ratio_used'])
        self.assertEqual(summarize(result)['expense_ratio_diagnostic'], cost)
        self.assertEqual(ci, saved)

    def test_unknown_positive_holding_blocks_portfolio_total(self):
        _, ci = make_case()
        costs = ci['accounts'][0]['holdings'][0]['costs']
        costs.update(expense_ratio_net=None, expense_ratio_gross=None)
        result = snapshot_expense_ratios(ci)
        self.assertEqual(result['status'], 'needs_input')
        self.assertIsNone(result['indicative_annualized_expense'])
        self.assertIsNone(result['blended_expense_ratio'])
        self.assertIsNone(result['holdings'][0]['indicative_annualized_expense'])

    def test_unknown_marker_overrides_stored_zero(self):
        _, ci = make_case()
        ci['accounts'][0]['holdings'][0]['costs']['expense_ratio_gross'] = None
        ci['unknown_fields'] = ['/accounts/0/holdings/0/costs/expense_ratio_net']
        result = snapshot_expense_ratios(ci)
        self.assertIsNone(result['indicative_annualized_expense'])

    def test_gross_fallback_is_identified(self):
        _, ci = make_case()
        ci['accounts'][0]['holdings'][0]['costs'].update(expense_ratio_net=None, expense_ratio_gross=D('.012'))
        result = snapshot_expense_ratios(ci)
        # 100000 *.012 = 1200; gross is an indication, not the actual net fee.
        self.assertEqual(result['indicative_annualized_expense'], D('1200'))
        self.assertEqual(result['holdings'][0]['ratio_kind'], 'gross')
        self.assertTrue(result['gross_ratio_used'])

    def test_zero_value_unknown_ratio_does_not_create_a_cost(self):
        _, ci = make_case()
        holding = ci['accounts'][0]['holdings'][0]
        holding['market_value'] = 0
        holding['costs'].update(expense_ratio_net=None, expense_ratio_gross=None)
        result = snapshot_expense_ratios(ci)
        self.assertEqual(result['indicative_annualized_expense'], D(0))
        self.assertIsNone(result['blended_expense_ratio'])

    def test_tax_outputs_do_not_change_with_expense_ratio(self):
        persona, ci = make_case()
        original = self.engine.calculate(persona, ci)
        ci['accounts'][0]['holdings'][0]['costs']['expense_ratio_net'] = D('.01')
        changed = self.engine.calculate(persona, ci)
        self.assertEqual(original['components']['federal'], changed['components']['federal'])
        self.assertEqual(original['annual_income_tax_total'], changed['annual_income_tax_total'])
        self.assertEqual(D(changed['expense_ratio_diagnostic']['indicative_annualized_expense']), D('1000'))

    def test_invalid_contract_has_no_expense_diagnostic(self):
        self.assertIsNone(self.engine.calculate({}, {})['expense_ratio_diagnostic'])
