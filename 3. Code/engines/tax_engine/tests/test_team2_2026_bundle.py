"""2026 source-based golden cases against the new provider, not a tax return."""
from decimal import Decimal as D
from pathlib import Path
import unittest

from annual_tax.federal import bracket_tax, preferential_tax
from annual_tax.policy_catalog import PolicyLookupError, load_policy_bundle
from annual_tax.federal_taxes.niit import niit_from_bundle

DATA = Path(__file__).resolve().parents[1] / 'docs' / 'team2' / 'federal_2026_p2_06.json'


class Federal2026BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = load_policy_bundle(DATA)

    def value(self, name, status, unit):
        return self.bundle.require(name, 'FED', status, unit).value

    def test_single_ordinary_rate_schedule_p2_06(self):
        # IRS rate schedule: 12,400*.10 = 1,240; plus $1*.12 = 1,240.12.
        # 1,240 + 38,000*.12 = 5,800; plus 55,300*.22 = 17,966.
        schedule = [(self.value(f'ordinary_upper_{i}', 'single', 'usd'),
                     self.value(f'ordinary_rate_{i}', 'single', 'fraction'))
                    for i in range(1, 7)]
        schedule.append((None, self.value('ordinary_rate_7', 'single', 'fraction')))
        for income, expected in (('12400', '1240'), ('12401', '1240.12'),
                                 ('50400', '5800'), ('105700', '17966')):
            with self.subTest(income=income):
                self.assertEqual(bracket_tax(D(income), schedule), D(expected))

    def test_single_gain_stack_p2_06(self):
        low = self.value('ltcg_zero_upper', 'single', 'usd')
        high = self.value('ltcg_fifteen_upper', 'single', 'usd')
        rates = [self.value('ltcg_rate_' + label, 'all', 'fraction')
                 for label in ('zero', 'fifteen', 'twenty')]
        self.assertEqual((low, high), (D('49450'), D('545500')))
        # First: 1*.00 + 1*.15 =.15. Second: 1*.15 + 1*.20 =.35.
        self.assertEqual(preferential_tax(D('49449'), D(2), low, high, *rates)['tax'], D('.15'))
        self.assertEqual(preferential_tax(D('545499'), D(2), low, high, *rates)['tax'], D('.35'))

    def test_niit_p2_06(self):
        # min(20,000, 210,000-200,000)*.038 = 380.
        # min(5,000, 270,000-250,000)*.038 = 190; at threshold = 0.
        for status, magi, investment, expected in (
            ('single', '210000', '20000', '380'),
            ('mfj', '270000', '5000', '190'),
            ('mfs', '125000', '20000', '0'),
        ):
            with self.subTest(status=status):
                self.assertEqual(niit_from_bundle(D(magi), D(investment), status, self.bundle), D(expected))

    def test_unsupported_fact_is_not_assumed(self):
        with self.assertRaises(PolicyLookupError):
            self.value('ordinary_rate_1', 'estate', 'fraction')
        with self.assertRaises(PolicyLookupError):
            self.value('amt_exemption', 'single', 'usd')

    def test_all_filing_statuses_official_schedule_boundaries(self):
        # Rev. Proc. 2025-32 tables 1-4 give first and top-band tax explicitly.
        cases = (
            ('single', '12400', '1240', '640600', '192979.25'),
            ('mfj', '24800', '2480', '768700', '206583.50'),
            ('qss', '24800', '2480', '768700', '206583.50'),
            ('mfs', '12400', '1240', '384350', '103291.75'),
            ('hoh', '17700', '1770', '640600', '191171'),
        )
        for status, first, first_tax, top, top_tax in cases:
            with self.subTest(status=status):
                schedule = [(self.value(f'ordinary_upper_{i}', status, 'usd'),
                             self.value(f'ordinary_rate_{i}', status, 'fraction'))
                            for i in range(1, 7)]
                schedule.append((None, self.value('ordinary_rate_7', status, 'fraction')))
                self.assertEqual(bracket_tax(D(first), schedule), D(first_tax))
                self.assertEqual(bracket_tax(D(top), schedule), D(top_tax))

    def test_all_individual_bracket_facts_match_irs_table(self):
        # Rev. Proc. 2025-32, section 4.01, tables 1-4.
        expected = {
            'single': ('12400', '50400', '105700', '201775', '256225', '640600'),
            'mfj': ('24800', '100800', '211400', '403550', '512450', '768700'),
            'qss': ('24800', '100800', '211400', '403550', '512450', '768700'),
            'mfs': ('12400', '50400', '105700', '201775', '256225', '384350'),
            'hoh': ('17700', '67450', '105700', '201750', '256200', '640600'),
        }
        rates = ('.10', '.12', '.22', '.24', '.32', '.35', '.37')
        for status, bounds in expected.items():
            with self.subTest(status=status):
                self.assertEqual(tuple(self.value(f'ordinary_upper_{i}', status, 'usd')
                                       for i in range(1, 7)), tuple(map(D, bounds)))
                self.assertEqual(tuple(self.value(f'ordinary_rate_{i}', status, 'fraction')
                                       for i in range(1, 8)), tuple(map(D, rates)))

    def test_standard_deduction_supporting_parameters(self):
        # Rev. Proc. 2025-32 section 4.14(2)-(3); eligibility is separate.
        for name, amount in (
            ('dependent_standard_deduction_floor', '1350'),
            ('dependent_standard_deduction_earned_income_addition', '450'),
            ('standard_deduction_additional_aged_blind_unmarried_not_surviving', '2050'),
            ('standard_deduction_additional_aged_blind_other', '1650'),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.value(name, 'all', 'usd'), D(amount))

    def test_all_status_gain_limits_deductions_and_niit(self):
        # Rev. Proc. 2025-32 sections 4.03 and 4.14; 2026 Pub. 505 NIIT.
        for status, low, high, standard, niit, loss in (
            ('single', '49450', '545500', '16100', '200000', '3000'),
            ('mfj', '98900', '613700', '32200', '250000', '3000'),
            ('qss', '98900', '613700', '32200', '250000', '3000'),
            ('mfs', '49450', '306850', '16100', '125000', '1500'),
            ('hoh', '66200', '579600', '24150', '200000', '3000'),
        ):
            with self.subTest(status=status):
                self.assertEqual(self.value('ltcg_zero_upper', status, 'usd'), D(low))
                self.assertEqual(self.value('ltcg_fifteen_upper', status, 'usd'), D(high))
                self.assertEqual(self.value('standard_deduction_basic', status, 'usd'), D(standard))
                self.assertEqual(self.value('niit_threshold', status, 'usd'), D(niit))
                self.assertEqual(self.value('capital_loss_limit', status, 'usd'), D(loss))

    def test_loss_limit_is_consumed_by_existing_carryover_worksheet(self):
        from annual_tax.capital_tax import carryover_worksheet
        # MFS: loss 5,000 - deduction 1,500 = 3,500 short carryover.
        limit = self.value('capital_loss_limit', 'mfs', 'usd')
        result = carryover_worksheet(D('-5000'), D('0'), D('1500'), D('10000'),
                                     adjustments_final=True, loss_limit=limit)
        self.assertEqual(result['short_term'], D('3500'))

    def test_additional_investment_parameters(self):
        # IRC 1256(a)(3): 40% short and 60% long; ordinary special-gain
        # rate caps are maxima, not flat rates.
        for name, value in (('section1256_short_share', '.4'), ('section1256_long_share', '.6'),
                            ('collectibles_max_rate', '.28'), ('unrecaptured_1250_max_rate', '.25')):
            with self.subTest(name=name):
                self.assertEqual(self.value(name, 'all', 'fraction'), D(value))

    def test_invalid_niit_inputs_rejected(self):
        for magi, investment in ((D('NaN'), D(1)), (D(1), D('Infinity')),
                                 (D(1), D(-1)), (1.0, D(1))):
            with self.subTest(magi=str(magi), investment=str(investment)):
                with self.assertRaises(ValueError):
                    niit_from_bundle(magi, investment, 'single', self.bundle)
