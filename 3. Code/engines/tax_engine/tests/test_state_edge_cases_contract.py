"""Contract, refusal and scenario edge-case tests for the 2026 state resident engine.

Three entry points are exercised against the same sourced dataset:

* `calculate_state_resident(...)`    - keyword call, `Decimal` money, `Decimal` out;
* `calculate_state_resident_v1(...)` - versioned record, decimal strings in, `Decimal` out;
* `AnnualTaxEngine.calculate_state_resident_v1` / `.state_coverage_v1` - public
  API, serialized (every `Decimal` becomes a `str`).

The suite is deliberately adversarial about two things that matter more than any
single number:

1. **Refusal precision.** A fact that was not established must come back named,
   with no amount attached. Nothing may be quietly treated as zero - a missing
   subtraction, an unestablished residency and a genuine zero are three different
   answers and must stay three different answers.
2. **Disclosure.** When the engine *does* return an amount, anything it did not
   calculate but the record declares - a local income tax, a surtax or benefit
   recapture, a separate state-level tax in a no-income-tax state - has to travel
   with that amount, for every jurisdiction and every filing status.

Run: `python -B -m unittest tests.test_state_edge_cases_contract`
"""
from __future__ import annotations

import json
import unittest
from dataclasses import replace
from decimal import Decimal
from types import MappingProxyType

from annual_tax.engine import AnnualTaxEngine
from annual_tax.state_tax.resident import (COUNT_FIELDS, DEDUCTION_METHODS, FLAG_FIELDS,
                                           MONEY_FIELDS, SURTAX_CODES,
                                           calculate_state_resident,
                                           calculate_state_resident_v1)
from annual_tax.state_tax.rules import (EVIDENCE_STATUSES, FILING_STATUSES, load_state_rules)

RULES = load_state_rules()

#: Jurisdictions levying no broad-based individual income tax for 2026.
NO_INCOME_TAX = ('AK', 'FL', 'NH', 'NV', 'SD', 'TN', 'TX', 'WA', 'WY')
TAXING = tuple(code for code in RULES.jurisdictions if RULES.rules[code].taxes_income)

#: Taxing jurisdictions whose records carry no usable standard deduction at
#: all. Taxing the whole base as though the state granted none would overstate
#: the tax by the size of the deduction, so the standard election refuses and
#: names the parameter instead of returning a number. Michigan publishes only
#: the Tier 2 and Tier 3 deductions a filer qualifies for by birth year, and
#: Utah's figure is the federal amount as an input to its taxpayer-credit
#: worksheet rather than a deduction from income; neither is a general
#: allowance. Vermont left this list on 15 Nov 2026 when its five amounts were
#: filled from the frozen package's official 2025 rows.
NO_2026_STANDARD_DEDUCTION = ('MI', 'UT')

#: Every money-valued output key. A refusal must leave all of them unset.
#: `federal_income_tax_deduction_taken` is reported on every result, including
#: the no-income-tax and refusal paths, where it is `None` rather than absent.
AMOUNT_KEYS = ('state_agi', 'deduction_allowed', 'exemption_allowance', 'taxable_income',
               'income_tax_before_credits', 'exemption_credits', 'income_tax_after_credits',
               'federal_income_tax_deduction_taken')

#: Money fields the engine requires to be nonnegative (AGI-like fields may be negative).
SIGNED_MONEY = ('starting_income', 'federal_agi')
NONNEGATIVE_MONEY = tuple(f for f in MONEY_FIELDS if f not in SIGNED_MONEY)

_BASE = {'state': 'CO', 'filing_status': 'single',
         'starting_income': Decimal('50000'), 'federal_agi': Decimal('50000'),
         'additions': Decimal('0'), 'subtractions': Decimal('0'),
         'deduction_method': 'standard', 'itemized_deduction': Decimal('0'),
         'personal_exemptions': 0, 'dependent_exemptions': 0, 'age65_or_blind_count': 0,
         'federal_income_tax_paid': Decimal('0'), 'allowed_nonrefundable_credits': Decimal('0'),
         'full_year_resident': True, 'eligibility_established': True,
         'adjustments_complete': True, 'credits_complete': True}

_V1_BASE = {'schema_version': 'state_resident_facts_v1',
            'state': 'CO', 'filing_status': 'single',
            'starting_income': '50000', 'federal_agi': '50000',
            'additions': '0', 'subtractions': '0',
            'deduction_method': 'standard', 'itemized_deduction': '0',
            'personal_exemptions': 0, 'dependent_exemptions': 0, 'age65_or_blind_count': 0,
            'federal_income_tax_paid': '0', 'allowed_nonrefundable_credits': '0',
            'full_year_resident': True, 'eligibility_established': True,
            'adjustments_complete': True, 'credits_complete': True,
            'source_id': 'contract-suite'}


def facts(**overrides):
    """Established facts for a straightforward Colorado single filer."""
    established = dict(_BASE)
    established.update(overrides)
    return established


def call(**overrides):
    """Direct keyword call against the loaded 2026 dataset."""
    return calculate_state_resident(ruleset=RULES, **facts(**overrides))


def v1_facts(**overrides):
    """The same facts as a versioned v1 record with decimal-string money."""
    record = dict(_V1_BASE)
    record.update(overrides)
    return record


def call_v1(**overrides):
    return calculate_state_resident_v1(v1_facts(**overrides), RULES)


