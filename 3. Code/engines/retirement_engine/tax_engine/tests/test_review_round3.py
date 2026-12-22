"""Second round of fixes from the review's advisor: actionable NIIT refusals, AMT preferential income uncapped, married-separate with an
itemizing spouse, a qualified-dividend sanity check. Owners: Person 2 (annual_federal_v1.py, annual_return.py), Person 3 (event_adapter.py,
persona_ci_bridge.py). Expected values worked by hand from the 2026 tables."""
import unittest
from decimal import Decimal as D

from annual_tax.annual_return import calculate_annual_return_v1
from annual_tax.engine import AnnualTaxEngine
from annual_tax.persona_ci_bridge import derive_standing_deductions
from tests.test_review_fixes import Base, lot, sale
from tests.test_review_senior import annual_facts
from tests.test_team3_persona_ci_bridge import case


class ActionableNiitRefusal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def facts(self, income, qd='0', niit='not_applicable', **kw):
        f = annual_facts(self.engine, 'single', income)
        f['income']['qualified_dividends'] = qd
        f['niit'] = {'applicability': niit, 'magi': None, 'investment_income': None, 'source_id': 'n'}
        f.update(kw)
        return f

    def test_a_contradicted_attestation_hands_back_the_numbers_to_attest_with(self):
        # AGI 250,000, qualified dividends 5,000 included in it
        r = self.engine.calculate_annual_federal_v1(self.facts('250000', qd='5000'))
        self.assertEqual(r['status'], 'needs_input')
        n = r['niit_inputs']
        self.assertEqual((D(n['adjusted_gross_income']), D(n['niit_threshold']), D(n['known_investment_income'])), (250000, 200000, 5000))

    def test_an_unknown_applicability_also_hands_back_the_numbers(self):
        r = self.engine.calculate_annual_federal_v1(self.facts('250000', qd='5000', niit='unknown'))
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('niit_applicability_unknown', r['issues'])
        self.assertEqual(D(r['niit_inputs']['adjusted_gross_income']), 250000)

    def test_a_gain_is_included_in_the_numbers(self):
        ev = [{'event_id': 'e', 'scope_id': 'r', 'owner_id': 'primary', 'account_id': 'A1', 'date': '2026-06-01', 'character': 'long_term',
               'adjusted_gain': '100000', 'source_id': 's'}]
        r = self.engine.calculate_annual_federal_v1(self.facts('150000', niit='unknown', capital_events=ev))
        self.assertEqual((D(r['niit_inputs']['adjusted_gross_income']), D(r['niit_inputs']['known_investment_income'])), (250000, 100000))

    def test_a_second_pass_with_those_numbers_succeeds(self):
        first = self.engine.calculate_annual_federal_v1(self.facts('250000', qd='5000'))
        n = first['niit_inputs']
        f = self.facts('250000', qd='5000', niit='applies')
        f['niit'].update(magi=n['adjusted_gross_income'], investment_income=n['known_investment_income'])
        r = self.engine.calculate_annual_federal_v1(f)
        self.assertEqual(r['status'], 'provisional')
        self.assertEqual(D(r['calculation']['niit']), 190)            # 3.8% x min(5,000, 50,000)


class AdapterRefusalHasNoNumber(Base):
    def test_the_event_path_nulls_the_tax_and_gives_the_numbers(self):
        r = self.run_year([lot('G', 'GGG', 100, 1000, '2020-01-01')], [sale('s', 'GGG', 100, 101000, '2026-06-01')], noncap='150000')
        self.assertEqual(r['status'], 'needs_input')
        self.assertIsNone(r['annual_federal']['bounded_federal_tax'])
        self.assertEqual(D(r['annual_federal']['niit_inputs']['adjusted_gross_income']), 250000)
        self.assertEqual(D(r['annual_federal']['niit_inputs']['known_investment_income']), 100000)

    def test_dividends_from_events_are_in_the_numbers(self):
        d = {'event_id': 'd', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': 'SSS', 'effective_date': '2026-06-15',
             'tax_bucket': 'taxable', 'components': [{'character': 'ordinary_dividend', 'amount': '5000'}]}
        r = self.run_year([lot('L', 'SSS', 100, 1000, '2020-01-01')], [d], noncap='250000')
        self.assertIsNone(r['annual_federal']['bounded_federal_tax'])
        self.assertEqual(D(r['annual_federal']['niit_inputs']['known_investment_income']), 5000)


