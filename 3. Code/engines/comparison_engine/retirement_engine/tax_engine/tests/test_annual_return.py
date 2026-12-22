"""Full annual federal assembly: every computed tax, in Form 1040 order.

The assembly's whole job is to put each tax on the correct side of the
nonrefundable credits and to refuse a total when a component did not resolve.
These tests pin both, because both fail silently: a tax in the wrong slot still
produces a plausible-looking return, and a component read as zero is
indistinguishable from a tax that was never computed.
"""
from decimal import Decimal as D
import json
import unittest

from annual_tax.annual_return import calculate_annual_return_v1, AnnualReturnError
from annual_tax.engine import AnnualTaxEngine

STANDARD_DEDUCTION_2026_SINGLE = D('16100')


def annual_facts(engine, **over):
    facts = {
        'schema_version': 'annual_federal_facts', 'event_year': 2026,
        'selected_policy_id': engine.policy.selected_federal_bundle.identity,
        'return_scope_id': 'E2E', 'filing_status': 'single',
        'coverage': {'start_date': '2026-01-01', 'end_date': '2026-12-31',
                     'owners': ['primary'], 'accounts': ['A1'],
                     'income_sources': ['all'], 'complete': True, 'source_id': 'cov'},
        'wash_status': {'final': True, 'pending': False, 'coverage_start': '2026-01-01',
                        'coverage_end': '2027-01-30', 'source_id': 'wash'},
        'capital_events': [],
        'prior_carryovers': {'short': '0', 'long': '0', 'source_id': 'carry'},
        'income': {'noncapital_income': '150000', 'adjustments': '0',
                   'qualified_dividends': '0', 'scope_supported': True, 'source_id': 'inc'},
        'deduction': {'method': 'basic_standard', 'eligible': True,
                      'itemized_amount': None, 'source_id': 'ded'},
        'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True,
                            'source_id': 'tc'},
        'niit': {'applicability': 'not_applicable', 'magi': None,
                 'investment_income': None, 'source_id': 'niit'},
        'credits': {'nonrefundable_eligible': '0', 'source_id': 'cr'},
        'other_taxes': {'pre_credit': '0', 'post_credit_excluding_niit': '0',
                        'complete': True, 'source_id': 'ot'},
    }
    facts.update(over)
    return facts


def self_employment_facts(profit='150000', **over):
    facts = {'schema_version': 'self_employment_tax_facts_v1', 'tax_year': 2026,
             'taxpayer_id': 't1',
             'businesses': [{'business_id': 'b1', 'net_profit_or_loss': profit,
                             'profit_is_net_of_expenses': True, 'subject_to_se_tax': True}],
             'social_security_wages_already_taxed': '0',
             'net_earnings_meet_filing_threshold': True, 'church_employee_income': '0',
             'optional_method_elected': 'none', 'exempt_from_se_tax': False}
    facts.update(over)
    return facts


def early_distribution_facts(base='20000', **over):
    facts = {'schema_version': 'early_distribution_facts_v1', 'tax_year': 2026,
             'return_scope_id': 'E2E',
             'distributions': [{'event_id': 'I1', 'kind': 'ira_distribution',
                                'additional_tax_base': base,
                                'reached_age_59_and_a_half': False,
                                'exception_applies': False}]}
    facts.update(over)
    return facts


def amt_facts(amti='700000', **over):
    facts = {'schema_version': 'alternative_minimum_tax_facts_v1', 'tax_year': 2026,
             'filing_status': 'single', 'alternative_minimum_taxable_income': amti,
             'regular_tax_for_comparison': None, 'amti_complete': True,
             'amt_foreign_tax_credit': None}
    facts.update(over)
    return facts


class BaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_a_return_with_no_component_taxes_is_the_regular_tax(self):
        """150,000 less the 16,100 standard deduction is 133,900 of taxable
        income; the 2026 single schedule gives 24,734.00."""
        result = calculate_annual_return_v1(annual_facts(self.engine), self.engine)
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['total_tax'], '24734.00')
        self.assertEqual(result['regular_tax_first_pass'], '24734.00')
        self.assertEqual(result['components'], {})

    def test_an_absent_component_contributes_nothing(self):
        plain = calculate_annual_return_v1(annual_facts(self.engine), self.engine)
        self.assertEqual(plain['other_taxes_pre_credit'], D('0'))
        self.assertEqual(plain['other_taxes_post_credit_excluding_niit'], D('0'))

    def test_a_record_that_is_not_annual_facts_is_rejected(self):
        for facts in ({}, {'schema_version': 'something_else'}, [], 'facts'):
            with self.subTest(facts=facts):
                with self.assertRaises(AnnualReturnError):
                    calculate_annual_return_v1(facts, self.engine)


class AdjustedGrossIncomeTests(unittest.TestCase):
    """AGI is the hinge: the deduction, every phase-out and the capital loss
    limit all key off it, so an error here moves every figure downstream.

    AGI = noncapital income - above-the-line adjustments + capital income,
    where capital income is the net gain, or minus the *allowed* loss deduction
    when the year is a net loss.
    """

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def agi(self, **over):
        result = self.engine.calculate_annual_federal_v1(annual_facts(self.engine, **over))
        calculation = result.get('calculation') or {}
        return calculation.get('adjusted_gross_income'), calculation.get('taxable_income')

    def events(self, *pairs):
        return [{'event_id': f'e{i}', 'scope_id': 'E2E', 'owner_id': 'primary',
                 'account_id': 'A1', 'date': '2026-06-01', 'character': character,
                 'adjusted_gain': amount, 'source_id': f's{i}'}
                for i, (character, amount) in enumerate(pairs)]

    def test_wages_alone_are_the_whole_agi(self):
        self.assertEqual(self.agi(), ('150000', '133900'))

    def test_above_the_line_adjustments_reduce_agi(self):
        agi, taxable = self.agi(income={'noncapital_income': '150000', 'adjustments': '10000',
                                        'qualified_dividends': '0', 'scope_supported': True,
                                        'source_id': 'inc'})
        self.assertEqual((agi, taxable), ('140000', '123900'))

    def test_a_net_capital_gain_raises_agi(self):
        self.assertEqual(self.agi(capital_events=self.events(('long_term', '20000')))[0],
                         '170000')

    def test_a_net_capital_loss_is_capped_at_the_sourced_limit(self):
        """A 10,000 loss cannot reduce AGI by more than the 3,000 the Schedule
        D limit allows; the rest is a carryover, not an AGI reduction."""
        self.assertEqual(self.agi(capital_events=self.events(('short_term', '-10000')))[0],
                         '147000')

    def test_the_loss_cap_follows_the_filing_status(self):
        """Married filing separately is limited to 1,500, not 3,000. Using one
        limit for every status would overstate the deduction by 1,500."""
        agi, _ = self.agi(filing_status='mfs',
                          capital_events=self.events(('short_term', '-10000')))
        self.assertEqual(agi, '148500')

    def test_a_loss_below_the_cap_is_allowed_in_full(self):
        self.assertEqual(self.agi(capital_events=self.events(('short_term', '-1000')))[0],
                         '149000')

    def test_gains_and_losses_net_before_the_cap_applies(self):
        """5,000 of gain against 9,000 of loss is a 4,000 net loss, and only
        then is the 3,000 limit reached."""
        self.assertEqual(
            self.agi(capital_events=self.events(('long_term', '5000'),
                                                ('short_term', '-9000')))[0], '147000')

    def test_a_long_term_gain_is_taxed_at_the_preferential_rate(self):
        """Proof the gain reached AGI as a *preferential* amount: 20,000 of
        long-term gain adds exactly 3,000 of tax, which is 15%, not the 24%
        ordinary rate that applies at this income."""
        plain = self.engine.calculate_annual_federal_v1(annual_facts(self.engine))
        with_gain = self.engine.calculate_annual_federal_v1(
            annual_facts(self.engine, capital_events=self.events(('long_term', '20000'))))
        self.assertEqual(D(with_gain['bounded_federal_tax']) - D(plain['bounded_federal_tax']),
                         D('3000.00'))

    def test_the_self_employment_deduction_reaches_agi_through_the_assembly(self):
        """The half-deduction is an above-the-line adjustment, so it must move
        AGI itself, not merely appear as a reported figure."""
        result = calculate_annual_return_v1(
            {**annual_facts(self.engine), 'self_employment': self_employment_facts()},
            self.engine)
        calculation = result['federal_return']['calculation']
        # 150,000 less the 10,597.1625 deductible half.
        self.assertEqual(calculation['adjusted_gross_income'], '139402.83750000')
        self.assertEqual(calculation['taxable_income'], '123302.83750000')