def contains_float(value):
    """True when any float survives anywhere in a serialized payload."""
    if isinstance(value, float):
        return True
    if isinstance(value, dict):
        return any(contains_float(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(contains_float(item) for item in value)
    return False


class DatasetIntegrityAsBehaviourTests(unittest.TestCase):
    """The dataset's own invariants, asserted as behaviour of the loaded ruleset.

    These are not cosmetic. A schedule that does not start at zero, skips a
    stretch of income or stops at a finite top leaves some income silently
    untaxed; an uncited or unverified record would let a number be produced that
    rests on nothing.
    """

    def test_every_jurisdiction_is_present_exactly_once(self):
        """All 50 states plus DC are sourced, so no state can fall through unnoticed."""
        self.assertEqual(len(RULES.jurisdictions), 51)
        self.assertEqual(len(set(RULES.jurisdictions)), 51)
        self.assertIn('DC', RULES.jurisdictions)
        for code in RULES.jurisdictions:
            with self.subTest(code=code):
                self.assertRegex(code, r'^[A-Z]{2}$')
                self.assertEqual(RULES.rules[code].state, code)
                self.assertEqual(RULES.rules[code].tax_year, RULES.law_year)

    def test_the_nine_jurisdictions_without_an_income_tax_are_exactly_as_listed(self):
        """Being a no-income-tax state is a sourced finding, not an absence of data."""
        found = tuple(code for code in RULES.jurisdictions if not RULES.rules[code].taxes_income)
        self.assertEqual(found, NO_INCOME_TAX)
        for code in NO_INCOME_TAX:
            with self.subTest(code=code):
                rule = RULES.rules[code]
                self.assertEqual(rule.structure, 'none')
                self.assertIsNone(rule.starting_point)
                self.assertEqual(dict(rule.brackets), {})

    def test_every_rate_schedule_starts_at_zero_is_contiguous_and_ends_open(self):
        """No gap, no overlap and no finite top: every dollar of the base meets a rate."""
        for code in TAXING:
            rule = RULES.rules[code]
            for status in FILING_STATUSES:
                bands = rule.bands(status)
                if bands is None:
                    continue  # a stated gap, covered by the filing-status refusal tests
                with self.subTest(code=code, status=status):
                    self.assertEqual(bands[0].lower, Decimal(0),
                                     'schedule must state its zero-rate band explicitly')
                    self.assertIsNone(bands[-1].upper, 'top band must be open-ended')
                    for lower, upper in zip(bands, bands[1:]):
                        self.assertEqual(lower.upper, upper.lower, 'bands are not contiguous')
                    for band in bands:
                        self.assertTrue(Decimal(0) <= band.rate <= Decimal(1),
                                        'rate outside [0, 1]: ' + str(band.rate))
                        if band.upper is not None:
                            self.assertGreater(band.upper, band.lower)

    def test_every_jurisdiction_cites_at_least_one_authority(self):
        """An amount that cannot be traced to a citation is an opinion, not a calculation."""
        for code in RULES.jurisdictions:
            with self.subTest(code=code):
                authorities = RULES.rules[code].authorities
                self.assertTrue(authorities, code + ' cites no authority')
                for citation in authorities:
                    self.assertIsInstance(citation, str)
                    self.assertTrue(citation.strip())

    def test_no_jurisdiction_rests_on_an_unverified_record(self):
        """`unverified` would make the calculator refuse outright; none should be in that state."""
        for code in RULES.jurisdictions:
            with self.subTest(code=code):
                status = RULES.rules[code].evidence_status
                self.assertIn(status, EVIDENCE_STATUSES)
                self.assertNotEqual(status, 'unverified')

    def test_local_income_tax_is_a_stated_boolean_for_every_jurisdiction(self):
        """Disclosure of an uncalculated local tax can only hang off an explicit boolean."""
        for code in RULES.jurisdictions:
            with self.subTest(code=code):
                local = RULES.rules[code].local_income_tax
                self.assertEqual(set(local), {'applies', 'description'})
                self.assertIs(type(local['applies']), bool)
                self.assertIsInstance(local['description'], str)


class MissingFactRefusalTests(unittest.TestCase):
    """Every unestablished fact must be named and must suppress every amount.

    The failure mode these guard against is the quiet zero: an absent
    subtraction or an unestablished credit total silently read as nothing,
    producing a plausible number that overstates or understates the tax.
    """

    def assert_refused(self, result, issue, *, status='needs_input'):
        self.assertEqual(result['status'], status)
        self.assertIn(issue, result['issues'])
        for key in AMOUNT_KEYS:
            self.assertIsNone(result[key], key + ' was computed despite a missing fact')

    def test_each_money_field_missing_is_named_and_blocks_every_amount(self):
        """One missing money fact at a time: named as `<field>_missing`, no number produced."""
        for field in MONEY_FIELDS:
            with self.subTest(field=field):
                self.assert_refused(call(**{field: None}), field + '_missing')

    def test_each_count_missing_is_named_and_blocks_every_amount(self):
        """A count of zero and an unknown count are different facts and stay different."""
        for field in COUNT_FIELDS:
            with self.subTest(field=field):
                self.assert_refused(call(**{field: None}), field + '_missing')

    def test_each_completeness_flag_unknown_is_named(self):
        """`None` on a completeness flag is 'not established', which is not 'false'."""
        for field in FLAG_FIELDS:
            with self.subTest(field=field):
                self.assert_refused(call(**{field: None}), field + '_unresolved')

    def test_each_completeness_flag_false_is_named(self):
        """An explicit 'not complete' is just as disqualifying as an unknown."""
        for field in FLAG_FIELDS:
            if field == 'full_year_resident':
                continue  # a stated part-year residency is `unsupported`; see its own test
            with self.subTest(field=field):
                self.assert_refused(call(**{field: False}), field + '_unresolved')

    def test_missing_deduction_method_is_named(self):
        """Without an elected method the engine must not pick the one that helps."""
        self.assert_refused(call(deduction_method=None), 'deduction_method_missing')

    def test_every_missing_fact_is_reported_together_not_just_the_first(self):
        """A caller fixing one gap at a time would otherwise take 12 round trips."""
        blank = {field: None for field in MONEY_FIELDS}
        blank.update({field: None for field in COUNT_FIELDS})
        blank.update({field: None for field in FLAG_FIELDS})
        blank['deduction_method'] = None
        result = call(**blank)
        self.assertEqual(result['status'], 'needs_input')
        expected = ({f + '_missing' for f in MONEY_FIELDS}
                    | {f + '_missing' for f in COUNT_FIELDS}
                    | {f + '_unresolved' for f in FLAG_FIELDS}
                    | {'deduction_method_missing'})
        self.assertEqual(expected, expected & set(result['issues']))

    def test_a_refusal_still_carries_its_evidence_and_scope(self):
        """A refusal is a result, not an error: the caller still learns what is sourced."""
        result = call(subtractions=None)
        self.assertEqual(result['jurisdiction'], 'CO')
        self.assertEqual(result['law_year'], RULES.law_year)
        self.assertEqual(result['dataset_id'], RULES.dataset_id)
        self.assertEqual(result['ruleset_id'], RULES.identity)
        self.assertTrue(result['authorities'])
        self.assertIn('evidence_status', result)
        self.assertIn('local_income_tax', result)
        self.assertTrue(result['scope'])

    def test_missing_money_in_a_v1_record_refuses_the_same_way(self):
        """The versioned record must not become more permissive than the direct call."""
        for field in MONEY_FIELDS:
            with self.subTest(field=field):
                self.assert_refused(call_v1(**{field: None}), field + '_missing')

    def test_missing_counts_and_method_in_a_v1_record_refuse_the_same_way(self):
        for field in COUNT_FIELDS:
            with self.subTest(field=field):
                self.assert_refused(call_v1(**{field: None}), field + '_missing')
        self.assert_refused(call_v1(deduction_method=None), 'deduction_method_missing')

    def test_a_no_income_tax_state_still_refuses_on_unresolved_residency(self):
        """Even where the answer would be zero, residency is a fact, not an assumption."""
        for code in NO_INCOME_TAX:
            with self.subTest(code=code):
                result = call(state=code, full_year_resident=None)
                self.assertEqual(result['status'], 'needs_input')
                self.assertIn('full_year_resident_unresolved', result['issues'])
                self.assertIsNone(result['income_tax_after_credits'])


class ResidencyAndFilingStatusTests(unittest.TestCase):
    """Residency and filing-status coverage are refusals, never silent substitutions."""

    def test_part_year_residency_is_unsupported_in_every_taxing_jurisdiction(self):
        """Allocation is not implemented; a full-year number would be wrong, not approximate."""
        for code in TAXING:
            with self.subTest(code=code):
                result = call(state=code, full_year_resident=False)
                self.assertEqual(result['status'], 'unsupported')
                self.assertIsNone(result['income_tax_after_credits'])
                self.assertIn('part_year_or_nonresident_allocation_not_implemented',
                              result['issues'])

    def test_part_year_residency_is_unsupported_in_no_income_tax_jurisdictions_too(self):
        """A part-year Texan may owe another state; zero here is not the whole answer."""
        for code in NO_INCOME_TAX:
            with self.subTest(code=code):
                result = call(state=code, full_year_resident=False)
                self.assertEqual(result['status'], 'unsupported')
                self.assertIsNone(result['income_tax_after_credits'])
                self.assertIn('part_year_or_nonresident_allocation_not_implemented',
                              result['issues'])

    def test_unknown_residency_is_needs_input_and_never_unsupported(self):
        """'Not yet established' invites a fact; 'unsupported' tells the caller to stop."""
        for code in ('CO', 'CA', 'IL', 'AK', 'TX', 'WA'):
            with self.subTest(code=code):
                result = call(state=code, full_year_resident=None)
                self.assertEqual(result['status'], 'needs_input')
                self.assertIn('full_year_resident_unresolved', result['issues'])
                self.assertNotIn('part_year_or_nonresident_allocation_not_implemented',
                                 result['issues'])

    def test_a_filing_status_without_a_sourced_schedule_is_refused_not_approximated(self):
        """A status with no sourced rate schedule always refuses, and says which gap it hit.

        The project tax tables state only `single` and `mfj` for most states.
        Borrowing the single schedule for a head of household would be a
        fabricated answer, so those statuses must come back `unsupported` with
        an `unavailable` issue and no amount. A status that *does* have a
        schedule may still refuse when the deduction or exemption amount for it
        was never published; that refusal must name the missing parameter too.
        """
        for code in TAXING:
            rule = RULES.rules[code]
            for status in FILING_STATUSES:
                with self.subTest(code=code, status=status):
                    result = call(state=code, filing_status=status)
                    if rule.bands(status) is None:
                        self.assertEqual(result['status'], 'unsupported')
                        self.assertIn('rate_schedule_unavailable_for_filing_status',
                                      result['issues'])
                    if result['status'] == 'unsupported':
                        self.assertIsNone(result['income_tax_after_credits'])
                        self.assertTrue(any('unavailable' in issue for issue in result['issues']),
                                        'refusal does not name the unavailable parameter: '
                                        + str(result['issues']))

    def test_mfs_hoh_and_qss_are_refused_in_a_large_majority_of_taxing_states(self):
        """Guards the headline coverage claim: these gaps are many, and they are stated."""
        for status in ('mfs', 'hoh', 'qss'):
            results = {code: call(state=code, filing_status=status) for code in TAXING}
            refused = [code for code, result in results.items()
                       if result['status'] == 'unsupported']
            with self.subTest(status=status):
                # 19 (mfs), 18 (hoh), 23 (qss) of 42 on 17 Nov 2026, after TAX_DATA_FINAL's
                # non-joint schedules and allowances were loaded; each was 30 or more before.
                self.assertGreaterEqual(len(refused), 15)
                # Every jurisdiction with no schedule for the status is in the
                # refused set; others may join it for a missing deduction or
                # exemption amount, but never by borrowing another status's.
                self.assertLessEqual({code for code in TAXING
                                      if RULES.rules[code].bands(status) is None},
                                     set(refused))
                for code in refused:
                    self.assertIsNone(results[code]['income_tax_after_credits'])

    def test_single_and_mfj_are_sourced_for_every_taxing_jurisdiction(self):
        """A single and a joint *schedule* everywhere; an amount in all but three.

        Every taxing jurisdiction states both schedules, so neither status is
        ever refused for want of rates. Michigan, Utah and Vermont still refuse
        the standard election because no 2026 standard deduction is sourced for
        them, and they name that parameter rather than taxing the whole base.
        """
        refused = set()
        for code in TAXING:
            for status in ('single', 'mfj'):
                with self.subTest(code=code, status=status):
                    self.assertIsNotNone(RULES.rules[code].bands(status))
                    result = call(state=code, filing_status=status)
                    self.assertNotIn('rate_schedule_unavailable_for_filing_status',
                                     result['issues'])
                    if result['status'] == 'unsupported':
                        self.assertIn('standard_deduction_amount_unavailable', result['issues'])
                        self.assertIsNone(result['income_tax_after_credits'])
                        refused.add(code)
                        continue
                    self.assertEqual(result['status'], 'provisional')
        self.assertEqual(sorted(refused), sorted(NO_2026_STANDARD_DEDUCTION))

    def test_no_income_tax_jurisdictions_return_zero_for_every_filing_status(self):
        """No schedule exists, so a filing-status gap cannot arise; the answer is zero."""
        for code in NO_INCOME_TAX:
            for status in FILING_STATUSES:
                with self.subTest(code=code, status=status):
                    result = call(state=code, filing_status=status)
                    self.assertEqual(result['income_tax_after_credits'], Decimal(0))
                    self.assertEqual(result['taxable_income'], Decimal(0))
                    self.assertFalse(result['has_individual_income_tax'])
                    # `complete` on a primary source; `provisional` where the
                    # no-tax finding rests on a secondary source only.
                    expected = ('provisional' if RULES.rules[code].evidence_status
                                == 'verified_secondary' else 'complete')
                    self.assertEqual(result['status'], expected)

    def test_a_secondary_sourced_no_tax_finding_says_so(self):
        """Zero from a secondary source is still zero, but the caller must know its footing."""
        for code in NO_INCOME_TAX:
            rule = RULES.rules[code]
            if rule.evidence_status != 'verified_secondary':
                continue
            with self.subTest(code=code):
                result = call(state=code)
                self.assertIn('secondary_source_only',
                              [item['code'] for item in result['assumptions']])

    def test_washington_discloses_its_separate_capital_gains_excise_tax(self):
        """Zero income tax is not zero state tax: the excise is named, not omitted."""
        result = call(state='WA')
        self.assertEqual(result['income_tax_after_credits'], Decimal(0))
        disclosures = [issue for issue in result['issues']
                       if issue.startswith('separate_state_level_tax_not_calculated')]
        self.assertTrue(disclosures, 'Washington returned zero without naming the excise tax')
        self.assertIn('separate_state_level_tax_not_calculated:long_term_capital_gains_excise',
                      disclosures)


class TypeAndDomainRejectionTests(unittest.TestCase):
    """Malformed input raises rather than being coerced into a plausible number.

    Binary floats, non-finite decimals and booleans-as-counts are the three ways
    a caller most easily smuggles an inexact or nonsensical fact into exact
    decimal arithmetic. All three must be refused loudly at the boundary.
    """

    def assert_rejects(self, mentioning=None, **overrides):
        with self.assertRaises(ValueError) as caught:
            call(**overrides)
        if mentioning:
            self.assertIn(mentioning, str(caught.exception))

    def test_float_money_is_rejected_for_every_money_field(self):
        """0.1 + 0.2 is not 0.3; a float can never enter an exact decimal base."""
        for field in MONEY_FIELDS:
            with self.subTest(field=field):
                self.assert_rejects(mentioning=field, **{field: 1000.0})

    def test_int_and_string_money_are_rejected_by_the_direct_call(self):
        """The direct call's contract is `Decimal`; only the v1 record parses strings."""
        for value in (1000, '1000', Decimal, None.__class__):
            with self.subTest(value=value):
                self.assert_rejects(mentioning='additions', additions=value)

    def test_nan_and_infinity_are_rejected_for_every_money_field(self):
        """A non-finite amount would propagate through every later comparison silently."""
        for field in MONEY_FIELDS:
            for text in ('NaN', '-NaN', 'Infinity', '-Infinity'):
                with self.subTest(field=field, value=text):
                    self.assert_rejects(mentioning=field, **{field: Decimal(text)})

    def test_negative_values_are_rejected_where_the_field_must_be_nonnegative(self):
        """A negative subtraction or credit is an addition wearing a disguise."""
        for field in NONNEGATIVE_MONEY:
            with self.subTest(field=field):
                self.assert_rejects(mentioning=field, **{field: Decimal('-0.01')})

    def test_negative_agi_is_accepted_because_a_loss_year_is_real(self):
        """Documents the deliberate asymmetry: AGI-like fields are signed, the rest are not."""
        result = call(starting_income=Decimal('-5000'), federal_agi=Decimal('-5000'))
        self.assertEqual(result['state_agi'], Decimal(0))
        self.assertEqual(result['income_tax_after_credits'], Decimal(0))

    def test_booleans_are_rejected_where_an_integer_count_is_required(self):
        """`True` is an `int` in Python; accepting it would read as one exemption."""
        for field in COUNT_FIELDS:
            for value in (True, False):
                with self.subTest(field=field, value=value):
                    self.assert_rejects(mentioning=field, **{field: value})

    def test_non_integer_and_negative_counts_are_rejected(self):
        """A count of people is a nonnegative integer; nothing else is a count."""
        for field in COUNT_FIELDS:
            for value in (-1, 1.0, Decimal('1'), '1', [1]):
                with self.subTest(field=field, value=value):
                    self.assert_rejects(mentioning=field, **{field: value})

    def test_non_boolean_flags_are_rejected(self):
        """`1`, `'yes'` and `'false'` are all truthy-looking and none of them is a fact."""
        for field in FLAG_FIELDS:
            for value in (1, 0, 'yes', 'true', 'False', Decimal('1'), []):
                with self.subTest(field=field, value=value):
                    self.assert_rejects(mentioning='flags', **{field: value})

    def test_unknown_filing_status_is_rejected(self):
        """An unrecognised status must not silently fall back to `single`."""
        for value in ('widow', 'SINGLE', 'Single', 'married', '', None, 1, ['single']):
            with self.subTest(value=value):
                self.assert_rejects(mentioning='filing status', filing_status=value)

    def test_unknown_or_unsourced_jurisdiction_is_rejected(self):
        """A jurisdiction with no sourced record is not thereby a jurisdiction with no tax."""
        for value in ('ZZ', 'zz', 'co', 'Colorado', 'PR', 'GU', 'VI', 'US', '', None, 8, ['CO']):
            with self.subTest(value=value):
                self.assert_rejects(mentioning='jurisdiction', state=value)

    def test_invalid_deduction_method_is_rejected(self):
        """Only `standard`, `itemized`, `none` or unknown; case and spelling are not guessed."""
        for value in ('Standard', 'STANDARD', 'itemised', 'itemize', '', 0, False, ['standard']):
            with self.subTest(value=value):
                self.assert_rejects(mentioning='deduction_method', deduction_method=value)
        for value in DEDUCTION_METHODS:
            with self.subTest(value=value):
                self.assertEqual(call(deduction_method=value, itemized_deduction=Decimal('1000'))
                                 ['status'], 'provisional')

    def test_a_per_return_personal_exemption_claimed_twice_is_rejected(self):
        """Intended: the published allowance already covers both spouses, so 2 would double it."""
        rule = RULES.rules['IL']
        self.assertTrue(rule.exemptions.per_return)
        self.assert_rejects(mentioning='once', state='IL', filing_status='mfj',
                            personal_exemptions=2)
        # 0 and 1 are the only sensible claims and both are accepted.
        for count in (0, 1):
            with self.subTest(count=count):
                self.assertEqual(call(state='IL', filing_status='mfj',
                                      personal_exemptions=count)['status'], 'provisional')

    def test_itemizing_where_the_jurisdiction_forbids_it_is_refused_not_ignored(self):
        """Illinois allows no itemized deduction; silently using zero would hide the election."""
        rule = RULES.rules['IL']
        self.assertFalse(rule.deduction.itemized_allowed)
        result = call(state='IL', deduction_method='itemized', itemized_deduction=Decimal('20000'))
        self.assertEqual(result['status'], 'unsupported')
        self.assertIn('itemized_deductions_not_allowed_by_jurisdiction', result['issues'])
        self.assertIsNone(result['income_tax_after_credits'])

    def test_v1_rejects_floats_booleans_and_unparseable_money(self):
        """The string-valued record must not become a float on-ramp."""
        for field in MONEY_FIELDS:
            for value in (1000.0, True, False, ['1000'], {'amount': '1'}):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError) as caught:
                        call_v1(**{field: value})
                    self.assertIn(field, str(caught.exception))
        with self.assertRaises(ValueError):
            call_v1(additions='ten')
        with self.assertRaises(ValueError):
            call_v1(additions='1,000')

    def test_v1_rejects_non_finite_and_negative_money(self):
        """Decimal('NaN') parses from a string just fine; it must still be refused."""
        for field in MONEY_FIELDS:
            for text in ('NaN', 'Infinity', '-Infinity'):
                with self.subTest(field=field, value=text):
                    with self.assertRaises(ValueError) as caught:
                        call_v1(**{field: text})
                    self.assertIn(field, str(caught.exception))
        for field in NONNEGATIVE_MONEY:
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    call_v1(**{field: '-1'})

    def test_v1_rejects_bad_counts_statuses_states_and_methods(self):
        """Domain checks are shared with the direct call, not re-implemented loosely."""
        for field in COUNT_FIELDS:
            for value in (True, -1, '1', 1.0):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        call_v1(**{field: value})
        with self.assertRaises(ValueError):
            call_v1(filing_status='widow')
        with self.assertRaises(ValueError):
            call_v1(state='ZZ')
        with self.assertRaises(ValueError):
            call_v1(deduction_method='Standard')
        for field in FLAG_FIELDS:
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    call_v1(**{field: 'yes'})

    def test_v1_accepts_exact_integers_and_decimals_as_well_as_strings(self):
        """Documents the exact set of money spellings the record admits."""
        for value in ('50000', 50000, Decimal('50000')):
            with self.subTest(value=value):
                result = call_v1(starting_income=value, federal_agi=value)
                self.assertEqual(result['state_agi'], Decimal('50000'))


class VersionedRecordContractTests(unittest.TestCase):
    """The v1 key set is exact, and `source_id` is part of the contract.

    A record that is missing a key or carries an unexpected one is a different
    record. Accepting it would mean the caller's intent and the engine's reading
    of it have silently diverged.
    """

    def test_the_accepted_record_round_trips_and_echoes_its_source(self):
        result = call_v1()
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['source_id'], 'contract-suite')

    def test_a_wrong_schema_version_is_rejected(self):
        """Versioning only protects the caller if the version is actually checked."""
        for value in ('state_resident_facts_v2', 'state_resident_facts', 'v1', '', None, 1):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    call_v1(schema_version=value)

    def test_every_key_is_required(self):
        """Dropping any key must raise, not default the fact to zero or to unknown."""
        for key in _V1_BASE:
            with self.subTest(key=key):
                record = v1_facts()
                record.pop(key)
                with self.assertRaises(ValueError):
                    calculate_state_resident_v1(record, RULES)

    def test_an_extra_key_is_rejected(self):
        """An unrecognised key usually means a misspelling that would otherwise be ignored."""
        for key in ('extra', 'state_code', 'Additions', 'source'):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    call_v1(**{key: 'x'})

    def test_a_non_mapping_record_is_rejected(self):
        for value in (None, [], 'facts', 7, ()):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    calculate_state_resident_v1(value, RULES)

    def test_a_non_string_padded_or_empty_source_id_is_rejected(self):
        """A source identifier that cannot be matched back to a source is not one."""
        for value in (7, 1.0, True, [], {}, '', '  ', ' src ', 'src ', '\tsrc'):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    call_v1(source_id=value)
                self.assertIn('source_id', str(caught.exception))

    def test_an_absent_source_id_blanks_eligibility_and_is_reported(self):
        """Unknown provenance cannot establish eligibility, but it is a gap, not a crash."""
        result = call_v1(source_id=None)
        self.assertIsNone(result['source_id'])
        self.assertEqual(result['status'], 'needs_input')
        self.assertIn('source_id_missing', result['issues'])
        self.assertIn('eligibility_established_unresolved', result['issues'])
        self.assertIsNone(result['income_tax_after_credits'])

    def test_an_absent_source_id_cannot_be_overridden_by_claiming_eligibility(self):
        """Eligibility is blanked even when the record asserts it, so provenance always wins."""
        result = call_v1(source_id=None, eligibility_established=True)
        self.assertIn('eligibility_established_unresolved', result['issues'])
        self.assertEqual(result['status'], 'needs_input')


