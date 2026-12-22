"""The persona + CI -> facts converter (annual_tax/persona_facts.py), 17 Nov 2026.

Expected figures are worked by hand from the example in examples/annual_return_2026_demo.py (single filer, 150,000 of
wages, the 16,100 standard deduction, 24,734.00 of federal tax) or follow from a rule stated in the module.
"""
from __future__ import annotations

import copy
import json
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax.engine import AnnualTaxEngine
from annual_tax.persona_facts import (CURRENT_PERSONA_VERSION, SWITCH_YEAR_ISSUE, attestation_template,
                                      calculate_year, facts_from_persona_ci, upgrade_persona)

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / 'manual_test' / 'cases' / 'B_persona_ci'
ENGINE = AnnualTaxEngine()


def load():
    return (json.loads((CASE / 'persona.json').read_text(encoding='utf-8')),
            json.loads((CASE / 'ci.json').read_text(encoding='utf-8')))


def full_attestations(year):
    """Everything the engine asks for, stated as TRUE for a synthetic test year (a caller's statement, not the converter's)."""
    return {
        'coverage': {'complete': True, 'income_sources': ['all'], 'source_id': 'test-coverage'},
        'wash_status': {'final': True, 'pending': False, 'coverage_start': '%d-01-01' % year,
                        'coverage_end': '%d-01-30' % (year + 1), 'source_id': 'test-wash'},
        'income': {'scope_supported': True, 'source_id': 'test-income'},
        'deduction': {'method': 'basic_standard', 'eligible': True, 'itemized_amount': None, 'source_id': 'test-deduction'},
        'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True, 'source_id': 'test-comp'},
        'niit': {'applicability': 'not_applicable', 'magi': None, 'investment_income': None, 'source_id': 'test-niit'},
        'credits': {'nonrefundable_eligible': '0', 'source_id': 'test-credits'},
        'other_taxes': {'pre_credit': '0', 'post_credit_excluding_niit': '0', 'complete': True, 'source_id': 'test-other'},
    }


class UpgradeTests(unittest.TestCase):
    def test_a_0_9_0_persona_loses_exactly_the_removed_fields(self):
        persona, _ = load()
        old = copy.deepcopy(persona)
        old['schema_version'] = '0.9.0'
        old['household']['primary']['life_expectancy_age'] = 90
        old['retirement']['horizon_age'] = 95
        old['derived'] = {'funded_ratio': None, 'funded_label': None}
        new, notes = upgrade_persona(old)
        self.assertEqual(new['schema_version'], CURRENT_PERSONA_VERSION)
        self.assertNotIn('life_expectancy_age', new['household']['primary'])
        self.assertNotIn('horizon_age', new['retirement'])
        self.assertNotIn('funded_ratio', new['derived'])
        self.assertNotIn('funded_label', new['derived'])
        self.assertTrue(any('horizon_age' in n for n in notes))
        self.assertEqual(old['retirement']['horizon_age'], 95, 'the input was changed')

    def test_a_current_persona_is_returned_unchanged(self):
        persona, _ = load()
        new, notes = upgrade_persona(persona)
        self.assertEqual(new, persona)
        self.assertEqual(notes, [])

    def test_an_unknown_version_is_refused(self):
        persona, _ = load()
        persona = dict(persona, schema_version='9.9.9')
        with self.assertRaises(ValueError):
            upgrade_persona(persona)
        with self.assertRaises(ValueError):
            upgrade_persona('not a persona')


