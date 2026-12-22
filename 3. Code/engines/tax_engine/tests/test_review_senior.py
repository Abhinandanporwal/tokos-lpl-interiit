"""C2: the enhanced senior deduction (TAX_DATA_STANDARD) and aged status. Owner: Person 2 (senior_deduction.py, annual_federal_v1.py, federal_return.py).

Rows used: 6,000 per qualified individual (L-B0404-V00005), reduced by 6% (L-B0406-V00001) of MAGI above 75,000 non-joint / 150,000 joint
(L-B0404-V00001/2/3), nothing for married-separate (L-B0666-V00001). The reduction applies to EACH person's 6,000 (statute text
L-B0015-V00004, GOV); the team-reported note T-parameters-318 (gone at 350,000 for two seniors) disagrees, and the statute wins.
Expected values were worked by hand from those rows before the code was written.
"""
import unittest
from decimal import Decimal as D

from annual_tax.engine import AnnualTaxEngine


def annual_facts(engine, status='single', income='50000', senior=None, events=None, **over):
    facts = {
        'schema_version': 'annual_federal_facts', 'event_year': 2026,
        'selected_policy_id': engine.policy.selected_federal_bundle.identity, 'return_scope_id': 'r', 'filing_status': status,
        'coverage': {'start_date': '2026-01-01', 'end_date': '2026-12-31', 'owners': ['primary'], 'accounts': ['A1'],
                     'income_sources': ['all'], 'complete': True, 'source_id': 'c'},
        'wash_status': {'final': True, 'pending': False, 'coverage_start': '2025-12-01', 'coverage_end': '2027-01-31', 'source_id': 'w'},
        'capital_events': events or [], 'prior_carryovers': {'short': '0', 'long': '0', 'source_id': 'p'},
        'income': {'noncapital_income': income, 'adjustments': '0', 'qualified_dividends': '0', 'scope_supported': True, 'source_id': 'i'},
        'deduction': {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 'd'},
        'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True, 'source_id': 't'},
        'niit': {'applicability': 'not_applicable', 'magi': None, 'investment_income': None, 'source_id': 'n'},
        'credits': {'nonrefundable_eligible': '0', 'source_id': 'c'},
        'other_taxes': {'pre_credit': '0', 'post_credit_excluding_niit': '0', 'complete': True, 'source_id': 'o'}}
    if senior is not None:
        facts['deduction']['senior_details'] = senior
    facts.update(over)
    return facts


