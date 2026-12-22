"""Itemized deduction components with the 2026 SALT cap (annual_tax/itemized_deduction.py) and the child tax credit reading (annual_tax/modelled_persona.py), 18 Nov 2026. Hand-worked.

SALT (final data 2026 tier 1): cap 40,400, phase-down above 505,000 of MAGI at 30%, never below 10,000. Married separate: 20,200, 252,500, floor 5,000.
  MAGI 400,000: no reduction -> 40,400.   MAGI 605,000: 100,000 x 30% = 30,000 -> 10,400.   MAGI 700,000: 40,400 - 58,500 < 0 -> the floor 10,000.   MFS MAGI 352,500: 100,000 x 30% -> 20,200 - 30,000 -> floor 5,000.
Components: medical 20,000 - 7.5% x 100,000 = 12,500; charity 10,000 - 0.5% x 100,000 = 9,500; mortgage interest 20,000 on a 1,000,000 balance with a 750,000 limit -> 20,000 x 0.75 = 15,000.
Child tax credit (2,200 per child under 17; 500 per other dependent; reduced by 5% of the income over 200,000 single / 400,000 joint, rounded up to 1,000):
  two children, single, income 250,000: 4,400 - 5% x 50,000 = 1,900;  one child and one 18-year-old dependent, joint, income 100,000: 2,200 + 500 = 2,700 (no reduction).
"""
import copy
import unittest
from decimal import Decimal as D

from annual_tax.itemized_deduction import figure, itemized_deduction, salt_cap
from annual_tax.modelled_persona import child_tax_credit, merge_attestations, model_persona
from tests.test_persona_facts import full_attestations, load


class Salt(unittest.TestCase):
    def test_cap_phase_down_and_floor(self):
        self.assertEqual(salt_cap('single', D('400000'))['limit'], D('40400'))
        self.assertEqual(salt_cap('single', D('505000'))['limit'], D('40400'))
        self.assertEqual(salt_cap('single', D('605000'))['limit'], D('10400'))
        self.assertEqual(salt_cap('single', D('700000'))['limit'], D('10000'))
        self.assertEqual(salt_cap('married_joint', D('605000'))['limit'], D('10400'))

    def test_married_separate_has_half_the_cap_and_threshold(self):
        self.assertEqual(salt_cap('mfs', D('250000'))['limit'], D('20200'))
        self.assertEqual(salt_cap('mfs', D('352500'))['limit'], D('5000'))

    def test_the_rows_are_named(self):
        r = salt_cap('single', D('400000'))
        self.assertEqual(r['cap'], D('40400'))
        self.assertTrue(all(x.startswith('E') for x in r['rows']))
        self.assertTrue(figure('salt_cap', 'single')['is_2026_law'])


class Components(unittest.TestCase):
    def deduct(self, **kw):
        base = dict(filing_status='single', agi=D('100000'), state_income_tax=D('0'), property_tax=D('0'), mortgage_interest=D('0'), mortgage_balance=None, charitable_gifts=D('0'), medical_expenses=D('0'))
        base.update(kw)
        return itemized_deduction(**base)

    def test_salt_is_the_lesser_of_the_taxes_paid_and_the_limit(self):
        self.assertEqual(self.deduct(state_income_tax=D('30000'), property_tax=D('15000'), agi=D('400000'))['components']['salt'], D('40400'))
        self.assertEqual(self.deduct(state_income_tax=D('5000'), property_tax=D('3000'))['components']['salt'], D('8000'))
        self.assertEqual(self.deduct(state_income_tax=D('30000'), property_tax=D('15000'), agi=D('605000'))['components']['salt'], D('10400'))

    def test_medical_charity_and_mortgage(self):
        self.assertEqual(self.deduct(medical_expenses=D('20000'))['components']['medical'], D('12500'))
        self.assertEqual(self.deduct(medical_expenses=D('7000'))['components']['medical'], D('0'))
        self.assertEqual(self.deduct(charitable_gifts=D('10000'))['components']['charity'], D('9500'))
        self.assertEqual(self.deduct(mortgage_interest=D('20000'), mortgage_balance=D('1000000'))['components']['mortgage_interest'], D('15000'))
        self.assertEqual(self.deduct(mortgage_interest=D('20000'), mortgage_balance=D('600000'))['components']['mortgage_interest'], D('20000'))

    def test_the_total_adds_up_and_the_year_flags_are_disclosed(self):
        r = self.deduct(state_income_tax=D('5000'), property_tax=D('3000'), medical_expenses=D('20000'), charitable_gifts=D('10000'), mortgage_interest=D('20000'), mortgage_balance=D('1000000'))
        self.assertEqual(r['amount'], D('8000') + D('12500') + D('9500') + D('15000'))
        self.assertTrue(any('not 2026 law' in f for f in r['flags']))
        self.assertIn('salt_sales_tax_option_not_offered', r['flags'])

    def test_a_high_income_is_flagged_for_the_overall_limitation(self):
        self.assertTrue([f for f in self.deduct(agi=D('800000'))['flags'] if f.startswith('overall_itemized_limitation_not_in_this_calculator')])

    def test_bad_input_is_refused(self):
        with self.assertRaises(ValueError):
            self.deduct(property_tax=D('-1'))
        with self.assertRaises(ValueError):
            self.deduct(medical_expenses=1000)


