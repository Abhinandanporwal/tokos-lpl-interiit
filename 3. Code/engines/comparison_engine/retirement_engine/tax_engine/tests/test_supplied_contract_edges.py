"""Edge cases on the 2026-11-15 persona and CI contracts.

Two upgrades landed together and they fail in opposite ways:

* **Persona 0.5.0 -> 0.9.0 announces itself.** The version string moved, so a
  stale record is rejected on its first field. The trap here is the *retired*
  field: `risk.tolerance` is gone, and anything still demanding it reports a
  missing fact on a record that is perfectly correct.
* **The CI release is silent.** Its `schema_version` is still `"0.1.0"` while
  `plan_fee`, `tax_flags.qof` and thirteen annuity fields became required.
  Every version gate in the engine passes a stale CI record, which then fails
  deep inside validation. These tests pin the refusal so the failure stays
  legible instead of surfacing as "some number is null".

The supplied persona records (`Persona/records/P01..P54.json`) are real client
profiles rather than fixtures, so they are also used here as a corpus: 54
independent records are a far better test of the contract than one synthetic.

Run: `python -B -m unittest tests.test_supplied_contract_edges`
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from annual_tax.engine import AnnualTaxEngine

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from new_ci_fixture import make_account, make_case  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RECORDS = sorted((ROOT / 'Persona' / 'records').glob('P[0-9][0-9].json'))


def codes(result):
    return {issue['code'] for issue in result['components']['validation']['issues']}


def paths(result):
    return {issue['path'] for issue in result['components']['validation']['issues']}


class TheEngineReadsTheCurrentContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_the_current_fixtures_are_structurally_valid(self):
        persona, ci = make_case()
        result = self.engine.calculate(persona, ci, 'contract-edges')
        self.assertTrue(result['components']['validation']['values']['structural_valid'],
                        sorted(codes(result)))

    def test_the_selected_contract_is_the_supplied_one(self):
        persona, ci = make_case()
        result = self.engine.calculate(persona, ci, 'contract-edges')
        self.assertEqual(result['policy_snapshot']['selected_ci_contract'],
                         'CI_PI/ci/schema/ci.schema.json')

    def test_a_record_that_still_carries_the_retired_risk_field_is_refused(self):
        """`risk.tolerance` was removed in 0.6.0; it is not merely ignored."""
        persona, ci = make_case()
        persona['risk']['tolerance'] = 'moderate'
        result = self.engine.calculate(persona, ci, 'contract-edges')
        self.assertFalse(result['components']['validation']['values']['structural_valid'])
        self.assertIn('schema_invalid', codes(result))

    def test_supplying_the_new_risk_field_raises_no_missing_provenance(self):
        """The provenance list must name the field the contract actually has.

        A list still demanding `/risk/tolerance` would report a missing fact on
        every correct 0.9.0 record -- a false shortfall, which is worse than a
        silent one because it looks like a real gap.
        """
        persona, ci = make_case()
        result = self.engine.calculate(persona, ci, 'contract-edges')
        self.assertNotIn('missing_provenance', codes(result))
        self.assertNotIn('/persona/risk/tolerance', paths(result))

    def test_dropping_the_new_risk_field_is_reported_against_its_own_path(self):
        persona, ci = make_case()
        del persona['risk']['change_vs_current']
        result = self.engine.calculate(persona, ci, 'contract-edges')
        self.assertIn('schema_invalid', codes(result))
        self.assertIn('/persona/risk/change_vs_current', paths(result))


class TheSilentCiUpgradeIsCaught(unittest.TestCase):
    """A CI record whose version says 0.1.0 but whose shape is the old one."""

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def stale(self, mutate):
        persona, ci = make_case()
        mutate(ci)
        # The version string is deliberately left alone: that is the point.
        self.assertEqual(ci['schema_version'], '0.1.0')
        return self.engine.calculate(persona, ci, 'contract-edges')

    def test_a_missing_plan_fee_is_refused_by_name(self):
        result = self.stale(lambda ci: ci['accounts'][0].pop('plan_fee'))
        self.assertFalse(result['components']['validation']['values']['structural_valid'])
        self.assertIn('/portfolio/accounts/0/plan_fee', paths(result))
        self.assertIsNone(result['annual_income_tax_total'])

    def test_a_missing_qof_flag_is_refused_by_name(self):
        result = self.stale(
            lambda ci: ci['accounts'][0]['holdings'][0]['tax_flags'].pop('qof'))
        self.assertIn('/portfolio/accounts/0/holdings/0/tax_flags/qof', paths(result))

    def test_a_missing_annuity_income_block_is_refused_by_name(self):
        def mutate(ci):
            ci['accounts'] = [make_account('annuity_nonqualified', 'A_ANN', 50000)]
            ci['accounts'][0]['account_facts']['annuity'].pop('payout_option')
        result = self.stale(mutate)
        self.assertIn('/portfolio/accounts/0/account_facts/annuity/payout_option', paths(result))

    def test_an_invalid_value_in_a_new_field_is_refused(self):
        """A present-but-wrong field must fail as loudly as an absent one."""
        def mutate(ci):
            ci['accounts'] = [make_account('annuity_nonqualified', 'A_ANN', 50000)]
            ci['accounts'][0]['account_facts']['annuity']['payout_option'] = 'monthly_forever'
        result = self.stale(mutate)
        self.assertIn('/portfolio/accounts/0/account_facts/annuity/payout_option', paths(result))

    def test_a_non_indexed_annuity_must_carry_null_indexed_terms(self):
        """`indexed_terms` belongs to `fixed_indexed` and `index_linked` only."""
        def mutate(ci):
            ci['accounts'] = [make_account('annuity_nonqualified', 'A_ANN', 50000)]
            annuity = ci['accounts'][0]['account_facts']['annuity']
            self.assertEqual(annuity['annuity_type'], 'fixed')
            self.assertIsNone(annuity['indexed_terms'])
            annuity.pop('indexed_terms')
        result = self.stale(mutate)
        self.assertIn('/portfolio/accounts/0/account_facts/annuity/indexed_terms', paths(result))

    def test_a_refused_snapshot_invents_no_amount(self):
        result = self.stale(lambda ci: ci['accounts'][0].pop('plan_fee'))
        self.assertIsNone(result['annual_income_tax_total'])
        self.assertIsNone(result['effective_rate'])
        self.assertEqual(result['finality_status'], 'needs_input')


class TheSuppliedPersonaRecordsAreUsable(unittest.TestCase):
    """54 real records, not one synthetic: the strongest contract check available."""

    def test_all_fifty_four_records_are_present(self):
        self.assertEqual(len(RECORDS), 54)

    def test_every_record_validates_against_the_shipped_schema(self):
        import jsonschema
        schema = json.loads((ROOT / 'Persona/schema/persona.schema.json').read_text(encoding='utf-8'))
        validator = jsonschema.Draft202012Validator(schema)
        for path in RECORDS:
            with self.subTest(record=path.stem):
                record = json.loads(path.read_text(encoding='utf-8'))
                errors = ['%s: %s' % ('/'.join(str(p) for p in e.absolute_path), e.message)
                          for e in validator.iter_errors(record)]
                self.assertEqual(errors, [])

    def test_every_record_is_on_the_current_schema_version(self):
        for path in RECORDS:
            with self.subTest(record=path.stem):
                record = json.loads(path.read_text(encoding='utf-8'))
                self.assertEqual(record['schema_version'], '0.12.0')
                self.assertNotIn('tolerance', record['risk'])
                self.assertIn(record['risk']['change_vs_current'], ('less', 'same', 'more'))

    def test_the_aggregate_file_agrees_with_the_individual_records(self):
        """`all_personas.json` is a convenience copy; a drifted copy is a trap."""
        bundle = json.loads((ROOT / 'Persona/records/all_personas.json').read_text(encoding='utf-8'))
        records = bundle['personas'] if isinstance(bundle, dict) else bundle
        by_id = {item['persona_id']: item for item in records}
        self.assertEqual(len(by_id), 54)
        for path in RECORDS:
            with self.subTest(record=path.stem):
                record = json.loads(path.read_text(encoding='utf-8'))
                self.assertEqual(by_id[record['persona_id']], record)

    def test_every_residence_state_is_in_the_state_rule_dataset(self):
        """A persona whose state the engine cannot name would fail only at run time."""
        from annual_tax.state_tax.rules import load_state_rules
        jurisdictions = set(load_state_rules().jurisdictions)
        for path in RECORDS:
            record = json.loads(path.read_text(encoding='utf-8'))
            state = record['household']['state']
            with self.subTest(record=path.stem, state=state):
                self.assertIn(state, jurisdictions)

    def test_a_supplied_record_reaches_the_engine_with_a_current_ci(self):
        """One end-to-end pass: a real persona, the synthetic CI shape."""
        engine = AnnualTaxEngine()
        _, ci = make_case()
        record = json.loads((RECORDS[0]).read_text(encoding='utf-8'))
        portfolio = copy.deepcopy(ci)
        portfolio['persona_id'] = record['persona_id']
        portfolio['persona_schema_version'] = record['schema_version']
        portfolio['valuation_date'] = record['valuation_date']
        portfolio['tax_year'] = record['tax_year']
        result = engine.calculate(record, portfolio, 'supplied-record-probe')
        # The wealth figures of a real record and a synthetic portfolio do not
        # reconcile, so this asserts the contract was read, not that the answer
        # is complete: no amount may be invented on the way.
        self.assertIn(result['finality_status'], ('needs_input', 'unsupported', 'provisional'))
        self.assertNotIn('schema_invalid', codes(result))


if __name__ == '__main__':
    unittest.main()
