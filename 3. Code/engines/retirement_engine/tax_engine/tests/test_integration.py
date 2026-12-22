"""Independent integration checks, using supplied fragments and parameter bounds.

Mocked-stage tests isolate orchestration; they are NOT full persona fixtures or
tax expected-results examples. Monetary probes come from supplied tax records.
"""
from __future__ import annotations
import json
from contextlib import ExitStack
from decimal import Decimal, localcontext
from pathlib import Path
from tests.workspace_temp import TemporaryDirectory
import unittest
from unittest.mock import patch

from annual_tax.__main__ import load_json
from annual_tax.core import Component, Context, D, Issue
from annual_tax.engine import AnnualTaxEngine
from annual_tax.realizations import determine
from annual_tax.jurisdictions import calculate_state
from annual_tax.reporting import audit_policy
from tests.new_ci_fixture import make_case

ROOT = Path(__file__).resolve().parents[1]


class IndependentIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()
        cls.policy = cls.engine.policy
        # Exact supplied standard deduction, not an invented household amount.
        cls.probe = cls.policy.number(cls.policy.find(fact_id='L-B0403-V00001')[0], 'usd')

    def _isolated(self, *, federal=None, state=None, local=None, health=None,
                  income=None, realizations=None, year=2026):
        """No client fixture: mocked stages prove assembly behavior only."""
        stages = {
            'inputs.validate': Component('complete', {'structural_valid': True}),
            'realizations.determine': realizations or Component('complete'),
            'federal.assemble_income': income or Component('complete', {'gross_income': self.probe}),
            'federal.calculate': federal or Component('complete', {'federal_total': self.probe}),
            'jurisdictions.calculate_state': state or Component('complete', {'annual_income_tax': D(0)}),
            'jurisdictions.calculate_local': local or Component('complete', {'annual_income_tax': D(0)}),
            'health.calculate': health or Component('complete', {'annual_health_total': D(0)}),
        }
        with ExitStack() as stack:
            for name, value in stages.items():
                stack.enter_context(patch('annual_tax.' + name, return_value=value))
            return self.engine.calculate({'tax_year': year}, {}, 'isolated-stage-boundary-probe')

    def test_actual_documented_fragment_is_missing_not_complete(self):
        # Exact limited facts in current Persona/PERSONAS.md Table 1 and
        # its universal date/year statement. This is not a complete P01 record.
        p = {'schema_version':'0.12.0','persona_id':'P01','tax_year':2026,
             'valuation_date':'2026-11-07','household':{'filing_status':'married_joint',
             'state':'IL','full_year_state_resident':True}}
        c = {'schema_version':'0.1.0'}
        result = self.engine.calculate(p, c)
        self.assertEqual(result['finality_status'], 'needs_input')
        self.assertIsNone(result['annual_income_tax_total'])
        self.assertIsNone(result['effective_rate'])
        paths = {item['path'] for item in result['missing_inputs']}
        self.assertIn('/persona/tax_inputs', paths)
        self.assertIn('/portfolio/accounts', paths)
        self.assertFalse(result['health_included_in_income_tax_total'])

    def test_unknown_local_amount_never_becomes_zero(self):
        result = self._isolated(local=Component('unsupported', {'annual_income_tax': None}, [
            Issue('local_gap', '/household/local_jurisdiction', 'No local base represented.', 'unsupported')]))
        self.assertIsNone(result['annual_income_tax_total'])
        self.assertEqual(result['components']['federal']['values']['federal_total'], str(self.probe))
        self.assertIsNone(result['components']['local']['values']['annual_income_tax'])
        self.assertEqual(result['finality_status'], 'unsupported')

    def test_missing_input_issue_affects_finality_even_with_unsupported_stage(self):
        result = self._isolated(federal=Component('unsupported', {'federal_total': None}, [
            Issue('missing_fact', '/tax_inputs/itemized_amount', 'Applicable amount is unknown.')]))
        self.assertEqual(result['finality_status'], 'needs_input')
        self.assertEqual(result['missing_inputs'][0]['path'], '/tax_inputs/itemized_amount')

    def test_unknown_stored_zero_carryover_remains_unresolved(self):
        # Current valid synthetic record with one existing amount marked unknown.
        keys = ('capital_loss_carryover_short_term', 'capital_loss_carryover_long_term',
                'suspended_passive_losses', 'nol_carryover', 'charitable_carryover')
        pointer = '/tax_inputs/capital_loss_carryover_short_term'
        from annual_tax.inputs import validate
        persona,portfolio = make_case()
        persona['unknown_fields'] = [pointer]
        ctx = Context(persona,portfolio,self.policy,
                      validation=validate(persona,portfolio,self.policy))
        self.assertTrue(ctx.validation.values['structural_valid'])
        result = determine(ctx)
        self.assertIsNone(result.values['carryovers_supplied'][keys[0]])
        self.assertEqual(result.values['carryover_input_states'][keys[0]]['state'], 'unknown')
        self.assertEqual(result.values['carryovers_supplied'][keys[1]], D(0))
        self.assertIsNone(result.values['carryovers_generated'])
        self.assertTrue(any(issue.path == '/persona'+pointer and issue.code == 'unknown_input'
                            for issue in ctx.validation.issues))

    def test_public_api_malformed_objects_return_missing_input(self):
        # Invalid supplied-contract types; no substitute client record is made.
        for persona, portfolio in ((None, {}), ([], {}), ({}, [])):
            with self.subTest(persona_type=type(persona).__name__, portfolio_type=type(portfolio).__name__):
                result = self.engine.calculate(persona, portfolio)
                self.assertEqual(result['finality_status'], 'needs_input')
                self.assertIsNone(result['annual_income_tax_total'])

    def test_unknown_stream_source_prevents_complete_state_jurisdiction_claim(self):
        # Texas no-tax evidence is L-B0087-V00003, but source-state null is unknown.
        ctx = Context({'household': {'state': 'TX', 'full_year_state_resident': True,
                          'other_state_income_states': [], 'filing_status': 'single'},
                       'retirement': {'other_income': [{'source_state': None}]},
                       'unknown_fields': ['/retirement/other_income/0/source_state']}, {}, self.policy)
        result = calculate_state(ctx)
        self.assertNotIn(result.status, ('complete', 'provisional'))
        self.assertTrue(any(issue.status == 'needs_input' for issue in result.issues))

    def test_unrelated_federal_gap_keeps_supported_state_value(self):
        result = self._isolated(federal=Component('unsupported', {'federal_total': None}))
        self.assertEqual(result['components']['state']['values']['annual_income_tax'], '0')
        self.assertIsNone(result['annual_income_tax_total'])

    def test_health_amounts_are_never_added_to_income_tax(self):
        result = self._isolated(health=Component('complete', {'annual_health_total': self.probe}))
        self.assertEqual(result['annual_income_tax_total'], str(self.probe))
        self.assertEqual(result['health_amounts']['annual_health_total'], str(self.probe))
        self.assertFalse(result['health_included_in_income_tax_total'])

    def test_provisional_status_survives_assembly(self):
        result = self._isolated(federal=Component('provisional', {'federal_total': self.probe}, assumptions=[
            {'source_year': '2025', 'policy_year': 2026, 'note': 'Isolated status propagation probe only.'}]))
        self.assertEqual(result['finality_status'], 'provisional')
        self.assertEqual(result['assumptions'][0]['source_year'], '2025')

    def test_snapshot_is_fixed_for_historical_scenario(self):
        first = self._isolated(year=2026)
        second = self._isolated(year=2025)
        self.assertEqual(first['policy_snapshot']['snapshot_id'], second['policy_snapshot']['snapshot_id'])
        self.assertEqual(second['policy_snapshot']['target_year'], 2026)
        self.assertEqual(second['scenario_tax_year'], 2025)

    def test_orchestration_restores_caller_decimal_context(self):
        with localcontext() as caller:
            caller.prec = 9
            result = self._isolated()
            self.assertEqual(caller.prec, 9)
        self.assertEqual(result['annual_income_tax_total'], str(self.probe))

    def test_json_decimal_parse_is_exact(self):
        # Rate fractions are decimals under the current supplied contracts.
        with TemporaryDirectory(dir=ROOT/'outputs') as directory:
            path = Path(directory)/'probe.json'
            path.write_text('{"expense_ratio_net":0.0075}', encoding='utf-8')
            result = load_json(path)
        self.assertEqual(result['expense_ratio_net'], Decimal('0.0075'))

    def test_duplicate_json_keys_are_rejected(self):
        with TemporaryDirectory(dir=ROOT/'outputs') as directory:
            path = Path(directory)/'probe.json'
            path.write_text('{"basis_total":0,"basis_total":null}', encoding='utf-8')
            with self.assertRaises(ValueError):
                load_json(path)

    def test_nonfinite_json_money_is_rejected(self):
        with TemporaryDirectory(dir=ROOT/'outputs') as directory:
            path = Path(directory)/'probe.json'
            for invalid in ('NaN', 'Infinity', '-Infinity'):
                path.write_text('{"basis_total":'+invalid+'}', encoding='utf-8')
                with self.assertRaises(ValueError):
                    load_json(path)

    def test_supplied_loop_evidence_is_linked_without_fetching(self):
        row = self.policy.find(fact_id='L-B0757-V00010')[0]
        reference = self.policy.reference(row)
        self.assertEqual(reference['source_year'], '2026')
        self.assertTrue(reference['self_reviewed'])
        self.assertEqual(reference['evidence']['vid'], row['evidence_id'])
        self.assertTrue(reference['evidence']['quote'])
        self.assertTrue(reference['evidence']['source_sha256'])

    def test_policy_audit_does_not_claim_calculation_coverage(self):
        report = audit_policy(self.policy)
        self.assertEqual(report['loop_missing_evidence'], [])
        self.assertTrue(report['unit_anomalies'])
        self.assertIn('Inventory only', report['coverage_scope'])
        self.assertNotIn('2027', report['by_year'])

    def test_trace_stage_and_deferred_module_identity_survive(self):
        result = self._isolated(federal=Component('complete', {'federal_total': self.probe},
            trace=[{'operation': 'isolated_assembly_trace', 'fact_id': 'L-B0403-V00001'}]))
        self.assertEqual(result['trace'][0]['stage'], 'federal')
        self.assertEqual(result['deferred_integrations']['status'], 'deferred')
        self.assertFalse(result['deferred_integrations']['deduction_or_basis_effect_assumed'])
        self.assertIn('forfeited_annuity_guarantees', result['deferred_integrations']['modules'])


if __name__ == '__main__':
    unittest.main()