class SelfEmploymentAssemblyTests(unittest.TestCase):
    """The tax goes after credits; its half goes above the line."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.result = calculate_annual_return_v1(
            {**annual_facts(cls.engine), 'self_employment': self_employment_facts()},
            cls.engine)

    def test_the_tax_and_its_deduction_are_both_applied(self):
        # 150,000 x 0.9235 = 138,525 net earnings.
        # 138,525 x 0.124 = 17,177.10 old age; x 0.029 = 4,017.225 Medicare.
        # Self-employment tax 21,194.325; half of it, 10,597.1625, is deducted.
        component = self.result['components']['self_employment_tax']
        self.assertEqual(component['self_employment_tax'], D('21194.3250000'))
        self.assertEqual(self.result['self_employment_deduction'], D('10597.16250000'))

    def test_the_deduction_actually_reduces_the_regular_tax(self):
        """A deduction recorded but not applied is the failure mode here, and
        it overstates the return by the deduction times the marginal rate."""
        without = calculate_annual_return_v1(annual_facts(self.engine), self.engine)
        self.assertLess(D(self.result['regular_tax_first_pass']),
                        D(without['regular_tax_first_pass']))
        self.assertEqual(self.result['regular_tax_first_pass'], '22190.6810000000')

    def test_the_tax_lands_in_the_post_credit_slot(self):
        """Schedule 2 Part II: nonrefundable credits cannot reach it."""
        self.assertEqual(self.result['other_taxes_post_credit_excluding_niit'],
                         D('21194.3250000'))
        self.assertEqual(self.result['other_taxes_pre_credit'], D('0'))
        self.assertEqual(self.result['placement']['self_employment_tax'], 'post_credit')

    def test_the_total_is_the_regular_tax_plus_the_self_employment_tax(self):
        # 22,190.681 + 21,194.325 = 43,385.006
        self.assertEqual(self.result['total_tax'], '43385.0060000000')

    def test_a_credit_cannot_absorb_the_self_employment_tax(self):
        """If the tax were in the pre-credit slot a credit would eat it."""
        with_credit = calculate_annual_return_v1(
            {**annual_facts(self.engine,
                            credits={'nonrefundable_eligible': '1000', 'source_id': 'cr'}),
             'self_employment': self_employment_facts()}, self.engine)
        self.assertEqual(D(self.result['total_tax']) - D(with_credit['total_tax']), D('1000'))
        self.assertEqual(with_credit['other_taxes_post_credit_excluding_niit'],
                         D('21194.3250000'))


class EarlyDistributionAssemblyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_the_additional_tax_stacks_after_credits(self):
        """10% of a 20,000 includible base is 2,000, added to 24,734.00."""
        result = calculate_annual_return_v1(
            {**annual_facts(self.engine), 'early_distributions': early_distribution_facts()},
            self.engine)
        self.assertEqual(
            result['components']['early_distribution_additional_tax']['total_additional_tax'],
            D('2000.0'))
        self.assertEqual(result['total_tax'], '26734.00')
        self.assertEqual(result['placement']['early_distribution_additional_tax'], 'post_credit')

    def test_an_unresolved_distribution_blocks_the_total(self):
        """A caller who has not established whether an exception applies gets
        no total, rather than a total that quietly assumed none did."""
        unresolved = early_distribution_facts()
        unresolved['distributions'][0].pop('exception_applies')
        result = calculate_annual_return_v1(
            {**annual_facts(self.engine), 'early_distributions': unresolved}, self.engine)
        self.assertIsNone(result['total_tax'])
        self.assertEqual(result['status'], 'needs_input')
        self.assertIn('early_distribution_additional_tax_unresolved', result['issues'])


class AlternativeMinimumTaxAssemblyTests(unittest.TestCase):
    """The AMT is Schedule 2 Part I, so credits DO reduce it."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.facts = annual_facts(
            cls.engine,
            income={'noncapital_income': '300000', 'adjustments': '0',
                    'qualified_dividends': '0', 'scope_supported': True, 'source_id': 'inc'},
            credits={'nonrefundable_eligible': '5000', 'source_id': 'cr'})
        cls.result = calculate_annual_return_v1(
            {**cls.facts, 'alternative_minimum_tax': amt_facts()}, cls.engine)

    def test_the_regular_tax_is_computed_first_and_fed_to_the_amt(self):
        """The AMT is measured against a regular tax that is not known until
        the return has been computed once, so the assembly runs two passes."""
        component = self.result['components']['alternative_minimum_tax']
        self.assertEqual(self.result['regular_tax_first_pass'], '68134.25')
        self.assertEqual(component['regular_tax_for_comparison'], D('68134.25'))
        # AMTI 700,000 is past the 680,200 complete phase-out, so no exemption.
        self.assertEqual(component['exemption'], D('0'))
        # 244,500 x 26% + 455,500 x 28% = 63,570 + 127,540 = 191,110
        self.assertEqual(component['tentative_minimum_tax'], D('191110.000'))
        # 191,110 - 68,134.25 = 122,975.75
        self.assertEqual(component['alternative_minimum_tax'], D('122975.750'))

    def test_the_amt_lands_in_the_pre_credit_slot(self):
        self.assertEqual(self.result['other_taxes_pre_credit'], D('122975.750'))
        self.assertEqual(self.result['other_taxes_post_credit_excluding_niit'], D('0'))
        self.assertEqual(self.result['placement']['alternative_minimum_tax'], 'pre_credit')

    def test_when_the_amt_applies_the_total_is_the_tentative_minimum_less_credits(self):
        """The defining property of the AMT: the taxpayer pays the tentative
        minimum tax. 191,110 - 5,000 of credits = 186,110. If the AMT had been
        placed after credits the total would be 191,110 and the credits would
        have been wasted against a tax they are entitled to offset."""
        self.assertEqual(self.result['total_tax'], '186110.000')

    def test_no_amt_where_the_regular_tax_already_exceeds_the_tentative_minimum(self):
        rich = annual_facts(
            self.engine,
            income={'noncapital_income': '700000', 'adjustments': '0',
                    'qualified_dividends': '0', 'scope_supported': True, 'source_id': 'inc'},
            credits={'nonrefundable_eligible': '5000', 'source_id': 'cr'})
        result = calculate_annual_return_v1({**rich, 'alternative_minimum_tax': amt_facts()},
                                            self.engine)
        self.assertEqual(result['components']['alternative_minimum_tax']['alternative_minimum_tax'],
                         D('0'))
        self.assertEqual(result['other_taxes_pre_credit'], D('0'))
        self.assertEqual(result['total_tax'], '204000.25')

    def test_an_unattested_amti_blocks_the_total(self):
        result = calculate_annual_return_v1(
            {**self.facts, 'alternative_minimum_tax': amt_facts(amti_complete=False)},
            self.engine)
        self.assertIsNone(result['total_tax'])
        self.assertIn('alternative_minimum_tax_unresolved', result['issues'])


