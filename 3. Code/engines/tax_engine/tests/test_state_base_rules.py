"""Topic ST-13 base rules: the sourced starting point of every jurisdiction.

Until the frozen tax package was wired in, the dataset recorded
``"starting_point": "federal_agi"`` for all 42 taxing jurisdictions with the
note "not stated per state in the project tables". That was a placeholder, and
in eleven jurisdictions it was wrong. Four of those start from federal
**taxable** income, which already contains the federal standard or itemized
deduction, so the engine was subtracting the same allowance twice.

These tests hold three lines:

1. **The dataset is the package.** Every token, tier and basis in
   ``state_income_tax_2026.json`` must still be derivable from
   ``TAX_DATA_FINAL/tax/ENGINE``. A hand edit to either side fails here.
2. **The loader refuses an unsourced or self-contradicting record.** A starting
   point with no ST-13 row behind it, a tier that disagrees with its own
   assumed flag, a "no deduction" record claiming one is already inside the
   starting point -- each is a load error, not a silent default.
3. **The arithmetic follows the token.** The deduction is taken exactly once,
   wherever the state's own base begins, and a jurisdiction the pipeline cannot
   start from is refused by name rather than approximated with federal AGI.

Run: `python -B -m unittest tests.test_state_base_rules`
"""
from __future__ import annotations

import csv
import json
import tempfile
from decimal import Decimal
from pathlib import Path
import unittest

from annual_tax.state_tax.resident import calculate_state_resident
from annual_tax.state_tax.rules import (ASSUMED_BASE_RULE_TIER, BASE_RULE_ELEMENTS,
                                        STARTING_POINTS, StateRuleError, load_state_rules)

ROOT = Path(__file__).resolve().parents[1]
ENGINE_TABLES = ROOT / 'TAX_DATA_FINAL' / 'tax' / 'ENGINE'
DATASET = ROOT / 'annual_tax' / 'state_tax' / 'data' / 'state_income_tax_2026.json'
RULES = load_state_rules()

#: The nine jurisdictions levying no broad-based individual income tax.
NO_INCOME_TAX = ('AK', 'FL', 'NH', 'NV', 'SD', 'TN', 'TX', 'WA', 'WY')

#: Read from topic ST-13, not asserted from memory: the package is the source,
#: and these names only say which behaviour each group is expected to show.
FEDERAL_TAXABLE_INCOME_STATES = ('CO', 'IA', 'ND', 'SC')
OWN_TAX_BASE_STATES = ('AL', 'AR', 'MA', 'MS', 'NJ', 'PA')


def package_methods():
    with (ENGINE_TABLES / 'base_rule_method_map.csv').open(encoding='utf-8-sig', newline='') as s:
        return list(csv.DictReader(s))


def base_cell(tier=4, token='federal_agi'):
    return {'token': token, 'tier': tier, 'basis': 'assumed' if tier >= 11 else 'verified',
            'audited_cell_status': 'RULE', 'note': 'synthetic', 'documents': []}


