"""The 19 Nov 2026 additions (D-031): student-loan interest deduction, the 2/37 itemized limitation, the 10% early-distribution tax, the Joint and Last Survivor RMD table, local income tax, the Medicare surcharge
and the complete-year wrapper. Hand-worked.

  student loan, single: MAGI 92,500 in the 85,000-100,000 range, interest 3,000 -> 2,500 x (100,000 - 92,500) / 15,000 = 1,250;  joint 190,000 in 175,000-205,000, interest 2,000 -> 2,000 x 15,000 / 30,000 = 1,000
  overall limitation, single: itemized 100,000, taxable income 700,000, threshold 640,600 -> 5.4% x min(100,000, 59,400) = 3,207.60
  early distribution: 10% of 10,000 taken at 50 = 1,000; at 59.4 still due; at 59.5 and over none
  local: Indiana Adams 1.6% x 50,000 = 800; New York City single base 10,000 -> 3.078% = 307.80; base 60,000 -> 1,813 + 3.876% x 10,000 = 2,200.60; base 31,000 (the middle bracket) -> 369 + (1,813 - 369) x 19,000 / 38,000 = 1,091 flagged
  Medicare: joint, 2 persons, MAGI 250,000 (band 2 from 218,000): 12 x 2 x (81.2 + 14.5) = 2,296.80; single, 1 person, MAGI 120,000 (band 2 from 109,000): 12 x 95.7 = 1,148.40; MAGI 100,000: 0
"""
import json
import os
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax import adjustments as A
from annual_tax import ira_distributions as I
from annual_tax import local_and_medicare as L
from annual_tax.engine import AnnualTaxEngine
from annual_tax.persona_facts import calculate_year_complete
from tests.test_ira_distributions import STATED, account
from tests.test_modelled_persona import retired_with_benefit
from tests.test_persona_facts import full_attestations, load

ENGINE = AnnualTaxEngine()
ROOT = Path(__file__).resolve().parents[1]


class Adjustments(unittest.TestCase):
    def test_student_loan_interest(self):
        self.assertEqual(A.student_loan_interest_deduction('single', D('92500'), D('3000'))['amount'], D('1250'))
        self.assertEqual(A.student_loan_interest_deduction('married_joint', D('190000'), D('2000'))['amount'], D('1000'))
        self.assertEqual(A.student_loan_interest_deduction('single', D('80000'), D('3000'))['amount'], D('2500'))          # capped at 2,500
        self.assertEqual(A.student_loan_interest_deduction('single', D('80000'), D('1200'))['amount'], D('1200'))          # less than the cap
        self.assertEqual(A.student_loan_interest_deduction('single', D('100000'), D('3000'))['amount'], D('0'))            # at the end of the range
        self.assertEqual(A.student_loan_interest_deduction('head_of_household', D('92500'), D('3000'))['amount'], D('1250'))   # the single column
        r = A.student_loan_interest_deduction('married_separate', D('50000'), D('3000'))
        self.assertEqual(r['amount'], D('0'))
        self.assertIn('student_loan_interest_not_allowed_married_separate', r['flags'])

    def test_overall_itemized_limitation(self):
        r = A.itemized_overall_limitation('single', D('100000'), D('700000'))
        self.assertEqual(r['reduction'], D('3207.6000'))
        self.assertEqual(r['limited_amount'], D('96792.4000'))
        self.assertEqual(A.itemized_overall_limitation('single', D('100000'), D('640600'))['reduction'], D('0'))
        self.assertEqual(A.itemized_overall_limitation('single', D('10000'), D('700000'))['reduction'], D('540.000'))      # limited by the itemized amount: 5.4% x 10,000
        self.assertEqual(A.itemized_overall_limitation('married_joint', D('100000'), D('700000'))['reduction'], D('0'))     # joint threshold 768,700

    def test_early_distribution_tax(self):
        self.assertEqual(A.early_distribution_tax(D('50'), D('10000'))['amount'], D('1000.0'))
        self.assertTrue(A.early_distribution_tax(D('59.4'), D('10000'))['applies'])
        self.assertFalse(A.early_distribution_tax(D('59.5'), D('10000'))['applies'])
        self.assertEqual(A.early_distribution_tax(D('40'), D('0'))['amount'], D('0'))
        self.assertTrue(any(f.startswith('no_exception_applied') for f in A.early_distribution_tax(D('50'), D('1'))['flags']))