class SeppRecaptureAssemblyTests(unittest.TestCase):
    """The recapture is computable; its statutory interest is not sourced."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.facts = {
            'schema_version': 'sepp_recapture_facts_v1', 'tax_year': 2026,
            'return_scope_id': 'E2E',
            'series': {'series_id': 'sepp-1', 'plan_kind': 'ira',
                       'modification_reason': 'other',
                       'sheltered_payments': ['12000', '12000', '12000'],
                       'first_payment_date': '2024-03-01',
                       'modification_date': '2026-09-01', 'birth_date': '1975-04-10'}}
        cls.result = calculate_annual_return_v1(
            {**annual_facts(cls.engine), 'sepp_recapture': cls.facts}, cls.engine)

    def test_the_recapture_is_computed_and_added_after_credits(self):
        # Three sheltered payments of 12,000 are 36,000; at 10% that is 3,600,
        # added to the 24,734.00 regular tax.
        component = self.result['components']['sepp_modification_recapture']
        self.assertEqual(component['sheltered_payments_total'], D('36000'))
        self.assertEqual(component['recapture_tax'], D('3600.0'))
        self.assertEqual(self.result['other_taxes_post_credit_excluding_niit'], D('3600.0'))
        self.assertEqual(self.result['total_tax'], '28334.00')

    def test_the_missing_interest_is_disclosed_rather_than_blocking(self):
        """Section 72(t)(4) charges the deferred tax plus interest, and the
        section 6621 rate is not in the tables. Refusing the whole return over
        one unsourced rate would be heavy-handed; dropping the interest
        silently would understate the total. So it is named instead."""
        self.assertEqual(self.result['status'], 'provisional')
        self.assertIn('sepp_recapture_interest_excluded_from_total', self.result['issues'])
        self.assertIn('interest on the SEPP modification recapture',
                      self.result['total_tax_excludes'])
        self.assertIsNone(
            self.result['components']['sepp_modification_recapture']['recapture_interest'])

    def test_a_disclosure_is_not_treated_as_a_blocker(self):
        """A regression guard: an earlier version appended the interest notice
        to the blocking issues, which nulled an otherwise complete total."""
        self.assertIsNotNone(self.result['total_tax'])

    def test_an_unresolved_series_still_blocks_the_total(self):
        broken = {**self.facts, 'series': {**self.facts['series'],
                                           'sheltered_payments': None,
                                           'sheltered_payments_total': None}}
        result = calculate_annual_return_v1(
            {**annual_facts(self.engine), 'sepp_recapture': broken}, self.engine)
        self.assertIsNone(result['total_tax'])
        self.assertEqual(result['status'], 'needs_input')
        self.assertIn('sepp_modification_recapture_unresolved', result['issues'])


class CombinedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.facts = annual_facts(
            cls.engine,
            income={'noncapital_income': '300000', 'adjustments': '0',
                    'qualified_dividends': '0', 'scope_supported': True, 'source_id': 'inc'},
            credits={'nonrefundable_eligible': '5000', 'source_id': 'cr'})
        cls.result = calculate_annual_return_v1(
            {**cls.facts, 'self_employment': self_employment_facts(),
             'early_distributions': early_distribution_facts(),
             'alternative_minimum_tax': amt_facts()}, cls.engine)

    def test_every_component_is_computed_and_reported(self):
        self.assertEqual(sorted(self.result['components']),
                         ['alternative_minimum_tax', 'early_distribution_additional_tax',
                          'self_employment_tax'])
        self.assertEqual(self.result['status'], 'provisional')

    def test_the_components_interact_in_the_right_order(self):
        """The self-employment deduction lowers the regular tax, which raises
        the AMT by the same amount, because the AMT is the excess of a fixed
        tentative minimum over that regular tax. The two must net out."""
        amt = D(self.result['components']['alternative_minimum_tax']['alternative_minimum_tax'])
        regular = D(self.result['regular_tax_first_pass'])
        self.assertEqual(regular + amt, D('191110.000'))

    def test_the_total_adds_every_part_exactly_once(self):
        # regular + AMT = 191,110 (tentative minimum); less 5,000 credits;
        # plus self-employment 21,194.325 and section 72(t) 2,000 after credits.
        # 186,110 + 23,194.325 = 209,304.325
        self.assertEqual(self.result['other_taxes_post_credit_excluding_niit'],
                         D('23194.3250000'))
        self.assertEqual(self.result['total_tax'], '209304.3250000000')

    def test_one_unresolved_component_blocks_the_whole_total(self):
        """Reading an unresolved component as zero is the defect this package
        found in the section 72(t) tax, which had a base and no rate applied."""
        broken = self_employment_facts()
        broken['businesses'][0]['profit_is_net_of_expenses'] = None
        result = calculate_annual_return_v1(
            {**self.facts, 'self_employment': broken}, self.engine)
        self.assertIsNone(result['total_tax'])
        self.assertEqual(result['status'], 'needs_input')
        self.assertIn('self_employment_tax_unresolved', result['issues'])

    def test_the_result_serializes(self):
        json.dumps(self.result, default=str)
        self.assertIsInstance(self.result['total_tax'], str)


if __name__ == '__main__':
    unittest.main()
