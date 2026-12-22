"""State rule loader and resident calculator mechanics, on synthetic jurisdictions.

These vectors prove the arithmetic and the refusals. They deliberately use
invented jurisdictions so that no test result can be mistaken for a claim about
a real state's law; sourced-state expectations live in test_state_resident_2026.
"""
from decimal import Decimal as D
import json
import tempfile
import unittest
from pathlib import Path

from annual_tax.state_tax.resident import calculate_state_resident, calculate_state_resident_v1
from annual_tax.state_tax.rules import StateRuleError, load_state_rules

FLAT = [['0', None, '0.05']]
GRADUATED = [['0', '10000', '0.02'], ['10000', '50000', '0.04'], ['50000', None, '0.06']]


def base_rule(starting_point='federal_agi', **cells):
    """A synthetic topic ST-13 record: every jurisdiction record carries one.

    Only the starting point is needed for most vectors; a test that exercises an
    assumed cell passes it by name, e.g. ``base_rule(other_state_credit=11)``.
    """
    tiers = {'starting_point': 4}
    tiers.update(cells)
    tokens = {'starting_point': starting_point}
    elements = {name: {'token': tokens.get(name, 'synthetic_' + name), 'tier': tier,
                       'basis': 'assumed' if tier >= 11 else 'verified',
                       'audited_cell_status': 'RULE', 'note': 'synthetic test fixture',
                       'documents': []}
                for name, tier in tiers.items()}
    return {'topic': 'ST-13', 'source_package': 'synthetic test fixture',
            'source_file': 'synthetic test fixture', 'tax_year': 2025,
            'has_assumed_elements': any(t >= 11 for t in tiers.values()), 'elements': elements}


def spec(**overrides):
    base = {'state': 'XA', 'tax_year': 2026, 'has_individual_income_tax': True,
            'structure': 'graduated', 'starting_point': 'federal_agi',
            'base_rule': base_rule(),
            'brackets': {status: list(GRADUATED) for status in ('single', 'mfj', 'mfs', 'hoh', 'qss')},
            'standard_deduction': {'model': 'fixed',
                                   'amounts': {'single': '5000', 'mfj': '10000', 'mfs': '5000',
                                               'hoh': '7500', 'qss': '10000'}},
            'exemptions': {'model': 'amount',
                           'personal': {'single': '1000', 'mfj': '1000', 'mfs': '1000',
                                        'hoh': '1000', 'qss': '1000'},
                           'dependent': '500'},
            'federal_income_tax_deduction': {'allowed': False},
            'authorities': ['synthetic test fixture'], 'evidence_status': 'verified_primary',
            'local_income_tax': {'applies': False, 'description': 'No locality taxes income here.'}}
    base.update(overrides)
    return base


def dataset(*specs, law_year=2026):
    states = {}
    for item in specs:
        states[item['state']] = item
    return {'format_version': 1, 'dataset_id': 'synthetic-state-rules', 'law_year': law_year,
            'states': states}


def ruleset_from(*specs, law_year=2026):
    handle = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    with handle as stream:
        json.dump(dataset(*specs, law_year=law_year), stream)
    return load_state_rules(Path(handle.name), law_year=law_year)


def resident(ruleset, **updates):
    values = dict(state='XA', filing_status='single', starting_income=D('100000'),
                  federal_agi=D('100000'), additions=D('0'), subtractions=D('0'),
                  deduction_method='standard', itemized_deduction=D('0'),
                  personal_exemptions=1, dependent_exemptions=0, age65_or_blind_count=0,
                  federal_income_tax_paid=D('0'), allowed_nonrefundable_credits=D('0'),
                  full_year_resident=True, eligibility_established=True,
                  adjustments_complete=True, credits_complete=True, ruleset=ruleset)
    values.update(updates)
    return calculate_state_resident(**values)


