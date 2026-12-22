"""Independent CI 0.1.0 integration checks on authorized synthetic records.

Contracts and policy are supplied material only. The invented monetary choices
below are client-test facts, never invented legal parameters or supplied records.
"""
from __future__ import annotations
from copy import deepcopy
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tests.workspace_temp import TemporaryDirectory
import unittest

from annual_tax.core import Context, D
from annual_tax.engine import AnnualTaxEngine, source_root
from annual_tax.federal import assemble_income, additional_medicare_from_tax_bases
from annual_tax.reporting import summarize
from tests.new_ci_fixture import PERSONA_FIXTURE, make_case, make_account, reconcile

PROJECT = Path(__file__).resolve().parents[1]
NEW_SOURCE = 'CI_PI/ci/schema/ci.schema.json'


def input_numbers(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {key: input_numbers(item) for key,item in value.items()}
    if isinstance(value, list):
        return [input_numbers(item) for item in value]
    return value


def source_single_regular(gross):
    """Independent direct-CSV integration of supplied 2026 single brackets."""
    with (source_root()/'TAX_DATA_STANDARD/tables/federal_facts.csv').open(encoding='utf-8-sig') as stream:
        rows = list(csv.DictReader(stream))
    standard = [r for r in rows if r['param']=='standard_deduction' and r['filing_status']=='single' and r['tax_year']=='2026']
    assert len(standard)==1
    taxable = max(D(0), D(gross)-D(standard[0]['value_std']))
    bands = {}
    for row in rows:
        if row['param'].startswith('ordinary_brackets.') and row['filing_status']=='single' and row['tax_year']=='2026':
            bands.setdefault(int(row['condition'].removeprefix('row ')),{})[row['param']] = D(row['value_std'])
    result,lower = D(0),D(0)
    for _,band in sorted(bands.items()):
        upper=band.get('ordinary_brackets.up_to_taxable_income',taxable)
        result += max(D(0),min(taxable,upper)-lower)*band['ordinary_brackets.rate']
        lower=upper
    return result


class CI010IndependentIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def roth_case(self):
        persona,ci = make_case()
        ci['accounts'] = [make_account('roth_ira', 'A_ROTH_REVIEW')]
        ci['accounts'][0]['account_facts']['roth']['distributions_this_year'] = {
            'amount': 10000, 'taxable_part': 2500}
        reconcile(persona,ci)
        return persona,ci

    def test_public_api_selects_original_nested_contract_and_hash(self):
        persona,ci = make_case()
        result = self.engine.calculate(persona,ci)
        self.assertTrue(result['components']['validation']['values']['structural_valid'])
        self.assertEqual(result['policy_snapshot']['selected_ci_contract'], NEW_SOURCE)
        actual = hashlib.sha256((source_root()/NEW_SOURCE).read_bytes()).hexdigest()
        self.assertEqual(result['policy_snapshot']['input_contracts_sha256'][NEW_SOURCE], actual)
        self.assertEqual(result['scenario_id'], ci['ci_id'])
        self.assertNotIn('ci_portfolio_id', ci)

    def test_current_fixture_and_sources_are_project_relative(self):
        self.assertEqual(PERSONA_FIXTURE,PROJECT/'tests/fixtures/persona_current.json')
        self.assertTrue(PERSONA_FIXTURE.is_file())
        self.assertEqual(source_root(),PROJECT)

    def test_noncurrent_declared_schema_is_rejected_without_fallback(self):
        persona,ci = make_case()
        ci['schema_version'] = '1.0.0'
        result = self.engine.calculate(persona,ci)
        self.assertFalse(result['components']['validation']['values']['structural_valid'])
        self.assertEqual(result['finality_status'],'needs_input')
        self.assertEqual(result['policy_snapshot']['selected_ci_contract'],NEW_SOURCE)
        self.assertIsNone(result['annual_income_tax_total'])

    def test_annual_amounts_remain_null_with_known_snapshot(self):
        persona,ci = make_case()
        result = self.engine.calculate(persona,ci)
        self.assertIsNone(result['annual_income_tax_total'])
        self.assertIsNone(result['components']['income']['values']['gross_income'])
        self.assertIsNone(result['components']['income']['values']['agi'])
        for key in ('federal_total','agi','taxable_income','regular_income_tax'):
            self.assertIsNone(result['components']['federal']['values'][key])
        self.assertNotEqual(result['finality_status'], 'complete')

    def test_no_sale_or_yield_payment_inferred(self):
        persona,ci = make_case()
        holding = ci['accounts'][0]['holdings'][0]
        holding['lots'][0]['basis_total'] = 40000
        holding['income'].update(trailing_yield=D('.10'), qualified_dividend=D(1))
        result = self.engine.calculate(persona,ci)
        realized = result['components']['realizations']['values']
        self.assertEqual(D(realized['embedded_gain_long_term']), D(60000))
        self.assertEqual(realized['reported_taxable_events'], [])
        self.assertIsNone(realized['taxable_events'])
        self.assertIsNone(realized['realized_long_term_gain'])
        self.assertEqual(D(result['components']['income']['values']['represented_income_gross']), D(133000))

    def test_reported_roth_part_is_included_once(self):
        persona,ci = self.roth_case()
        result = self.engine.calculate(persona,ci)
        income = result['components']['income']['values']
        events = result['components']['realizations']['values']['reported_taxable_events']
        self.assertEqual(len(events), 1)
        self.assertEqual(D(events[0]['amount']), D(2500))
        self.assertEqual(D(income['represented_income_gross']), D(135500))
        rows = [entry for entry in income['ledger'] if entry['character'] == 'reported_roth_distribution']
        self.assertEqual(len(rows), 1)
        self.assertFalse(events[0]['distribution_ordering_verified'])
        self.assertIsNone(events[0]['additional_tax'])

    def test_unknown_roth_default_is_not_known_zero(self):
        persona,ci = self.roth_case()
        path = '/accounts/0/account_facts/roth/distributions_this_year/taxable_part'
        ci['accounts'][0]['account_facts']['roth']['distributions_this_year']['taxable_part'] = 0
        ci['unknown_fields'] = [path]
        result = self.engine.calculate(persona,ci)
        self.assertTrue(result['components']['validation']['values']['structural_valid'])
        self.assertEqual(result['finality_status'], 'needs_input')
        self.assertIsNone(result['components']['income']['values']['represented_income_gross'])
        self.assertIsNone(result['components']['realizations']['values']['reported_taxable_events'][0]['amount'])

    def test_duplicate_account_identity_blocks_event_processing(self):
        persona,ci = self.roth_case()
        ci['accounts'].append(deepcopy(ci['accounts'][0]))
        reconcile(persona,ci)
        result = self.engine.calculate(persona,ci)
        self.assertFalse(result['components']['validation']['values']['structural_valid'])
        self.assertIsNone(result['annual_income_tax_total'])
        self.assertIsNone(result['components']['realizations']['values']['taxable_events'])

    def test_internal_duplicate_reported_event_is_never_added_twice(self):
        from annual_tax.inputs import validate
        from annual_tax.realizations import determine
        persona,ci = self.roth_case()
        ctx = Context(persona,ci,self.engine.policy)
        ctx.validation = validate(persona,ci,self.engine.policy)
        ctx.realizations = determine(ctx)
        ctx.realizations.values['reported_taxable_events'].append(
            deepcopy(ctx.realizations.values['reported_taxable_events'][0]))
        income = assemble_income(ctx)
        self.assertIsNone(income.values['represented_income_gross'])
        self.assertTrue(any(issue.code == 'duplicate_reported_event' for issue in income.issues))
        self.assertEqual(len([r for r in income.values['ledger'] if r['character']=='reported_roth_distribution']), 1)

    def test_compact_output_has_no_trace_and_no_annual_zero_fill(self):
        persona,ci = self.roth_case()
        compact = summarize(self.engine.calculate(persona,ci))
        def keys(value):
            if isinstance(value,dict):
                for key,item in value.items():
                    yield key
                    yield from keys(item)
            elif isinstance(value,list):
                for item in value:
                    yield from keys(item)
        self.assertNotIn('trace', set(keys(compact)))
        self.assertNotIn('components', compact)
        self.assertIsNone(compact['annual']['income_tax_total'])
        self.assertIsNone(compact['annual']['federal_income_tax'])
        self.assertEqual(compact['policy']['selected_ci_contract'], NEW_SOURCE)
        self.assertIn('Diagnostics are not complete annual liabilities', compact['scope_note'])

    def test_cli_accepts_nested_record_and_summary_flag(self):
        persona,ci = self.roth_case()
        with TemporaryDirectory(dir=PROJECT/'outputs') as directory:
            directory = Path(directory)
            for name,value in [('persona.json',persona),('ci.json',ci)]:
                (directory/name).write_text(json.dumps(input_numbers(value)),encoding='utf-8')
            execution = subprocess.run([sys.executable,'-B','-m','annual_tax','--persona',str(directory/'persona.json'),
                '--portfolio',str(directory/'ci.json'),'--summary'], cwd=PROJECT, capture_output=True,text=True)
            self.assertEqual(execution.returncode, 0, execution.stderr)
            compact = json.loads(execution.stdout)
        self.assertEqual(compact['policy']['selected_ci_contract'], NEW_SOURCE)
        self.assertIsNone(compact['annual']['income_tax_total'])
        self.assertEqual(D(compact['diagnostics_only']['regular_rate_schedule_tax_on_represented_income']),source_single_regular(135500))

    def test_earlier_combined_medicare_rule_marks_helper_provisional(self):
        # L-B0013-V00052 is a supplied 2025 rule used with 2026 parameters.
        result = additional_medicare_from_tax_bases(D(300000),D(0),'single',self.engine.policy)
        self.assertTrue(any(a.get('code')=='earlier_policy' and a.get('fact_id')=='L-B0013-V00052' for a in result.assumptions))
        self.assertEqual(result.status,'provisional')

    def test_qualified_annuity_stream_is_not_nii(self):
        # Supplied exclusion rule L-B0013-V00013; qualified is existing Persona field.
        persona,ci = make_case()
        persona['retirement']['other_income'] = [{'type':'annuity','owner':'primary',
            'annual_amount':5000,'start_age':18,'end_age':None,'inflation_indexed':False,
            'taxable_fraction':1,'after_tax_basis':0,'source_state':'TX','foreign_source_country':None,
            'sponsor_type':None,'material_participation':None,'personal_use_days':None,
            'qualified':True,'state_exempt':False,'withholding':0}]
        result = self.engine.calculate(persona,ci)
        income=result['components']['income']['values']
        federal=result['components']['federal']['values']
        self.assertEqual(D(income['represented_income_gross']),D(138000))
        self.assertEqual(D(federal['represented_investment_income_before_allocable_deductions']),D(0))
        self.assertEqual(D(federal['niit_on_represented_receipts']),D(0))
        self.assertIsNone(federal['niit'])

    def test_obsolete_flat_shape_is_rejected_without_conversion(self):
        persona,_ = make_case()
        # Obsolete keys are a deliberate invalid-input probe, never a loaded
        # earlier schema or a supported migration/fallback path.
        result = self.engine.calculate(persona,{'ci_portfolio_id':'OBSOLETE_PROBE','holdings':[]})
        self.assertFalse(result['components']['validation']['values']['structural_valid'])
        self.assertEqual(result['finality_status'],'needs_input')
        self.assertEqual(result['policy_snapshot']['selected_ci_contract'], NEW_SOURCE)
        self.assertIsNone(result['annual_income_tax_total'])

    def test_source_contracts_and_policy_are_read_only(self):
        paths = [source_root()/path for path in (NEW_SOURCE,
            'CI_PI/ci/schema/CI_SCHEMA.md','Persona/PERSONA_SCHEMA.md',
            'TAX_DATA_STANDARD/tables/federal_facts.csv','TAX_DATA_STANDARD/tables/rules_text.csv')]
        before = {str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
        persona,ci = self.roth_case()
        self.engine.calculate(persona,ci)
        after = {str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
        self.assertEqual(before,after)


if __name__ == '__main__':
    unittest.main()
