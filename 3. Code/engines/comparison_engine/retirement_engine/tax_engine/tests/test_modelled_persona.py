"""Caller-side modelled readings of a persona (annual_tax/modelled_persona.py, 18 Nov 2026).

Hand-worked on the manual test case B (single filer, Texas, born 1986-03-15, 133,000 gross, valuation 2026-11-07):
  * a 10,000 pre-tax 401(k) deferral: the taxed wage is 133,000 - 10,000 = 123,000 and the deferral field becomes 0
  * a person born 1958-03-15 is 68 at the valuation date; claim age 67, benefit estimate 30,000: a full year of 30,000 is received
"""
from __future__ import annotations

import copy
import json
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from annual_tax.modelled_persona import LABEL_DEFERRAL, LABEL_SOCIAL_SECURITY, _limits, merge_attestations, model_persona
from annual_tax.persona_facts import facts_from_persona_ci
from tests.test_persona_facts import full_attestations, load

ENGINE = AnnualTaxEngine()


def with_deferral(amount, key='traditional_401k', gross=133000):
    persona, ci = load()
    persona['household']['primary']['contributions'][key] = amount
    persona['household']['primary']['earned_income']['annual_gross'] = gross
    return persona, ci


def retired_with_benefit(benefit=30000, claim=67, born='1958-03-15'):
    persona, ci = load()
    p = persona['household']['primary']
    p['date_of_birth'] = born
    p['earned_income']['annual_gross'] = 0
    p['social_security'] = {'claim_age': claim, 'annual_benefit_at_claim_age': benefit, 'benefit_at_full_retirement_age': benefit}
    return persona, ci


def codes(result):
    return [s['code'] for s in result['skipped']]


class TheLimitsComeFromTheData(unittest.TestCase):
    def test_the_two_limits_are_read_from_the_final_data_rows(self):
        limits = _limits()
        self.assertEqual(limits['traditional_401k']['value'], D('24500'))
        self.assertEqual(limits['traditional_401k']['row_id'], 'E013430')
        self.assertEqual(limits['simple_ira']['value'], D('17000'))
        self.assertEqual(limits['simple_ira']['row_id'], 'E013568')


class PreTaxDeferrals(unittest.TestCase):
    def test_the_deferral_comes_out_of_the_gross_and_is_labelled(self):
        persona, _ = with_deferral(10000)
        before = copy.deepcopy(persona)
        r = model_persona(persona)
        self.assertEqual(persona, before, 'the input was changed')
        p = r['persona']['household']['primary']
        self.assertEqual(p['earned_income']['annual_gross'], 123000)
        self.assertEqual(p['contributions']['traditional_401k'], 0)
        self.assertEqual([a['label'] for a in r['applied']], [LABEL_DEFERRAL])
        self.assertEqual(r['applied'][0]['from'], '133000')
        self.assertEqual(r['applied'][0]['to'], '123000')
        self.assertEqual(r['skipped'], [])

    def test_the_engine_refuses_without_it_and_builds_the_wage_with_it(self):
        persona, ci = with_deferral(10000)
        att = full_attestations(2026)
        refused = facts_from_persona_ci(persona, ci, attestations=att, engine=ENGINE)
        self.assertTrue(any(i['code'] == 'persona_income_not_established' and 'contribution_deductibility_unresolved' in i['message'] for i in refused['issues']))
        self.assertIsNone(refused['annual_federal_facts']['income']['noncapital_income'])
        r = model_persona(persona)
        ok = facts_from_persona_ci(r['persona'], ci, attestations=att, engine=ENGINE)
        self.assertFalse(any(i['code'] == 'persona_income_not_established' for i in ok['issues']), ok['issues'])
        self.assertEqual(ok['annual_federal_facts']['income']['noncapital_income'], '123000')

    def test_a_simple_ira_deferral_uses_its_own_limit(self):
        persona, _ = with_deferral(16000, key='simple_ira')
        self.assertEqual(model_persona(persona)['persona']['household']['primary']['earned_income']['annual_gross'], 117000)
        persona, _ = with_deferral(17500, key='simple_ira')                      # above the 17,000 SIMPLE limit
        r = model_persona(persona)
        self.assertEqual(codes(r), ['above_limit'])
        self.assertEqual(r['persona']['household']['primary']['earned_income']['annual_gross'], 133000)

    def test_both_kinds_together_are_added(self):
        persona, _ = with_deferral(10000)
        persona['household']['primary']['contributions']['simple_ira'] = 2000
        r = model_persona(persona)
        self.assertEqual(r['persona']['household']['primary']['earned_income']['annual_gross'], 121000)

    def test_cases_left_alone_and_why(self):
        persona, _ = with_deferral(30000)                                        # above the 24,500 limit: the excess is taxable and the split is not known
        self.assertEqual(codes(model_persona(persona)), ['above_limit'])
        persona, _ = with_deferral(10000, gross=8000)                            # more than the pay
        self.assertEqual(codes(model_persona(persona)), ['deferral_above_pay'])
        persona, _ = with_deferral(10000)
        persona['household']['primary']['earned_income']['self_employed'] = True
        self.assertEqual(codes(model_persona(persona)), ['self_employed'])
        persona, _ = with_deferral(10000)
        persona['unknown_fields'] = ['/household/primary/earned_income/annual_gross']
        self.assertEqual(codes(model_persona(persona)), ['gross_unknown'])
        persona, _ = with_deferral(10000)
        persona['unknown_fields'] = ['/household/primary/contributions/traditional_401k']
        self.assertEqual(codes(model_persona(persona)), ['deferral_unknown'])

    def test_no_deferral_means_nothing_to_do(self):
        persona, _ = load()
        r = model_persona(persona)
        self.assertEqual(r['applied'], [])
        self.assertEqual(r['skipped'], [])
        self.assertEqual(r['persona'], persona)


