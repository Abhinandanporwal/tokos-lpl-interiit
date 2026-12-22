"""Bounded federal arithmetic on established facts; not a public-input schema."""
from decimal import Decimal as D
import unittest
from unittest.mock import patch

from annual_tax.engine import AnnualTaxEngine
from annual_tax.federal_return import calculate_federal_bounded
from tests.new_ci_fixture import make_case


class BoundedFederalReturnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def calculate(self, **updates):
        facts = dict(policy=self.engine.policy, filing_status='single',
                     adjusted_gross_income=D('133000'), preferential_income=D(0),
                     income_complete=True, income_scope_supported=True,
                     deduction_method='basic_standard', deduction_eligible=True,
                     itemized_deduction=None, rate_schedule_applicable=True,
                     niit_applicability='applies', niit_magi=D('210000'),
                     net_investment_income=D('20000'), pre_credit_other_tax=D('100'),
                     allowed_nonrefundable_credits=D('200'), post_credit_other_tax=D('1000'),
                     components_complete=True)
        facts.update(updates)
        return calculate_federal_bounded(**facts)

    def test_complete_bounded_order_and_distinct_bases(self):
        # IRS 2026 single: AGI 133000 - 16100 = 116900 taxable.
        # 17966 + (116900-105700)*.24 = 20654 regular tax.
        # NIIT min(210000-200000,20000)*.038 = 380.
        # (20654 + 100) - 200 + 380 + 1000 = 21934.
        result = self.calculate()
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(result['taxable_income'], D('116900'))
        self.assertEqual(result['regular_tax'], D('20654'))
        self.assertEqual(result['niit'], D('380'))
        self.assertEqual(result['federal_total'], D('21934'))
        self.assertEqual(result['niit_magi'], D('210000'))

    def test_nonrefundable_credit_never_offsets_post_credit_taxes(self):
        # 20654 regular + 100 Part I, capped by credits of 30000 -> 0;
        # NIIT 380 + other after-credit taxes 1000 remain = 1380.
        result = self.calculate(allowed_nonrefundable_credits=D('30000'))
        self.assertEqual(result['federal_total'], D('1380'))
        self.assertEqual(result['nonrefundable_credits_used'], D('20754'))

    def test_eligible_preferential_income_stacks_above_ordinary(self):
        # AGI 160000 - 16100 = 143900; ordinary 123900, preferential 20000.
        # Ordinary 17966 + (123900 - 105700)*.24 = 22334;
        # preferential 20000*.15 = 3000; regular tax = 25334.
        result = self.calculate(adjusted_gross_income=D('160000'), preferential_income=D('20000'))
        self.assertEqual(result['ordinary_taxable_income'], D('123900'))
        self.assertEqual(result['regular_tax'], D('25334'))

    def test_established_eligible_itemized_deduction(self):
        # 133000 - 20000 = 113000; 17966 + 7300*.24 = 19718.
        result = self.calculate(deduction_method='itemized', itemized_deduction=D('20000'))
        self.assertEqual(result['regular_tax'], D('19718'))

    def test_missing_facts_do_not_create_complete_total(self):
        for change in ({'adjusted_gross_income': None}, {'income_complete': None},
                       {'deduction_eligible': None}, {'rate_schedule_applicable': None},
                       {'niit_applicability': 'unknown'}, {'niit_magi': None},
                       {'pre_credit_other_tax': None}, {'allowed_nonrefundable_credits': None},
                       {'post_credit_other_tax': None}, {'components_complete': None}):
            with self.subTest(change=change):
                result = self.calculate(**change)
                self.assertIsNone(result['federal_total'])
                self.assertNotEqual(result['status'], 'complete')

    def test_unknown_eligibility_and_unsupported_scope_not_converted_to_zero(self):
        for change in ({'deduction_eligible': False}, {'income_scope_supported': False},
                       {'rate_schedule_applicable': False}):
            with self.subTest(change=change):
                result = self.calculate(**change)
                self.assertEqual(result['status'], 'unsupported')
                self.assertIsNone(result['federal_total'])

    def test_nonapplicable_niit_explicitly_zero(self):
        # NIIT not applicable; 20654 + 100 - 200 + 1000 = 21554.
        result = self.calculate(niit_applicability='not_applicable', niit_magi=None,
                                net_investment_income=None)
        self.assertEqual(result['niit'], D(0))
        self.assertEqual(result['federal_total'], D('21554'))

    def test_invalid_amounts_are_rejected(self):
        for change in ({'adjusted_gross_income': 100.0}, {'preferential_income': D(-1)},
                       {'allowed_nonrefundable_credits': D('NaN')}, {'income_complete': 1},
                       {'net_investment_income': D(-1)}):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    self.calculate(**change)

    def test_public_engine_runs_dependency_stage_without_certifying_snapshot(self):
        persona, portfolio = make_case()
        with patch('annual_tax.federal_return.calculate_federal_bounded', wraps=calculate_federal_bounded) as stage:
            result = self.engine.calculate(persona, portfolio)
        stage.assert_called_once()
        self.assertIsNone(result['components']['federal']['values']['federal_total'])
        self.assertIsNone(result['annual_income_tax_total'])
        traces = [t for t in result['trace'] if t.get('operation') == 'bounded_federal_return']
        self.assertEqual(len(traces), 1)
        self.assertNotEqual(traces[0]['status'], 'complete')