class LocalAndMedicare(unittest.TestCase):
    def test_local_tax(self):
        self.assertEqual(L.local_income_tax('US-IN-ADAMS', 'IN', 'single', D('50000'), D('1500'))[0], D('800.000'))
        self.assertEqual(L.local_income_tax('US-NY-NYC', 'NY', 'single', D('10000'), D('0'))[0], D('307.80000'))
        self.assertEqual(L.local_income_tax('US-NY-NYC', 'NY', 'single', D('60000'), D('0'))[0], D('2200.60000'))
        mid, flags = L.local_income_tax('US-NY-NYC', 'NY', 'single', D('31000'), D('0'))
        self.assertEqual(mid, D('1091'))
        self.assertTrue(flags and flags[0].startswith('approx:'))

    def test_what_is_not_charged_says_so(self):
        self.assertEqual(L.local_income_tax('US-OH-COLUMBUS', 'OH', 'single', D('50000'), D('1000')), (D('0'), ['local_tax_not_charged:US-OH-COLUMBUS (a local tax on earned income only)']))
        amount, flags = L.local_income_tax(None, 'IN', 'single', D('50000'), D('1000'))
        self.assertEqual(amount, D('0'))
        self.assertTrue(flags[0].startswith('local_income_tax_not_charged:IN'))
        self.assertEqual(L.local_income_tax(None, 'TX', 'single', D('50000'), D('0')), (D('0'), []))
        self.assertTrue(L.local_income_tax('US-IN-ADAMS', 'OH', 'single', D('1'), D('0'))[1][0].startswith('local_tax_not_charged'))

    def test_medicare_surcharge(self):
        self.assertEqual(L.medicare_surcharge(2, 'mfj', False, D('250000'))['medicare_surcharge_usd'], D('2296.8'))
        self.assertEqual(L.medicare_surcharge(1, 'single', False, D('120000'))['medicare_surcharge_usd'], D('1148.4'))
        self.assertEqual(L.medicare_surcharge(1, 'single', False, D('100000'))['medicare_surcharge_usd'], D('0'))
        self.assertEqual(L.medicare_surcharge(0, 'single', False, D('900000'))['medicare_surcharge_usd'], D('0'))
        self.assertIsNone(L.medicare_surcharge(1, 'single', False, None)['medicare_surcharge_usd'])                           # unknown MAGI: never zero
        self.assertFalse(L.medicare_surcharge(1, 'single', False, D('120000'))['included_in_income_tax_total'])

    def test_it_equals_the_transition_engine_when_both_are_present(self):
        tr = ROOT.parent.parent / 'transition_engine' / 'transition_engine_v2' / 'src'
        if not tr.exists():
            self.skipTest('the transition engine copy is not next to this engine')
        sys.path.insert(0, str(tr))
        try:
            from transition import irmaa, localtax
        finally:
            sys.path.remove(str(tr))
        for loc, st in (('US-IN-ADAMS', 'IN'), ('US-NY-NYC', 'NY'), ('US-MD-CALVERT', 'MD')):
            for base in (0, 5000, 10000, 31000, 60000, 250000):
                for fs in ('single', 'mfj'):
                    a = L.local_income_tax(loc, st, fs, D(base), D(500))[0]
                    b = localtax.rules().tax(loc, st, fs, float(base), 500.0)[0]
                    self.assertAlmostEqual(float(a), b, places=6, msg=(loc, base, fs))
        for fs in ('single', 'mfj', 'mfs'):
            for magi in (50000, 109000, 109001, 150000, 218001, 300000, 600000):
                a, b = L.medicare_surcharge(1, fs, False, D(magi))['medicare_surcharge_usd'], irmaa.info(1, fs, False, 0.0, float(magi), 2026)['extra_annual_premium_usd']
                self.assertAlmostEqual(float(a), b, places=2, msg=(fs, magi))


class JointLife(unittest.TestCase):
    def test_the_joint_table_needs_the_statement_and_the_age_gap(self):
        persona = {'household': {'primary': {'date_of_birth': '1951-06-15'}, 'spouse': {'date_of_birth': '1970-06-15'}}}      # 75 and 56: a gap of 19
        portfolio = {'accounts': [account('A1', value=280000, prior=283000)]}
        uniform = I.compute(persona, portfolio, ENGINE.policy, 2026, STATED)
        self.assertEqual(uniform['ledger'][0]['rmd_table'], 'uniform_lifetime')
        self.assertEqual(uniform['taxable_total'], D('283000') / D('24.6'))
        joint = I.compute(persona, portfolio, ENGINE.policy, 2026, dict(STATED, spouse_sole_beneficiary=True))
        divisor = I._joint_table()[(75, 56)]
        self.assertEqual(joint['ledger'][0]['rmd_table'], 'joint_last_survivor')
        self.assertEqual(joint['taxable_total'], D('283000') / divisor)
        self.assertGreater(divisor, D('24.6'))
        self.assertLess(joint['taxable_total'], uniform['taxable_total'])                      # a younger spouse lowers the requirement
        close = {'household': {'primary': {'date_of_birth': '1951-06-15'}, 'spouse': {'date_of_birth': '1948-06-15'}}}         # the spouse is older: the uniform table stays
        self.assertEqual(I.compute(close, portfolio, ENGINE.policy, 2026, dict(STATED, spouse_sole_beneficiary=True))['ledger'][0]['rmd_table'], 'uniform_lifetime')
        ten = {'household': {'primary': {'date_of_birth': '1951-06-15'}, 'spouse': {'date_of_birth': '1961-06-15'}}}           # exactly 10 years: not MORE than 10
        self.assertEqual(I.compute(ten, portfolio, ENGINE.policy, 2026, dict(STATED, spouse_sole_beneficiary=True))['ledger'][0]['rmd_table'], 'uniform_lifetime')

    def test_the_table_is_in_the_final_data(self):
        self.assertGreater(len(I._joint_table()), 14000)


