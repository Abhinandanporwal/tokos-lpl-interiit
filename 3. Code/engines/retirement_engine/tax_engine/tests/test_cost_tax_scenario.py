"""Sale-fee / tax integration using IRS Pub 550 amount-realized convention."""
from copy import deepcopy
from decimal import Decimal as D
import unittest

from annual_tax.engine import AnnualTaxEngine
from tests.test_portfolio_costs import facts, trade, make_case
from tests.test_team2_annual_api import annual_facts
from tests.runtime_data import needs_asset_data


@needs_asset_data
class CostTaxScenarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def inputs(self):
        persona, ci = make_case()
        annual = annual_facts(self.engine)
        annual['return_scope_id'] = persona['persona_id']
        annual['coverage']['owners'] = ['primary']
        annual['coverage']['accounts'] = [ci['accounts'][0]['account_id']]
        annual['capital_events'] = [annual['capital_events'][0]]
        event = annual['capital_events'][0]
        event.update(scope_id=persona['persona_id'], owner_id='primary',
                     account_id=ci['accounts'][0]['account_id'], adjusted_gain='5000')
        annual['income']['noncapital_income'] = '50000'
        annual['niit'].update(applicability='not_applicable', magi='55000', investment_income='5000')
        annual['credits']['nonrefundable_eligible'] = '0'
        annual['other_taxes'].update(pre_credit='0', post_credit_excluding_niit='0')
        row = trade(ci, date='2010-06-01', quote_basis='execution', capital_event_id='sale-a',
                    tax_cost_convention='before_fees', tax_eligible=True)
        costs = facts(event_year=2010, trades=[row],
                      tax_reconciliation={'wash_after_costs': True, 'niit_bases_after_costs': True})
        return persona, ci, annual, costs

    def test_eligible_sale_fee_changes_gain_and_tax_exactly_once(self):
        p, ci, annual, costs = self.inputs()
        original = deepcopy((p, ci, annual, costs))
        before = self.engine.calculate_annual_federal_v1(annual)
        result = self.engine.calculate_portfolio_scenario_v1(p, ci, annual, costs)
        # Before: AGI 55000; taxable 38900. 1240 + (38900-12400)*.12 = 4420.
        # After: gain 5000-7=4993; taxable 38893; 1240 + 26493*.12 = 4419.16.
        self.assertEqual(D(before['bounded_federal_tax']), D('4420'))
        self.assertEqual(D(result['annual_federal']['bounded_federal_tax']), D('4419.16'))
        self.assertEqual(D(result['fee_adjustments'][0]['gain_after']), D('4993'))
        self.assertEqual(D(result['portfolio']['portfolio_costs']['cases']['base']['modeled_cost_total']), D(7))
        self.assertIsNone(result['complete_cost_and_tax_total'])
        self.assertEqual((p, ci, annual, costs), original)

    def test_already_net_gain_is_not_reduced_twice(self):
        p, ci, annual, costs = self.inputs()
        annual['capital_events'][0]['adjusted_gain'] = '4993'
        costs['trades'][0]['tax_cost_convention'] = 'already_net'
        result = self.engine.calculate_portfolio_scenario_v1(p, ci, annual, costs)
        self.assertEqual(D(result['annual_federal']['bounded_federal_tax']), D('4419.16'))
        self.assertEqual(result['fee_adjustments'], [])

    def test_unknown_bases_qualification_or_identity_refused(self):
        for field in ('wash', 'niit', 'eligible', 'price', 'owner', 'account', 'event', 'unlinked'):
            p, ci, annual, costs = self.inputs()
            if field == 'wash': costs['tax_reconciliation']['wash_after_costs'] = None
            if field == 'niit': costs['tax_reconciliation']['niit_bases_after_costs'] = None
            if field == 'eligible': costs['trades'][0]['tax_eligible'] = None
            if field == 'price': costs['trades'][0]['quote_basis'] = 'midpoint'
            if field == 'owner': annual['capital_events'][0]['owner_id'] = 'other-owner'
            if field == 'account': annual['capital_events'][0]['account_id'] = 'other-account'
            if field == 'event': costs['trades'][0]['capital_event_id'] = 'wrong'
            if field == 'unlinked': costs['trades'][0].pop('capital_event_id')
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.engine.calculate_portfolio_scenario_v1(p, ci, annual, costs)