class LoaderTests(unittest.TestCase):
    def test_rejects_noncontiguous_and_unbounded_schedules(self):
        for bands in ([['0', '100', '0.01'], ['200', None, '0.02']],
                      [['0', '100', '0.01']],
                      [['100', None, '0.02']],
                      [['0', '100', '1.5']]):
            with self.subTest(bands=bands):
                with self.assertRaises(StateRuleError):
                    ruleset_from(spec(brackets={s: list(bands) for s in
                                                ('single', 'mfj', 'mfs', 'hoh', 'qss')}))

    def test_requires_every_filing_status_key(self):
        with self.assertRaises(StateRuleError):
            ruleset_from(spec(brackets={'single': list(FLAT)}))

    def test_flat_structure_rejects_multiple_positive_rates(self):
        with self.assertRaises(StateRuleError):
            ruleset_from(spec(structure='flat'))

    def test_a_taxing_record_must_state_the_federal_deduction_position(self):
        """Absence is not a finding. Alabama, Missouri and Oregon do allow a
        federal income tax deduction, so a silent default of 'not allowed'
        would overstate tax while looking like a settled fact."""
        incomplete = spec()
        del incomplete['federal_income_tax_deduction']
        with self.assertRaises(StateRuleError):
            ruleset_from(incomplete)

    def test_no_tax_state_must_not_claim_a_starting_point(self):
        with self.assertRaises(StateRuleError):
            ruleset_from({'state': 'XZ', 'tax_year': 2026, 'has_individual_income_tax': False,
                          'structure': 'none', 'starting_point': 'federal_agi',
                          'authorities': ['x'], 'evidence_status': 'verified_primary'})

    def test_structure_and_tax_flag_must_agree(self):
        with self.assertRaises(StateRuleError):
            ruleset_from(spec(structure='none'))

    def test_age_allowance_may_not_sit_on_both_sides(self):
        """Recorded as both a deduction addition and an exemption, an age or
        blindness allowance is granted twice. Kansas' $850 did exactly that."""
        with self.assertRaises(StateRuleError):
            ruleset_from(spec(
                standard_deduction={'model': 'fixed',
                                    'amounts': {s: '5000' for s in
                                                ('single', 'mfj', 'mfs', 'hoh', 'qss')},
                                    'additional_age65_or_blind': '850'},
                exemptions={'model': 'amount',
                            'personal': {s: '1000' for s in
                                         ('single', 'mfj', 'mfs', 'hoh', 'qss')},
                            'age65_or_blind': '850'}))

    def test_age_addition_to_a_deduction_the_state_does_not_grant_is_rejected(self):
        """An addition to a standard deduction that does not exist can never be
        applied, so the record must place the allowance under exemptions."""
        with self.assertRaises(StateRuleError):
            ruleset_from(spec(standard_deduction={'model': 'none',
                                                  'additional_age65_or_blind': '700'}))

    def test_identity_tracks_file_content(self):
        one = ruleset_from(spec())
        two = ruleset_from(spec(evidence_status='verified_secondary'))
        self.assertNotEqual(one.identity, two.identity)
        self.assertEqual(len(one.identity), 64)

    def test_zero_rate_first_band_is_accepted_and_applied(self):
        bands = [['0', '20000', '0'], ['20000', None, '0.05']]
        rules = ruleset_from(spec(brackets={s: list(bands) for s in
                                            ('single', 'mfj', 'mfs', 'hoh', 'qss')},
                                  standard_deduction={'model': 'none'},
                                  exemptions={'model': 'none'}))
        result = resident(rules, starting_income=D('50000'), federal_agi=D('50000'))
        self.assertEqual(result['taxable_income'], D('50000'))
        self.assertEqual(result['income_tax_before_credits'], D('1500'))