class SeniorDeduction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def tax(self, status, income, count, eligible=True):
        return self.engine.calculate_annual_federal_v1(annual_facts(
            self.engine, status, income, senior={'qualified_count': count, 'eligibility_established': eligible}))

    def test_hand_worked_single_cases(self):
        for income, expect_ded, expect_tax in (('50000', 6000, 3100), ('100000', 4500, 12180), ('175000', 0, 30734), ('180000', 0, 31934)):
            with self.subTest(income=income):
                r = self.tax('single', income, 1)
                self.assertEqual(r['status'], 'provisional', r['issues'])
                self.assertEqual(D(r['calculation']['senior_deduction']), expect_ded)
                self.assertEqual(D(r['bounded_federal_tax']), expect_tax)

    def test_two_seniors_on_a_joint_return_are_reduced_person_by_person(self):
        for income, expect_ded, expect_tax in (('100000', 12000, 6200), ('200000', 6000, 25020), ('250000', 0, 37468)):
            with self.subTest(income=income):
                r = self.tax('mfj', income, 2)
                self.assertEqual(D(r['calculation']['senior_deduction']), expect_ded)
                self.assertEqual(D(r['bounded_federal_tax']), expect_tax)

    def test_one_senior_on_a_joint_return(self):
        r = self.tax('mfj', '200000', 1)
        self.assertEqual((D(r['calculation']['senior_deduction']), D(r['bounded_federal_tax'])), (3000, 25680))

    def test_head_of_household_and_surviving_spouse_use_the_non_joint_threshold(self):
        self.assertEqual(D(self.tax('hoh', '100000', 1)['bounded_federal_tax']), 8598)
        self.assertEqual(D(self.tax('qss', '100000', 1)['bounded_federal_tax']), 7100)

    def test_married_filing_separately_gets_nothing_and_says_so(self):
        r = self.tax('mfs', '50000', 1)
        self.assertEqual(D(r['calculation']['senior_deduction']), 0)
        self.assertIn('senior_deduction_not_allowed_married_filing_separately', r['issues'])

    def test_phaseout_edges_are_continuous(self):
        a = D(self.tax('single', '74999', 1)['calculation']['senior_deduction'])
        b = D(self.tax('single', '75001', 1)['calculation']['senior_deduction'])
        self.assertEqual((a, b), (6000, D('5999.94')))

    def test_unestablished_eligibility_or_bad_counts_never_become_zero(self):
        self.assertEqual(self.tax('single', '50000', 1, eligible=False)['status'], 'needs_input')
        with self.assertRaises(ValueError):
            self.tax('single', '50000', 2)
        with self.assertRaises(ValueError):
            self.tax('mfj', '50000', 3)

    def test_no_senior_details_means_no_deduction(self):
        r = self.engine.calculate_annual_federal_v1(annual_facts(self.engine, 'single', '50000'))
        self.assertEqual(D(r['bounded_federal_tax']), 3820)           # 33900 taxable: 1240 + 12% x 21500
        self.assertNotIn('senior_deduction', r['calculation'])

    def test_the_senior_deduction_reaches_the_capital_loss_carryover(self):
        # income 18000, a 10000 short-term loss: AGI 15000 after the 3000 deduction; std 16100 + senior 6000 -> signed taxable -7100,
        # so none of the 3000 deduction was "used" (Schedule D worksheet) and the whole 10000 carries forward (not 8100).
        ev = [{'event_id': 'e', 'scope_id': 'r', 'owner_id': 'primary', 'account_id': 'A1', 'date': '2026-06-01', 'character': 'short_term',
               'adjusted_gain': '-10000', 'source_id': 's'}]
        r = self.engine.calculate_annual_federal_v1(annual_facts(
            self.engine, 'single', '18000', senior={'qualified_count': 1, 'eligibility_established': True}, events=ev))
        self.assertEqual(r['status'], 'provisional', r['issues'])
        self.assertEqual(D(r['capital']['carryovers']['short_term']), 10000)

    def test_works_with_any_deduction_method(self):
        # standard_detailed with one aged condition: 16100 + 2050 = 18150, plus the senior 6000: taxable 50000 - 24150 = 25850 -> 1240 + 12% x 13450
        f = annual_facts(self.engine, 'single', '50000', senior={'qualified_count': 1, 'eligibility_established': True})
        f['deduction'].update(method='standard_detailed', standard_details={
            'dependent': False, 'earned_income': '50000', 'eligible_age_blind_count': 1, 'spouse_itemizes': False})
        r = self.engine.calculate_annual_federal_v1(f)
        self.assertEqual(D(r['bounded_federal_tax']), D('2854'))
        # itemized 20000: taxable 50000 - 20000 - 6000 = 24000 -> 1240 + 12% x 11600
        f = annual_facts(self.engine, 'single', '50000', senior={'qualified_count': 1, 'eligibility_established': True})
        f['deduction'].update(method='itemized', itemized_amount='20000')
        self.assertEqual(D(self.engine.calculate_annual_federal_v1(f)['bounded_federal_tax']), D('2632'))

    def test_sunset_year_is_recorded_not_enforced(self):
        # The statute covers taxable years before 2029; the engine applies 2026 law to every event year (an assumption, not law).
        f = annual_facts(self.engine, 'single', '50000', senior={'qualified_count': 1, 'eligibility_established': True},
                         event_year=2030)
        for k in ('start_date', 'end_date'):
            f['coverage'][k] = f['coverage'][k].replace('2026', '2030')
        f['wash_status'].update(coverage_start='2029-12-01', coverage_end='2031-01-31')
        r = self.engine.calculate_annual_federal_v1(f)
        self.assertEqual(r['status'], 'provisional', r['issues'])
        self.assertEqual(D(r['calculation']['senior_deduction']), 6000)
        self.assertIn('senior_deduction_sunset_ignored_for_event_year', r['issues'])


if __name__ == '__main__':
    unittest.main()
