"""Tax engine  (22 Nov 2026, round M-071): Utah's tax-exempt interest and the federal senior deduction, hand-worked on the TC-40 2025 instructions.
  retirement credit, single, Utah income 30,000, one person born 1952 or before: 450 less 2.5% x (30,000 - 25,000) = 325;  with 10,000 of tax-exempt interest the income is 40,000: 450 - 2.5% x 15,000 = 75
  line 21 worksheet: federal AGI 21,000 single: standard deduction 15,750 + senior deduction 6,000 = 21,750 >= 21,000 -> exempt; without the senior deduction 21,000 > 15,750 -> not exempt"""
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from annual_tax.state_pipeline import calculate_state
from annual_tax.state_tax.resident import calculate_state_resident_v1
from tests.test_special_states_m069 import facts


class UtahInterestAndSeniorDeduction(unittest.TestCase):
    UF = {'federal_deduction': '15750', 'taxable_social_security': '0', 'retirement_credit_people': 1, 'military_retirement': '0', 'tax_exempt_interest': '0'}

    def test_tax_exempt_interest_lowers_the_retirement_credit(self):
        r0 = calculate_state_resident_v1(facts('UT', 'single', 30000, state_special_rules=True, utah_credit_facts=dict(self.UF)))
        r1 = calculate_state_resident_v1(facts('UT', 'single', 30000, state_special_rules=True, utah_credit_facts=dict(self.UF, tax_exempt_interest='10000')))
        self.assertEqual(r0['special_credits']['utah_other_credit'], D(325))
        self.assertEqual(r1['special_credits']['utah_other_credit'], D(75))

    def test_the_senior_deduction_joins_the_standard_deduction_in_the_line_21_worksheet(self):
        no = calculate_state_resident_v1(facts('UT', 'single', 21000, state_special_rules=True, utah_credit_facts=dict(self.UF, retirement_credit_people=0)))
        yes = calculate_state_resident_v1(facts('UT', 'single', 21000, state_special_rules=True, utah_credit_facts=dict(self.UF, retirement_credit_people=0, senior_deduction='6000')))
        self.assertGreater(no['income_tax_after_credits'], 0)
        self.assertEqual(yes['income_tax_after_credits'], D(0))
        self.assertTrue(any(a['code'] == 'utah_qualified_exempt_taxpayer' for a in yes['assumptions']))

    def test_the_pipeline_passes_both_figures(self):
        engine = AnnualTaxEngine()
        group = {'state': 'UT', 'full_year_resident': True, 'other_state_income': False, 'dependents': 0, 'age65_or_blind_count': 0}
        calc = {'adjusted_gross_income': '21000', 'taxable_income': '5250', 'regular_tax': '525', 'deduction': '15750', 'senior_deduction': '6000'}
        annual = {'status': 'provisional', 'calculation': calc}
        r = calculate_state(engine, group, 'single', annual, {'tax_year': 2026, 'people_ages': [70], 'tax_exempt_interest': '10000'})
        self.assertEqual(D(r['income_tax']), D(0))                                                   # exempt through the worksheet
        self.assertNotIn('utah_tax_exempt_interest_not_given_taken_as_zero', r.get('issues', []))
        r2 = calculate_state(engine, group, 'single', annual, {'tax_year': 2026, 'people_ages': [70]})
        self.assertIn('utah_tax_exempt_interest_not_given_taken_as_zero', r2.get('issues', []))


if __name__ == '__main__':
    unittest.main()
