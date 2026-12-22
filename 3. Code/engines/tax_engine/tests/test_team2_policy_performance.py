"""Regression checks for policy lookup behavior, including mutable rows."""
from decimal import Decimal
from copy import deepcopy
from dataclasses import asdict
import pickle
import unittest
from unittest.mock import patch

from annual_tax.policy import Policy
from annual_tax.policy_catalog import PolicyBundle, PolicyFact, PolicyLookupError, load_policy_bundle


class PolicyLookupRegressionTests(unittest.TestCase):
    def test_policy_format_version_requires_integer_not_boolean_or_float(self):
        # JSON true and 1.0 compare equal to Python integer 1 but are not v1.
        for version in ('true', '1.0'):
            payload = '{"format_version":' + version + ',"bundle_id":"test","law_year":2026,"groups":[]}'
            with self.subTest(version=version), patch('pathlib.Path.read_text', return_value=payload):
                with self.assertRaises(ValueError):
                    load_policy_bundle('unused.json')

    def test_legacy_find_reflects_row_and_list_mutation(self):
        policy = Policy.__new__(Policy)
        first = {'jurisdiction': 'FED', 'param': 'rate', 'value': '1'}
        second = {'jurisdiction': 'IL', 'param': 'rate', 'value': '2'}
        policy.rows = [first, second]
        self.assertEqual(policy.find(jurisdiction='FED'), [first])
        first['jurisdiction'] = 'IL'
        policy.rows.append({'jurisdiction': 'FED', 'param': 'rate', 'value': '3'})
        self.assertEqual([r['value'] for r in policy.find(jurisdiction='FED')], ['3'])
        self.assertEqual([r['value'] for r in policy.find(jurisdiction='IL', param='rate')], ['1', '2'])
        self.assertEqual(len(policy.find()), 3)

    def test_bundle_lookup_preserves_applicability_and_duplicate_refusal(self):
        def fact(value, start, end):
            return PolicyFact('rate', 'FED', 'all', 'fraction', Decimal(value),
                              2024, start, end, 'synthetic', 'synthetic')
        good = PolicyBundle('test', 2025, [fact('.1', 2025, 2025), fact('.2', 2026, 2026)])
        self.assertEqual(good.require('rate', 'FED', 'all', 'fraction').value, Decimal('.1'))
        self.assertIs(deepcopy(good), good)
        self.assertNotIn('_index', asdict(good))
        restored = pickle.loads(pickle.dumps(good))
        self.assertEqual(restored.identity, good.identity)
        self.assertEqual(restored.require('rate', 'FED', 'all', 'fraction').value, Decimal('.1'))
        duplicate = PolicyBundle('test', 2025, [fact('.1', 2025, 2025), fact('.1', 2024, 2026)])
        with self.assertRaises(PolicyLookupError):
            duplicate.require('rate', 'FED', 'all', 'fraction')
