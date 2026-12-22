"""Offline policy invariants, grounded in supplied guide/schema/records."""
import unittest
from decimal import Decimal
from annual_tax.engine import AnnualTaxEngine
from annual_tax.policy import PolicyError
from annual_tax.reporting import audit_policy

class PolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = AnnualTaxEngine().policy

    def test_guide_main_table_count_and_fixed_year(self):
        # 00_TAX_DATA_GUIDE.md section 2: six main tables contain 34,550 facts.
        self.assertEqual(len(self.policy.rows), 34550)
        self.assertTrue(all(r['tax_year']=='undated' or int(r['tax_year'])<=2026 for r in self.policy.rows))
        self.assertEqual(self.policy.snapshot()['target_year'], 2026)

    def test_all_loop_facts_resolve_supplied_evidence(self):
        # schemas/evidence_loop.schema.json: fact.evidence_id links to evidence.vid.
        for row in self.policy.rows:
            if row['source']=='loop':
                ev = self.policy.evidence(row)
                self.assertEqual(ev['vid'], row['evidence_id'])
                self.assertTrue(ev['quote'])
                self.assertTrue(ev['source_sha256'])

    def test_fallback_reference_preserves_actual_year(self):
        row = next(r for r in self.policy.rows if r['is_fallback']=='1')
        ref = self.policy.reference(row)
        self.assertTrue(ref['is_fallback'])
        self.assertEqual(ref['source_year'], row['tax_year'])
        self.assertLess(int(ref['source_year']), 2026)

    def test_anomalous_unit_is_never_used_as_zero(self):
        # logs/UNIT_ANOMALIES.csv: ambiguous units have blank value_std.
        row = self.policy.find(fact_id='L-B0208-V00049')[0]
        with self.assertRaises(PolicyError):
            self.policy.number(row, 'fraction')

    def test_fraction_units_and_source_decimal(self):
        row = next(r for r in self.policy.rows if r['unit_std']=='fraction' and r['value_std'] and not r['unit_flag'])
        self.assertEqual(self.policy.number(row,'fraction'),Decimal(row['value_std']))
        with self.assertRaises(PolicyError):
            self.policy.number(row,'usd')

    def test_self_reviewed_status_survives(self):
        row = self.policy.find(fact_id='L-B0757-V00010')[0]
        self.assertTrue(self.policy.reference(row)['self_reviewed'])

    def test_audit_does_not_claim_executable_coverage(self):
        audit = audit_policy(self.policy)
        self.assertEqual(audit['loop_missing_evidence'], [])
        self.assertEqual(len(audit['unit_anomalies']),22)
        self.assertIn('Inventory only',audit['coverage_scope'])

if __name__=='__main__':
    unittest.main()
