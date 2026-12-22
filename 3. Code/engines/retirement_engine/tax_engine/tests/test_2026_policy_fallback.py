"""Synthetic policy records test fallback mechanics, not real tax law."""
from decimal import Decimal
import unittest
from unittest.mock import patch

from annual_tax.engine import AnnualTaxEngine
from annual_tax.policy_catalog import PolicyBundle, PolicyFact, PolicyLookupError, with_latest_fallback, fallback_facts
from annual_tax.reporting import summarize
from tests.test_team2_annual_api import annual_facts


def fact(name, value, source, start, end, status='single'):
    return PolicyFact(name, 'FED', status, 'usd', Decimal(value), source, start, end,
                      'synthetic authority', 'synthetic')


class FixedLawAndFallbackTests(unittest.TestCase):
    def test_only_2026_can_be_selected(self):
        self.assertEqual(AnnualTaxEngine().policy.target_year, 2026)
        for year in (2025, 2027, True, '2026'):
            with self.subTest(year=year), self.assertRaises(ValueError):
                AnnualTaxEngine(law_year=year)

    def test_historical_event_uses_2026_law(self):
        engine = AnnualTaxEngine()
        result = engine.calculate_annual_federal_v1(annual_facts(engine))
        self.assertEqual(result['event_year'], 2010)
        self.assertEqual(result['law_year'], 2026)
        self.assertEqual(Decimal(result['bounded_federal_tax']), Decimal('21934'))
        self.assertEqual(result['policy_fallback_facts'], [])

    def test_fallback_chooses_latest_older_law_and_records_source(self):
        current = PolicyBundle('current', 2026, (fact('current', '10', 2025, 2026, 2026),))
        older = PolicyBundle('old', 2024, (fact('missing', '20', 2024, 2024, 2024),))
        newer = PolicyBundle('newer', 2025, (fact('missing', '30', 2025, 2025, 2025),
                                               fact('current', '999', 2025, 2025, 2025)))
        result = with_latest_fallback(current, [older, newer])
        self.assertEqual(result.require('current', 'FED', 'single', 'usd').value, Decimal('10'))
        self.assertEqual(result.require('missing', 'FED', 'single', 'usd').value, Decimal('30'))
        self.assertEqual(fallback_facts(result)[0]['prior_law_year'], 2025)
        self.assertEqual(fallback_facts(result)[0]['source_year'], 2025)

    def test_ambiguous_latest_or_missing_is_not_silently_chosen(self):
        current = PolicyBundle('current', 2026, ())
        prior = PolicyBundle('prior', 2025, (fact('missing', '1', 2025, 2025, 2025),
                                              fact('missing', '2', 2025, 2025, 2025)))
        with self.assertRaises(PolicyLookupError):
            with_latest_fallback(current, [prior])
        with self.assertRaises(PolicyLookupError):
            current.require('absent', 'FED', 'single', 'usd')

    def test_later_sources_and_future_bundles_are_not_used(self):
        current = PolicyBundle('current', 2026, ())
        future_source = PolicyBundle('old', 2025, (fact('missing', '1', 2027, 2025, 2025),))
        future_bundle = PolicyBundle('future', 2027, (fact('missing', '2', 2027, 2027, 2027),))
        result = with_latest_fallback(current, [future_source, future_bundle])
        self.assertEqual(fallback_facts(result), [])
        with self.assertRaises(PolicyLookupError):
            result.require('missing', 'FED', 'single', 'usd')

    def test_public_result_exposes_available_fallback_provenance(self):
        prior = PolicyBundle('synthetic', 2025, (fact('synthetic_missing', '30', 2025, 2025, 2025),))
        with patch('annual_tax.engine.with_latest_fallback',
                   side_effect=lambda current, unused: with_latest_fallback(current, [prior])):
            engine = AnnualTaxEngine()
        result = engine.calculate_annual_federal_v1(annual_facts(engine))
        self.assertEqual(result['policy_fallback_facts'][0]['parameter'], 'synthetic_missing')
        self.assertEqual(result['policy_fallback_facts'][0]['status'], 'prior_value_not_verified_for_target_year')
        self.assertEqual(result['status'], 'provisional')
        summary = summarize({'policy_snapshot': {'policy_fallback_facts': result['policy_fallback_facts']}})
        self.assertEqual(summary['policy']['policy_fallback_facts'][0]['prior_law_year'], 2025)

    def test_mutated_law_year_is_rejected_on_public_methods(self):
        engine = AnnualTaxEngine()
        facts = annual_facts(engine)
        engine.policy.target_year = 2025
        for method, value in ((engine.calculate_annual_federal_v1, facts),
                              (engine.calculate_illinois_resident_v1, {}),
                              (engine.calculate_standard_deduction_v1, {})):
            with self.subTest(method=method.__name__), self.assertRaisesRegex(ValueError, '2026'):
                method(value)