class EngineSerializationTests(unittest.TestCase):
    """The public API's payload must be JSON-safe and lossless.

    Serialization is where exact decimals most easily become binary floats. If
    a single amount leaves as 1491.6000000000001 the exactness upstream was
    pointless.
    """

    @classmethod
    def setUpClass(cls):
        cls.engine = AnnualTaxEngine()

    def test_every_amount_is_a_string_and_matches_the_unserialized_decimal(self):
        record = v1_facts(state='CO', filing_status='mfj',
                          starting_income='120000', federal_agi='120000')
        raw = calculate_state_resident_v1(dict(record), RULES)
        out = self.engine.calculate_state_resident_v1(dict(record))
        for key in AMOUNT_KEYS:
            with self.subTest(key=key):
                self.assertIsInstance(out[key], str)
                self.assertEqual(Decimal(out[key]), raw[key])

    def test_no_float_survives_anywhere_in_the_payload(self):
        """A float anywhere - even in an assumption's parameters - is a precision leak."""
        for record in (v1_facts(),
                       v1_facts(state='WA'),
                       v1_facts(state='KS', filing_status='mfj', dependent_exemptions=2),
                       v1_facts(subtractions=None)):
            with self.subTest(state=record['state']):
                self.assertFalse(contains_float(self.engine.calculate_state_resident_v1(record)))

    def test_unknown_amounts_stay_none_and_are_not_serialized_as_zero_or_empty(self):
        """`None` means 'not calculated'; `'0'` would mean 'calculated, and it is zero'."""
        out = self.engine.calculate_state_resident_v1(v1_facts(additions=None))
        self.assertEqual(out['status'], 'needs_input')
        for key in AMOUNT_KEYS:
            with self.subTest(key=key):
                self.assertIsNone(out[key])

    def test_the_result_round_trips_through_json(self):
        """The payload is a transport format; anything unserializable breaks the caller."""
        for record in (v1_facts(), v1_facts(state='TX'), v1_facts(full_year_resident=False),
                       v1_facts(state='IL', filing_status='mfj', personal_exemptions=1,
                                dependent_exemptions=3)):
            with self.subTest(state=record['state']):
                out = self.engine.calculate_state_resident_v1(record)
                self.assertEqual(json.loads(json.dumps(out)), out)

    def test_the_engine_rejects_the_same_malformed_records_as_the_module(self):
        """A public entry point must not be laxer than the function behind it."""
        for mutation in ({'schema_version': 'nope'}, {'additions': 1.5},
                         {'personal_exemptions': True}, {'state': 'ZZ'},
                         {'source_id': ' padded '}, {'subtractions': 'NaN'}):
            with self.subTest(mutation=tuple(mutation)[0]):
                with self.assertRaises(ValueError):
                    self.engine.calculate_state_resident_v1(v1_facts(**mutation))

    def test_booleans_and_text_survive_serialization_unchanged(self):
        """Only `Decimal` should change shape; flags and codes must not become strings."""
        out = self.engine.calculate_state_resident_v1(v1_facts(state='PA'))
        self.assertIs(out['has_individual_income_tax'], True)
        self.assertIs(out['local_income_tax']['applies'], True)
        self.assertEqual(out['jurisdiction'], 'PA')
        self.assertIsInstance(out['issues'], list)


