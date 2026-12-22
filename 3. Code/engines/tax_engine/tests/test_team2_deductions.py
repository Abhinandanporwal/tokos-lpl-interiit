"""Source-based standard deduction cases on established eligibility facts."""
from decimal import Decimal as D
import unittest

from annual_tax.engine import AnnualTaxEngine
from annual_tax.deductions import standard_deduction
from annual_tax.policy_catalog import load_policy_bundle
from pathlib import Path


class StandardDeductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p2025 = load_policy_bundle(Path(__file__).resolve().parents[1] / 'docs/team2/federal_2025_p2_06.json')
        cls.p2026 = AnnualTaxEngine().policy.selected_federal_bundle

    def calculate(self, **changes):
        data = dict(policy=self.p2026, filing_status='single', dependent=False,
                    earned_income=None, eligible_age_blind_count=0,
                    spouse_itemizes=None, eligibility_established=True)
        data.update(changes)
        return standard_deduction(**data)

    def test_2025_irs_dependent_examples(self):
        # IRS Pub 501: 150 wages -> max(1350, 150+450) = 1350.
        result = self.calculate(policy=self.p2025, dependent=True, earned_income=D('150'))
        self.assertEqual(result['deduction'], D('1350'))
        # Same publication: 2900 earned + 450, plus 2000 for blindness = 5350.
        result = self.calculate(policy=self.p2025, dependent=True, earned_income=D('2900'),
                                eligible_age_blind_count=1)
        self.assertEqual(result['deduction'], D('5350'))

    def test_2026_basic_dependent_and_additional(self):
        # Dependent with 20000 earned: min(16100,max(1350,20450)) = 16100.
        # Two eligible age/blind conditions add 2*2050 = 4100.
        result = self.calculate(dependent=True, earned_income=D('20000'), eligible_age_blind_count=2)
        self.assertEqual(result['deduction'], D('20200'))

    def test_joint_and_separate_statuses(self):
        # 2025 joint standard 31500 plus two eligible conditions *1600 = 34700.
        joint = self.calculate(policy=self.p2025, filing_status='mfj', eligible_age_blind_count=2)
        self.assertEqual(joint['deduction'], D('34700'))
        # Separate return with spouse itemizing cannot claim the standard amount.
        separate = self.calculate(filing_status='mfs', spouse_itemizes=True)
        self.assertEqual(separate['deduction'], D(0))

    def test_missing_eligibility_or_earned_income_is_not_zero(self):
        for change in ({'dependent': None}, {'dependent': True, 'earned_income': None},
                       {'filing_status': 'mfs', 'spouse_itemizes': None},
                       {'eligible_age_blind_count': None}, {'eligibility_established': None}):
            with self.subTest(change=change):
                self.assertIsNone(self.calculate(**change)['deduction'])

    def test_bad_numbers_and_flags_rejected(self):
        for change in ({'earned_income': -1.0}, {'earned_income': D('NaN')},
                       {'eligible_age_blind_count': 3}, {'dependent': 1}):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    self.calculate(**change)

    def test_versioned_public_api(self):
        engine = AnnualTaxEngine()
        facts = {'schema_version': 'standard_deduction_facts_v1',
                 'selected_policy_id': engine.policy.selected_federal_bundle.identity,
                 'filing_status': 'single', 'dependent': True, 'earned_income': '2900',
                 'eligible_age_blind_count': 1, 'spouse_itemizes': None,
                 'eligibility_established': True, 'source_id': 'eligibility-record'}
        result = engine.calculate_standard_deduction_v1(facts)
        self.assertEqual(result['deduction'], '5400')
        self.assertEqual(result['status'], 'provisional')
        facts['source_id'] = None
        self.assertIsNone(engine.calculate_standard_deduction_v1(facts)['deduction'])
