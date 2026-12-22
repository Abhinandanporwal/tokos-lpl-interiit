"""Current-contract and Persona helper tests, using authorized synthetic cases.

Expected constraints come only from Persona/PERSONA_SCHEMA.md and
CI_PI/ci/schema/{ci.schema.json,CI_SCHEMA.md}. There is no legacy intake route.
"""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace

from annual_tax.core import D
from annual_tax.inputs import CI_SOURCE, PERSONA_SOURCE, _field_states, _schema_issues, age_on, load_contract, lookup, pointer, validate
from annual_tax.new_ci import NEW_CI_GUIDE, load_new_contract
from tests.new_ci_fixture import make_case

SOURCE = Path(__file__).resolve().parents[1]


class SuppliedContractTests(unittest.TestCase):
    policy = SimpleNamespace(root=SOURCE / 'TAX_DATA_STANDARD')

    @classmethod
    def setUpClass(cls):
        cls.persona_schema = load_contract(SOURCE, PERSONA_SOURCE)
        cls.ci_schema = load_contract(SOURCE, CI_SOURCE)

    def test_only_current_canonical_schema_paths_are_configured(self):
        self.assertEqual(CI_SOURCE, 'CI_PI/ci/schema/ci.schema.json')
        self.assertEqual(NEW_CI_GUIDE, 'CI_PI/ci/schema/CI_SCHEMA.md')
        self.assertEqual(self.ci_schema['properties']['schema_version'], {'enum': ['0.1.0', '0.1.1', '0.1.2']})      #: 0.1.1 and 0.1.2 are additive

    def test_json_schema_and_current_guide_are_identical(self):
        self.assertEqual(self.ci_schema, load_contract(SOURCE, NEW_CI_GUIDE))
        self.assertEqual(load_new_contract(SOURCE), self.ci_schema)

    def test_loader_does_not_substitute_another_schema_when_requested_path_absent(self):
        with self.assertRaises(FileNotFoundError):
            load_contract(SOURCE, 'CI_PI/nonexistent_schema.json')

    def test_missing_persona_fields_are_exact_and_do_not_echo_values(self):
        result = _schema_issues({}, self.persona_schema, '/persona', PERSONA_SOURCE)
        self.assertIn('/persona/household', {issue.path for issue in result})
        self.assertIn('/persona/tax_inputs', {issue.path for issue in result})
        self.assertTrue(all(issue.code == 'schema_invalid' for issue in result))

    def test_legacy_flat_record_is_rejected_without_route_or_field_conversion(self):
        persona, _ = make_case()
        legacy = {'ci_portfolio_id': 'REJECTED_FLAT_SHAPE', 'persona_id': persona['persona_id'], 'generation_tier': 'realistic', 'valuation_date': persona['valuation_date'], 'total_market_value': 0, 'holdings': []}
        result = validate(persona, legacy, self.policy)
        self.assertFalse(result.values['structural_valid'])
        self.assertEqual(result.values['contract_source'], CI_SOURCE)
        self.assertTrue(any(issue.path == '/portfolio/accounts' for issue in result.issues))
        self.assertNotIn('accounts', legacy)

    def test_current_required_version_cannot_be_omitted(self):
        persona, ci = make_case()
        del ci['schema_version']
        result = validate(persona, ci, self.policy)
        self.assertFalse(result.values['structural_valid'])
        self.assertTrue(any(issue.path == '/portfolio/schema_version' for issue in result.issues))

    def test_undefined_transaction_extension_cannot_be_ignored(self):
        persona, ci = make_case()
        ci['transactions'] = []
        result = validate(persona, ci, self.policy)
        self.assertFalse(result.values['structural_valid'])
        self.assertTrue(any(issue.code == 'schema_invalid' for issue in result.issues))

    def test_declared_ci_money_minimum_rejects_negative_basis(self):
        schema = self.ci_schema['$defs']['money_or_null']
        self.assertEqual(_schema_issues(D('-0.01'), schema, '/basis_total', CI_SOURCE)[0].code, 'schema_invalid')
        self.assertEqual(_schema_issues(D('0'), schema, '/basis_total', CI_SOURCE), [])

    def test_supplied_date_format_is_enforced(self):
        schema = self.ci_schema['$defs']['date']
        self.assertEqual(_schema_issues('2026-11-07', schema, '/date', CI_SOURCE), [])
        self.assertEqual(len(_schema_issues('2026-02-30', schema, '/date', CI_SOURCE)), 1)

    def test_married_joint_requires_spouse_object(self):
        schema = {'$defs': self.persona_schema['$defs'], **self.persona_schema['properties']['household']}
        issues = _schema_issues({'filing_status': 'married_joint', 'spouse': None}, schema, '/household', PERSONA_SOURCE)
        self.assertTrue(any(issue.path == '/household/spouse' for issue in issues))

    def test_hoh_requires_dependent(self):
        schema = {'$defs': self.persona_schema['$defs'], **self.persona_schema['properties']['household']}
        issues = _schema_issues({'filing_status': 'head_of_household', 'dependents': [], 'spouse': None}, schema, '/household', PERSONA_SOURCE)
        self.assertTrue(any(issue.path == '/household/dependents' for issue in issues))

    def test_unknown_zero_differs_from_known_zero(self):
        fragment = {'tax_inputs': {'capital_loss_carryover_short_term': 0}, 'unknown_fields': ['/tax_inputs/capital_loss_carryover_short_term']}
        states = _field_states(fragment)
        self.assertEqual(states['/tax_inputs/capital_loss_carryover_short_term'], 'unknown')
        fragment['unknown_fields'] = []
        self.assertNotIn('/tax_inputs/capital_loss_carryover_short_term', _field_states(fragment))

    def test_intentionally_unset_and_not_applicable_are_distinct(self):
        fragment = {'retirement': {'checkpoint_ages': []}, 'profile': {'client_inflation_rate': None}, 'household': {'filing_status': 'single', 'spouse': None, 'mfs_facts': None}, 'unknown_fields': []}
        states = _field_states(fragment)
        self.assertEqual(states['/retirement/checkpoint_ages'], 'intentionally_unset')
        self.assertEqual(states['/profile/client_inflation_rate'], 'intentionally_unset')
        self.assertEqual(states['/household/spouse'], 'not_applicable')

    def test_json_pointers_preserve_array_relationships(self):
        self.assertEqual(lookup({'other_income': [{'owner': 'primary'}]}, '/other_income/0/owner'), (True, 'primary'))
        self.assertEqual(lookup({'other_income': []}, '/other_income/0/owner'), (False, None))
        self.assertEqual(lookup({'other_income': [{'owner': 'primary'}]}, '/other_income/-1/owner'), (False, None))
        self.assertEqual(lookup({'other_income': [{'owner': 'primary'}]}, '/other_income/00/owner'), (False, None))
        self.assertEqual(lookup({'bad~2': 0}, '/bad~2'), (False, None))
        self.assertEqual(lookup({'a/b': {'~': 0}}, '/a~1b/~0'), (True, 0))
        self.assertEqual(pointer(['a/b', '~']), '/a~1b/~0')

    def test_age_at_persona_minimum_boundary_uses_valuation_date(self):
        self.assertEqual(age_on('2008-11-07', '2026-11-07'), 18)
        self.assertEqual(age_on('2008-11-08', '2026-11-07'), 17)

    def test_incomplete_records_return_structured_missing_input(self):
        result = validate({}, {}, self.policy)
        self.assertEqual(result.status, 'needs_input')
        self.assertFalse(result.values['structural_valid'])
        self.assertEqual(result.values['contract_source'], CI_SOURCE)

    def test_nonfinite_money_is_actionable_instead_of_raising(self):
        result = validate({'wealth': {'investable_wealth': D('NaN')}}, {}, self.policy)
        self.assertFalse(result.values['structural_valid'])
        self.assertEqual(result.issues[0].path, '/persona/wealth/investable_wealth')

    def test_unknown_nonzero_requires_flagged_default_provenance(self):
        persona, ci = make_case()
        persona['retirement']['withdrawal_rate'] = 1
        persona['unknown_fields'] = ['/retirement/withdrawal_rate']
        result = validate(persona, ci, self.policy)
        self.assertTrue(any(i.code == 'cross_field_invalid' and i.path == '/persona/retirement/withdrawal_rate' for i in result.issues))

    def test_unknown_parent_pointer_prevents_consuming_descendants(self):
        persona, ci = make_case()
        persona['unknown_fields'] = ['/tax_inputs']
        result = validate(persona, ci, self.policy)
        self.assertFalse(result.values['structural_valid'])
        self.assertTrue(any(i.code == 'cross_field_invalid' and i.path == '/persona/tax_inputs' for i in result.issues))

    def test_non_object_input_returns_current_schema_failure(self):
        result = validate([], [], self.policy)
        self.assertFalse(result.values['structural_valid'])
        self.assertEqual(result.values['contract_source'], CI_SOURCE)


if __name__ == '__main__':
    unittest.main()