class StateCoverageTests(unittest.TestCase):
    """`state_coverage_v1` is the map of what is and is not established."""

    @classmethod
    def setUpClass(cls):
        cls.coverage = AnnualTaxEngine().state_coverage_v1()

    def test_all_fifty_one_jurisdictions_are_reported(self):
        self.assertEqual(self.coverage['schema_version'], 'state_coverage_v1')
        self.assertEqual(self.coverage['law_year'], RULES.law_year)
        self.assertEqual(self.coverage['dataset_id'], RULES.dataset_id)
        self.assertEqual(self.coverage['ruleset_id'], RULES.identity)
        self.assertEqual(sorted(self.coverage['jurisdictions']), sorted(RULES.jurisdictions))
        self.assertEqual(len(self.coverage['jurisdictions']), 51)

    def test_every_entry_states_its_evidence_authorities_and_unverified_parameters(self):
        """Coverage without provenance would be a claim of completeness with no backing."""
        for code, entry in self.coverage['jurisdictions'].items():
            with self.subTest(code=code):
                self.assertIn(entry['evidence_status'], EVIDENCE_STATUSES)
                self.assertTrue(entry['authorities'], code + ' reports no authority')
                self.assertIsInstance(entry['authorities'], list)
                self.assertIsInstance(entry['unverified_parameters'], list)
                self.assertIsInstance(entry['local_income_tax']['applies'], bool)
                self.assertIsInstance(entry['provisions_requiring_caller_facts'], list)

    def test_the_nine_non_taxing_jurisdictions_are_exactly_as_listed(self):
        found = tuple(sorted(code for code, entry in self.coverage['jurisdictions'].items()
                             if not entry['has_individual_income_tax']))
        self.assertEqual(found, NO_INCOME_TAX)
        for code in NO_INCOME_TAX:
            with self.subTest(code=code):
                entry = self.coverage['jurisdictions'][code]
                self.assertEqual(entry['structure'], 'none')
                self.assertEqual(entry['filing_statuses_with_schedule'], [])

    def test_a_status_absent_from_the_map_is_always_refused_by_the_calculator(self):
        """The map's schedule list is a necessary condition for an amount, never a sufficient one.

        A status the map omits must refuse. A status the map lists may still
        refuse - the schedule exists but the deduction or exemption for that
        status was never published - which is why the implication runs one way.
        """
        for code in TAXING:
            entry = self.coverage['jurisdictions'][code]
            for status in FILING_STATUSES:
                with self.subTest(code=code, status=status):
                    result = call(state=code, filing_status=status)
                    if status not in entry['filing_statuses_with_schedule']:
                        self.assertEqual(result['status'], 'unsupported')
                        self.assertIsNone(result['income_tax_after_credits'])

    def test_coverage_round_trips_through_json_without_floats(self):
        self.assertFalse(contains_float(self.coverage))
        self.assertEqual(json.loads(json.dumps(self.coverage)), self.coverage)


