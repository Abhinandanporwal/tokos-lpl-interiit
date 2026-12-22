"""Source-derived boundary tests for added federal support, not client records.

Internal fragments inherit the documented schema-boundary construction in
test_federal. NIIT bases here are internal mathematical test bases, never new
external client fields. Expected tax uses the supplied statutory lesser-of
rule and supplied 2026 rate/threshold values.
"""
from __future__ import annotations
import copy
import unittest

from tests import test_federal as original      # package-style, like every other test module; works from any launch directory
from annual_tax.core import Component, Context, D
from annual_tax.federal import (additional_medicare_from_tax_bases, assemble_income,
                                calculate, niit_from_tax_bases, ordinary_schedule,
                                parameter)


class FederalExtensionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        original.FederalTests.setUpClass()
        cls.policy = original.FederalTests.policy

    def fragment(self):
        return original.FederalTests()._fragment()

    def calculation(self, p, events=None):
        ctx = Context(p, {}, self.policy)
        if events is not None:
            ctx.realizations = Component(values={'reported_taxable_events': events})
        ctx.income = assemble_income(ctx)
        return ctx, calculate(ctx)

    def amount(self):
        return parameter(self.policy, Component(), ['standard_deduction_single'], 'single', 'usd')

    def event(self, amount, event_id='boundary:roth_distribution:2026'):
        return {'event_id': event_id, 'event_type': 'caller_reported_roth_distribution',
            'character': 'ordinary', 'amount': amount, 'gross_amount': amount,
            'owner': 'primary', 'account_id': 'boundary', 'jurisdiction': 'FL',
            'input_path': '/portfolio/accounts/0/account_facts/roth/distributions_this_year/taxable_part',
            'provenance': [], 'distribution_ordering_verified': False}

    def test_known_itemized_total_used_once_and_components_not_added(self):
        # PARAMETERS Table 7 and omitted-input decision explicitly say to use
        # existing itemized total. Amount derives from supplied standard parameter.
        p = self.fragment()
        amount = self.amount()
        schedule = ordinary_schedule(self.policy, 'single')
        p['household']['primary']['earned_income']['annual_gross'] = amount + schedule[0][0]
        p['tax_inputs'].update(deduction_method='itemized', itemized_amount=amount,
            itemized_components={'mortgage_interest': amount + D(1)})
        _, result = self.calculation(p)
        self.assertEqual(result.values['caller_itemized_deduction_on_represented_income'], amount)
        self.assertEqual(result.values['regular_rate_schedule_tax_on_represented_income'], schedule[0][0] * schedule[0][1])
        self.assertNotIn('standard_deduction_on_represented_income', result.values)
        self.assertIsNone(result.values['federal_total'])

    def test_unknown_itemized_total_cannot_use_flagged_value(self):
        p = self.fragment()
        p['tax_inputs'].update(deduction_method='itemized', itemized_amount=self.amount())
        p['unknown_fields'] = ['/tax_inputs/itemized_amount']
        _, result = self.calculation(p)
        self.assertNotIn('caller_itemized_deduction_on_represented_income', result.values)

    def test_components_without_total_not_guessed_deductible(self):
        p = self.fragment()
        p['tax_inputs'].update(deduction_method='itemized', itemized_amount=None,
            itemized_components={'mortgage_interest': self.amount()})
        _, result = self.calculation(p)
        self.assertNotIn('regular_rate_schedule_tax_on_represented_income', result.values)
        self.assertTrue(any(i.code == 'itemized_eligibility_missing' for i in result.issues))

    def test_ira_hsa_use_adjustment_aggregate_not_deposits_again(self):
        p = self.fragment()
        amount = self.amount()
        p['household']['primary']['earned_income']['annual_gross'] = amount * D(2)
        p['household']['primary']['contributions'].update(traditional_ira=amount, hsa=amount)
        p['tax_inputs']['above_the_line_adjustments'] = amount
        ctx, _ = self.calculation(p)
        self.assertEqual(ctx.income.values['represented_income_agi'], amount)
        self.assertFalse(any(i.code == 'contribution_deductibility_unresolved' for i in ctx.income.issues))

    def test_unknown_adjustment_aggregate_still_blocks(self):
        p = self.fragment()
        p['unknown_fields'] = ['/tax_inputs/above_the_line_adjustments']
        ctx, _ = self.calculation(p)
        self.assertIsNone(ctx.income.values['represented_income_agi'])

    def test_plan_gross_wage_exclusion_still_unresolved(self):
        p = self.fragment()
        p['household']['primary']['contributions']['traditional_401k'] = self.amount()
        ctx, _ = self.calculation(p)
        self.assertIsNone(ctx.income.values['represented_income_agi'])

    def test_reported_roth_taxable_part_added_once_not_market_value(self):
        amount = self.amount()
        ctx, _ = self.calculation(self.fragment(), [self.event(amount)])
        self.assertEqual(ctx.income.values['represented_income_gross'], amount)
        row = ctx.income.values['ledger'][-1]
        self.assertEqual(row['character'], 'reported_roth_distribution')
        self.assertEqual(row['event_id'], 'boundary:roth_distribution:2026')
        self.assertEqual(row['account_id'], 'boundary')
        self.assertIsNone(ctx.income.values['agi'])

    def test_reported_roth_unknown_taxable_part_not_zero(self):
        ctx, _ = self.calculation(self.fragment(), [self.event(None)])
        self.assertIsNone(ctx.income.values['represented_income_gross'])
        self.assertIsNone(ctx.income.values['ledger'][-1]['amount'])

    def test_duplicate_event_identity_withholds_subtotal(self):
        event = self.event(self.amount())
        ctx, _ = self.calculation(self.fragment(), [event, copy.deepcopy(event)])
        self.assertIsNone(ctx.income.values['known_taxable_income_subtotal'])
        self.assertEqual(len([x for x in ctx.income.values['ledger'] if x.get('event_id')]), 1)

    def test_pension_roth_overlap_cannot_be_double_counted(self):
        p = self.fragment()
        p['retirement']['other_income'] = [{'type': 'pension', 'owner': 'primary',
            'annual_amount': self.amount(), 'start_age': 18, 'end_age': None,
            'taxable_fraction': 1, 'source_state': 'FL'}]
        ctx, _ = self.calculation(p, [self.event(self.amount())])
        self.assertIsNone(ctx.income.values['represented_income_gross'])
        self.assertIsNone(ctx.income.values['known_taxable_income_subtotal'])
        self.assertTrue(any(i.code == 'reported_account_income_overlap' for i in ctx.income.issues))

    def test_unresolved_retirement_report_blocks_represented_tax(self):
        ctx = Context(self.fragment(), {}, self.policy)
        ctx.realizations = Component(values={'reported_taxable_events': [],
            'unresolved_reported_distributions': [{'account_id': 'boundary'}]})
        ctx.income = assemble_income(ctx)
        self.assertIsNone(ctx.income.values['represented_income_agi'])

    def test_zero_nii_receipts_resolve_only_scoped_zero(self):
        _, result = self.calculation(self.fragment())
        self.assertEqual(result.values['niit_on_represented_receipts'], D(0))
        self.assertEqual(result.values['additional_medicare_on_represented_earned_receipts'], D(0))
        self.assertIsNone(result.values['niit'])

    def test_roth_report_excluded_from_represented_nii(self):
        _, result = self.calculation(self.fragment(), [self.event(self.amount())])
        self.assertEqual(result.values['represented_investment_income_before_allocable_deductions'], D(0))
        self.assertEqual(result.values['niit_on_represented_receipts'], D(0))

    def annuity_fragment(self, qualified):
        p = self.fragment()
        p['retirement']['other_income'] = [{'type': 'annuity', 'owner': 'primary',
            'annual_amount': self.amount(), 'start_age': 18, 'end_age': None,
            'taxable_fraction': 1, 'qualified': qualified, 'source_state': 'FL'}]
        return p

    def test_qualified_annuity_excluded_from_represented_nii(self):
        # L-B0434-V00001 excludes distributions from qualified arrangements.
        ctx, result = self.calculation(self.annuity_fragment(True))
        self.assertEqual(ctx.income.values['represented_income_gross'], self.amount())
        self.assertEqual(result.values['represented_investment_income_before_allocable_deductions'], D(0))
        self.assertEqual(result.values['niit_on_represented_receipts'], D(0))

    def test_nonqualified_annuity_included_in_represented_nii(self):
        # L-B0434-V00013 explicitly lists nonqualified annuities.
        _, result = self.calculation(self.annuity_fragment(False))
        self.assertEqual(result.values['represented_investment_income_before_allocable_deductions'], self.amount())
        self.assertIsNone(result.values['niit_on_represented_receipts'])

    def test_unknown_annuity_qualification_withholds_nii_subtotal(self):
        ctx, result = self.calculation(self.annuity_fragment(None))
        self.assertEqual(ctx.income.values['represented_income_gross'], self.amount())
        self.assertIsNone(result.values['represented_investment_income_before_allocable_deductions'])
        self.assertIsNone(result.values['niit_on_represented_receipts'])
        self.assertTrue(any(i.code == 'annuity_niit_qualification_unknown' for i in result.issues))

    def test_flagged_default_annuity_qualification_not_treated_as_known(self):
        p = self.annuity_fragment(True)
        p['unknown_fields'] = ['/retirement/other_income/0/qualified']
        _, result = self.calculation(p)
        self.assertIsNone(result.values['represented_investment_income_before_allocable_deductions'])
        self.assertIsNone(result.values['niit_on_represented_receipts'])

    def test_niit_internal_threshold_and_lesser_of_boundaries(self):
        for filing in ('single', 'mfj', 'mfs', 'hoh', 'qss'):
            threshold = parameter(self.policy, Component(), ['niit_threshold'], filing, 'usd')
            rate = parameter(self.policy, Component(), ['niit_rate'], 'all', 'fraction')
            self.assertEqual(niit_from_tax_bases(threshold, D(1), filing, self.policy).values['tax'], D(0))
            self.assertEqual(niit_from_tax_bases(threshold + D(1), D(2), filing, self.policy).values['tax'], rate)
            self.assertEqual(niit_from_tax_bases(threshold + D(2), D(1), filing, self.policy).values['tax'], rate)

    def test_niit_internal_does_not_allow_negative_or_float_nii(self):
        with self.assertRaises(ValueError):
            niit_from_tax_bases(D(0), D(-1), 'single', self.policy)
        with self.assertRaises(ValueError):
            niit_from_tax_bases(D(0), 0.0, 'single', self.policy)

    def test_additional_medicare_internal_correct_qss_tax(self):
        # B0389-V00001 says QSS 200k, unlike NIIT 250k. Rejected conflicting
        # tax-team row and source preference must remain visible.
        threshold = parameter(self.policy, Component(), ['additional_medicare_threshold'], 'qss', 'usd')
        rate = parameter(self.policy, Component(), ['additional_medicare_rate'], 'all', 'fraction')
        result = additional_medicare_from_tax_bases(threshold, D(1), 'qss', self.policy)
        self.assertEqual(result.values['tax'], rate)
        self.assertEqual(result.status, 'provisional')
        self.assertTrue(any(a['code'] == 'resolved_source_conflict' for a in result.assumptions))

    def test_additional_medicare_internal_combines_bases(self):
        threshold = parameter(self.policy, Component(), ['additional_medicare_threshold'], 'mfj', 'usd')
        result = additional_medicare_from_tax_bases(threshold / D(2), threshold / D(2), 'mfj', self.policy)
        self.assertEqual(result.values['tax'], D(0))
        with self.assertRaises(ValueError):
            additional_medicare_from_tax_bases(D(-1), D(0), 'mfj', self.policy)

    def test_additional_medicare_fallback_dependency_provisional(self):
        threshold = parameter(self.policy, Component(), ['additional_medicare_threshold'], 'single', 'usd')
        result = additional_medicare_from_tax_bases(threshold + D(1), D(0), 'single', self.policy)
        self.assertEqual(result.status, 'provisional')
        self.assertTrue(any(a.get('fact_id') == 'L-B0013-V00052' and a.get('source_year') == '2025' for a in result.assumptions))


if __name__ == '__main__':
    unittest.main()