class ArithmeticTests(unittest.TestCase):
    def test_graduated_schedule_deduction_and_exemption_order(self):
        # 100000 - 5000 standard - 1000 exemption = 94000 taxable.
        # 10000*.02 + 40000*.04 + 44000*.06 = 200 + 1600 + 2640 = 4440.
        result = resident(ruleset_from(spec()))
        self.assertEqual(result['taxable_income'], D('94000'))
        self.assertEqual(result['income_tax_before_credits'], D('4440'))
        self.assertEqual(result['income_tax_after_credits'], D('4440'))
        self.assertEqual(result['status'], 'provisional')

    def test_additions_and_subtractions_build_the_state_base(self):
        result = resident(ruleset_from(spec()), additions=D('7000'), subtractions=D('2000'))
        self.assertEqual(result['state_agi'], D('105000'))
        self.assertEqual(result['taxable_income'], D('99000'))

    def test_bracket_boundary_is_exact(self):
        rules = ruleset_from(spec(standard_deduction={'model': 'none'}, exemptions={'model': 'none'}))
        at = resident(rules, starting_income=D('10000'), federal_agi=D('10000'))
        over = resident(rules, starting_income=D('10000.01'), federal_agi=D('10000.01'))
        self.assertEqual(at['income_tax_before_credits'], D('200'))
        self.assertEqual(over['income_tax_before_credits'] - at['income_tax_before_credits'],
                         D('0.01') * D('0.04'))

    def test_zero_income_and_oversized_subtraction_cannot_go_negative(self):
        rules = ruleset_from(spec())
        zero = resident(rules, starting_income=D('0'), federal_agi=D('0'))
        under = resident(rules, starting_income=D('1000'), federal_agi=D('1000'),
                         subtractions=D('9000'))
        for result in (zero, under):
            # A subtraction larger than income floors the state base at zero
            # rather than carrying a negative amount into the schedule.
            self.assertEqual(result['state_agi'], D('0'))
            self.assertEqual(result['taxable_income'], D('0'))
            self.assertEqual(result['income_tax_after_credits'], D('0'))

    def test_credits_cannot_create_a_refund(self):
        result = resident(ruleset_from(spec()), allowed_nonrefundable_credits=D('999999'))
        self.assertEqual(result['income_tax_after_credits'], D('0'))
        self.assertGreater(result['income_tax_before_credits'], D('0'))

    def test_exemption_credit_model_reduces_tax_not_base(self):
        # A per-person credit, so the claimed count multiplies it.
        rules = ruleset_from(spec(exemptions={
            'model': 'credit', 'per_return': False,
            'personal': {s: '140' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')},
            'dependent': '400'}))
        result = resident(rules, personal_exemptions=2, dependent_exemptions=1)
        # Base keeps the full 95000; credits of 2*140 + 400 = 680 reduce tax.
        self.assertEqual(result['taxable_income'], D('95000'))
        self.assertEqual(result['exemption_allowance'], D('0'))
        self.assertEqual(result['exemption_credits'], D('680'))
        self.assertEqual(result['income_tax_before_credits'] - result['income_tax_after_credits'], D('680'))

    def test_per_return_allowance_is_claimed_once_not_per_person(self):
        # Kansas publishes 18320 for a joint return, already covering both
        # spouses; claiming it twice would double a statutory allowance.
        rules = ruleset_from(spec(exemptions={
            'model': 'amount',
            'personal': {'single': '9160', 'mfj': '18320', 'mfs': '9160',
                         'hoh': '9160', 'qss': '9160'}}))
        joint = resident(rules, filing_status='mfj', personal_exemptions=1)
        self.assertEqual(joint['exemption_allowance'], D('18320'))
        self.assertEqual(resident(rules, personal_exemptions=0)['exemption_allowance'], D('0'))
        with self.assertRaises(ValueError):
            resident(rules, filing_status='mfj', personal_exemptions=2)

    def test_amounts_too_wide_for_exact_arithmetic_are_refused_not_rounded(self):
        """Exactness is the contract: a value needing more than the 40-digit
        context raises this module's ValueError rather than a rounded amount,
        and rather than a bare decimal exception escaping the public API."""
        rules = ruleset_from(spec())
        huge = D('9' * 38 + '.99')
        with self.assertRaises(ValueError) as caught:
            resident(rules, starting_income=huge, federal_agi=huge)
        self.assertIn('exact arithmetic', str(caught.exception))
        self.assertNotIsInstance(caught.exception, ArithmeticError)

    def test_age_allowance_gap_is_reported_once_from_either_side(self):
        """Where a state grants the allowance on the deduction side, the
        exemption side must not also report it missing, and the reverse."""
        on_deduction = ruleset_from(spec(
            standard_deduction={'model': 'fixed',
                                'amounts': {s: '5000' for s in
                                            ('single', 'mfj', 'mfs', 'hoh', 'qss')},
                                'additional_age65_or_blind': '1200'},
            exemptions={'model': 'amount',
                        'personal': {s: '1000' for s in
                                     ('single', 'mfj', 'mfs', 'hoh', 'qss')}}))
        result = resident(on_deduction, age65_or_blind_count=2)
        self.assertEqual(result['deduction_allowed'], D('7400'))
        self.assertFalse([i for i in result['issues'] if 'age65' in i])
        neither = ruleset_from(spec())
        self.assertEqual(
            [i for i in resident(neither, age65_or_blind_count=1)['issues'] if 'age65' in i],
            ['age65_or_blind_allowance_unavailable'])

    def test_per_person_age_allowance_may_differ_by_filing_status(self):
        # K.S.A. 79-32,119(b) allows 850 for single and HOH but 700 for married.
        rules = ruleset_from(spec(exemptions={
            'model': 'amount',
            'personal': {s: '9160' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')},
            'age65_or_blind': {'single': '850', 'mfj': '700', 'mfs': '700',
                               'hoh': '850', 'qss': '850'}}))
        single = resident(rules, age65_or_blind_count=1)
        joint = resident(rules, filing_status='mfj', age65_or_blind_count=2)
        self.assertEqual(single['exemption_allowance'], D('10010'))
        self.assertEqual(joint['exemption_allowance'], D('10560'))

    def test_a_dependent_credit_can_accompany_an_amount_exemption(self):
        """Maine grants a $5,300 personal exemption and a $305 per-dependent
        credit. One reduces the base, the other the tax, and a schema that held
        only one of them silently dropped the credit."""
        rules = ruleset_from(spec(exemptions={
            'model': 'amount',
            'personal': {s: '5300' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')},
            'dependent_credit': '305'}))
        plain = resident(rules, dependent_exemptions=0)
        with_two = resident(rules, dependent_exemptions=2)
        # The base is untouched; the credit comes off the tax.
        self.assertEqual(with_two['taxable_income'], plain['taxable_income'])
        self.assertEqual(with_two['exemption_credits'], D('610'))
        self.assertEqual(plain['income_tax_after_credits'] - with_two['income_tax_after_credits'],
                         D('610'))

    def test_a_credit_model_may_not_also_state_a_separate_dependent_credit(self):
        """Both would be credits, so the record would be saying the same thing
        twice in two places and inviting one of them to be counted twice."""
        with self.assertRaises(StateRuleError):
            ruleset_from(spec(exemptions={
                'model': 'credit',
                'personal': {s: '140' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')},
                'dependent_credit': '305'}))

    def test_a_dependent_only_record_grants_dependents_and_says_so(self):
        """Georgia and New York grant a dependent exemption and no personal
        one. That is the law, not a missing parameter, so nothing is refused.
        A caller who claims a personal exemption is told it was worth nothing
        rather than left to infer it from an unchanged amount."""
        rules = ruleset_from(spec(exemptions={'model': 'amount', 'dependent': '4000'}))
        result = resident(rules, personal_exemptions=1, dependent_exemptions=2)
        self.assertEqual(result['exemption_allowance'], D('8000'))
        self.assertEqual(result['status'], 'provisional')
        self.assertIn('jurisdiction_grants_no_personal_exemption', result['issues'])
        # It is a statement about the law, not a missing parameter.
        self.assertFalse([i for i in result['issues'] if i.endswith('_unavailable')])
        # Claiming none raises nothing at all.
        self.assertNotIn('jurisdiction_grants_no_personal_exemption',
                         resident(rules, personal_exemptions=0,
                                  dependent_exemptions=2)['issues'])

    def test_a_record_granting_neither_must_say_none(self):
        with self.assertRaises(StateRuleError):
            ruleset_from(spec(exemptions={'model': 'amount'}))

    def test_agi_cliff_phaseout_removes_the_whole_allowance(self):
        rules = ruleset_from(spec(exemptions={
            'model': 'amount',
            'personal': {s: '2925' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')},
            'phaseout': {'type': 'agi_cliff', 'basis': 'federal_agi',
                         'thresholds': {'single': '250000', 'mfj': '500000', 'mfs': '250000',
                                        'hoh': '250000', 'qss': '500000'}}}))
        at = resident(rules, starting_income=D('250000'), federal_agi=D('250000'))
        over = resident(rules, starting_income=D('250000.01'), federal_agi=D('250000.01'))
        self.assertEqual(at['exemption_allowance'], D('2925'))
        self.assertEqual(over['exemption_allowance'], D('0'))

    def test_linear_phaseout_of_the_standard_deduction(self):
        rules = ruleset_from(spec(standard_deduction={
            'model': 'fixed_with_phaseout',
            'amounts': {s: '10000' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')},
            'phaseout': {'type': 'linear_reduction', 'rate': '0.25', 'floor': '0',
                         'thresholds': {s: '80000' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')}}}))
        # 100000 is 20000 over; 20000 *.25 = 5000 reduction, leaving 5000.
        self.assertEqual(resident(rules)['deduction_allowed'], D('5000'))
        # Far enough above the threshold the deduction floors at zero, never negative.
        self.assertEqual(resident(rules, starting_income=D('500000'),
                                  federal_agi=D('500000'))['deduction_allowed'], D('0'))

    def test_stepped_phaseout_rounds_each_partial_step_up(self):
        rules = ruleset_from(spec(exemptions={
            'model': 'amount',
            'personal': {s: '3200' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')},
            'phaseout': {'type': 'stepped_reduction', 'step': '2500', 'step_amount': '200',
                         'floor': '0', 'thresholds': {s: '90000' for s in
                                                      ('single', 'mfj', 'mfs', 'hoh', 'qss')}}}))
        # 10000 over the threshold is four whole 2500 steps: 3200 - 800 = 2400.
        self.assertEqual(resident(rules)['exemption_allowance'], D('2400'))
        # One dollar into the fifth step counts the whole step.
        self.assertEqual(resident(rules, starting_income=D('100001'),
                                  federal_agi=D('100001'))['exemption_allowance'], D('2200'))

    def test_percent_of_agi_deduction_respects_floor_and_ceiling(self):
        rules = ruleset_from(spec(standard_deduction={
            'model': 'percent_of_agi', 'rate': '0.15',
            'minimum': {s: '1800' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')},
            'maximum': {s: '2700' for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')}}))
        self.assertEqual(resident(rules, starting_income=D('10000'),
                                  federal_agi=D('10000'))['deduction_allowed'], D('1800'))
        self.assertEqual(resident(rules, starting_income=D('15000'),
                                  federal_agi=D('15000'))['deduction_allowed'], D('2250'))
        self.assertEqual(resident(rules)['deduction_allowed'], D('2700'))

    def test_federal_income_tax_deduction_is_capped(self):
        rules = ruleset_from(spec(federal_income_tax_deduction={
            'allowed': True, 'caps': {'single': '5000', 'mfj': '10000', 'mfs': '5000',
                                      'hoh': '5000', 'qss': '10000'}}))
        capped = resident(rules, federal_income_tax_paid=D('12000'))
        under = resident(rules, federal_income_tax_paid=D('3000'))
        self.assertEqual(capped['federal_income_tax_deduction_taken'], D('5000'))
        self.assertEqual(under['federal_income_tax_deduction_taken'], D('3000'))
        self.assertEqual(capped['taxable_income'], D('89000'))

    def test_federal_tax_ignored_where_not_deductible(self):
        result = resident(ruleset_from(spec()), federal_income_tax_paid=D('12000'))
        self.assertEqual(result['federal_income_tax_deduction_taken'], D('0'))
        self.assertTrue(any(a['code'] == 'federal_income_tax_not_deductible'
                            for a in result['assumptions']))

    def test_itemized_election_replaces_the_standard_amount(self):
        result = resident(ruleset_from(spec()), deduction_method='itemized',
                          itemized_deduction=D('22000'))
        self.assertEqual(result['deduction_allowed'], D('22000'))
        self.assertEqual(result['taxable_income'], D('77000'))

    def test_itemized_refused_where_the_jurisdiction_forbids_it(self):
        rules = ruleset_from(spec(standard_deduction={'model': 'none', 'itemized_allowed': False}))
        result = resident(rules, deduction_method='itemized', itemized_deduction=D('22000'))
        self.assertEqual(result['status'], 'unsupported')
        self.assertIn('itemized_deductions_not_allowed_by_jurisdiction', result['issues'])


class RefusalTests(unittest.TestCase):
    def test_missing_facts_return_no_amount(self):
        rules = ruleset_from(spec())
        for updates in ({'starting_income': None}, {'additions': None}, {'credits_complete': None},
                        {'personal_exemptions': None}, {'deduction_method': None},
                        {'full_year_resident': None}, {'age65_or_blind_count': None}):
            with self.subTest(updates=updates):
                result = resident(rules, **updates)
                self.assertIsNone(result['income_tax_after_credits'])
                self.assertEqual(result['status'], 'needs_input')

    def test_part_year_residence_is_unsupported_not_zero(self):
        result = resident(ruleset_from(spec()), full_year_resident=False)
        self.assertEqual(result['status'], 'unsupported')
        self.assertIsNone(result['income_tax_after_credits'])
        self.assertIn('part_year_or_nonresident_allocation_not_implemented', result['issues'])

    def test_invalid_inputs_are_rejected(self):
        rules = ruleset_from(spec())
        for updates in ({'additions': 0.0}, {'subtractions': D('-1')}, {'starting_income': D('NaN')},
                        {'personal_exemptions': True}, {'personal_exemptions': -1},
                        {'credits_complete': 1}, {'filing_status': 'married'},
                        {'state': 'ZZ'}, {'deduction_method': 'estimated'}):
            with self.subTest(updates=updates):
                with self.assertRaises(ValueError):
                    resident(rules, **updates)

    def test_absent_schedule_for_a_status_is_unsupported(self):
        brackets = {s: list(GRADUATED) for s in ('single', 'mfj', 'mfs', 'hoh', 'qss')}
        brackets['hoh'] = None
        rules = ruleset_from(spec(brackets=brackets))
        result = resident(rules, filing_status='hoh')
        self.assertEqual(result['status'], 'unsupported')
        self.assertIn('rate_schedule_unavailable_for_filing_status', result['issues'])

    def test_unverified_parameters_block_a_number(self):
        rules = ruleset_from(spec(evidence_status='unverified', unverified=['brackets']))
        result = resident(rules)
        self.assertEqual(result['status'], 'unsupported')
        self.assertIsNone(result['income_tax_after_credits'])

    def test_secondary_evidence_is_reported_not_hidden(self):
        rules = ruleset_from(spec(evidence_status='verified_secondary'))
        result = resident(rules)
        self.assertEqual(result['status'], 'provisional')
        self.assertTrue(any(a['code'] == 'secondary_source_parameters' for a in result['assumptions']))

    def test_missing_status_amount_is_unsupported_not_substituted(self):
        rules = ruleset_from(spec(standard_deduction={
            'model': 'fixed', 'amounts': {'single': None, 'mfj': '10000', 'mfs': '5000',
                                          'hoh': '7500', 'qss': '10000'}}))
        result = resident(rules)
        self.assertEqual(result['status'], 'unsupported')
        self.assertIn('standard_deduction_amount_unavailable', result['issues'])
        self.assertIsNone(result['income_tax_after_credits'])

    def test_local_income_tax_is_never_assumed_zero(self):
        rules = ruleset_from(spec(local_income_tax={
            'applies': True, 'description': 'Counties levy a separate income tax.'}))
        self.assertIn('local_income_tax_not_calculated', resident(rules)['issues'])

    def test_unrepresented_surtax_is_flagged_as_understating_tax(self):
        # A recapture adds to tax, so a caller cannot supply it as a subtraction.
        rules = ruleset_from(spec(provisions=[
            {'code': 'surtax_or_benefit_recapture', 'description': 'high-income benefit recapture',
             'represented_in_calculation': False}]))
        result = resident(rules)
        self.assertIn('surtax_or_recapture_not_calculated:surtax_or_benefit_recapture',
                      result['issues'])
        self.assertEqual(result['status'], 'provisional')

    def test_a_represented_provision_raises_no_gap(self):
        rules = ruleset_from(spec(provisions=[
            {'code': 'surtax_or_benefit_recapture', 'description': 'folded into the schedule',
             'represented_in_calculation': True}]))
        result = resident(rules)
        self.assertEqual(result['caller_established_provisions'], [])
        self.assertFalse(any(i.startswith('surtax_or_recapture') for i in result['issues']))


class NoIncomeTaxTests(unittest.TestCase):
    def nontaxing(self, **overrides):
        base = {'state': 'XN', 'tax_year': 2026, 'has_individual_income_tax': False,
                'structure': 'none', 'authorities': ['synthetic test fixture'],
                'base_rule': base_rule('none_no_broad_based_state_income_tax'),
                'evidence_status': 'verified_primary',
                'local_income_tax': {'applies': False, 'description': 'No locality taxes income here.'}}
        base.update(overrides)
        return base

    def test_full_year_resident_of_a_no_tax_state_is_zero(self):
        rules = ruleset_from(self.nontaxing())
        result = resident(rules, state='XN')
        self.assertEqual(result['income_tax_after_credits'], D('0'))
        self.assertEqual(result['status'], 'complete')

    def test_unknown_residence_is_not_a_zero(self):
        rules = ruleset_from(self.nontaxing())
        result = resident(rules, state='XN', full_year_resident=None)
        self.assertIsNone(result['income_tax_after_credits'])
        self.assertEqual(result['status'], 'needs_input')

    def test_separate_state_level_tax_is_reported(self):
        rules = ruleset_from(self.nontaxing(provisions=[
            {'code': 'long_term_capital_gains_excise', 'description': 'separate excise tax',
             'represented_in_calculation': False}]))
        result = resident(rules, state='XN')
        self.assertIn('separate_state_level_tax_not_calculated:long_term_capital_gains_excise',
                      result['issues'])
        self.assertEqual(result['income_tax_after_credits'], D('0'))


class VersionedRecordTests(unittest.TestCase):
    def record(self, **updates):
        facts = {'schema_version': 'state_resident_facts_v1', 'state': 'XA',
                 'filing_status': 'single', 'starting_income': '100000', 'federal_agi': '100000',
                 'additions': '0', 'subtractions': '0', 'deduction_method': 'standard',
                 'itemized_deduction': '0', 'personal_exemptions': 1, 'dependent_exemptions': 0,
                 'age65_or_blind_count': 0, 'federal_income_tax_paid': '0',
                 'allowed_nonrefundable_credits': '0', 'full_year_resident': True,
                 'eligibility_established': True, 'adjustments_complete': True,
                 'credits_complete': True, 'source_id': 'state-record'}
        facts.update(updates)
        return facts

    def test_versioned_record_matches_the_direct_call(self):
        rules = ruleset_from(spec())
        result = calculate_state_resident_v1(self.record(), rules)
        self.assertEqual(result['income_tax_after_credits'], D('4440'))
        self.assertEqual(result['source_id'], 'state-record')

    def test_missing_source_blocks_eligibility(self):
        rules = ruleset_from(spec())
        result = calculate_state_resident_v1(self.record(source_id=None), rules)
        self.assertIsNone(result['income_tax_after_credits'])
        self.assertIn('source_id_missing', result['issues'])

    def test_unknown_or_extra_keys_are_rejected(self):
        rules = ruleset_from(spec())
        for facts in (self.record(schema_version='state_resident_facts_v2'),
                      {**self.record(), 'extra': 1},
                      {k: v for k, v in self.record().items() if k != 'federal_agi'}):
            with self.subTest(facts=sorted(facts)):
                with self.assertRaises(ValueError):
                    calculate_state_resident_v1(facts, rules)


if __name__ == '__main__':
    unittest.main()
