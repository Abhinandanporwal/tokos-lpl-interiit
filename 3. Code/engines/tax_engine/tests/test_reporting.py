"""Compact reports must keep nulls and distinguish diagnostics from annual totals."""
import unittest
from annual_tax.reporting import summarize

class ReportingTests(unittest.TestCase):
    def test_nulls_preserved_and_evidence_omitted(self):
        # Output-shape boundary probe, not a client record or tax-law expectation.
        result={'finality_status':'unsupported','annual_income_tax_total':None,
                'components':{'federal':{'status':'unsupported','values':{'regular_rate_schedule_tax_on_represented_income':'0'}}},
                'trace':[{'large_policy_evidence':'output-only probe'}],
                'unsupported_rules':[{'code':'gap','path':'/','status':'unsupported','message':'gap'}]*2}
        summary=summarize(result)
        self.assertIsNone(summary['annual']['income_tax_total'])
        self.assertIsNone(summary['annual']['federal_income_tax'])
        self.assertEqual(summary['diagnostics_only']['regular_rate_schedule_tax_on_represented_income'],'0')
        self.assertEqual(len(summary['unsupported']),1)
        self.assertNotIn('trace',summary)

    def test_empty_report_is_unavailable_not_zero(self):
        summary=summarize({})
        self.assertTrue(all(value is None for value in summary['annual'].values()))

if __name__=='__main__':unittest.main()