class SocialSecurity(unittest.TestCase):
    def test_a_person_past_the_claim_age_receives_a_full_year(self):
        persona, ci = retired_with_benefit()
        r = model_persona(persona)
        self.assertEqual(r['attestations_extra']['social_security']['benefits_received'], '30000')
        self.assertTrue(r['attestations_extra']['social_security']['adjustments_all_deductible_in_worksheet'])
        self.assertEqual([a['label'] for a in r['applied']], [LABEL_SOCIAL_SECURITY])

    def test_the_engine_names_the_gap_without_it_and_takes_the_receipts_with_it(self):
        persona, ci = retired_with_benefit()
        att = full_attestations(2026)
        refused = facts_from_persona_ci(persona, ci, attestations=att, engine=ENGINE)
        self.assertTrue(any('social_security_actual_receipts_missing' in i['message'] for i in refused['issues'] if i['code'] == 'persona_income_not_established'))
        r = model_persona(persona)
        ok = facts_from_persona_ci(r['persona'], ci, attestations=merge_attestations(att, r['attestations_extra']), engine=ENGINE)
        self.assertFalse(any(i['code'] == 'persona_income_not_established' for i in ok['issues']), ok['issues'])
        self.assertEqual(ok['annual_federal_facts']['income']['social_security']['benefits_received'], '30000')

    def test_a_person_before_the_claim_age_receives_nothing_and_nothing_is_stated(self):
        persona, _ = retired_with_benefit(born='1986-03-15')                     # age 40, claim 67
        r = model_persona(persona)
        self.assertEqual(r['attestations_extra'], {})
        self.assertEqual(r['applied'], [])

    def test_two_people_are_added(self):
        persona, _ = retired_with_benefit()
        persona['household']['filing_status'] = 'married_joint'
        persona['household']['spouse'] = copy.deepcopy(persona['household']['primary'])
        persona['household']['spouse']['social_security'] = {'claim_age': 62, 'annual_benefit_at_claim_age': 12000, 'benefit_at_full_retirement_age': 15000}
        r = model_persona(persona)
        self.assertEqual(r['attestations_extra']['social_security']['benefits_received'], '42000')

    def test_left_alone_when_adjustments_or_benefits_are_not_clear(self):
        persona, _ = retired_with_benefit()
        persona['tax_inputs']['above_the_line_adjustments'] = 500
        r = model_persona(persona)
        self.assertEqual(codes(r), ['adjustments_not_zero'])
        self.assertEqual(r['attestations_extra'], {})
        persona, _ = retired_with_benefit()
        persona['unknown_fields'] = ['/household/primary/social_security/annual_benefit_at_claim_age']
        self.assertEqual(codes(model_persona(persona)), ['social_security_unknown'])


class SwitchesAndMerging(unittest.TestCase):
    def test_each_reading_can_be_switched_off(self):
        persona, _ = with_deferral(10000)
        r = model_persona(persona, choices={'pretax_deferrals_excluded': False})
        self.assertEqual(r['applied'], [])
        self.assertEqual(r['persona'], persona)
        persona, _ = retired_with_benefit()
        self.assertEqual(model_persona(persona, choices={'social_security_full_year': False})['attestations_extra'], {})

    def test_an_unknown_choice_is_refused(self):
        persona, _ = load()
        with self.assertRaises(ValueError):
            model_persona(persona, choices={'guess_everything': True})

    def test_the_callers_own_statement_is_never_overwritten(self):
        att = full_attestations(2026)
        att['social_security'] = {'benefits_received': '1', 'adjustments_all_deductible_in_worksheet': True}
        with self.assertRaises(ValueError):
            merge_attestations(att, {'social_security': {'benefits_received': '30000'}})
        merged = merge_attestations(full_attestations(2026), {'social_security': {'benefits_received': '30000'}})
        self.assertEqual(merged['social_security']['benefits_received'], '30000')


if __name__ == '__main__':
    unittest.main()
