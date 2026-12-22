"""RMD-1 start-age integration tests for tax engine."""
from __future__ import annotations

import hashlib
import unittest
from decimal import Decimal as D
from pathlib import Path

from annual_tax.engine import AnnualTaxEngine
from annual_tax.ira_distributions import compute
from annual_tax.rmd_rule import start_age

ROOT = Path(__file__).resolve().parents[1]
STATED = {'year_end_balance': 'snapshot_balance', 'no_rollover_transfer_or_qcd': True,
          'no_current_year_nondeductible_contribution': True,
          'required_minimum_distribution': 'at_least_required', 'source_id': 'rmd-v14-test'}


def account():
    return {'account_id': 'IRA1', 'account_type': 'traditional_ira', 'owner': 'primary',
            'tax_bucket': 'tax_deferred', 'value': 100000,
            'account_facts': {'retirement': {'after_tax_basis': 0,
                                             'prior_year_end_balance': 100000,
                                             'distributions_taken_this_year': 0}}}


def calculate(dob, year):
    persona = {'household': {'primary': {'date_of_birth': dob}}}
    return compute(persona, {'accounts': [account()]}, AnnualTaxEngine().policy, year, STATED)


class RmdStartAgeV14(unittest.TestCase):
    def test_shared_rule_boundary_birth_dates_are_used_in_engine_calculation(self):
        expected = {
            '1949-06-30': 72,
            '1949-07-01': 72,
            '1950-12-31': 72,
            '1951-01-01': 73,
            '1958-12-31': 73,
            '1959-01-01': 73,
            '1959-12-31': 73,
            '1960-01-01': 75,
        }
        for dob, expected_age in expected.items():
            with self.subTest(dob=dob):
                result = calculate(dob, 2026)
                rule = result['ledger'][0]['rmd_rule']
                self.assertEqual(rule, {
                    'rule_id': 'RMD-1', 'age': expected_age,
                    'source': start_age(dob)[1],
                    'assumption': start_age(dob)[2],
                })

    def test_born_1962_is_not_required_to_take_an_rmd_at_73(self):
        result = calculate('1962-06-15', 2035)
        entry = result['ledger'][0]
        self.assertEqual(entry['age_reached_in_year'], 73)
        self.assertEqual(entry['rmd_rule']['age'], 75)
        self.assertFalse(entry['rmd_applies'])
        self.assertEqual(D(entry['ira']['required_minimum']), D('0'))

    def test_missing_date_of_birth_uses_the_old_data_row_fallback(self):
        result = compute({'household': {'primary': {}}}, {'accounts': [account()]},
                         AnnualTaxEngine().policy, 2026, STATED)
        rule = result['ledger'][0]['rmd_rule']
        self.assertEqual(rule['age'], 73)
        self.assertIn('E013593', rule['source'])
        self.assertFalse(rule['assumption'])
        self.assertFalse(result['ledger'][0]['rmd_applies'])

    def test_1959_rule_is_flagged_in_result_assumptions(self):
        result = calculate('1959-04-10', 2032)
        self.assertTrue(result['ledger'][0]['rmd_rule']['assumption'])
        self.assertIn('rmd_1959_start_age_assumption', [x['code'] for x in result['assumptions']])

    def test_shared_rule_file_matches_its_pinned_sha256(self):
        source = (ROOT / 'annual_tax' / 'rmd_rule.py').read_bytes()
        expected = (ROOT / 'annual_tax' / 'rmd_rule.sha256').read_text(encoding='ascii').split()[0]
        self.assertEqual(hashlib.sha256(source).hexdigest(), expected)


if __name__ == '__main__':
    unittest.main()
