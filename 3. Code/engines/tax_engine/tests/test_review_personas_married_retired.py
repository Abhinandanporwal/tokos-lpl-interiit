"""Retired and married personas, the contradiction check, and the per-year helper. Owner: Person 3 (persona_ci_bridge.py).
Every expected tax was worked by hand from the 2026 tables (arithmetic in the comments); written before the engine was run on these cases, not before the code existed."""
import json
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax.engine import AnnualTaxEngine
from annual_tax.persona_ci_bridge import derive_standing_deductions
from tests.test_team3_persona_ci_bridge import attest, case, sale


class RetiredAndMarriedPersonas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.ctx = cls.engine.run_context_v1(2026)

    def test_retired_66_year_old_with_a_pension_and_a_gain(self):
        persona, ci = case()
        person = persona['household']['primary']
        person.update(date_of_birth='1960-05-01', retirement_age=65)
        person['earned_income']['annual_gross'] = 0
        persona['retirement']['other_income'] = [{
            'type': 'pension', 'owner': 'primary', 'annual_amount': 40000, 'start_age': 60, 'end_age': None, 'inflation_indexed': False,
            'taxable_fraction': 1.0, 'after_tax_basis': None, 'source_state': None, 'foreign_source_country': None, 'sponsor_type': None,
            'material_participation': None, 'personal_use_days': None, 'qualified': None, 'state_exempt': None, 'withholding': 0}]
        r = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], self.ctx, attest())
        self.assertEqual(r['status'], 'provisional', [i for i in r['issues'] if i['blocking']])
        # AGI 50,000; standard 16,100 + 2,050; senior 6,000 (MAGI below 75,000): taxable 25,850; ordinary 15,850 -> 1,240 + 12% x 3,450 = 1,654;
        # the 10,000 gain sits inside the 0% zone. (The review measured 2,620 before the fix.)
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), 1654)

    def test_a_caller_count_that_contradicts_the_date_of_birth_is_refused(self):
        a = attest()
        a['deduction'] = {'method': 'standard_detailed', 'eligible': True, 'itemized_amount': None, 'source_id': 'd',
                          'standard_details': {'dependent': False, 'earned_income': '133000', 'eligible_age_blind_count': 0, 'spouse_itemizes': False}}
        persona, ci = case()
        persona['household']['primary']['date_of_birth'] = '1961-03-15'
        r = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], self.ctx, a)
        self.assertEqual(r['status'], 'needs_input')
        self.assertIn('standard_details_contradict_persona', [i['code'] for i in r['issues'] if i['blocking']])

    def test_a_matching_standard_detailed_count_is_accepted(self):
        a = attest()
        a['deduction'] = {'method': 'standard_detailed', 'eligible': True, 'itemized_amount': None, 'source_id': 'd',
                          'standard_details': {'dependent': False, 'earned_income': '133000', 'eligible_age_blind_count': 1, 'spouse_itemizes': False}}
        persona, ci = case()
        persona['household']['primary']['date_of_birth'] = '1961-03-15'
        r = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [sale('e1', '2026-12-01', '40', '50000')], self.ctx, a)
        self.assertEqual(D(r['annual_federal']['bounded_federal_tax']), D('21201.20'))

    def test_the_helper_rebuilds_the_deduction_each_year_for_a_client_aging_through_65(self):
        persona, _ = case()
        persona['household']['primary']['date_of_birth'] = '1962-06-15'      # 65 on 2027-06-15: first aged at the end of 2027
        base = {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 'd'}
        for year, aged in ((2025, False), (2026, False), (2027, True), (2028, True), (2029, True)):
            out = derive_standing_deductions(persona, 'single', year, base, [])
            self.assertEqual(out['method'], 'standard_detailed' if aged else 'basic_standard', year)
            self.assertEqual('senior_details' in out, aged, year)

    def married(self, dob1, dob2, ssn1=True, ssn2=True):
        root = Path(__file__).resolve().parents[1] / 'examples' / 'scenario_matrix' / '02'
        persona = json.loads((root / 'persona.json').read_text(encoding='utf-8'), parse_float=D)
        ci = json.loads((root / 'ci.json').read_text(encoding='utf-8'), parse_float=D)
        people = persona['household']
        retired = dob1 < '1962' or dob2 < '1962'
        for key, dob, ssn in (('primary', dob1, ssn1), ('spouse', dob2, ssn2)):
            people[key].update(date_of_birth=dob, has_valid_ssn=ssn)
            if dob < '1962':
                people[key]['retirement_age'] = 62
                people[key]['earned_income']['annual_gross'] = 0
            else:
                people[key]['earned_income']['annual_gross'] = 30000 if key == 'primary' else 20000
        def pension(owner, amount):
            return {'type': 'pension', 'owner': owner, 'annual_amount': amount, 'start_age': 60, 'end_age': None, 'inflation_indexed': False,
                    'taxable_fraction': 1.0, 'after_tax_basis': None, 'source_state': None, 'foreign_source_country': None, 'sponsor_type': None,
                    'material_participation': None, 'personal_use_days': None, 'qualified': None, 'state_exempt': None, 'withholding': 0}
        # income 50,000 in every case: pensions where a person is retired, wages where not
        persona['retirement']['other_income'] = [pension(k, a) for k, a, d in (('primary', 30000, dob1), ('spouse', 20000, dob2)) if d < '1962']
        a = attest(persona_investment_streams='covered_by_events')
        a['wash_status'] = {'coverage_start': '2026-10-01', 'coverage_end': '2027-01-31', 'source_id': 'w'}
        r = self.engine.calculate_persona_ci_annual_federal_v1(persona, ci, [], self.ctx, a)
        self.assertEqual(r['status'], 'provisional', [i for i in r['issues'] if i['blocking']])
        return D(r['annual_federal']['bounded_federal_tax'])

    def test_two_seniors_one_senior_and_a_spouse_without_a_taxpayer_number(self):
        # AGI 50,000 (wages; the persona's interest and dividends are attested as covered by events). Married filing jointly:
        # two seniors: standard 32,200 + 2 x 1,650 = 35,500, senior 2 x 6,000 -> taxable 2,500 -> 250
        self.assertEqual(self.married('1955-01-01', '1957-05-05'), 250)
        # spouse without a valid SSN: senior 6,000 only; the aged amounts still apply -> taxable 50,000 - 35,500 - 6,000 = 8,500 -> 850
        self.assertEqual(self.married('1955-01-01', '1957-05-05', ssn2=False), 850)
        # spouse aged 38: one aged condition: standard 33,850, senior 6,000 -> taxable 10,150 -> 1,015
        self.assertEqual(self.married('1955-01-01', '1988-02-10'), 1015)
        # nobody aged: 50,000 - 32,200 = 17,800 -> 1,780
        self.assertEqual(self.married('1986-03-15', '1988-02-10'), 1780)


if __name__ == '__main__':
    unittest.main()