def with_dependents(ages, filing='single', gross=250000, relationships=None):
    persona, ci = load()
    persona['household']['filing_status'] = filing
    persona['household']['primary']['earned_income']['annual_gross'] = gross
    persona['household']['dependents'] = [{'age': a, 'relationship': (relationships or ['child'] * len(ages))[i], 'claimed_as_tax_dependent': True, 'us_citizen_or_resident': True} for i, a in enumerate(ages)]
    persona['unknown_fields'] = []
    return persona, ci


class ChildTaxCredit(unittest.TestCase):
    def test_two_children_over_the_threshold(self):
        r = child_tax_credit(with_dependents([4, 10])[0])
        self.assertEqual(r['amount'], D('1900'))                                       # 4,400 - 5% x 50,000
        self.assertEqual((r['children'], r['others']), (2, 0))

    def test_a_child_and_an_other_dependent_with_no_reduction(self):
        r = child_tax_credit(with_dependents([4, 18], filing='married_joint', gross=100000)[0])
        self.assertEqual(r['amount'], D('2700'))
        self.assertEqual((r['children'], r['others']), (1, 1))

    def test_the_excess_is_rounded_up_to_the_next_1000(self):
        r = child_tax_credit(with_dependents([4], gross=250500)[0])                  # excess 50,500 -> 51,000 x 5% = 2,550; 2,200 - 2,550 < 0 -> 0
        self.assertEqual(r['amount'], D('0'))
        r = child_tax_credit(with_dependents([4, 5], gross=210500)[0])               # excess 10,500 -> 11,000 x 5% = 550; 4,400 - 550 = 3,850
        self.assertEqual(r['amount'], D('3850'))

    def test_no_dependents_no_credit(self):
        self.assertEqual(child_tax_credit(with_dependents([])[0])['amount'], D('0'))

    def test_an_estimate_near_the_threshold_is_left_to_the_caller(self):
        self.assertIn('skipped', child_tax_credit(with_dependents([4], gross=202000)[0]))

    def test_it_is_added_to_the_callers_credits_and_never_replaces_them(self):
        persona, ci = with_dependents([4, 10])
        m = model_persona(persona)
        self.assertEqual(m['attestations_extra']['credits_add'], '1900')
        att = full_attestations(2026)
        att['credits']['nonrefundable_eligible'] = '300'
        merged = merge_attestations(att, m['attestations_extra'])
        self.assertEqual(merged['credits']['nonrefundable_eligible'], '2200')
        self.assertNotIn('credits_add', merged)
        self.assertEqual([a['code'] for a in m['applied'] if a['code'] == 'child_tax_credit'], ['child_tax_credit'])

    def test_the_input_persona_is_not_changed(self):
        persona, _ = with_dependents([4, 10])
        before = copy.deepcopy(persona)
        model_persona(persona)
        self.assertEqual(persona, before)


if __name__ == '__main__':
    unittest.main()
