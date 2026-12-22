"""C2 / H2e: aged, blind and senior facts are derived from the persona (date of birth, is_blind, has_valid_ssn), not left to the caller.

Owner: Person 3 (persona_ci_bridge.py). Expected taxes were worked by hand from the 2026 tables before the code was written:
  base case (40 years old, 133,000 wages + 10,000 long-term gain) = 22,154
  aged 65 at year end: standard 16,100 + 2,050, senior 6,000 - 6% x (143,000 - 75,000) = 1,920, taxable 122,930 -> 21,201.20
  blind, 40 years old: standard 18,150, no senior deduction, taxable 124,850 -> 21,662.00
  aged and blind: standard 16,100 + 2 x 2,050 = 20,200, senior 1,920, taxable 120,880 -> 20,709.20
"""
import copy
import unittest
from datetime import date
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from annual_tax.senior_deduction import qualifies_by_age
from tests.test_team3_persona_ci_bridge import attest, case, sale


class PersonaAgedAndBlind(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.ctx = cls.engine.run_context_v1(2026)

    def run_persona(self, dob=None, blind=None, ssn=None, att=None, mutate=None):
        persona, ci = case()
        person = persona['household']['primary']
        if dob:
            person['date_of_birth'] = dob
        if blind is not None:
            person['is_blind'] = blind
        if ssn is not None:
            person['has_valid_ssn'] = ssn
        if mutate:
            mutate(persona)
        return self.engine.calculate_persona_ci_annual_federal_v1(
            persona, ci, [sale('e1', '2026-12-01', '40', '50000')], self.ctx, att or attest())

    def tax(self, r):
        self.assertEqual(r['status'], 'provisional', [i for i in r['issues'] if i['blocking']])
        return D(r['annual_federal']['bounded_federal_tax'])

    def test_unchanged_for_a_forty_year_old(self):
        self.assertEqual(self.tax(self.run_persona()), 22154)

    def test_a_filer_who_is_65_at_year_end_gets_the_aged_amount_and_the_senior_deduction(self):
        r = self.run_persona(dob='1961-03-15')
        self.assertEqual(self.tax(r), D('21201.20'))
        self.assertIn('aged_or_blind_amount_derived_from_persona', [i['code'] for i in r['issues']])
        self.assertEqual(D(r['annual_federal']['calculation']['senior_deduction']), 1920)

    def test_born_on_1_january_1962_is_65_in_2026_but_2_january_is_not(self):
        self.assertEqual(self.tax(self.run_persona(dob='1962-01-01')), D('21201.20'))
        self.assertEqual(self.tax(self.run_persona(dob='1962-01-02')), 22154)

    def test_blind_only(self):
        self.assertEqual(self.tax(self.run_persona(blind=True)), 21662)

    def test_aged_and_blind(self):
        self.assertEqual(self.tax(self.run_persona(dob='1961-03-15', blind=True)), D('20709.20'))

    def test_a_missing_taxpayer_number_removes_only_the_senior_deduction(self):
        # no valid SSN: the senior deduction is not allowed; the aged standard amount is unaffected: 18,150 -> taxable 124,850 -> 21,662
        self.assertEqual(self.tax(self.run_persona(dob='1961-03-15', ssn=False)), 21662)

    def test_a_filer_who_can_be_claimed_as_a_dependent_is_routed_through_the_dependent_rule(self):
        # earned income 133,000: the dependent limit (earned income + 450, capped at the basic amount) is the basic 16,100, so 22,154.
        r = self.run_persona(mutate=lambda p: p['household']['primary'].update(can_be_claimed_as_dependent=True))
        self.assertEqual(self.tax(r), 22154)
        self.assertIn('aged_or_blind_amount_derived_from_persona', [i['code'] for i in r['issues']])
        self.assertEqual(r['annual_federal']['standard_deduction']['deduction'], '16100')

    def test_caller_supplied_standard_detailed_wins_and_is_not_silently_replaced(self):
        a = attest()
        a['deduction'] = {'method': 'itemized', 'eligible': True, 'itemized_amount': '20000', 'source_id': 'd'}
        r = self.run_persona(dob='1961-03-15', att=a)
        # itemized 20,000 and senior 1,920: taxable 143,000 - 20,000 - 1,920 = 121,080 (pref 10,000): ordinary 111,080
        # 17,966 + 24% x 5,380 = 19,257.20 + 1,500 = 20,757.20
        self.assertEqual(self.tax(r), D('20757.20'))

    def test_age_rule_helper(self):
        self.assertTrue(qualifies_by_age(date(1962, 1, 1), 2026))
        self.assertFalse(qualifies_by_age(date(1962, 1, 2), 2026))
        self.assertTrue(qualifies_by_age(date(1961, 12, 31), 2026))
        self.assertTrue(qualifies_by_age(date(1961, 1, 1), 2025))      # L-B0437-V00001: 2025 -> born before 2 January 1961
        self.assertFalse(qualifies_by_age(date(1961, 1, 2), 2025))


if __name__ == '__main__':
    unittest.main()
