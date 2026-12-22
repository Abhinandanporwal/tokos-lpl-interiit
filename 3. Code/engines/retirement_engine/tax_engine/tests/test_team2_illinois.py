"""Bounded Illinois resident income tax; amounts from established facts."""
from decimal import Decimal as D
import unittest

from annual_tax.engine import AnnualTaxEngine
from annual_tax.state_tax.illinois import calculate_illinois_resident
from annual_tax.policy_catalog import load_policy_bundle
from pathlib import Path


class IllinoisResidentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = AnnualTaxEngine().policy.selected_federal_bundle

    def calculate(self, **updates):
        values = dict(policy=self.policy, filing_status='mfj', federal_agi=D('100000'),
                      additions=D('2000'), subtractions=D('10000'),
                      eligible_exemptions=2, additional_allowance=D('1000'),
                      allowed_nonrefundable_credits=D('1000'),
                      full_year_resident=True, eligibility_established=True,
                      adjustments_complete=True, credits_complete=True)
        values.update(updates)
        return calculate_illinois_resident(**values)

    def test_resident_adjustments_exemptions_and_credits(self):
        # IL 2026: base 100000+2000-10000=92000; exemption 2*2925+1000=6850.
        # Net 85150; at 4.95% = 4214.925; less credit 1000 = 3214.925.
        result = self.calculate()
        self.assertEqual(result['base_income'], D('92000'))
        self.assertEqual(result['taxable_income'], D('85150'))
        self.assertEqual(result['income_tax_after_credits'], D('3214.925'))
        self.assertEqual(result['status'], 'provisional')

    def test_2025_policy_uses_2025_exemption(self):
        # 2025 allowance 2*2850+1000=6700; net 92000-6700=85300.
        # 85300*.0495-1000 = 3222.35.
        policy = load_policy_bundle(Path(__file__).resolve().parents[1] / 'docs/team2/federal_2025_p2_06.json')
        result = self.calculate(policy=policy)
        self.assertEqual(result['exemption_allowance'], D('6700'))
        self.assertEqual(result['income_tax_after_credits'], D('3222.35'))

    def test_exemption_limit_boundary_and_credit_cap(self):
        # Joint AGI exactly 500000 is eligible; 500001 is over the limit.
        at_limit = self.calculate(federal_agi=D('500000'), additions=D(0), subtractions=D(0))
        over = self.calculate(federal_agi=D('500001'), additions=D(0), subtractions=D(0),
                              allowed_nonrefundable_credits=D('100000'))
        self.assertEqual(at_limit['exemption_allowance'], D('6850'))
        self.assertEqual(over['exemption_allowance'], D(0))
        self.assertEqual(over['income_tax_after_credits'], D(0))

    def test_negative_base_and_missing_dependencies(self):
        # A subtraction exceeding income cannot create negative taxable income.
        result = self.calculate(federal_agi=D(0), additions=D(0), subtractions=D('10000'))
        self.assertEqual(result['taxable_income'], D(0))
        self.assertEqual(result['income_tax_after_credits'], D(0))
        for updates in ({'full_year_resident': None}, {'full_year_resident': False},
                        {'credits_complete': None}, {'subtractions': None},
                        {'eligible_exemptions': None}):
            with self.subTest(updates=updates):
                self.assertIsNone(self.calculate(**updates)['income_tax_after_credits'])

    def test_inexact_invalid_and_negative_inputs_rejected(self):
        for updates in ({'additions': 0.0}, {'subtractions': D(-1)},
                        {'federal_agi': D('NaN')}, {'eligible_exemptions': True},
                        {'credits_complete': 1}):
            with self.subTest(updates=updates):
                with self.assertRaises(ValueError):
                    self.calculate(**updates)

    def test_public_versioned_resident_path(self):
        engine = AnnualTaxEngine()
        facts = {'schema_version': 'illinois_resident_facts_v1',
                 'selected_policy_id': engine.policy.selected_federal_bundle.identity,
                 'filing_status': 'mfj', 'federal_agi': '100000', 'additions': '2000',
                 'subtractions': '10000', 'eligible_exemptions': 2,
                 'additional_allowance': '1000', 'allowed_nonrefundable_credits': '1000',
                 'full_year_resident': True, 'eligibility_established': True,
                 'adjustments_complete': True, 'credits_complete': True, 'source_id': 'state-record'}
        result = engine.calculate_illinois_resident_v1(facts)
        self.assertEqual(result['income_tax_after_credits'], '3214.9250')
        self.assertEqual(result['status'], 'provisional')
        facts['source_id'] = None
        self.assertIsNone(engine.calculate_illinois_resident_v1(facts)['income_tax_after_credits'])