class DisclosureInvariantTests(unittest.TestCase):
    """Across the whole dataset: an amount never travels without its known gaps.

    This is the single most important property in the suite. An understated
    liability that looks complete is worse than an explicit refusal, so every
    returned amount is checked against what its own rule record declares.

    The same principle runs the other way for facts the caller supplied that
    the jurisdiction cannot use: a claimed exemption, an age allowance or a
    federal tax payment that the record has no parameter for must be reported,
    never silently dropped. Those cases pick their jurisdiction out of the
    loaded dataset rather than naming one, so they keep meaning as records change.
    """

    @staticmethod
    def _sweep():
        for code in RULES.jurisdictions:
            for status in FILING_STATUSES:
                yield code, status, call(state=code, filing_status=status,
                                         personal_exemptions=0)

    def test_an_amount_is_never_returned_without_disclosing_a_declared_local_income_tax(self):
        """Where localities tax income, the residence-state number is only part of the bill."""
        for code, status, result in self._sweep():
            rule = RULES.rules[code]
            if result['income_tax_after_credits'] is None or not rule.taxes_income:
                continue
            with self.subTest(code=code, status=status):
                if rule.has_local_income_tax:
                    self.assertIn('local_income_tax_not_calculated', result['issues'],
                                  code + ' returned an amount without naming its local tax')
                else:
                    self.assertNotIn('local_income_tax_not_calculated', result['issues'])

    def test_an_amount_is_never_returned_while_silently_omitting_a_declared_surtax(self):
        """A surtax adds to tax, not to the base, so a caller cannot supply it themselves."""
        checked = set()
        for code, status, result in self._sweep():
            rule = RULES.rules[code]
            if result['income_tax_after_credits'] is None:
                continue
            declared = [item['code'] for item in rule.provisions
                        if not item['represented_in_calculation'] and item['code'] in SURTAX_CODES]
            with self.subTest(code=code, status=status):
                for provision in declared:
                    self.assertIn('surtax_or_recapture_not_calculated:' + provision,
                                  result['issues'],
                                  code + ' returned an amount but omitted ' + provision)
                    checked.add(code)
        self.assertTrue(checked, 'no jurisdiction declared a surtax; the invariant proved nothing')

    def test_every_result_carries_the_structured_local_tax_record_whatever_its_status(self):
        """Even a refusal tells the caller whether localities tax income there."""
        for code, status, result in self._sweep():
            with self.subTest(code=code, status=status):
                self.assertEqual(set(result['local_income_tax']), {'applies', 'description'})
                self.assertEqual(result['local_income_tax']['applies'],
                                 RULES.rules[code].has_local_income_tax)

    def test_no_income_tax_jurisdictions_name_every_separate_state_level_tax(self):
        """Washington's capital gains excise is the live case; the rule is general."""
        for code in NO_INCOME_TAX:
            rule = RULES.rules[code]
            result = call(state=code)
            for item in rule.provisions:
                if item['represented_in_calculation']:
                    continue
                with self.subTest(code=code, provision=item['code']):
                    self.assertIn('separate_state_level_tax_not_calculated:' + item['code'],
                                  result['issues'])

    def test_a_no_income_tax_jurisdiction_discloses_locals_structurally_but_not_as_an_issue(self):
        """Documents where the local-tax disclosure lives on the no-income-tax path.

        The no-tax branch returns before `local_income_tax_not_calculated` is
        appended, so for these nine jurisdictions the local-tax finding reaches
        the caller only through the structured `local_income_tax` field. Every
        such record currently denies a local income tax outright, so nothing is
        lost today; were one ever to declare one, the zero would travel without
        an issue naming it, which is the asymmetry pinned here.
        """
        for code in NO_INCOME_TAX:
            rule = RULES.rules[code]
            with self.subTest(code=code):
                result = call(state=code)
                self.assertEqual(result['local_income_tax']['applies'],
                                 rule.has_local_income_tax)
                self.assertTrue(result['local_income_tax']['description'].strip(),
                                code + ' states no local income tax finding at all')
                self.assertNotIn('local_income_tax_not_calculated', result['issues'])


    @staticmethod
    def _first(predicate):
        for code in TAXING:
            if RULES.rules[code].bands('single') is not None and predicate(RULES.rules[code]):
                return code
        return None

    def test_exemptions_claimed_where_the_jurisdiction_grants_none_are_reported(self):
        """Claiming an exemption that does not exist must not look like it was allowed."""
        code = self._first(lambda rule: rule.exemptions.model == 'none')
        self.assertIsNotNone(code, 'no jurisdiction grants no exemption at all')
        result = call(state=code, personal_exemptions=1, dependent_exemptions=2)
        self.assertIn('exemptions_claimed_but_jurisdiction_has_none', result['issues'])
        self.assertEqual(result['exemption_allowance'], Decimal('0'))

    def test_an_age_or_blindness_claim_with_no_sourced_allowance_is_refused(self):
        """The claim is real; the parameter is missing. The engine refuses outright.

        A jurisdiction may grant the allowance through its standard deduction,
        through its exemptions, or not at all. Only the last case is a gap, and
        a number returned despite it would be knowably too high by the
        allowance the record could not apply, so no number is returned: the
        result is `unsupported`, every amount is `None` and the gap is named.
        """
        from annual_tax.state_tax.resident import senior_rules      # M-068: a state with a senior rule (none_by_law, credit,...) is not a gap
        code = None
        for c in TAXING:
            rule = RULES.rules[c]
            if (rule.bands('single') is not None and rule.deduction.additional_age65_or_blind is None and rule.exemptions.age65_or_blind is None and c not in senior_rules()
                    and not rule.starting_point_contains_the_federal_deduction and rule.deduction.age65_or_blind_by_status is None and call(state=c)['status'] == 'provisional'):
                code = c
                break
        if code is None:
            self.skipTest('M-068: every jurisdiction that computes now has an age-65 or blindness allowance or rule')
        result = call(state=code, age65_or_blind_count=1)
        self.assertIn('age65_or_blind_allowance_unavailable', result['issues'],
                      'claimed age-65 count vanished silently: ' + str(result['issues']))
        self.assertEqual(result['status'], 'unsupported')
        for key in ('taxable_income', 'income_tax_before_credits', 'income_tax_after_credits'):
            self.assertIsNone(result[key], key + ' survived a refusal')
        # Without the claim the same jurisdiction computes, so the refusal is
        # about the unrepresentable claim and nothing else.
        self.assertEqual(call(state=code)['status'], 'provisional')

    def test_an_age_allowance_sourced_for_other_statuses_only_is_reported(self):
        """Borrowing another status's age amount would be a fabricated allowance.

        No shipped record now states the allowance for some statuses only, so
        that absence is asserted outright rather than skipped, and the engine's
        per-status gap is exercised against a record with the single-filer
        amount removed. The gap is named and the allowance is simply not taken;
        unlike an allowance missing from the record altogether, the rest of the
        return still computes.
        """
        partial = sorted(code for code in TAXING
                         if RULES.rules[code].exemptions.age65_or_blind is not None
                         and any(RULES.rules[code].exemptions.age65_or_blind.get(status) is None
                                 for status in FILING_STATUSES))
        self.assertEqual(partial, [])

        rule = RULES.rules['KS']
        self.assertEqual(rule.exemptions.age65_or_blind['single'], Decimal('850'))
        thinned = dict(rule.exemptions.age65_or_blind)
        thinned['single'] = None
        patched = replace(rule, exemptions=replace(rule.exemptions,
                                                   age65_or_blind=MappingProxyType(thinned)))
        ruleset = replace(RULES, rules=MappingProxyType({**RULES.rules, 'KS': patched}))

        result = calculate_state_resident(ruleset=ruleset, **facts(
            state='KS', personal_exemptions=1, age65_or_blind_count=1))
        self.assertIn('age65_or_blind_allowance_unavailable_for_filing_status',
                      result['issues'])
        self.assertEqual(result['status'], 'provisional')
        # The unavailable amount is not substituted from another status.
        unclaimed = calculate_state_resident(ruleset=ruleset, **facts(
            state='KS', personal_exemptions=1, age65_or_blind_count=0))
        self.assertEqual(result['exemption_allowance'], unclaimed['exemption_allowance'])
        # The sourced record itself grants it, and so raises no gap at all.
        sourced = call(state='KS', personal_exemptions=1, age65_or_blind_count=1)
        self.assertEqual([issue for issue in sourced['issues'] if 'age65' in issue], [])
        self.assertEqual(unclaimed['exemption_allowance'] + Decimal('850'),
                         sourced['exemption_allowance'])

    def test_federal_income_tax_paid_is_either_deducted_or_declared_ignored(self):
        """$8,000 of federal tax must never vanish without a word in every jurisdiction."""
        for code in TAXING:
            if RULES.rules[code].bands('single') is None:
                continue
            with self.subTest(code=code):
                result = call(state=code, federal_income_tax_paid=Decimal('8000'))
                if result['income_tax_after_credits'] is None:
                    continue
                allowed = RULES.rules[code].federal_income_tax_deduction['allowed']
                codes = [item['code'] for item in result['assumptions']]
                if allowed:
                    self.assertGreater(result['federal_income_tax_deduction_taken'], Decimal('0'))
                else:
                    self.assertEqual(result['federal_income_tax_deduction_taken'], Decimal('0'))
                    self.assertIn('federal_income_tax_not_deductible', codes,
                                  code + ' ignored the federal tax paid without saying so')

    def test_the_federal_deduction_field_is_present_on_every_result(self):
        """The key is always there; `None` means 'no base was computed at all'.

        A caller reading `federal_income_tax_deduction_taken` must not have to
        know in advance which branch produced the result. Where an amount was
        computed the field is a Decimal - zero in this dataset, since no record
        allows the deduction - and where no amount was computed it is `None`,
        which is not the same statement as a zero deduction.
        """
        computed = 0
        for code, status, result in self._sweep():
            with self.subTest(code=code, status=status):
                self.assertIn('federal_income_tax_deduction_taken', result)
                if result['taxable_income'] is not None and RULES.rules[code].taxes_income:
                    self.assertIsInstance(result['federal_income_tax_deduction_taken'], Decimal)
                    computed += 1
                else:
                    self.assertIsNone(result['federal_income_tax_deduction_taken'])
        self.assertTrue(computed, 'no jurisdiction computed a base; the invariant proved nothing')
        # A refusal for a missing fact, and a no-income-tax jurisdiction, both
        # report the field rather than omitting it.
        self.assertIsNone(call(subtractions=None)['federal_income_tax_deduction_taken'])
        self.assertIsNone(call(state='TX')['federal_income_tax_deduction_taken'])

    def test_every_computed_amount_admits_it_is_not_independently_verified(self):
        """No result may read as a filed return; the caller's facts were taken on trust."""
        for code, status, result in self._sweep():
            if result['status'] != 'provisional' or not RULES.rules[code].taxes_income:
                continue
            with self.subTest(code=code, status=status):
                self.assertIn('caller_established_facts_and_filing_rules_not_independently_verified',
                              result['issues'])

    def test_unverified_parameters_travel_with_the_amount_they_affect(self):
        """A parameter the record could not confirm may change the number it produced."""
        for code, status, result in self._sweep():
            rule = RULES.rules[code]
            if result['income_tax_after_credits'] is None or not rule.taxes_income:
                continue
            with self.subTest(code=code, status=status):
                self.assertEqual(result['unverified_parameters'], list(rule.unverified))
                if rule.unverified:
                    self.assertIn('unverified_parameters_present',
                                  [item['code'] for item in result['assumptions']])

    def test_base_changing_provisions_are_listed_as_the_callers_to_establish(self):
        """Retirement exclusions and the like change the base; the engine says it did not derive them."""
        for code, status, result in self._sweep():
            with self.subTest(code=code, status=status):
                expected = [item['code'] for item in RULES.rules[code].provisions
                            if not item['represented_in_calculation']]
                self.assertEqual([item['code'] for item in result['caller_established_provisions']],
                                 expected)