def synthetic(**overrides):
    """A minimal one-jurisdiction dataset, written to a temporary file."""
    record = {
        'state': 'XB', 'tax_year': 2026, 'has_individual_income_tax': True,
        'structure': 'flat', 'starting_point': 'federal_agi',
        'base_rule': {'topic': 'ST-13', 'source_package': 'synthetic',
                      'source_file': 'synthetic', 'tax_year': 2025,
                      'has_assumed_elements': False,
                      'elements': {'starting_point': base_cell()}},
        'brackets': {status: [['0', None, '0.05']] for status in ('single', 'mfj', 'mfs', 'hoh', 'qss')},
        'standard_deduction': {'model': 'fixed',
                               'amounts': {s: '5000' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')}},
        'exemptions': {'model': 'none'},
        'federal_income_tax_deduction': {'allowed': False},
        'authorities': ['synthetic test fixture'], 'evidence_status': 'verified_primary',
        'local_income_tax': {'applies': False, 'description': 'None.'}}
    record.update(overrides)
    return {'format_version': 1, 'dataset_id': 'synthetic', 'law_year': 2026,
            'states': {'XB': record}}


class DatasetMatchesThePackage(unittest.TestCase):
    """The committed dataset must still be derivable from the frozen tables."""

    def test_every_taxing_jurisdiction_takes_its_starting_point_from_st13(self):
        tokens = {row['jurisdiction']: row['value'] for row in package_methods()
                  if row['param'] == 'state_taxable_income_starting_point'}
        self.assertEqual(len(tokens), 42)
        for code, token in sorted(tokens.items()):
            with self.subTest(code=code):
                self.assertEqual(RULES.rules[code].starting_point, token)
                self.assertIn(token, STARTING_POINTS)

    def test_every_jurisdiction_carries_all_six_elements_or_is_a_no_tax_state(self):
        for code in RULES.jurisdictions:
            with self.subTest(code=code):
                elements = RULES.rules[code].base_rule.elements
                if code in NO_INCOME_TAX:
                    self.assertEqual(set(elements), {'starting_point'})
                    self.assertEqual(elements['starting_point'].token,
                                     'none_no_broad_based_state_income_tax')
                else:
                    self.assertEqual(set(elements), set(BASE_RULE_ELEMENTS))

    def test_tiers_and_bases_match_the_package_row_for_row(self):
        names = {'state_taxable_income_starting_point': 'starting_point',
                 'state_additions_to_starting_point': 'additions',
                 'state_subtractions_from_starting_point': 'subtractions',
                 'other_state_credit_method': 'other_state_credit',
                 'part_year_nonresident_income_scope': 'part_year_income_scope',
                 'part_year_nonresident_tax_method': 'part_year_tax_method'}
        for row in package_methods():
            cell = RULES.rules[row['jurisdiction']].base_rule.elements[names[row['param']]]
            with self.subTest(code=row['jurisdiction'], element=cell.element):
                self.assertEqual(cell.token, row['value'])
                self.assertEqual(cell.tier, int(row['tier']))
                self.assertEqual(cell.basis, row['basis'])

    def test_the_build_tool_is_idempotent_and_the_dataset_is_current(self):
        """`tools/apply_base_rules.py --check` is the drift alarm for this wiring."""
        from tools import apply_base_rules
        self.assertEqual(apply_base_rules.main(['--check']), 0)

    def test_no_jurisdiction_still_carries_the_placeholder_note(self):
        data = json.loads(DATASET.read_text(encoding='utf-8'))
        for code, state in sorted(data['states'].items()):
            with self.subTest(code=code):
                self.assertNotIn('starting_point: not stated in the project tables',
                                 state.get('unverified') or [])

    def test_an_assumed_element_is_named_in_the_unverified_list(self):
        data = json.loads(DATASET.read_text(encoding='utf-8'))
        for code in RULES.jurisdictions:
            assumed = RULES.rules[code].base_rule.assumed_elements
            notes = ' '.join(data['states'][code].get('unverified') or [])
            with self.subTest(code=code):
                if assumed:
                    self.assertIn('base rule (ST-13): assumed', notes)
                    for name in assumed:
                        self.assertIn(name, notes)
                else:
                    self.assertNotIn('base rule (ST-13): assumed', notes)


class LoaderRefusals(unittest.TestCase):
    """An unsourced or self-contradicting record must fail to load."""

    def load(self, payload):
        handle = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        with handle as stream:
            json.dump(payload, stream)
        return load_state_rules(Path(handle.name))

    def test_a_record_without_a_base_rule_is_refused(self):
        payload = synthetic()
        del payload['states']['XB']['base_rule']
        with self.assertRaisesRegex(StateRuleError, 'base_rule is required'):
            self.load(payload)

    def test_a_base_rule_without_a_starting_point_is_refused(self):
        payload = synthetic()
        payload['states']['XB']['base_rule']['elements'] = {'additions': base_cell(token='x')}
        with self.assertRaisesRegex(StateRuleError, 'must state a starting point'):
            self.load(payload)

    def test_a_starting_point_that_contradicts_its_base_rule_is_refused(self):
        payload = synthetic(starting_point='federal_taxable_income')
        with self.assertRaisesRegex(StateRuleError, 'ST-13 base rule does not'):
            self.load(payload)

    def test_an_unknown_starting_point_token_is_refused(self):
        payload = synthetic(starting_point='state_gross_income')
        payload['states']['XB']['base_rule']['elements']['starting_point'] = base_cell(
            token='state_gross_income')
        with self.assertRaisesRegex(StateRuleError, 'starting_point must be one of'):
            self.load(payload)

    def test_an_unknown_element_name_is_refused(self):
        payload = synthetic()
        payload['states']['XB']['base_rule']['elements']['invented'] = base_cell()
        with self.assertRaisesRegex(StateRuleError, 'only known ST-13 elements'):
            self.load(payload)

    def test_a_stale_assumed_flag_is_refused_rather_than_trusted(self):
        """The flag understates the shortfall if it drifts, so it is checked."""
        payload = synthetic()
        payload['states']['XB']['base_rule']['elements']['starting_point'] = base_cell(
            tier=ASSUMED_BASE_RULE_TIER)
        with self.assertRaisesRegex(StateRuleError, 'has_assumed_elements disagrees'):
            self.load(payload)

    def test_a_no_deduction_record_cannot_claim_one_is_already_inside(self):
        payload = synthetic(standard_deduction={'model': 'none',
                                                'already_included_in_starting_point': True})
        with self.assertRaisesRegex(StateRuleError, 'records no deduction but claims one'):
            self.load(payload)

    def test_the_already_inside_flag_needs_a_starting_point_that_contains_one(self):
        payload = synthetic()
        payload['states']['XB']['standard_deduction']['already_included_in_starting_point'] = True
        with self.assertRaisesRegex(StateRuleError, 'does not contain one'):
            self.load(payload)

    def test_a_no_tax_jurisdiction_still_needs_an_st13_record(self):
        payload = synthetic(has_individual_income_tax=False, structure='none')
        for key in ('starting_point', 'brackets', 'standard_deduction', 'exemptions',
                    'federal_income_tax_deduction'):
            payload['states']['XB'].pop(key, None)
        del payload['states']['XB']['base_rule']
        with self.assertRaisesRegex(StateRuleError, 'base_rule is required'):
            self.load(payload)


class TheDeductionIsTakenExactlyOnce(unittest.TestCase):
    """The edge the placeholder hid: who may subtract the federal allowance."""

    @staticmethod
    def resident(state, starting, federal_agi=None, method='standard', itemized='0'):
        return calculate_state_resident(
            state=state, filing_status='single', starting_income=Decimal(starting),
            federal_agi=Decimal(federal_agi if federal_agi is not None else starting),
            additions=Decimal(0), subtractions=Decimal(0), deduction_method=method,
            itemized_deduction=Decimal(itemized), personal_exemptions=0,
            dependent_exemptions=0, age65_or_blind_count=0,
            federal_income_tax_paid=Decimal(0), allowed_nonrefundable_credits=Decimal(0),
            full_year_resident=True, eligibility_established=True,
            adjustments_complete=True, credits_complete=True, ruleset=RULES)

    def test_a_conformity_allowance_is_not_subtracted_from_federal_taxable_income(self):
        for code in ('CO', 'ND', 'IA'):
            with self.subTest(code=code):
                rule = RULES.rules[code]
                self.assertEqual(rule.starting_point, 'federal_taxable_income')
                self.assertTrue(rule.deduction.already_included_in_starting_point)
                result = self.resident(code, '90000', federal_agi='106100')
                self.assertEqual(result['deduction_allowed'], Decimal(0))
                self.assertEqual(result['state_agi'], Decimal('90000'))
                self.assertEqual(result['taxable_income'], Decimal('90000'))
                self.assertIn('standard_deduction_already_inside_the_starting_point',
                              [a['code'] for a in result['assumptions']])

    def test_a_states_own_allowance_survives_the_same_starting_point(self):
        """South Carolina starts from federal taxable income and still deducts.

        Its SCIAD is tier 1 in the package and is the state's own published
        allowance, not the federal figure renamed, so the rule that stops a
        double count must not reach it.
        """
        rule = RULES.rules['SC']
        self.assertEqual(rule.starting_point, 'federal_taxable_income')
        self.assertFalse(rule.deduction.already_included_in_starting_point)
        result = self.resident('SC', '90000', federal_agi='106100')
        self.assertEqual(result['deduction_allowed'], rule.deduction.amounts['single'])
        self.assertEqual(result['taxable_income'],
                         Decimal('90000') - rule.deduction.amounts['single'])

    def test_montana_deducts_the_federal_amount_on_its_own_line(self):
        """`federal_agi_then_federal_standard_or_itemized_deduction` still starts at AGI.

        The token names what Montana does after the starting figure, so the
        deduction is a real subtraction and the starting figure is federal AGI.
        """
        rule = RULES.rules['MT']
        self.assertEqual(rule.starting_point,
                         'federal_agi_then_federal_standard_or_itemized_deduction')
        self.assertTrue(rule.starting_income_is_federal_agi)
        self.assertFalse(rule.starting_point_contains_the_federal_deduction)
        self.assertFalse(rule.deduction.already_included_in_starting_point)
        result = self.resident('MT', '106100')
        self.assertEqual(result['deduction_allowed'], rule.deduction.amounts['single'])

    def test_no_federal_agi_jurisdiction_claims_the_allowance_is_already_inside(self):
        for code in RULES.jurisdictions:
            rule = RULES.rules[code]
            if rule.deduction is None:
                continue
            with self.subTest(code=code):
                if rule.deduction.already_included_in_starting_point:
                    self.assertEqual(rule.starting_point, 'federal_taxable_income')

    def test_an_own_tax_base_jurisdiction_is_not_silently_given_a_federal_figure(self):
        """The calculator still answers, but the pipeline is what refuses.

        `calculate_state_resident` takes the figure the caller says is at the
        jurisdiction's own starting point, so its contract is unchanged; the
        token is reported so a caller can see which figure was required.
        """
        for code in OWN_TAX_BASE_STATES:
            with self.subTest(code=code):
                rule = RULES.rules[code]
                self.assertEqual(rule.starting_point, 'own_tax_base')
                self.assertFalse(rule.starting_income_is_federal_agi)
                self.assertFalse(rule.starting_point_contains_the_federal_deduction)
                self.assertEqual(self.resident(code, '50000')['starting_point'], 'own_tax_base')


class ResultsCarryTheRuleAndItsAssumptions(unittest.TestCase):
    def test_every_result_reports_the_base_rule_with_tiers(self):
        result = TheDeductionIsTakenExactlyOnce.resident('IL', '100000')
        base = result['base_rule']
        self.assertEqual(base['topic'], 'ST-13')
        self.assertEqual(base['tax_year'], 2025)
        self.assertEqual(base['elements']['starting_point']['token'], 'federal_agi')
        self.assertEqual(set(base['elements']), set(BASE_RULE_ELEMENTS))

    def test_an_assumed_cell_is_disclosed_on_the_result(self):
        """Alabama's other-state credit cap is tier 11: assumed, not read."""
        rule = RULES.rules['AL']
        self.assertIn('other_state_credit', rule.base_rule.assumed_elements)
        result = TheDeductionIsTakenExactlyOnce.resident('AL', '50000')
        disclosure = [a for a in result['assumptions']
                      if a['code'] == 'state_base_rule_assumed:other_state_credit']
        self.assertEqual(len(disclosure), 1)
        self.assertEqual(disclosure[0]['tier'], ASSUMED_BASE_RULE_TIER)
        self.assertIn('assumed', disclosure[0]['message'])

    def test_a_verified_jurisdiction_raises_no_assumed_disclosure(self):
        result = TheDeductionIsTakenExactlyOnce.resident('IL', '50000')
        self.assertEqual([a for a in result['assumptions']
                          if a['code'].startswith('state_base_rule_assumed')], [])

    def test_no_income_tax_jurisdictions_report_the_token_and_still_return_zero(self):
        for code in NO_INCOME_TAX:
            with self.subTest(code=code):
                result = TheDeductionIsTakenExactlyOnce.resident(code, '250000')
                self.assertIsNone(result['starting_point'])
                self.assertEqual(result['base_rule']['elements']['starting_point']['token'],
                                 'none_no_broad_based_state_income_tax')
                self.assertEqual(result['income_tax_after_credits'], Decimal(0))

    def test_coverage_reports_the_tokens_and_the_double_count_flag(self):
        from annual_tax.engine import AnnualTaxEngine
        coverage = AnnualTaxEngine().state_coverage_v1()['jurisdictions']
        self.assertEqual(coverage['CO']['base_rule']['tokens']['starting_point'],
                         'federal_taxable_income')
        self.assertTrue(coverage['CO']['standard_deduction_already_in_starting_point'])
        self.assertFalse(coverage['SC']['standard_deduction_already_in_starting_point'])
        self.assertIn('other_state_credit', coverage['AL']['base_rule']['assumed_elements'])
        self.assertEqual(coverage['AK']['base_rule']['assumed_elements'], [])


if __name__ == '__main__':
    unittest.main()
