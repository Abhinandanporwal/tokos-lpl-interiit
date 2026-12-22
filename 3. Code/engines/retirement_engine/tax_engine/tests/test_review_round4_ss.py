"""Taxable Social Security (section 86) from the supplied tables: statute text in law_text_verbatim (SS-FED-IRC86) and the base amounts
(ss_base_amount / ss_adjusted_base_amount 2026: 25,000 / 34,000 single, 32,000 / 44,000 joint, 0 / 0 married-separate living with the spouse).
The input is an explicit benefits-received amount (the persona's claim-age figure is NOT a receipt). Hand figures, with P = AGI before Social Security +
tax-exempt interest + half the benefits, t1 / t2 the two base amounts:
  a1 = min(0.5 B, 0.5 (P - t1));  if P > t2: min(0.85 (P - t2) + min(a1, 0.5 (t2 - t1)), 0.85 B) else a1
  IRS Pub 915 worked example (L-B0035-V00012/13): single over 65, pension 17,000 + interest 700, benefits 1,500: P = 18,450 < 25,000 -> 0
  single A 30,000 B 20,000: P 40,000 -> 0.85 x 6,000 + min(7,500, 4,500) = 9,600
  single A 20,000 B 16,000: P 28,000 -> a1 = min(8,000, 1,500) = 1,500
  joint A 50,000 B 30,000: P 65,000 -> 0.85 x 21,000 + min(15,000, 6,000) = 23,850 (cap 25,500)
  single A 100,000 B 20,000: capped at 0.85 x 20,000 = 17,000
  married separate living with the spouse A 10,000 B 20,000: P 20,000, t1 = t2 = 0 -> 17,000
  single A 20,000 B 16,000 tax-exempt interest 5,000: P 33,000 -> 4,000"""
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from tests.test_review_senior import annual_facts


def ss(benefits, tei='0', mfs_lived=None, adjustments_ok=None):
    return {'benefits_received': benefits, 'tax_exempt_interest': tei, 'mfs_lived_with_spouse': mfs_lived,
            'adjustments_all_deductible_in_worksheet': adjustments_ok, 'source_id': 'ssa-1099'}


class TaxableSocialSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def run_ss(self, status, income, group, **over):
        f = annual_facts(self.engine, status, income)
        f['income']['social_security'] = group
        f.update(over)
        return self.engine.calculate_annual_federal_v1(f)

    def taxable(self, status, income, group):
        r = self.run_ss(status, income, group)
        self.assertEqual(r['status'], 'provisional', r['issues'])
        return D(r['social_security']['taxable_benefits'])

    def test_irs_publication_915_worked_example(self):
        self.assertEqual(self.taxable('single', '17700', ss('1500')), 0)

    def test_second_tier_single(self):
        self.assertEqual(self.taxable('single', '30000', ss('20000')), 9600)

    def test_first_tier_single(self):
        self.assertEqual(self.taxable('single', '20000', ss('16000')), 1500)

    def test_joint_second_tier(self):
        self.assertEqual(self.taxable('mfj', '50000', ss('30000')), 23850)

    def test_the_85_percent_cap(self):
        self.assertEqual(self.taxable('single', '100000', ss('20000')), 17000)

    def test_married_separate_living_with_the_spouse_has_zero_bases(self):
        self.assertEqual(self.taxable('mfs', '10000', ss('20000', mfs_lived=True)), 17000)

    def test_married_separate_living_apart_uses_the_single_bases(self):
        self.assertEqual(self.taxable('mfs', '30000', ss('20000', mfs_lived=False)), 9600)

    def test_tax_exempt_interest_raises_provisional_income(self):
        self.assertEqual(self.taxable('single', '20000', ss('16000', tei='5000')), 4000)

    def test_head_of_household_and_surviving_spouse_use_the_non_joint_bases(self):
        for status in ('hoh', 'qss'):
            self.assertEqual(self.taxable(status, '30000', ss('20000')), 9600)

    def test_no_benefits_is_zero(self):
        self.assertEqual(self.taxable('single', '30000', ss('0')), 0)

    def test_it_reaches_agi_and_the_tax(self):
        # wages 30,000 + 9,600 taxable benefits: AGI 39,600; standard 16,100; taxable 23,500 -> 1,240 + 12% x 11,100 = 2,572
        r = self.run_ss('single', '30000', ss('20000'))
        self.assertEqual(D(r['calculation']['adjusted_gross_income']), 39600)
        self.assertEqual(D(r['bounded_federal_tax']), 2572)

    def test_it_raises_niit_magi_but_is_not_investment_income(self):
        # wages 190,000 + benefits 40,000 (85% taxable: P = 190,000 + 20,000 = 210,000 -> 0.85 x 176,000 + 4,500 = 154,100 -> capped 34,000): AGI 224,000
        f = annual_facts(self.engine, 'single', '190000')
        f['income']['social_security'] = ss('40000')
        f['niit'] = {'applicability': 'computed', 'magi': None, 'investment_income': '10000', 'source_id': 'n'}
        r = self.engine.calculate_annual_federal_v1(f)
        self.assertEqual(D(r['calculation']['adjusted_gross_income']), 224000)
        self.assertEqual(D(r['calculation']['niit']), 380)      # 3.8% x min(10,000, 24,000)

    def test_unknown_or_unsplit_inputs_are_refused_not_assumed(self):
        self.assertEqual(self.run_ss('single', '30000', ss(None))['status'], 'needs_input')
        self.assertEqual(self.run_ss('mfs', '30000', ss('20000', mfs_lived=None))['status'], 'needs_input')
        f = annual_facts(self.engine, 'single', '30000')
        f['income']['adjustments'] = '1000'
        f['income']['social_security'] = ss('20000')
        r = self.engine.calculate_annual_federal_v1(f)
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('social_security_adjustments_split_required', r['issues'])
        f['income']['social_security'] = ss('20000', adjustments_ok=True)
        self.assertEqual(self.engine.calculate_annual_federal_v1(f)['status'], 'provisional')

    def test_without_the_group_nothing_changes(self):
        r = self.engine.calculate_annual_federal_v1(annual_facts(self.engine, 'single', '30000'))
        self.assertNotIn('social_security', r)


