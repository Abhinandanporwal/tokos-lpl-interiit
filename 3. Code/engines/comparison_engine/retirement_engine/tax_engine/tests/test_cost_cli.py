"""The CLI consumes cost DATA through the engine's public scenario interface."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

from tests.test_ci010_integration import input_numbers
from tests.workspace_temp import TemporaryDirectory
from tests.runtime_data import needs_asset_data

ROOT = Path(__file__).resolve().parents[1]


@needs_asset_data
class CostCommandLineTests(unittest.TestCase):
    def test_combined_cost_tax_cli_summary(self):
        from annual_tax.engine import AnnualTaxEngine
        from tests.test_cost_tax_scenario import CostTaxScenarioTests
        # Reuse explicit synthetic fixture construction, not another test run.
        builder = CostTaxScenarioTests()
        builder.engine = AnnualTaxEngine()
        persona, portfolio, annual, costs = builder.inputs()
        with TemporaryDirectory(dir=ROOT/'outputs') as directory:
            directory = Path(directory)
            for name, value in (('persona', persona), ('portfolio', portfolio), ('annual', annual), ('costs', costs)):
                (directory/(name+'.json')).write_text(json.dumps(input_numbers(value)), encoding='utf-8')
            execution = subprocess.run([sys.executable, '-B', '-m', 'annual_tax',
                    '--persona', str(directory/'persona.json'), '--portfolio', str(directory/'portfolio.json'),
                    '--annual-facts', str(directory/'annual.json'), '--cost-facts', str(directory/'costs.json'),
                    '--summary'], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(execution.returncode, 0, execution.stderr)
        result = json.loads(execution.stdout)
        self.assertEqual(result['law_year'], 2026)
        self.assertEqual(result['annual_federal']['bounded_federal_tax'], '4419.16')
        self.assertIn('cases', result['portfolio']['portfolio_costs'])
        self.assertNotIn('components', result['portfolio'])
