"""The standard-or-itemized choice wired into the annual year (persona_facts.calculate_year_with_itemized, 18 Nov 2026, D-029). Hand-worked on manual case B (single, 133,000 of wages, AGI 133,000, standard deduction 16,100):

  itemized = SALT min(40,400 cap, 8,000 paid) + mortgage interest 20,000 (balance 300,000, inside the 750,000 limit) + charity 5,000 - 0.5% x 133,000 = 4,335   = 32,335  (> 16,100)
  taxable income = 133,000 - 32,335 = 100,665
SALT computed (salt_source='computed'): the state tax of this return plus the property tax; the states that start from federal TAXABLE income (CO, IA, ND, SC) depend on the deduction, so the passes are iterated;
an AGI-start state does not: the second pass reproduces the first amount and stops.
"""
import copy
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine
from annual_tax.persona_facts import calculate_year_with_itemized
from tests.test_persona_facts import full_attestations, load

ENGINE = AnnualTaxEngine()


def run(components=None, state='TX', salt='stated', property_tax=None, balance=300000):
    persona, ci = load()
    persona['household']['state'] = state
    comps = {'mortgage_interest': 20000, 'state_local_taxes_paid': 8000, 'charitable_gifts': 5000, 'medical_expenses': 0, 'investment_interest': 0, 'other': 0}
    comps.update(components or {})
    persona['tax_inputs']['itemized_components'] = comps
    persona['wealth']['mortgage_balance'] = balance
    persona['wealth']['annual_property_tax'] = property_tax if property_tax is not None else 3000
    persona['unknown_fields'] = []
    return calculate_year_with_itemized(persona, ci, tax_year=ci['tax_year'], attestations=full_attestations(ci['tax_year']), engine=ENGINE, salt_source='persona' if salt == 'stated' else 'computed'), persona


def calc(result):
    return result['federal']['annual_federal']['calculation']


class Choice(unittest.TestCase):
    def test_itemizing_wins_and_the_taxable_income_is_exact(self):
        r, _ = run()
        self.assertTrue(r['itemized']['applied'], r['itemized'])
        self.assertEqual(D(r['itemized']['itemized_deduction']), D('32335'))
        self.assertEqual(D(r['itemized']['standard_deduction']), D('16100'))
        self.assertEqual(D(str(calc(r)['taxable_income'])), D('100665'))
        self.assertEqual(D(str(calc(r)['deduction'])), D('32335'))
        self.assertIn('salt_is_the_persona_state_local_taxes_paid', r['itemized']['flags'])
        self.assertEqual(r['itemized']['rounds'], 1)

    def test_the_tax_is_lower_than_with_the_standard_deduction(self):
        itemized, _ = run()
        small, _ = run(components={'mortgage_interest': 0, 'charitable_gifts': 0, 'state_local_taxes_paid': 0})
        self.assertFalse(small['itemized']['applied'])
        self.assertLess(D(str(itemized['federal']['annual_federal']['bounded_federal_tax'])), D(str(small['federal']['annual_federal']['bounded_federal_tax'])))

    def test_the_standard_deduction_is_kept_when_it_is_larger(self):
        r, _ = run(components={'mortgage_interest': 2000, 'state_local_taxes_paid': 3000, 'charitable_gifts': 0})
        self.assertFalse(r['itemized']['applied'])
        self.assertIn('standard deduction', r['itemized']['reason'])
        self.assertEqual(D(str(calc(r)['deduction'])), D('16100'))

    def test_the_salt_cap_binds(self):
        r, _ = run(components={'state_local_taxes_paid': 60000, 'mortgage_interest': 0, 'charitable_gifts': 0})
        self.assertEqual(D(r['itemized']['components']['salt']), D('40400'))

    def test_a_persona_without_components_is_left_alone(self):
        persona, ci = load()
        r = calculate_year_with_itemized(persona, ci, tax_year=ci['tax_year'], attestations=full_attestations(ci['tax_year']), engine=ENGINE)
        self.assertFalse(r['itemized']['applied'])

    def test_an_unknown_component_stops_the_itemizing(self):
        persona, ci = load()
        persona['tax_inputs']['itemized_components'] = {'mortgage_interest': 0, 'state_local_taxes_paid': 8000, 'charitable_gifts': 0, 'medical_expenses': 0, 'investment_interest': 0, 'other': 0}
        persona['unknown_fields'] = ['/tax_inputs/itemized_components/mortgage_interest']
        r = calculate_year_with_itemized(persona, ci, tax_year=ci['tax_year'], attestations=full_attestations(ci['tax_year']), engine=ENGINE)
        self.assertFalse(r['itemized']['applied'])
        self.assertIn('unknown', r['itemized']['reason'])

    def test_not_applied_components_are_flagged(self):
        r, _ = run(components={'investment_interest': 1500})
        self.assertTrue(any(f.startswith('itemized_component_not_applied:investment_interest') for f in r['itemized']['flags']))

    def test_the_inputs_are_not_changed(self):
        persona, ci = load()
        persona['tax_inputs']['itemized_components'] = {'mortgage_interest': 20000, 'state_local_taxes_paid': 8000, 'charitable_gifts': 5000, 'medical_expenses': 0, 'investment_interest': 0, 'other': 0}
        att = full_attestations(ci['tax_year'])
        before = (copy.deepcopy(persona), copy.deepcopy(att))
        calculate_year_with_itemized(persona, ci, tax_year=ci['tax_year'], attestations=att, engine=ENGINE)
        self.assertEqual((persona, att), before)


class IteratedSalt(unittest.TestCase):
    def test_a_state_that_starts_from_agi_needs_one_confirming_round(self):
        r, _ = run(state='WI', salt='computed')
        it = r['itemized']
        self.assertTrue(it['applied'] and it['iterated'], it)
        self.assertEqual(it['rounds'], 2)
        self.assertEqual(it['trace'][0], it['trace'][1])                                   # the state tax does not move with the federal deduction
        self.assertIn('salt_is_the_state_tax_of_this_return_plus_the_persona_property_tax', it['flags'])

    def test_a_state_that_starts_from_federal_taxable_income_is_iterated_to_a_fixed_point(self):
        r, _ = run(state='CO', salt='computed')
        it = r['itemized']
        self.assertTrue(it['applied'], it)
        self.assertGreaterEqual(it['rounds'], 2)
        self.assertNotIn('itemized_iteration_not_converged_after_8_rounds', it['flags'])
        final_state_tax = D(str(r['state']['income_tax']))
        self.assertLessEqual(abs(D(it['components']['salt']) - (final_state_tax + D('3000'))), D('0.5'))      # SALT used = the state tax of the FINAL pass + the property tax

    def test_south_carolina_too(self):
        r, _ = run(state='SC', salt='computed')
        it = r['itemized']
        if it['applied']:
            self.assertNotIn('itemized_iteration_not_converged_after_8_rounds', it['flags'])
            self.assertLessEqual(abs(D(it['components']['salt']) - (D(str(r['state']['income_tax'])) + D('3000'))), D('0.5'))

    def test_without_a_state_tax_and_without_a_stated_salt_nothing_is_guessed(self):
        r, _ = run(state='PA', salt='computed')                                            # Pennsylvania builds its own base: no state figure
        self.assertFalse(r['itemized']['applied'])
        self.assertIn('SALT cannot be built', r['itemized']['reason'])


if __name__ == '__main__':
    unittest.main()
