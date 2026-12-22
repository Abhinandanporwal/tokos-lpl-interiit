"""Run from project root: python examples/policy_boundary_probe.py (offline)."""
from pathlib import Path
import json
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from annual_tax.engine import AnnualTaxEngine
from annual_tax.core import serialize
from annual_tax.health import irmaa_monthly_tier

policy = AnnualTaxEngine().policy
row = policy.find(fact_id='L-B0757-V00010')[0]
boundary = policy.number(row, 'usd')
result = {'kind': 'parameter_boundary_probe_not_client_record',
          'boundary_source': policy.reference(row),
          'conditional_monthly_result': irmaa_monthly_tier(policy, boundary, 'single')}
destination = Path(__file__).resolve().parents[1]/'outputs/medicare_boundary.result.json'
destination.write_text(json.dumps(serialize(result), indent=2)+'\n', encoding='utf-8')
print(destination)
