"""Public snapshot inputs cannot certify annual capital carryovers."""
import unittest
from unittest.mock import patch

from annual_tax.capital_tax import calculate_capital_year
from annual_tax.engine import AnnualTaxEngine
from tests.new_ci_fixture import make_case


class PublicCarryoverIntegrationTests(unittest.TestCase):
    def test_public_path_calls_capital_stage_without_inventing_events(self):
        engine = AnnualTaxEngine()
        persona, portfolio = make_case()
        with patch('annual_tax.capital_tax.calculate_capital_year', wraps=calculate_capital_year) as stage:
            result = engine.calculate(persona, portfolio)
        stage.assert_called_once()
        call = stage.call_args.kwargs
        self.assertIsNone(call['events'])
        self.assertIsNone(call['taxable_income'])
        self.assertIsNone(call['coverage_complete'])
        self.assertIsNone(call['wash_adjustments_final'])
        self.assertIsNone(call['pending_wash_sales'])
        self.assertIsNone(call['worksheet_applicability_confirmed'])
        self.assertIsNone(result['carryovers']['generated'])
        self.assertIsNone(result['annual_income_tax_total'])
        trace = [t for t in result['trace'] if t.get('operation') == 'annual_capital_netting']
        self.assertEqual(len(trace), 1)
        self.assertEqual(trace[0]['status'], 'needs_input')
        self.assertIn('annual_events_missing', trace[0]['issues'])
        self.assertIn('wash_adjustments_unresolved', trace[0]['issues'])

    def test_invalid_inputs_do_not_run_capital_stage(self):
        engine = AnnualTaxEngine()
        persona, portfolio = make_case()
        portfolio['schema_version'] = 'invalid'
        with patch('annual_tax.capital_tax.calculate_capital_year', wraps=calculate_capital_year) as stage:
            result = engine.calculate(persona, portfolio)
        stage.assert_not_called()
        self.assertIsNone(result['carryovers']['generated'])
