"""Policy calculations and public 2026-only selection."""
from decimal import Decimal as D
from pathlib import Path
import unittest

from annual_tax.engine import AnnualTaxEngine, source_root
from annual_tax.federal import bracket_tax, ordinary_schedule
from annual_tax.policy import Policy
from annual_tax.policy_catalog import load_policy_bundle
from tests.test_team2_annual_api import annual_facts


class LawYearSelectionTests(unittest.TestCase):
    def test_historical_schedule_fixture_remains_valid_for_internal_arithmetic(self):
        # Internal historical fixture verifies the generic bracket calculation;
        # the public engine must not select 2025 law.
        policy = Policy(source_root() / 'TAX_DATA_STANDARD')
        policy.target_year = 2025
        policy.selected_federal_bundle = load_policy_bundle(Path(source_root()) / 'docs/team2/federal_2025_p2_06.json')
        self.assertEqual(bracket_tax(D('103350'), ordinary_schedule(policy, 'single')), D('17651'))
        self.assertEqual(policy.selected_federal_bundle.require('standard_deduction_basic', 'FED', 'single', 'usd').value, D('15750'))
        for filing, upper, expected in (
            ('single', '626350', '188769.75'), ('mfs', '375800', '101077.25'),
            ('mfj', '751600', '202154.50'), ('qss', '751600', '202154.50'),
            ('hoh', '626350', '187031.50'),
        ):
            with self.subTest(filing=filing):
                self.assertEqual(bracket_tax(D(upper), ordinary_schedule(policy, filing)), D(expected))

    def test_historical_events_use_2026_law(self):
        engine = AnnualTaxEngine()
        result = engine.calculate_annual_federal_v1(annual_facts(engine))
        self.assertEqual((result['event_year'], result['law_year']), (2010, 2026))
        self.assertEqual(D(result['bounded_federal_tax']), D('21934'))
        self.assertIsNone(result['federal_total'])

    def test_wrong_policy_identity_rejected(self):
        engine = AnnualTaxEngine()
        facts = annual_facts(engine)
        facts['selected_policy_id'] = 'different-bundle'
        with self.assertRaises(ValueError):
            engine.calculate_annual_federal_v1(facts)

    def test_non_2026_public_years_rejected(self):
        for year in (2024, 2025, 2027, True, '2026'):
            with self.subTest(year=year), self.assertRaises(ValueError):
                AnnualTaxEngine(law_year=year)

    def test_mutated_legacy_snapshot_year_is_rejected(self):
        engine = AnnualTaxEngine()
        engine.policy.target_year = 2025
        with self.assertRaisesRegex(ValueError, '2026'):
            engine.calculate({}, {})