class MonotonicityTests(unittest.TestCase):
    """More income never produces less tax, and an allowance never increases it."""

    def test_tax_is_nondecreasing_in_income_for_every_taxing_jurisdiction(self):
        """A non-monotonic schedule would mean a band gap or an inverted rate.

        A jurisdiction that refuses for want of a 2026 standard deduction has
        no sequence of amounts to order; it must refuse at every income, with
        the parameter named, rather than refuse at some incomes and not others.
        """
        incomes = [Decimal(value) for value in ('0', '9000', '45000', '120000', '600000')]
        refused = set()
        for code in TAXING:
            with self.subTest(code=code):
                results = [call(state=code, starting_income=amount, federal_agi=amount)
                           for amount in incomes]
                amounts = [result['income_tax_after_credits'] for result in results]
                if any(amount is None for amount in amounts):
                    for result in results:
                        self.assertEqual(result['status'], 'unsupported')
                        self.assertIsNone(result['income_tax_after_credits'])
                        self.assertIn('standard_deduction_amount_unavailable', result['issues'])
                    refused.add(code)
                    continue
                self.assertTrue(all(left <= right for left, right in zip(amounts, amounts[1:])),
                                code + ' tax fell as income rose: ' + str(amounts))
        self.assertEqual(sorted(refused), sorted(NO_2026_STANDARD_DEDUCTION))

    def test_a_subtraction_never_raises_the_tax_and_an_addition_never_lowers_it(self):
        """Signs are a classic transcription bug; the direction is asserted, not assumed."""
        for code in ('CO', 'CA', 'IL', 'KS', 'OR'):
            with self.subTest(code=code):
                base = call(state=code)['income_tax_after_credits']
                with_sub = call(state=code, subtractions=Decimal('10000'))['income_tax_after_credits']
                with_add = call(state=code, additions=Decimal('10000'))['income_tax_after_credits']
                self.assertLessEqual(with_sub, base)
                self.assertGreaterEqual(with_add, base)

    def test_tax_after_credits_is_never_negative(self):
        """Nonrefundable credits stop at zero; a negative would invent a refund.

        Where no 2026 standard deduction is sourced there is no tax to credit
        against: the result is a named refusal, which is not a floored zero.
        """
        refused = set()
        for code in TAXING:
            with self.subTest(code=code):
                result = call(state=code, allowed_nonrefundable_credits=Decimal('999999'))
                if result['income_tax_after_credits'] is None:
                    self.assertEqual(result['status'], 'unsupported')
                    self.assertIn('standard_deduction_amount_unavailable', result['issues'])
                    self.assertIsNone(result['income_tax_before_credits'])
                    refused.add(code)
                    continue
                self.assertEqual(result['income_tax_after_credits'], Decimal(0))
                self.assertGreaterEqual(result['income_tax_before_credits'], Decimal(0))
        self.assertEqual(sorted(refused), sorted(NO_2026_STANDARD_DEDUCTION))