class ConversionTests(unittest.TestCase):
    def test_without_attestations_the_converter_names_what_is_missing_and_does_not_assume(self):
        persona, ci = load()
        result = facts_from_persona_ci(persona, ci, tax_year=ci['tax_year'], engine=ENGINE)
        self.assertEqual(result['status'], 'needs_input')
        self.assertIsNone(result['household'])
        self.assertIsNone(result['annual_federal_facts'])
        self.assertIn('coverage.complete', result['missing_attestations'])
        self.assertEqual(len(result['missing_attestations']), sum(len(v) for v in attestation_template().values()))

    def test_the_attestation_template_is_all_unset(self):
        template = attestation_template()
        self.assertTrue(all(value is None for group in template.values() for value in group.values()))

    def test_with_attestations_the_converter_is_ready_and_carries_provenance(self):
        persona, ci = load()
        year = ci['tax_year']
        result = facts_from_persona_ci(persona, ci, tax_year=year, attestations=full_attestations(year), engine=ENGINE)
        self.assertEqual(result['status'], 'ready', [i for i in result['issues'] if i['blocking']])
        facts = result['annual_federal_facts']
        self.assertEqual(facts['schema_version'], 'annual_federal_facts')
        self.assertEqual(facts['capital_events'], [])
        self.assertEqual(facts['event_year'], year)
        self.assertIn('filing_status', result['provenance'])
        self.assertIn('income.noncapital_income', result['provenance'])
        self.assertEqual(result['provenance']['coverage'], 'caller attestation coverage (never set by the converter)')

    def test_the_inputs_are_never_mutated(self):
        persona, ci = load()
        a, b, att = copy.deepcopy(persona), copy.deepcopy(ci), full_attestations(ci['tax_year'])
        keep = copy.deepcopy(att)
        facts_from_persona_ci(persona, ci, tax_year=ci['tax_year'], attestations=att, engine=ENGINE)
        self.assertEqual((persona, ci, att), (a, b, keep))

    def test_the_converter_is_deterministic(self):
        persona, ci = load()
        year = ci['tax_year']
        one = facts_from_persona_ci(persona, ci, tax_year=year, attestations=full_attestations(year), engine=ENGINE)
        two = facts_from_persona_ci(persona, ci, tax_year=year, attestations=full_attestations(year), engine=ENGINE)
        self.assertEqual(json.dumps(one, sort_keys=True, default=str), json.dumps(two, sort_keys=True, default=str))

    def test_a_wrong_tax_year_is_blocked_not_converted(self):
        persona, ci = load()
        result = facts_from_persona_ci(persona, ci, tax_year=ci['tax_year'] + 1, attestations=full_attestations(ci['tax_year'] + 1),
                                       engine=ENGINE)
        self.assertEqual(result['status'], 'blocked')
        self.assertIn('event_year_mismatch', [i['code'] for i in result['issues']])

    def test_bad_arguments_raise_value_error(self):
        persona, ci = load()
        with self.assertRaises(ValueError):
            facts_from_persona_ci(persona, ci, mode='sometime', engine=ENGINE)
        with self.assertRaises(ValueError):
            facts_from_persona_ci(persona, ci, tax_year='2026', engine=ENGINE)
        with self.assertRaises(ValueError):
            facts_from_persona_ci(persona, ci, events='none', engine=ENGINE)
        with self.assertRaises(ValueError):
            facts_from_persona_ci(persona, ci, attestations=[1], engine=ENGINE)


class SwitchYearTests(unittest.TestCase):
    def test_in_the_switch_year_events_are_ignored_and_listed(self):
        persona, ci = load()
        year = ci['tax_year']
        event = {'event_id': 'sale-1', 'event_type': 'sale', 'effective_date': '%d-12-01' % year}
        result = facts_from_persona_ci(persona, ci, tax_year=year, attestations=full_attestations(year), engine=ENGINE,
                                       mode='switch_year', events=[event])
        self.assertEqual(result['ignored_events'], ['sale-1'])
        self.assertIn(SWITCH_YEAR_ISSUE[0], [i['code'] for i in result['issues']])
        self.assertEqual(result['event_path']['events'], [], 'a switch-year event reached the tax engine: it would be counted twice')
        self.assertEqual(result['status'], 'ready')


class CalculateYearTests(unittest.TestCase):
    def test_a_ready_client_runs_to_a_federal_and_state_result(self):
        persona, ci = load()
        year = ci['tax_year']
        result = calculate_year(persona, ci, tax_year=year, attestations=full_attestations(year), engine=ENGINE)
        self.assertEqual(result['conversion']['status'], 'ready')
        self.assertIsNotNone(result['federal'])
        self.assertIn(result['federal']['status'], ('provisional', 'needs_input', 'unsupported', 'complete'))
        self.assertIsNotNone(result['state'])

    def test_a_client_that_is_not_ready_is_not_calculated(self):
        persona, ci = load()
        result = calculate_year(persona, ci, tax_year=ci['tax_year'], engine=ENGINE)
        self.assertEqual(result['conversion']['status'], 'needs_input')
        self.assertIsNone(result['federal'])
        self.assertIsNone(result['state'])

    def test_the_state_figure_is_calculated_from_the_annual_federal_result(self):
        # Until 18 Nov 2026 `calculate_year` handed the state calculator the wrapper instead of its `annual_federal` result, so EVERY client got
        # `federal_result_unavailable_for_state_tax`. Wisconsin, single, 133,000 of wages: the state figure must exist and equal the one the events path embeds.
        persona, ci = load()
        persona['household']['state'] = 'WI'
        year = ci['tax_year']
        result = calculate_year(persona, ci, tax_year=year, attestations=full_attestations(year), engine=ENGINE)
        self.assertEqual(result['conversion']['status'], 'ready')
        state = result['state']
        self.assertNotIn('federal_result_unavailable_for_state_tax', state['issues'])
        self.assertIn(state['status'], ('provisional', 'complete'))
        self.assertIsNotNone(state['income_tax'])
        self.assertGreater(D(str(state['income_tax'])), D('0'))
        self.assertEqual(D(str(state['income_tax'])), D(str(result['federal']['state']['income_tax'])))


if __name__ == '__main__':
    unittest.main()