class CompleteYear(unittest.TestCase):
    def run_year(self, state='WI', locality=None, aged=False, magi=None):
        persona, ci = retired_with_benefit() if aged else load()
        persona['household']['state'] = state
        persona['household']['local_jurisdiction'] = locality
        if magi is not None:
            persona['tax_inputs']['magi_two_years_ago'] = magi
        att = full_attestations(ci['tax_year'])
        if aged:
            from annual_tax.modelled_persona import merge_attestations, model_persona
            m = model_persona(persona)
            persona, att = m['persona'], merge_attestations(att, m['attestations_extra'])
        return calculate_year_complete(persona, ci, tax_year=ci['tax_year'], attestations=att, engine=ENGINE)

    def test_the_total_is_federal_plus_state(self):
        r = self.run_year()
        fed = D(str(r['federal']['annual_federal']['bounded_federal_tax']))
        st = D(str(r['state']['income_tax']))
        self.assertEqual(r['extras']['total_taxes'], fed + st)
        self.assertEqual(r['extras']['early_distribution_tax']['amount'], D('0'))
        self.assertEqual(r['extras']['medicare_surcharge_usd'], D('0'))                       # a person of 40

    def test_local_tax_is_on_the_state_base(self):
        r = self.run_year(state='IN', locality='US-IN-ADAMS')
        base = D(str(r['state']['detail']['taxable_income']))
        self.assertEqual(r['extras']['local_income_tax']['amount'], D('0.016') * base)
        self.assertEqual(r['extras']['total_taxes'], D(str(r['federal']['annual_federal']['bounded_federal_tax'])) + D(str(r['state']['income_tax'])) + D('0.016') * base)

    def test_the_switch_year_leaves_the_local_tax_to_the_transition_engine(self):
        persona, ci = load()
        persona['household']['state'] = 'IN'
        persona['household']['local_jurisdiction'] = 'US-IN-ADAMS'
        r = calculate_year_complete(persona, ci, tax_year=ci['tax_year'], attestations=full_attestations(ci['tax_year']), engine=ENGINE, mode='switch_year')
        self.assertIsNone(r['extras']['local_income_tax']['amount'])
        self.assertIn('local_tax_of_the_switch_year_is_owned_by_the_transition_engine', r['extras']['local_income_tax']['flags'])

    def test_a_person_of_68_gets_the_surcharge_of_two_years_ago(self):
        r = self.run_year(aged=True, magi=120000)
        self.assertEqual(r['extras']['medicare_surcharge_usd'], D('1148.4'))

    def test_the_overall_limitation_is_applied_in_the_itemized_choice(self):
        persona, ci = load()
        persona['household']['state'] = 'TX'
        persona['household']['primary']['earned_income']['annual_gross'] = 1500000
        persona['tax_inputs']['itemized_components'] = {'mortgage_interest': 0, 'state_local_taxes_paid': 40400, 'charitable_gifts': 600000, 'medical_expenses': 0, 'investment_interest': 0, 'other': 0}
        persona['unknown_fields'] = []
        from annual_tax.persona_facts import calculate_year_with_itemized
        r = calculate_year_with_itemized(persona, ci, tax_year=ci['tax_year'], attestations=full_attestations(ci['tax_year']), engine=ENGINE)
        self.assertTrue(r['itemized']['applied'], r['itemized'])
        # worked from the AGI the return actually has (the fixture adds a little income to the 1,500,000 of wages): itemized = SALT (40,400 phased down to its 10,000 floor) + 600,000 - 0.5% x AGI;
        # taxable income after it = AGI - itemized; the reduction = 5.4% x min(itemized, taxable income - 640,600)
        agi = D(r['itemized']['agi'])
        salt = max(D('10000'), D('40400') - D('0.3') * (agi - D('505000')))                   # the SALT cap phased down by 30% of the MAGI over 505,000, never below 10,000
        itemized = salt + D('600000') - D('0.005') * agi
        reduction = D('0.054') * min(itemized, max(D(0), agi - itemized - D('640600')))
        self.assertGreater(reduction, D('10000'))
        self.assertAlmostEqual(float(D(r['itemized']['itemized_deduction'])), float(itemized - reduction), places=2)
        self.assertTrue(any(f.startswith('overall_itemized_limitation_applied:') for f in r['itemized']['flags']))


if __name__ == '__main__':
    unittest.main()