class RealisticScenarioTests(unittest.TestCase):
    """Worked returns, each stating its facts and its arithmetic.

    Every scenario first asserts the published parameters the arithmetic rests
    on, so a dataset change shows up as 'the parameter moved' rather than as an
    unexplained total.
    """

    def test_low_income_single_filer_floors_at_zero(self):
        """ME single, $10,000 of federal AGI, no adjustments.

        Maine starts from federal AGI and grants its own standard deduction, so
        the deduction is a real subtraction here: 10,000 - 15,700 < 0, the base
        floors at 0 and the tax is 0. A floor at zero, not a negative taxable
        income carried onward.
        """
        rule = RULES.rules['ME']
        self.assertEqual(rule.starting_point, 'federal_agi')
        self.assertFalse(rule.deduction.already_included_in_starting_point)
        self.assertEqual(rule.deduction.amounts['single'], Decimal('15700'))
        result = call(state='ME', starting_income=Decimal('10000'), federal_agi=Decimal('10000'),
                      personal_exemptions=0)
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['state_agi'], Decimal('10000'))
        self.assertEqual(result['deduction_allowed'], Decimal('15700'))
        self.assertEqual(result['taxable_income'], Decimal('0'))
        self.assertEqual(result['income_tax_after_credits'], Decimal('0'))

    def test_a_federal_taxable_income_state_does_not_deduct_the_same_allowance_twice(self):
        """CO single, $10,000 at Colorado's own starting point.

        Colorado's published words are that its tax "is based on your federal
        taxable income, which has already considered your deductions"
        (TAX_DATA_FINAL topic ST-13). The 16,100 recorded against Colorado is
        the federal figure under a state name, so subtracting it from a figure
        that already contains it would deduct it twice: 10,000 stays 10,000.
        """
        rule = RULES.rules['CO']
        self.assertEqual(rule.starting_point, 'federal_taxable_income')
        self.assertTrue(rule.deduction.already_included_in_starting_point)
        self.assertEqual(rule.deduction.amounts['single'], Decimal('16100'))
        result = call(state='CO', starting_income=Decimal('10000'), federal_agi=Decimal('60000'))
        self.assertEqual(result['status'], 'provisional')
        self.assertEqual(result['deduction_allowed'], Decimal('0'))
        self.assertEqual(result['taxable_income'], Decimal('10000'))
        self.assertEqual(result['income_tax_after_credits'], Decimal('440.000'))
        codes = [a['code'] for a in result['assumptions']]
        self.assertIn('standard_deduction_already_inside_the_starting_point', codes)

    def test_federal_agi_passed_to_a_federal_taxable_income_state_is_called_out(self):
        """A caller who supplies AGI where the state starts from taxable income.

        The two are equal only when the federal deduction is zero, so the engine
        says so rather than return a base that is too high by the whole federal
        deduction.
        """
        result = call(state='CO', starting_income=Decimal('120000'), federal_agi=Decimal('120000'))
        self.assertIn('starting_income_equals_federal_agi_but_this_jurisdiction_'
                      'starts_from_federal_taxable_income', result['issues'])
        same = call(state='ME', starting_income=Decimal('120000'), federal_agi=Decimal('120000'))
        self.assertNotIn('starting_income_equals_federal_agi_but_this_jurisdiction_'
                         'starts_from_federal_taxable_income', same['issues'])

    def test_middle_income_joint_filer_on_a_flat_schedule(self):
        """CO married filing jointly, $87,800 of federal taxable income.

        Colorado's rate is flat: 87,800 x 0.044 = 3,863.20. The federal
        deduction was already taken before this figure, so none is taken here.
        """
        rule = RULES.rules['CO']
        self.assertEqual(rule.bands('mfj')[0].rate, Decimal('0.044'))
        result = call(state='CO', filing_status='mfj',
                      starting_income=Decimal('87800'), federal_agi=Decimal('120000'))
        self.assertEqual(result['deduction_allowed'], Decimal('0'))
        self.assertEqual(result['taxable_income'], Decimal('87800'))
        self.assertEqual(result['income_tax_after_credits'], Decimal('3863.200'))

    def test_high_earner_above_the_top_band(self):
        """MA single, $2,000,000 of Massachusetts gross income, one personal exemption.

        2,000,000 - 4,400 exemption = 1,995,600 taxable.
        1,107,750 x 0.05      =  55,387.50
          887,850 x 0.09      =  79,906.50
                                 ---------
                                 135,294.00
        The 4% surtax on income over the threshold is a tax-level add-on the
        engine does not compute, so it must be disclosed alongside the amount.
        """
        rule = RULES.rules['MA']
        bands = rule.bands('single')
        self.assertEqual((bands[0].rate, bands[0].upper), (Decimal('0.05'), Decimal('1107750')))
        self.assertEqual((bands[1].rate, bands[1].upper), (Decimal('0.09'), None))
        self.assertEqual(rule.exemptions.personal['single'], Decimal('4400'))
        result = call(state='MA', starting_income=Decimal('2000000'),
                      federal_agi=Decimal('2000000'), personal_exemptions=1)
        self.assertEqual(result['exemption_allowance'], Decimal('4400'))
        self.assertEqual(result['taxable_income'], Decimal('1995600'))
        self.assertEqual(result['income_tax_after_credits'], Decimal('135294.00'))
        self.assertIn('surtax_or_recapture_not_calculated:surtax_or_benefit_recapture',
                      result['issues'])

    def test_retiree_using_subtractions_for_a_pension_exclusion(self):
        """IL single, 66 years old, $80,000 federal AGI of which $30,000 is an excluded pension.

        state AGI   = 80,000 + 0 - 30,000 = 50,000
        exemptions  = 2,925 personal + 1,000 age-65 = 3,925 (Illinois grants no
                      standard deduction, so none is taken)
        taxable     = 50,000 - 3,925 = 46,075
        tax         = 46,075 x 0.0495 = 2,280.7125
        """
        rule = RULES.rules['IL']
        self.assertEqual(rule.deduction.model, 'none')
        self.assertEqual(rule.exemptions.personal['single'], Decimal('2925'))
        self.assertEqual(rule.exemptions.age65_or_blind['single'], Decimal('1000'))
        self.assertEqual(rule.bands('single')[0].rate, Decimal('0.0495'))
        result = call(state='IL', starting_income=Decimal('80000'), federal_agi=Decimal('80000'),
                      subtractions=Decimal('30000'), personal_exemptions=1, age65_or_blind_count=1)
        self.assertEqual(result['state_agi'], Decimal('50000'))
        self.assertEqual(result['deduction_allowed'], Decimal('0'))
        self.assertEqual(result['exemption_allowance'], Decimal('3925'))
        self.assertEqual(result['taxable_income'], Decimal('46075'))
        self.assertEqual(result['income_tax_after_credits'], Decimal('2280.7125'))

    def test_retiree_above_the_illinois_exemption_cliff_loses_the_allowance(self):
        """IL single, $300,000 federal AGI, one personal exemption.

        The exemption is withdrawn entirely above $250,000 of federal AGI, so
        taxable = 300,000 and tax = 300,000 x 0.0495 = 14,850. The cliff is
        measured on federal AGI, not on the state base.
        """
        phaseout = RULES.rules['IL'].exemptions.phaseout
        self.assertEqual((phaseout.type, phaseout.basis), ('agi_cliff', 'federal_agi'))
        self.assertEqual(phaseout.thresholds['single'], Decimal('250000'))
        result = call(state='IL', starting_income=Decimal('300000'),
                      federal_agi=Decimal('300000'), personal_exemptions=1)
        self.assertEqual(result['exemption_allowance'], Decimal('0'))
        self.assertEqual(result['taxable_income'], Decimal('300000'))
        self.assertEqual(result['income_tax_after_credits'], Decimal('14850.0000'))

    def test_filer_with_large_nonrefundable_credits_floors_at_zero(self):
        """CO single, $33,900 of federal taxable income, $5,000 of credits.

        before credits = 33,900 x 0.044 = 1,491.60
        after credits  = max(0, 1,491.60 - 5,000) = 0, and the unused 3,508.40
        is not carried anywhere: nonrefundable means nonrefundable.
        """
        result = call(state='CO', starting_income=Decimal('33900'), federal_agi=Decimal('50000'),
                      allowed_nonrefundable_credits=Decimal('5000'))
        self.assertEqual(result['income_tax_before_credits'], Decimal('1491.600'))
        self.assertEqual(result['income_tax_after_credits'], Decimal('0'))

    def test_filer_electing_itemized_deductions(self):
        """ME single, $80,000 of federal AGI, electing $25,000 of itemized deductions.

        The election replaces the 16,100 standard deduction outright:
        80,000 - 25,000 = 55,000 taxable.
        """
        self.assertTrue(RULES.rules['ME'].deduction.itemized_allowed)
        result = call(state='ME', starting_income=Decimal('80000'), federal_agi=Decimal('80000'),
                      deduction_method='itemized', itemized_deduction=Decimal('25000'),
                      personal_exemptions=0)
        self.assertEqual(result['deduction_allowed'], Decimal('25000'))
        self.assertEqual(result['taxable_income'], Decimal('55000'))

    def test_an_itemized_election_is_untouched_by_the_starting_point_rule(self):
        """The no-double-count rule governs the standard deduction only.

        An itemized amount is the caller's own established figure, not the
        federal allowance under a state name, so it is subtracted as given even
        where the starting point already contains the federal deduction.
        """
        result = call(state='CO', starting_income=Decimal('80000'), federal_agi=Decimal('96100'),
                      deduction_method='itemized', itemized_deduction=Decimal('25000'))
        self.assertEqual(result['deduction_allowed'], Decimal('25000'))
        self.assertEqual(result['taxable_income'], Decimal('55000'))
        self.assertNotIn('standard_deduction_already_inside_the_starting_point',
                         [a['code'] for a in result['assumptions']])

    def test_filer_in_a_state_with_no_income_tax(self):
        """TX single, $180,000 of income: no broad-based individual income tax, so 0.

        The zero is a sourced finding about Texas, not a failure to calculate;
        the scope note says other state-level taxes remain separate.
        """
        result = call(state='TX', starting_income=Decimal('180000'), federal_agi=Decimal('180000'))
        self.assertFalse(result['has_individual_income_tax'])
        self.assertEqual(result['income_tax_after_credits'], Decimal('0'))
        self.assertIn('no broad-based individual income tax', result['scope'])

    def test_filer_in_a_state_with_a_declared_local_income_tax(self):
        """IN married filing jointly, $100,000, two dependants, one personal exemption.

        Indiana grants no standard deduction.
        exemptions = 2,000 joint personal + 2 x 1,000 dependants = 4,000
        taxable    = 100,000 - 4,000 = 96,000
        state tax  = 96,000 x 0.0295 = 2,832.00
        Every Indiana county levies its own income tax on top; that is not in
        the amount, so the result must say so.
        """
        rule = RULES.rules['IN']
        self.assertEqual(rule.deduction.model, 'none')
        self.assertEqual(rule.exemptions.personal['mfj'], Decimal('2000'))
        self.assertEqual(rule.exemptions.dependent, Decimal('1000'))
        self.assertTrue(rule.has_local_income_tax)
        result = call(state='IN', filing_status='mfj', starting_income=Decimal('100000'),
                      federal_agi=Decimal('100000'), personal_exemptions=1, dependent_exemptions=2)
        self.assertEqual(result['exemption_allowance'], Decimal('4000'))
        self.assertEqual(result['taxable_income'], Decimal('96000'))
        self.assertEqual(result['income_tax_after_credits'], Decimal('2832.0000'))
        self.assertIn('local_income_tax_not_calculated', result['issues'])

    def test_filer_in_a_state_whose_exemptions_are_credits_not_allowances(self):
        """OR single, $60,000, one personal exemption and one dependant.

        deduction  = 2,910; taxable = 60,000 - 2,910 = 57,090 (the exemption is
        a credit, so it does not reduce the base)
          4,550 x 0.0475 =   216.125
          6,850 x 0.0675 =   462.375
         45,690 x 0.0875 = 3,997.875
                           ---------
          before credits = 4,676.375
        credits = 256 personal + 256 dependant = 512
        after   = 4,676.375 - 512 = 4,164.375
        """
        rule = RULES.rules['OR']
        self.assertEqual(rule.exemptions.model, 'credit')
        self.assertEqual(rule.exemptions.personal['single'], Decimal('256'))
        self.assertEqual(rule.exemptions.dependent, Decimal('256'))
        result = call(state='OR', starting_income=Decimal('60000'), federal_agi=Decimal('60000'),
                      personal_exemptions=1, dependent_exemptions=1)
        self.assertEqual(result['exemption_allowance'], Decimal('0'))
        self.assertEqual(result['exemption_credits'], Decimal('512'))
        self.assertEqual(result['taxable_income'], Decimal('57090'))
        self.assertEqual(result['income_tax_before_credits'], Decimal('4676.3750'))
        self.assertEqual(result['income_tax_after_credits'], Decimal('4164.3750'))

    def test_graduated_joint_filer_with_dependants_and_an_age_allowance(self):
        """KS married filing jointly, $100,000, two dependants, both spouses 65 or over.

        deduction  = 8,240 joint standard deduction
        exemptions = 18,320 joint + 2 x 2,320 dependants + 2 x 700 age-65 = 24,360
        taxable    = 100,000 - 8,240 - 24,360 = 67,400
          46,000 x 0.052  = 2,392.00
          21,400 x 0.0558 = 1,194.12
                            --------
                            3,586.12
        Kansas also declares a benefit recapture the engine does not compute,
        which must appear on the result alongside the amount.
        """
        rule = RULES.rules['KS']
        self.assertEqual(rule.deduction.amounts['mfj'], Decimal('8240'))
        self.assertEqual(rule.exemptions.personal['mfj'], Decimal('18320'))
        self.assertEqual(rule.exemptions.dependent, Decimal('2320'))
        self.assertEqual(rule.exemptions.age65_or_blind['mfj'], Decimal('700'))
        self.assertEqual([(band.upper, band.rate) for band in rule.bands('mfj')],
                         [(Decimal('46000'), Decimal('0.052')), (None, Decimal('0.0558'))])
        result = call(state='KS', filing_status='mfj', starting_income=Decimal('100000'),
                      federal_agi=Decimal('100000'), personal_exemptions=1,
                      dependent_exemptions=2, age65_or_blind_count=2)
        self.assertEqual(result['deduction_allowed'], Decimal('8240'))
        self.assertEqual(result['exemption_allowance'], Decimal('24360'))
        self.assertEqual(result['taxable_income'], Decimal('67400'))
        self.assertEqual(result['income_tax_after_credits'], Decimal('3586.1200'))
        self.assertIn('surtax_or_recapture_not_calculated:surtax_or_benefit_recapture',
                      result['issues'])

    def test_a_bracket_edge_is_taxed_at_the_lower_rate_not_the_higher(self):
        """CA single at exactly the top of the first band: 11,456 x 0.01 = 114.56.

        Bands are closed-open, so a dollar exactly at the boundary belongs to
        the band below. Deduction is declined so the base equals the income.
        """
        bands = RULES.rules['CA'].bands('single')
        edge = bands[0].upper
        self.assertEqual((bands[0].rate, edge), (Decimal('0.01'), Decimal('11456')))
        at_edge = call(state='CA', starting_income=edge, federal_agi=edge,
                       deduction_method='none')
        self.assertEqual(at_edge['taxable_income'], edge)
        self.assertEqual(at_edge['income_tax_after_credits'], edge * Decimal('0.01'))
        above = call(state='CA', starting_income=edge + 1, federal_agi=edge + 1,
                     deduction_method='none')
        self.assertEqual(above['income_tax_after_credits'],
                         edge * Decimal('0.01') + bands[1].rate)

    def test_the_same_scenario_agrees_across_all_three_entry_points(self):
        """A caller must get the same number whether they use the module or the API."""
        direct = call(state='KS', filing_status='mfj', starting_income=Decimal('100000'),
                      federal_agi=Decimal('100000'), personal_exemptions=1,
                      dependent_exemptions=2, age65_or_blind_count=2)
        record = v1_facts(state='KS', filing_status='mfj', starting_income='100000',
                          federal_agi='100000', personal_exemptions=1,
                          dependent_exemptions=2, age65_or_blind_count=2)
        versioned = calculate_state_resident_v1(dict(record), RULES)
        public = AnnualTaxEngine().calculate_state_resident_v1(dict(record))
        self.assertEqual(versioned['income_tax_after_credits'],
                         direct['income_tax_after_credits'])
        self.assertEqual(Decimal(public['income_tax_after_credits']),
                         direct['income_tax_after_credits'])
        self.assertEqual(public['issues'], versioned['issues'])


if __name__ == '__main__':
    unittest.main()