class TwoPassNiitCannotUnderstate(Base):
    def test_gain_plus_event_dividends_are_all_in_the_figure_to_attest(self):
        # wages 240,000 + a 20,000 long-term gain + 5,000 of ordinary dividends from events: AGI 265,000, investment income 25,000
        d = {'event_id': 'd', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': 'SSS',
             'effective_date': '2026-06-15', 'tax_bucket': 'taxable', 'components': [{'character': 'ordinary_dividend', 'amount': '5000'}]}
        lots = [lot('L', 'SSS', 100, 1000, '2020-01-01'), lot('G', 'GGG', 100, 1000, '2020-01-01')]
        evs = [d, sale('s', 'GGG', 100, 21000, '2026-06-01')]
        first = self.run_year(lots, evs, noncap='240000')
        n = first['annual_federal']['niit_inputs']
        self.assertEqual((D(n['adjusted_gross_income']), D(n['known_investment_income'])), (265000, 25000))
        # second pass with those numbers: NIIT = 3.8% x min(25,000, 265,000 - 200,000) = 950, not the 760 a gains-only figure would give
        niit = {'applicability': 'applies', 'magi': n['adjusted_gross_income'], 'investment_income': n['known_investment_income'], 'source_id': 'n'}
        second = self.run_year(lots, evs, noncap='240000', niit=niit)
        self.assertEqual(second['status'], 'provisional')
        self.assertEqual(D(second['annual_federal']['calculation']['niit']), 950)


class AmtPreferentialIncomeIsNotCapped(unittest.TestCase):
    def test_a_return_whose_taxable_income_is_zero_still_refuses_amt_on_gains(self):
        e = AnnualTaxEngine()
        f = annual_facts(e, 'single', '300000')
        f['income']['qualified_dividends'] = '250000'
        f['deduction'].update(method='itemized', itemized_amount='400000')
        f['niit'] = {'applicability': 'applies', 'magi': '300000', 'investment_income': '250000', 'source_id': 'n'}
        amt = {'schema_version': 'alternative_minimum_tax_facts_v1', 'tax_year': 2026, 'filing_status': 'single',
               'alternative_minimum_taxable_income': '300000', 'regular_tax_for_comparison': None, 'amti_complete': True, 'amt_foreign_tax_credit': None}
        r = calculate_annual_return_v1({**f, 'alternative_minimum_tax': amt}, e)
        self.assertEqual(r['components']['alternative_minimum_tax']['status'], 'unsupported')
        self.assertIsNone(r['total_tax'])


class MarriedSeparateWithAnItemizingSpouse(unittest.TestCase):
    def test_the_standard_deduction_is_zero_even_when_nobody_is_aged_or_blind(self):
        e = AnnualTaxEngine()
        persona, _ = case()
        persona['household']['mfs_facts'] = {'lived_apart_all_year': False, 'spouse_itemizes': True}
        issues = []
        ded = derive_standing_deductions(persona, 'mfs', 2026, {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 'd'}, issues)
        self.assertEqual(ded['method'], 'standard_detailed')
        self.assertIs(ded['standard_details']['spouse_itemizes'], True)
        f = annual_facts(e, 'mfs', '50000')
        f['deduction'] = ded
        r = e.calculate_annual_federal_v1(f)
        # no standard deduction: taxable 50,000 -> 1,240 + 12% x 37,600 = 5,752
        self.assertEqual(D(r['bounded_federal_tax']), 5752)

    def test_a_spouse_who_does_not_itemize_changes_nothing(self):
        persona, _ = case()
        persona['household']['mfs_facts'] = {'lived_apart_all_year': False, 'spouse_itemizes': False}
        ded = derive_standing_deductions(persona, 'mfs', 2026, {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 'd'}, [])
        self.assertEqual(ded['method'], 'basic_standard')


class QualifiedDividendsAreASubsetOfIncome(unittest.TestCase):
    def test_qualified_dividends_larger_than_total_income_are_refused(self):
        e = AnnualTaxEngine()
        f = annual_facts(e, 'single', '10000')
        f['income']['qualified_dividends'] = '30000'
        r = e.calculate_annual_federal_v1(f)
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('qualified_dividends_exceed_noncapital_income', r['issues'])


    def test_zero_dividends_with_a_negative_income_is_not_flagged(self):
        e = AnnualTaxEngine()
        r = e.calculate_annual_federal_v1(annual_facts(e, 'single', '-5000'))
        self.assertNotIn('qualified_dividends_exceed_noncapital_income', r['issues'])


if __name__ == '__main__':
    unittest.main()
