"""Boundary/helper tests only, not invented complete client records.

Source: supplied tables/federal_facts.csv ordinary_brackets.*, standard_deduction;
CAP-01 L-B0025 netting and loss rules; B0438 QDCG worksheet. Small deltas are
constructed boundary values permitted by the task. No outside tax expected values.
"""
from __future__ import annotations
import copy
import os
from pathlib import Path
import unittest

from annual_tax.core import Component, Context, D
from annual_tax.federal import (FILING, PolicyGap, assemble_income, bracket_tax,
                                calculate, net_capital, ordinary_schedule,
                                parameter, preferential_tax)
from annual_tax.policy import Policy

SOURCE = Path(__file__).resolve().parents[1]


class FederalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = Policy(SOURCE / 'TAX_DATA_STANDARD')

    def test_all_filing_status_schedules_first_boundary(self):
        for filing in FILING.values():
            with self.subTest(filing=filing):
                schedule = ordinary_schedule(self.policy, filing)
                first, rate = schedule[0]
                # Exact expectation: supplied first upper times supplied first rate.
                self.assertEqual(bracket_tax(first, schedule), first * rate)
                self.assertEqual(bracket_tax(first + D(1), schedule), first * rate + schedule[1][1])

    def test_each_schedule_boundary_integrates_preceding_bands(self):
        for filing in FILING.values():
            schedule = ordinary_schedule(self.policy, filing)
            expected, previous = D(0), D(0)
            for upper, rate in schedule:
                if upper is None:
                    continue
                expected += (upper - previous) * rate
                self.assertEqual(bracket_tax(upper, schedule), expected)
                previous = upper

    def test_zero_schedule_tax(self):
        self.assertEqual(bracket_tax(D(0), ordinary_schedule(self.policy, 'single')), D(0))

    def test_negative_taxable_rejected(self):
        with self.assertRaises(ValueError):
            bracket_tax(D(-1), ordinary_schedule(self.policy, 'single'))

    def test_missing_bracket_does_not_guess(self):
        policy = copy.copy(self.policy)
        policy.rows = [r for r in policy.rows if r['fact_id'] != 'T-parameters-4..1.0-ordinary_brackets.rate']
        with self.assertRaises(PolicyGap):
            ordinary_schedule(policy, 'single')

    def test_conflicting_bracket_does_not_choose_first(self):
        policy = copy.copy(self.policy)
        row = dict(next(r for r in policy.rows if r['fact_id'] == 'T-parameters-4..1.0-ordinary_brackets.rate'))
        row['value_std'] = str(D(row['value_std']) + D('.01'))
        policy.rows = policy.rows + [row]
        with self.assertRaises(PolicyGap):
            ordinary_schedule(policy, 'single')

    def test_standard_deduction_agreeing_aliases_trace_sources(self):
        result = Component()
        value = parameter(self.policy, result, ['standard_deduction', 'standard_deduction_single'], 'single', 'usd')
        row = next(r for r in self.policy.rows if r['fact_id'] == 'L-B0403-V00001')
        self.assertEqual(value, D(row['value_std']))
        self.assertIn(row['fact_id'], [x['policy']['fact_id'] for x in result.trace])
        self.assertTrue(any(x['code'] == 'tax_team_not_independently_verified' for x in result.assumptions))

    def test_parameter_conflict_is_explicit(self):
        policy = copy.copy(self.policy)
        row = dict(next(r for r in policy.rows if r['fact_id'] == 'L-B0403-V00001'))
        row['value_std'] = str(D(row['value_std']) + D(1))
        policy.rows = policy.rows + [row]
        with self.assertRaises(PolicyGap):
            parameter(policy, Component(), ['standard_deduction_single'], 'single', 'usd')

    def test_capital_stack_crosses_zero_rate_boundary(self):
        result = Component()
        low = parameter(self.policy, result, ['ltcg_zero_rate_max_taxable_income'], 'single', 'usd')
        high = parameter(self.policy, result, ['ltcg_fifteen_rate_max_taxable_income'], 'single', 'usd')
        rates = [parameter(self.policy, result, [name], 'not_applicable', 'fraction') for name in
                 ['qdcg_worksheet_line9_rate','qdcg_worksheet_line18_rate','qdcg_worksheet_line21_rate']]
        stack = preferential_tax(low - D(1), D(2), low, high, *rates)
        self.assertEqual(stack['zero_rate_amount'], D(1))
        self.assertEqual(stack['fifteen_rate_amount'], D(1))
        self.assertEqual(stack['twenty_rate_amount'], D(0))
        self.assertEqual(stack['tax'], rates[0] + rates[1])
        self.assertTrue(any(x['source_year'] == '2025' for x in result.assumptions if x['code'] == 'earlier_policy'))

    def test_capital_stack_crosses_fifteen_rate_boundary(self):
        result = Component()
        low = parameter(self.policy, result, ['ltcg_zero_rate_max_taxable_income'], 'single', 'usd')
        high = parameter(self.policy, result, ['ltcg_fifteen_rate_max_taxable_income'], 'single', 'usd')
        rates = [parameter(self.policy, result, [name], 'not_applicable', 'fraction') for name in
                 ['qdcg_worksheet_line9_rate','qdcg_worksheet_line18_rate','qdcg_worksheet_line21_rate']]
        stack = preferential_tax(high - D(1), D(2), low, high, *rates)
        self.assertEqual(stack['fifteen_rate_amount'], D(1))
        self.assertEqual(stack['twenty_rate_amount'], D(1))
        self.assertEqual(stack['tax'], rates[1] + rates[2])

    def test_capital_netting_opposite_character(self):
        # L-B0025-V00018/V00025; delta around supplied single loss limit.
        limit = parameter(self.policy, Component(), ['capital_loss_deduction_limit'], 'single', 'usd')
        result = net_capital(-limit, limit + D(1), limit)
        self.assertEqual(result['preferential_gain'], D(1))
        self.assertEqual(result['ordinary_gain'], D(0))
        result = net_capital(limit + D(1), -limit, limit)
        self.assertEqual(result['ordinary_gain'], D(1))
        self.assertEqual(result['preferential_gain'], D(0))

    def test_loss_cap_and_unresolved_carryover(self):
        # L-B0025-V00030 for MFS; deduction cannot simply be subtracted to
        # certify next-year losses when adjusted-taxable-income rule is absent.
        limit = parameter(self.policy, Component(), ['capital_loss_deduction_limit'], 'mfs', 'usd')
        result = net_capital(-limit - D(1), D(0), limit)
        self.assertEqual(result['capital_loss_deduction'], limit)
        self.assertIsNone(result['next_year_short_term_carryover'])

    def _fragment(self):
        """Internal validation fragment. Values are schema boundaries, never a sample persona."""
        return {'valuation_date': '2026-11-07', 'unknown_fields': [], 'household': {
            'filing_status': 'single', 'state': 'FL', 'spouse': None, 'primary': {
                # Valuation date is from CI example; birth date is derived at
                # Persona schema's 18-year minimum, not a supplied individual.
                'date_of_birth': '2008-11-07', 'tax_residency_status': 'us_citizen',
                'earned_income': {'annual_gross': 0, 'self_employed': False},
                'contributions': {k: 0 for k in ['traditional_401k','traditional_ira','sep_or_solo_401k','simple_ira','hsa']},
                'social_security': {'annual_benefit_at_claim_age': 0, 'claim_age': 62},
                'can_be_claimed_as_dependent': False, 'is_blind': False}},
            'retirement': {'other_income': []}, 'tax_inputs': {'deduction_method': 'standard',
                'above_the_line_adjustments': 0, 'tax_exempt_interest': 0,
                'capital_loss_carryover_short_term': 0, 'capital_loss_carryover_long_term': 0,
                'suspended_passive_losses': 0, 'nol_carryover': 0}}

    def test_income_zero_distinct_unknown(self):
        p = self._fragment()
        c = Context(p, {}, self.policy)
        self.assertEqual(assemble_income(c).values['represented_income_gross'], D(0))
        p['unknown_fields'] = ['/household/primary/earned_income/annual_gross']
        result = assemble_income(c)
        self.assertIsNone(result.values['represented_income_gross'])
        self.assertIsNone(result.values['ledger'][0]['amount'])

    def test_income_unknown_parent_does_not_become_zero(self):
        p = self._fragment()
        p['unknown_fields'] = ['/household/primary/earned_income']
        result = assemble_income(Context(p, {}, self.policy))
        self.assertIsNone(result.values['represented_income_gross'])

    def test_wealth_and_spending_never_enter_income(self):
        p = self._fragment()
        # Supplied schema boundary money values remain outside income paths.
        p['wealth'] = {'investable_wealth': 32200}
        p['retirement']['income_need'] = {'annual_amount': 32200, 'basis': 'after_tax'}
        result = assemble_income(Context(p, {}, self.policy))
        self.assertEqual(result.values['known_taxable_income_subtotal'], D(0))

    def test_annual_income_not_certified_from_snapshot(self):
        result = assemble_income(Context(self._fragment(), {}, self.policy))
        self.assertIsNone(result.values['agi'])
        self.assertIsNone(result.values['gross_income'])
        self.assertEqual(result.status, 'unsupported')

    def test_represented_regular_calculation_separate_from_annual_total(self):
        p = self._fragment()
        # Derived boundary: standard deduction plus first ordinary bracket cap.
        schedule = ordinary_schedule(self.policy, 'single')
        std = parameter(self.policy, Component(), ['standard_deduction_single'], 'single', 'usd')
        p['household']['primary']['earned_income']['annual_gross'] = std + schedule[0][0]
        ctx = Context(p, {}, self.policy)
        ctx.income = assemble_income(ctx)
        result = calculate(ctx)
        self.assertEqual(result.values['regular_rate_schedule_tax_on_represented_income'], schedule[0][0] * schedule[0][1])
        self.assertIsNone(result.values['federal_total'])
        self.assertIsNone(result.values['agi'])
        self.assertTrue(any(x.code == 'tax_table_not_implemented' for x in result.issues))

    def test_income_unsupported_business_gross_not_profit(self):
        p = self._fragment()
        p['household']['primary']['earned_income'] = {'annual_gross': 1, 'self_employed': True}
        result = assemble_income(Context(p, {}, self.policy))
        self.assertIsNone(result.values['represented_income_agi'])
        self.assertTrue(any(x.code == 'self_employment_gross_not_profit' for x in result.issues))

    def test_unknown_dependent_does_not_allow_standard_deduction(self):
        p = self._fragment()
        p['unknown_fields'] = ['/household/primary/can_be_claimed_as_dependent']
        ctx = Context(p, {}, self.policy)
        ctx.income = assemble_income(ctx)
        result = calculate(ctx)
        self.assertNotIn('regular_rate_schedule_tax_on_represented_income', result.values)

    def test_unknown_deduction_method_does_not_consume_default(self):
        p = self._fragment()
        p['unknown_fields'] = ['/tax_inputs/deduction_method']
        ctx = Context(p, {}, self.policy)
        ctx.income = assemble_income(ctx)
        result = calculate(ctx)
        self.assertNotIn('regular_rate_schedule_tax_on_represented_income', result.values)


if __name__ == '__main__':
    unittest.main()
