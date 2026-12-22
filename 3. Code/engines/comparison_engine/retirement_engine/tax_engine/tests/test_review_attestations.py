"""H1, H2, M2, M6 from the independent review: attestations that contradict facts the engine holds, hidden refusal reasons, and uncaught
exceptions. Owners: Person 2 (annual_federal_v1.py, federal_taxes/amt.py, annual_return.py), Person 3 (event_adapter.py).
Expected values were worked by hand from the 2026 tables before the fixes were written.
"""
import copy
import unittest
from decimal import Decimal as D

from annual_tax.annual_return import calculate_annual_return_v1
from annual_tax.engine import AnnualTaxEngine
from tests.test_review_fixes import Base, buy, hh, lot, sale
from tests.test_review_senior import annual_facts


class NiitAttestation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def facts(self, income, qd='0', niit='not_applicable', **kw):
        f = annual_facts(self.engine, 'single', income)
        f['income']['qualified_dividends'] = qd
        f['niit'] = {'applicability': niit, 'magi': None, 'investment_income': None, 'source_id': 'n'}
        f.update(kw)
        return f

    def test_not_applicable_is_refused_when_agi_is_over_the_threshold_and_known_investment_income_exists(self):
        # AGI 250,000 (200,000 threshold) with 5,000 of qualified dividends the engine itself holds: NIIT would be 3.8% x min(5,000, 50,000) = 190
        r = self.engine.calculate_annual_federal_v1(self.facts('250000', qd='5000'))
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('niit_not_applicable_contradicts_agi_over_threshold', r['issues'])
        self.assertIsNone(r['bounded_federal_tax'])

    def test_a_long_term_gain_in_the_events_counts_as_known_investment_income(self):
        ev = [{'event_id': 'e', 'scope_id': 'r', 'owner_id': 'primary', 'account_id': 'A1', 'date': '2026-06-01', 'character': 'long_term',
               'adjusted_gain': '100000', 'source_id': 's'}]
        r = self.engine.calculate_annual_federal_v1(self.facts('150000', capital_events=ev))
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('niit_not_applicable_contradicts_agi_over_threshold', r['issues'])
        self.assertIsNotNone(r['capital'])                      # the capital result is kept for diagnosis

    def test_over_the_threshold_without_known_investment_income_is_a_visible_non_blocking_issue(self):
        r = self.engine.calculate_annual_federal_v1(self.facts('250000'))
        self.assertEqual(r['status'], 'provisional')
        self.assertIn('niit_attested_not_applicable_agi_above_threshold', r['issues'])

    def test_at_or_below_the_threshold_nothing_is_said(self):
        for income in ('199999', '200000'):
            r = self.engine.calculate_annual_federal_v1(self.facts(income, qd='5000'))
            self.assertEqual(r['status'], 'provisional')
            self.assertNotIn('niit_not_applicable_contradicts_agi_over_threshold', r['issues'])
            self.assertNotIn('niit_attested_not_applicable_agi_above_threshold', r['issues'])

    def test_applies_is_untouched(self):
        f = self.facts('250000', qd='5000', niit='applies')
        f['niit'].update(magi='250000', investment_income='5000')
        r = self.engine.calculate_annual_federal_v1(f)
        self.assertEqual(r['status'], 'provisional')
        self.assertEqual(D(r['calculation']['niit']), 190)        # 3.8% x min(5,000, 250,000 - 200,000)


class NiitThroughTheEventPath(Base):
    def test_a_sale_that_pushes_agi_over_the_threshold_with_not_applicable_is_refused(self):
        r = self.run_year([lot('G', 'GGG', 100, 1000, '2020-01-01')], [sale('s', 'GGG', 100, 101000, '2026-06-01')], noncap='150000')
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('niit_not_applicable_contradicts_agi_over_threshold', [i['code'] for i in r['issues']])


