"""Qualified REIT-only Section 199A cases; taxpayer eligibility is established."""
from decimal import Decimal as D
import unittest

from annual_tax.engine import AnnualTaxEngine
from annual_tax.federal_taxes.reit_qbi import calculate_reit_qbi
from tests.test_team2_annual_api import annual_facts


class ReitQbiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.policy = cls.engine.policy.selected_federal_bundle

    def test_deduction_and_taxable_income_limit(self):
        # Qualified 10000 *.20 = 2000.  Taxable 30000 minus
        # qualified dividends/net capital gain 28000 = 2000;.20 = 400 limit.
        result = calculate_reit_qbi(policy=self.policy, qualified_reit_dividends=D('10000'),
                                    prior_reit_ptp_loss=D(0), taxable_before_qbi=D('30000'),
                                    net_capital_gain_and_qualified_dividends=D('28000'),
                                    eligibility_established=True, other_qbi_absent=True)
        self.assertEqual(result['deduction'], D('400'))

    def test_prior_loss_is_offset_and_carries_forward(self):
        # Prior loss 3000 minus qualified REIT dividends 1000 leaves 2000 loss.
        result = calculate_reit_qbi(policy=self.policy, qualified_reit_dividends=D('1000'),
                                    prior_reit_ptp_loss=D('3000'), taxable_before_qbi=D('50000'),
                                    net_capital_gain_and_qualified_dividends=D(0),
                                    eligibility_established=True, other_qbi_absent=True)
        self.assertEqual(result['deduction'], D(0))
        self.assertEqual(result['next_year_reit_ptp_loss'], D('2000'))

    def test_unknown_other_qbi_or_prior_loss_refuses_final_amount(self):
        result = calculate_reit_qbi(policy=self.policy, qualified_reit_dividends=D('1000'),
                                    prior_reit_ptp_loss=None, taxable_before_qbi=D('50000'),
                                    net_capital_gain_and_qualified_dividends=D(0),
                                    eligibility_established=True, other_qbi_absent=None)
        self.assertIsNone(result['deduction'])

    def test_annual_api_applies_qualified_reit_deduction_once(self):
        facts = annual_facts(self.engine)
        facts['income']['reit_199a'] = {'qualified_dividends': '10000', 'prior_reit_ptp_loss': '0',
                                      'eligibility_established': True, 'other_qbi_absent': True,
                                      'source_id': 'reit-statement'}
        result = self.engine.calculate_annual_federal_v1(facts)
        # 133000 AGI - 16100 standard - 2000 QBI = 114900 taxable.
        # 17966 + 9200*.24 = 20174; 20174 + 100 - 200 + 380 + 1000 = 21454.
        self.assertEqual(result['reit_qbi']['deduction'], '2000.00')
        self.assertEqual(D(result['bounded_federal_tax']), D('21454'))
        self.assertIsNone(result['federal_total'])

    def test_annual_unknown_reit_loss_does_not_assume_zero(self):
        facts = annual_facts(self.engine)
        facts['income']['reit_199a'] = {'qualified_dividends': '10000', 'prior_reit_ptp_loss': None,
                                      'eligibility_established': True, 'other_qbi_absent': True,
                                      'source_id': 'reit-statement'}
        result = self.engine.calculate_annual_federal_v1(facts)
        self.assertEqual(result['status'], 'needs_input')
        self.assertIsNone(result['bounded_federal_tax'])