class SocialSecurityInThePipelines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_events_path_with_a_tax_exempt_interest_event(self):
        from tests.test_review_fixes import hh, lot
        from annual_tax.event_adapter import context_for_engine, run_annual_federal
        ctx = context_for_engine(self.engine, 2026, law_year=2026, dollar_basis='nominal_usd')
        h = hh(self.engine, noncap='20000')
        h['income']['social_security'] = ss('16000')
        d = {'event_id': 'd', 'event_type': 'distribution', 'owner_id': 'owner-a', 'account_id': 'acct-a', 'asset_id': 'SSS',
             'effective_date': '2026-06-15', 'tax_bucket': 'taxable', 'components': [{'character': 'tax_exempt_interest', 'amount': '5000'}]}
        r = run_annual_federal({'lots': [lot('L', 'SSS', 100, 1000, '2020-01-01')]}, [d], ctx, h, self.engine)
        self.assertEqual(r['status'], 'provisional', [i for i in r['issues'] if i['blocking']])
        # A 20,000, B 16,000, tax-exempt interest 5,000 from the event: P = 33,000 -> 4,000 taxable (the hand case above)
        self.assertEqual(D(r['annual_federal']['social_security']['taxable_benefits']), 4000)

    def test_retired_persona_with_a_pension_and_attested_benefits(self):
        from tests.test_team3_persona_ci_bridge import attest, case
        persona, ci = case()
        person = persona['household']['primary']
        person.update(date_of_birth='1955-01-01', retirement_age=62)
        person['earned_income']['annual_gross'] = 0
        person['social_security'] = {'claim_age': 67, 'annual_benefit_at_claim_age': 24000, 'benefit_at_full_retirement_age': 24000}
        persona['retirement']['other_income'] = [{
            'type': 'pension', 'owner': 'primary', 'annual_amount': 40000, 'start_age': 60, 'end_age': None, 'inflation_indexed': False,
            'taxable_fraction': 1.0, 'after_tax_basis': None, 'source_state': None, 'foreign_source_country': None, 'sponsor_type': None,
            'material_participation': None, 'personal_use_days': None, 'qualified': None, 'state_exempt': None, 'withholding': 0}]
        a = attest()
        a['social_security'] = {'benefits_received': '20000', 'source_id': 'ssa-1099'}
        r = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [], self.engine.run_context_v1(2026), a)
        self.assertEqual(r['status'], 'provisional', [i for i in r['issues'] if i['blocking']])
        # A 40,000, B 20,000: P 50,000 -> 0.85 x 16,000 + min(10,000, 4,500) = 18,100, capped at 17,000: AGI 57,000;
        # standard 16,100 + 2,050, senior 6,000 (MAGI under 75,000): taxable 32,850 -> 1,240 + 12% x 20,450 = 3,694
        self.assertEqual(D(r['annual_federal']['social_security']['taxable_benefits']), 17000)
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 3694)

    def test_the_persona_claim_age_figure_alone_is_not_a_receipt(self):
        from tests.test_team3_persona_ci_bridge import attest, case
        persona, ci = case()
        person = persona['household']['primary']
        person.update(date_of_birth='1955-01-01', retirement_age=62)
        person['earned_income']['annual_gross'] = 0
        person['social_security'] = {'claim_age': 67, 'annual_benefit_at_claim_age': 24000, 'benefit_at_full_retirement_age': 24000}
        r = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [], self.engine.run_context_v1(2026), attest())
        self.assertEqual(r['status'], 'needs_input')


if __name__ == '__main__':
    unittest.main()