class AmtWithPreferentialIncome(unittest.TestCase):
    """The tables carry no Form 6251 Part III / section 55(b)(3) rule, so AMT with gains is refused instead of being taxed 26/28%."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def amt_facts(self, amti, regular, preferential='absent'):
        f = {'schema_version': 'alternative_minimum_tax_facts_v1', 'tax_year': 2026, 'filing_status': 'single',
             'alternative_minimum_taxable_income': amti, 'regular_tax_for_comparison': regular, 'amti_complete': True,
             'amt_foreign_tax_credit': None}
        if preferential != 'absent':
            f['preferential_income_in_amti'] = preferential
        return f

    def test_ordinary_only_amti_is_unchanged(self):
        # 700,000 AMTI, no exemption left, regular tax 68,134.25: 26% x 244,500 + 28% x 455,500 = 191,110; AMT 122,975.75
        r = self.engine.calculate_alternative_minimum_tax_v1(self.amt_facts('700000', '68134.25', '0'))
        self.assertEqual(r['status'], 'provisional')
        self.assertEqual(D(r['alternative_minimum_tax']), D('122975.75'))

    def test_positive_preferential_income_is_unsupported_and_null(self):
        r = self.engine.calculate_alternative_minimum_tax_v1(self.amt_facts('400000', '58170', '300000'))
        self.assertEqual(r['status'], 'unsupported')
        self.assertIsNone(r['alternative_minimum_tax'])
        self.assertIn('amt_preferential_income_rules_not_in_tables', r['issues'])

    def test_a_standalone_call_that_does_not_say_gets_a_named_issue(self):
        r = self.engine.calculate_alternative_minimum_tax_v1(self.amt_facts('700000', '68134.25'))
        self.assertIn('amti_preferential_income_not_declared', r['issues'])

    def test_the_assembly_passes_its_own_first_pass_preferential_income(self):
        f = annual_facts(self.engine, 'single', '700000')
        f['income']['qualified_dividends'] = '600000'
        f['niit'] = {'applicability': 'applies', 'magi': '700000', 'investment_income': '600000', 'source_id': 'n'}
        amt = self.amt_facts('700000', None)
        amt['regular_tax_for_comparison'] = None
        r = calculate_annual_return_v1({**f, 'alternative_minimum_tax': amt}, self.engine)
        self.assertIsNone(r['total_tax'])
        self.assertEqual(r['components']['alternative_minimum_tax']['status'], 'unsupported')

    def test_the_assembly_is_unchanged_without_preferential_income(self):
        f = annual_facts(self.engine, 'single', '300000')
        f['credits']['nonrefundable_eligible'] = '5000'
        amt = self.amt_facts('700000', None)
        amt['regular_tax_for_comparison'] = None
        r = calculate_annual_return_v1({**f, 'alternative_minimum_tax': amt}, self.engine)
        self.assertEqual(D(r['total_tax']), 186110)             # the demo's hand-worked figure: 191,110 - 5,000


class RefusalReasonsAreVisible(Base):
    """M2: a refusal's reason must be in the top-level issues, not only inside annual_federal."""

    def test_wash_coverage_refusal_reaches_the_top_level(self):
        r = self.run_year([lot('L', 'SSS', 100, 10000, '2025-01-01')], [sale('s', 'SSS', 100, 5000, '2026-12-20')],
                          wash_status={'coverage_start': '2026-01-01', 'coverage_end': '2026-12-31', 'source_id': 'w'})
        self.assertEqual(r['status'], 'needs_input')
        blocking = [i['code'] for i in r['issues'] if i['blocking']]
        self.assertIn('wash_sale_window_coverage_incomplete', blocking)


class EarlyDistributionAndAnnuityAreLoud(Base):
    def household_with_accounts(self):
        h = hh(self.engine)
        h['coverage']['accounts'] = ['acct-a', 'IRA', 'ANN']
        return h

    def run_events(self, events):
        from annual_tax.event_adapter import context_for_engine, run_annual_federal
        ctx = context_for_engine(self.engine, 2026, law_year=2026, dollar_basis='nominal_usd')
        return run_annual_federal({'lots': []}, events, ctx, self.household_with_accounts(), self.engine)

    def test_an_ira_withdrawal_says_the_additional_tax_is_not_computed_here(self):
        ev = {'event_id': 'i', 'event_type': 'ira_distribution', 'owner_id': 'owner-a', 'account_id': 'IRA', 'effective_date': '2026-06-01',
              'distributions': '20000', 'conversions': '0', 'year_end_value': '80000', 'basis': '0'}
        r = self.run_events([ev])
        self.assertEqual(r['status'], 'provisional')
        self.assertIn('early_distribution_additional_tax_not_computed', [i['code'] for i in r['issues']])

    def test_an_annuity_event_says_section_72q_is_not_computed_here(self):
        ev = {'event_id': 'a', 'event_type': 'annuity_surrender', 'owner_id': 'owner-a', 'account_id': 'ANN', 'effective_date': '2026-06-01',
              'amount_received': '200000', 'investment_in_contract_before': '150000'}
        r = self.run_events([ev])
        self.assertIn('annuity_additional_tax_72q_not_computed', [i['code'] for i in r['issues']])

    def test_a_direct_1035_exchange_has_nothing_to_add_a_tax_to(self):
        ev = {'event_id': 'x', 'event_type': 'annuity_exchange', 'owner_id': 'owner-a', 'account_id': 'ANN', 'effective_date': '2026-05-01',
              'to_account_id': 'ANN2', 'investment_in_contract_before': '150000', 'direct_exchange': True, 'partial': False}
        h_accounts = ['acct-a', 'IRA', 'ANN', 'ANN2']
        from annual_tax.event_adapter import context_for_engine, run_annual_federal
        hh_ = hh(self.engine)
        hh_['coverage']['accounts'] = h_accounts
        ctx = context_for_engine(self.engine, 2026, law_year=2026, dollar_basis='nominal_usd')
        r = run_annual_federal({'lots': []}, [ev], ctx, hh_, self.engine)
        self.assertEqual(r['status'], 'provisional')
        self.assertNotIn('annuity_additional_tax_72q_not_computed', [i['code'] for i in r['issues']])

    def test_a_sale_only_year_gets_neither(self):
        r = self.run_year([lot('G', 'GGG', 100, 1000, '2020-01-01')], [sale('s', 'GGG', 100, 2000, '2026-06-01')])
        codes = [i['code'] for i in r['issues']]
        self.assertNotIn('early_distribution_additional_tax_not_computed', codes)
        self.assertNotIn('annuity_additional_tax_72q_not_computed', codes)


class MalformedMoneyIsRefusedNotRaised(Base):
    def test_bool_and_comma_income_are_structured_refusals(self):
        for bad in (True, '100,000', '1e', ' ', '--5'):
            with self.subTest(bad=bad):
                from annual_tax.event_adapter import context_for_engine, run_annual_federal
                ctx = context_for_engine(self.engine, 2026, law_year=2026, dollar_basis='nominal_usd')
                h = hh(self.engine)
                h['income']['noncapital_income'] = bad
                r = run_annual_federal({'lots': []}, [], ctx, h, self.engine)
                self.assertEqual(r['status'], 'needs_input')
                self.assertTrue([i for i in r['issues'] if i['blocking']])


if __name__ == '__main__':
    unittest.main()
