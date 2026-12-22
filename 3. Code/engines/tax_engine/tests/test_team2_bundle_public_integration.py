"""Public-path checks for bounded federal policy bundle integration."""
from dataclasses import replace
from decimal import Decimal as D
import unittest

from annual_tax.engine import AnnualTaxEngine
from annual_tax.policy_catalog import PolicyBundle
from tests.new_ci_fixture import make_case


class PublicBundleIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_public_engine_uses_selected_2026_bundle(self):
        persona, portfolio = make_case()
        result = self.engine.calculate(persona, portfolio)
        self.assertEqual(result['policy_snapshot']['target_year'], 2026)
        federal = result['components']['federal']['values']
        # 133,000 represented income - 16,100 deduction = 116,900;
        # 17,966 + (116,900 - 105,700) *.24 = 20,654.
        self.assertEqual(D(federal['regular_rate_schedule_tax_on_represented_income']), D('20654'))
        self.assertIsNone(federal['federal_total'])
        self.assertIsNone(result['annual_income_tax_total'])
        self.assertTrue(any(t.get('operation') == 'selected_federal_policy_fact' for t in result['trace']))
        self.assertTrue(any('federal_2026_p2_06.json' in name
                            for name in result['policy_snapshot']['files_sha256']))

    def test_changing_selected_bundle_changes_public_diagnostic(self):
        # Synthetic scenario only: deduction 16,000 rather than 16,100 raises
        # taxable represented income by 100; 100 *.24 = 24 additional tax.
        engine = AnnualTaxEngine()
        original = engine.policy.selected_federal_bundle
        facts = [replace(f, value=D('16000')) if f.parameter == 'standard_deduction_basic'
                 and f.filing_status == 'single' else f for f in original.facts]
        engine.policy.selected_federal_bundle = PolicyBundle('synthetic-test', 2026, facts)
        persona, portfolio = make_case()
        result = engine.calculate(persona, portfolio)
        self.assertEqual(D(result['components']['federal']['values']
                           ['regular_rate_schedule_tax_on_represented_income']), D('20678'))

    def test_missing_covered_fact_is_not_replaced_by_old_policy(self):
        engine = AnnualTaxEngine()
        bundle = engine.policy.selected_federal_bundle
        facts = [f for f in bundle.facts if not (f.parameter == 'ordinary_rate_7'
                                                  and f.filing_status == 'single')]
        engine.policy.selected_federal_bundle = PolicyBundle('incomplete-test', 2026, facts)
        persona, portfolio = make_case()
        result = engine.calculate(persona, portfolio)
        self.assertNotIn('regular_rate_schedule_tax_on_represented_income',
                         result['components']['federal']['values'])
        self.assertTrue(any(i['code'] == 'federal_policy_gap' for i in result['unsupported_rules']))
