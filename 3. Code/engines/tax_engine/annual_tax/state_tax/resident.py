"""Full-year resident state income tax on caller-established components.

The caller establishes the state's additions, subtractions, exemption and
dependent counts, itemized amounts and credits, including eligibility,
allocation and source coverage. This module applies the sourced statutory
schedule, deduction, exemption and credit mechanics for the requested
jurisdiction and filing status, exactly and unrounded.

This is not a complete state return. Part-year and nonresident allocation,
other-state credits, local income taxes, alternative minimum taxes, refundable
credits, payments and penalties are outside the calculated result and are
reported as explicit gaps rather than assumed to be zero.
"""
from __future__ import annotations

import json
from decimal import Context, Decimal, DecimalException, Inexact, localcontext
from pathlib import Path

from .rules import FILING_STATUSES, StateRule, load_state_rules
from .special import al_dependent_exemption, al_standard_deduction, michigan_allowance, special_rules, utah_exempt, utah_other_credits, utah_taxpayer_credit

ZERO = Decimal(0)

MONEY_FIELDS = ('starting_income', 'federal_agi', 'additions', 'subtractions',
                'itemized_deduction', 'federal_income_tax_paid', 'allowed_nonrefundable_credits')
# Every amount a result can carry. A refusal clears all of them: a half-built
# figure on an `unsupported` result invites being read as an answer.
AMOUNT_FIELDS = ('state_agi', 'deduction_allowed', 'exemption_allowance', 'exemption_credits',
                 'federal_income_tax_deduction_taken', 'taxable_income',
                 'income_tax_before_credits', 'income_tax_after_credits')
COUNT_FIELDS = ('personal_exemptions', 'dependent_exemptions', 'age65_or_blind_count')
FLAG_FIELDS = ('full_year_resident', 'eligibility_established',
               'adjustments_complete', 'credits_complete')
DEDUCTION_METHODS = ('standard', 'itemized', 'none')
# Seven states grant an age-65 (or blindness) allowance that does not fit the one-slot "additional amount per box" model of the state records (AZ MT NM OH SC WV KY, 18 Nov 2026).
# Each has a small rule in a file of its own, every figure a row of the final data (tools/apply_senior_rules.py). Used only when an age or blindness claim is made.
SENIOR_FILE = Path(__file__).resolve().parent / 'data' / 'state_senior_rules_2026.json'
OPTIONAL_FACT_KEYS = {'age65_count', 'blind_count', 'retirement_deduction_claimed', 'state_special_rules', 'utah_credit_facts'}
_SENIOR_CACHE: dict = {}
# Provision codes that add to tax rather than to the taxable base.
SURTAX_CODES = ('surtax_or_benefit_recapture', 'alternative_minimum_tax')


def _base_rule_report(rule: StateRule) -> dict:
    """The jurisdiction's ST-13 base rule, as the result carries it.

    Every element travels with the tier and basis the frozen package gave it, so
    a reader can tell a rule read from the state's own document from one assumed
    because that document was never obtained.
    """
    base = rule.base_rule
    return {'topic': base.topic, 'source': base.source_package, 'source_file': base.source_file,
            'tax_year': base.tax_year, 'assumed_elements': list(base.assumed_elements),
            'elements': {name: {'token': cell.token, 'tier': cell.tier, 'basis': cell.basis,
                                'audited_cell_status': cell.audited_cell_status,
                                'note': cell.note, 'documents': list(cell.documents)}
                         for name, cell in sorted(base.elements.items())}}


def _base_rule_assumptions(rule: StateRule) -> list[dict]:
    """One disclosure per ST-13 element the package could only assume."""
    notes = []
    for name in rule.base_rule.assumed_elements:
        cell = rule.base_rule.elements[name]
        notes.append({
            'code': 'state_base_rule_assumed:' + name,
            'message': ('The ' + name.replace('_', ' ') + ' rule for this jurisdiction is an '
                        'assumption: its own document was not read and the method read in other '
                        'states was applied. Any output that rests on it must say "assumed".'),
            'token': cell.token, 'tier': cell.tier, 'audited_cell_status': cell.audited_cell_status,
            'reason': cell.note})
    return notes


def _refuse(result: dict, *issues: str) -> dict:
    """Mark the result unsupported and clear every partially computed amount."""
    result['status'] = 'unsupported'
    result['issues'].extend(issues)
    for field in AMOUNT_FIELDS + ('senior_allowance', 'senior_credit'):
        if field in AMOUNT_FIELDS or field in result:
            result[field] = None
    return result


def senior_rules() -> dict:
    """{state: rule} for the seven states with a rule of their own for the age-65 / blindness allowance (empty if the file is absent)."""
    if 'rules' not in _SENIOR_CACHE:
        _SENIOR_CACHE['rules'] = json.loads(SENIOR_FILE.read_text(encoding='utf-8'))['states'] if SENIOR_FILE.exists() else {}
    return _SENIOR_CACHE['rules']


def _senior_effect(senior: dict, filing_status: str, bases: dict, age_n: int, blind_n: int, combined: int,
                   retirement_claimed, income_less_exemptions: Decimal):
    """-> (base reduction, credit, assumption notes, gap codes). A gap means refuse: a claim the rule cannot value is never turned into a number."""
    kind, notes = senior['kind'], []
    if kind == 'banded_by_federal_agi':                       # New Mexico: one deduction per person aged 65 or older OR blind, by federal AGI band and filing-status column
        table = senior['bands'].get(filing_status)
        if table is None:
            return None, ZERO, notes, ['senior_rule_filing_status_unavailable']
        income, amount = bases['federal_agi'], ZERO
        for band in table:
            upper = band['federal_agi_not_over']
            if upper is None or income <= Decimal(upper):
                amount = Decimal(band['amount_per_person'])
                break
        return amount * combined, ZERO, notes, []
    if kind == 'separate_amounts':                            # Arizona: each age-65 person and each blind person has their own amount
        return age_n * Decimal(senior['age65_amount']['value']) + blind_n * Decimal(senior['blind_amount']['value']), ZERO, notes, []
    if kind == 'none_by_law':                                 # CT NC NY (21 Nov 2026): the income tax has no age-65 or blindness allowance: the claim is accepted and adds nothing
        notes.append({'code': 'age65_or_blind_allowance_none_by_law',
                      'message': 'The state income tax has no additional allowance for age 65 or older or for blindness (%s, row %s); the claim adds nothing and is not refused.' % (senior['reading'], senior['evidence']['row_id'])})
        return ZERO, ZERO, notes, []
    if senior.get('blindness') == 'no_amount_in_data' and blind_n:
        return None, ZERO, notes, ['blindness_allowance_not_in_data_for_state']
    if kind == 'age_amount':                                  # Montana
        return age_n * Decimal(senior['age65_amount']['value']), ZERO, notes, []
    if kind == 'age_amount_reduced_by_retirement_deduction':  # South Carolina
        amount = age_n * Decimal(senior['age65_amount']['value'])
        if retirement_claimed is None:
            notes.append({'code': 'sc_age_deduction_full_amount_stands_for_the_retirement_deduction',
                          'message': ('South Carolina reduces the age-65 deduction by the retirement-income deduction a taxpayer claims, so the two together never exceed the amount per person. '
                                      'No separate retirement deduction was supplied (the calculator does not model one), so the full age deduction stands in for both. '
                                      'If a retirement deduction is also subtracted elsewhere, pass retirement_deduction_claimed.')})
            return amount, ZERO, notes, []
        return max(ZERO, amount - retirement_claimed), ZERO, notes, []
    if kind == 'age_amount_capped_by_income':                 # West Virginia: up to the cap per person, never more than the income there is
        cap = age_n * Decimal(senior['age65_amount']['value'])
        notes.append({'code': 'wv_senior_deduction_cap_year', 'message': 'The West Virginia senior deduction cap is the tax year %s figure (%s), not 2026 law.' % (senior['age65_amount']['tax_year'], senior['age65_amount']['row_id'])})
        return min(cap, bases['state_agi']), ZERO, notes, []
    if kind == 'credit_per_person':                           # Kentucky; Arkansas (21 Nov 2026, M-068)
        if senior['credit'].get('tax_year') == 'undated':
            notes.append({'code': 'ky_senior_credit_undated', 'message': 'The Kentucky credit per person aged 65 or older comes from an undated page (%s).' % senior['credit']['row_id']})
        else:
            notes.append({'code': 'senior_credit_per_person_year', 'message': 'The credit per person aged 65 or older is the tax year %s figure (%s).' % (senior['credit']['tax_year'], senior['credit']['row_id'])})
        if senior.get('unless_retirement_claimed') and retirement_claimed is not None and retirement_claimed > ZERO:
            notes.append({'code': 'senior_credit_not_given_with_a_retirement_exemption', 'message': 'The extra credit for age 65 is not available to a filer who claims the retirement income exemption: none given.'})
            return ZERO, ZERO, notes, []
        return ZERO, age_n * Decimal(senior['credit']['value']), notes, []
    if kind == 'credit_per_return_with_limit':                # Ohio: one credit per return, only when modified AGI less exemptions is not over the limit
        credit = Decimal(senior['credit']['value']) if age_n and income_less_exemptions <= Decimal(senior['magi_limit']['value']) else ZERO
        notes.append({'code': 'oh_senior_credit_magi_is_the_state_income_base', 'message': 'Ohio modified AGI is taken as the state income base less the exemption allowance (the engine holds no other figure).'})
        return ZERO, credit, notes, []
    return None, ZERO, notes, ['senior_rule_kind_unsupported']


def _band_tax(base: Decimal, bands) -> Decimal:
    """Exact graduated tax on an established nonnegative base."""
    total = ZERO
    for band in bands:
        top = base if band.upper is None else min(base, band.upper)
        if top > band.lower:
            total += (top - band.lower) * band.rate
    return total


def _phaseout_reduction(phaseout, allowance: Decimal, filing_status: str,
                        bases: dict) -> tuple[Decimal, str | None]:
    """Return the allowance after a stated reduction, or a gap code.

    The reduction is measured against the income basis the rule names, which is
    not always the same base the allowance is subtracted from.
    """
    if phaseout.type == 'none':
        return allowance, None
    income = bases.get(phaseout.basis)
    if income is None:
        return allowance, 'phaseout_basis_missing'
    if phaseout.thresholds is None or phaseout.thresholds.get(filing_status) is None:
        return allowance, 'phaseout_threshold_unavailable'
    threshold = phaseout.thresholds[filing_status]
    if income <= threshold:
        return allowance, None
    excess = income - threshold
    if phaseout.type == 'agi_cliff':
        # A cliff withdraws the allowance down to the floor; it never adds to it.
        return min(allowance, phaseout.floor), None
    if phaseout.type == 'linear_reduction':
        if phaseout.rate is None:
            return allowance, 'phaseout_rate_unavailable'
        return max(phaseout.floor, allowance - excess * phaseout.rate), None
    if phaseout.type == 'stepped_reduction':
        if phaseout.step is None or phaseout.step_amount is None or phaseout.step <= 0:
            return allowance, 'phaseout_step_unavailable'
        # Exact floor division: `excess / step` can exceed the context and
        # trip the Inexact trap on the rule's own arithmetic, not the caller's.
        steps = int(excess // phaseout.step)
        if excess % phaseout.step:
            steps += 1
        return max(phaseout.floor, allowance - phaseout.step_amount * steps), None
    return allowance, 'phaseout_type_unsupported'


def _standard_deduction(rule: StateRule, filing_status: str, bases: dict,
                        age65_or_blind_count: int) -> tuple[Decimal | None, list[str]]:
    deduction, gaps = rule.deduction, []
    if deduction.model == 'none':
        return ZERO, gaps
    if deduction.already_included_in_starting_point:
        # The jurisdiction's starting figure is federal taxable income, and the
        # amounts this record carries are the federal deduction under a state
        # name (`document_grade` derived in the frozen package). Subtracting
        # them here would deduct the same allowance twice. This is a correct
        # treatment rather than a missing input, so it is disclosed as an
        # assumption by the caller below, not raised as a gap.
        return ZERO, gaps
    if deduction.model == 'percent_of_agi':
        income = bases['state_agi']
        amount = income * deduction.rate
        floor = deduction.minimum.get(filing_status) if deduction.minimum else None
        ceiling = deduction.maximum.get(filing_status) if deduction.maximum else None
        if deduction.minimum is not None and floor is None:
            return None, ['standard_deduction_bounds_unavailable']
        if deduction.maximum is not None and ceiling is None:
            return None, ['standard_deduction_bounds_unavailable']
        # A floor without a cap, or neither, is a shape the law may take.
        if floor is not None:
            amount = max(amount, floor)
        if ceiling is not None:
            amount = min(amount, ceiling)
    else:
        base_amount = deduction.amounts.get(filing_status) if deduction.amounts else None
        if base_amount is None:
            return None, ['standard_deduction_amount_unavailable']
        amount = base_amount
    # A record places an age or blindness allowance on exactly one side, which
    # the loader enforces. Whether it is missing altogether is decided once, by
    # the exemption side, so a state that grants it there raises no gap here.
    if deduction.additional_age65_or_blind is not None and age65_or_blind_count:
        amount += deduction.additional_age65_or_blind * age65_or_blind_count
    if deduction.age65_or_blind_by_status is not None and age65_or_blind_count:
        addition = deduction.age65_or_blind_by_status.get(filing_status)
        if addition is None:
            # The record publishes an addition for other filing statuses but none for this one.
            return None, gaps + ['age65_or_blind_allowance_unavailable_for_filing_status']
        amount += addition * age65_or_blind_count
    if deduction.model in ('fixed_with_phaseout', 'sliding_scale'):
        amount, gap = _phaseout_reduction(deduction.phaseout, amount, filing_status, bases)
        if gap:
            return None, gaps + ['standard_deduction_' + gap]
    return max(ZERO, amount), gaps


def _age65_or_blind_inside_starting_point(rule: StateRule) -> bool:
    """A jurisdiction that starts from federal taxable income (Colorado, Iowa, North Dakota) takes the federal deduction with it, and the federal
    standard deduction already carries the additional amount for age 65 or blindness. The state's own record then holds the federal amount under a
    state name (`already_included_in_starting_point`) and states no age or blindness allowance of its own, so none is added here and none is
    missing. This is the same reasoning the engine already applies to the standard deduction itself. It rests on the caller passing federal
    taxable income that was computed with the aged / blind additions (the pipeline does), and it is disclosed as an assumption."""
    return (rule.deduction.already_included_in_starting_point and rule.starting_point_contains_the_federal_deduction
            and rule.exemptions.age65_or_blind is None and not rule.deduction.grants_age65_or_blind)


def _exemption_allowance(rule: StateRule, filing_status: str, bases: dict, personal: int,
                         dependents: int, age65_or_blind_count: int, senior_usable: bool = False):
    """Return (allowance, separate per-dependent credit, gaps).

    The allowance reduces either the base or the tax, according to the model.
    The per-dependent credit is separate, because a state may grant its personal
    allowance as an amount and still credit each dependent against tax.
    """
    exemptions, gaps = rule.exemptions, []
    granted_elsewhere = rule.deduction.grants_age65_or_blind or _age65_or_blind_inside_starting_point(rule) or senior_usable
    if age65_or_blind_count and exemptions.age65_or_blind is None and not granted_elsewhere:
        # The caller claims an allowance neither side of this record can apply.
        # Returning a number anyway would be knowably too high, so refuse: a
        # claim the engine cannot represent is a gap, not a rounding detail.
        return None, ZERO, ['age65_or_blind_allowance_unavailable']
    if exemptions.model == 'none':
        if personal or dependents:
            gaps.append('exemptions_claimed_but_jurisdiction_has_none')
        return ZERO, ZERO, gaps
    if exemptions.personal is None:
        # The record states a dependent allowance and no personal one, which is
        # the law in Georgia and New York. Nothing is missing, so nothing is
        # refused; the personal side simply contributes zero. A caller who
        # claimed one is told it was worth nothing rather than left to infer it.
        if personal:
            gaps.append('jurisdiction_grants_no_personal_exemption')
        total = ZERO
    else:
        basic = exemptions.personal.get(filing_status)
        if basic is None:
            return None, ZERO, ['personal_exemption_amount_unavailable']
        # A per-return allowance already covers both spouses on a joint return,
        # so it is claimed once; only a per-person allowance is multiplied.
        total = (basic if personal else ZERO) if exemptions.per_return else basic * personal
    dependent_credit = ZERO
    if dependents:
        if exemptions.dependent is None and exemptions.dependent_credit is None:
            return None, ZERO, ['dependent_exemption_amount_unavailable']
        if exemptions.dependent is not None:
            total += exemptions.dependent * dependents
        if exemptions.dependent_credit is not None:
            dependent_credit = exemptions.dependent_credit * dependents
    if age65_or_blind_count and exemptions.age65_or_blind is not None:
        extra = exemptions.age65_or_blind.get(filing_status)
        if extra is None:
            gaps.append('age65_or_blind_allowance_unavailable_for_filing_status')
        else:
            total += extra * age65_or_blind_count
    total, gap = _phaseout_reduction(exemptions.phaseout, total, filing_status, bases)
    if gap:
        return None, ZERO, gaps + ['exemption_' + gap]
    return max(ZERO, total), dependent_credit, gaps


def calculate_state_resident(*, state, filing_status, starting_income, federal_agi, additions,
                             subtractions, deduction_method, itemized_deduction,
                             personal_exemptions, dependent_exemptions, age65_or_blind_count,
                             federal_income_tax_paid, allowed_nonrefundable_credits,
                             full_year_resident, eligibility_established, adjustments_complete,
                             credits_complete, ruleset=None, age65_count=None, blind_count=None,
                             retirement_deduction_claimed=None, state_special_rules=False, utah_credit_facts=None):
    """Return a provisional full-year resident income-tax diagnostic or explicit gaps.

    `starting_income` is the amount at the jurisdiction's own starting point
    (federal AGI, federal taxable income or state gross income); the rule record
    names which. No federal deduction or exemption is substituted for a state
    amount, and no amount is inferred from an absent parameter.
    """
    ruleset = ruleset or load_state_rules()
    if not isinstance(state, str) or state not in ruleset.rules:
        raise ValueError('unsupported or unsourced state jurisdiction')
    if filing_status not in FILING_STATUSES:
        raise ValueError('unsupported federal filing status')
    if deduction_method is not None and deduction_method not in DEDUCTION_METHODS:
        raise ValueError('deduction_method must be standard, itemized, none or unknown')
    values = {'starting_income': starting_income, 'federal_agi': federal_agi,
              'additions': additions, 'subtractions': subtractions,
              'itemized_deduction': itemized_deduction,
              'federal_income_tax_paid': federal_income_tax_paid,
              'allowed_nonrefundable_credits': allowed_nonrefundable_credits}
    signed = ('starting_income', 'federal_agi')
    for name, value in values.items():
        if value is None:
            continue
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValueError(name + ' must be a finite Decimal or unknown')
        if name not in signed and value < 0:
            raise ValueError(name + ' must be nonnegative')
    counts = {'personal_exemptions': personal_exemptions, 'dependent_exemptions': dependent_exemptions,
              'age65_or_blind_count': age65_or_blind_count}
    for name, value in counts.items():
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(name + ' must be a nonnegative integer or unknown')
    for name, value in (('age65_count', age65_count), ('blind_count', blind_count)):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(name + ' must be a nonnegative integer or absent')
    if (age65_count is None) != (blind_count is None):
        raise ValueError('age65_count and blind_count are given together or not at all')
    if age65_count is not None and age65_or_blind_count is not None and age65_count + blind_count != age65_or_blind_count:
        raise ValueError('age65_count + blind_count must equal age65_or_blind_count (a person who is both counts in each)')
    if retirement_deduction_claimed is not None and (not isinstance(retirement_deduction_claimed, Decimal) or not retirement_deduction_claimed.is_finite() or retirement_deduction_claimed < 0):
        raise ValueError('retirement_deduction_claimed must be a nonnegative finite Decimal or absent')
    senior_rule = senior_rules().get(state)
    split_given = age65_count is not None
    flags = {'full_year_resident': full_year_resident, 'eligibility_established': eligibility_established,
             'adjustments_complete': adjustments_complete, 'credits_complete': credits_complete}
    if any(value is not None and type(value) is not bool for value in flags.values()):
        raise ValueError('residency and completeness flags must be booleans or unknown')

    rule = ruleset.require(state)
    #  (21 Nov 2026, M-069): Alabama and Utah have rules the one-slot record cannot hold (state_special_rules_2026.json). OPT-IN: a direct call keeps the  behaviour unless it passes state_special_rules=True (the pipeline does).
    special = special_rules().get(state) if state_special_rules is True else None
    result = {'status': 'needs_input', 'issues': [], 'law_year': ruleset.law_year,
              'dataset_id': ruleset.dataset_id, 'ruleset_id': ruleset.identity,
              'jurisdiction': state, 'filing_status': filing_status,
              'has_individual_income_tax': rule.has_individual_income_tax,
              'tax_structure': rule.structure, 'starting_point': rule.starting_point,
              'base_rule': _base_rule_report(rule),
              'state_agi': None, 'deduction_allowed': None, 'exemption_allowance': None,
              'federal_income_tax_deduction_taken': None,
              'taxable_income': None, 'income_tax_before_credits': None,
              'exemption_credits': None, 'income_tax_after_credits': None,
              'evidence_status': rule.evidence_status, 'authorities': list(rule.authorities),
              'unverified_parameters': list(rule.unverified),
              'local_income_tax': dict(rule.local_income_tax),
              'caller_established_provisions': [p for p in rule.provisions
                                                if not p['represented_in_calculation']],
              'assumptions': _base_rule_assumptions(rule),
              'scope': ('Unrounded full-year resident state individual income tax only. '
                        'Excludes part-year and nonresident allocation, credits for taxes paid to '
                        'other states, local income taxes, refundable credits, payments and penalties.')}

    if not rule.has_individual_income_tax:
        result['scope'] = ('Jurisdiction imposes no broad-based individual income tax for this law year; '
                           'other state-level taxes on individuals remain separate.')
        if full_year_resident is not True:
            # Residence stated as part-year is a different answer from residence
            # not yet established: the first is outside what this calculates,
            # the second is a missing fact. Neither is a zero.
            if full_year_resident is False:
                result['status'] = 'unsupported'
                result['issues'].append('part_year_or_nonresident_allocation_not_implemented')
            else:
                result['issues'].append('full_year_resident_unresolved')
            return result
        for item in result['caller_established_provisions']:
            result['issues'].append('separate_state_level_tax_not_calculated:' + item['code'])
        if rule.has_local_income_tax:
            result['issues'].append('local_income_tax_not_calculated')
        result.update({'state_agi': None, 'taxable_income': ZERO,
                       'income_tax_before_credits': ZERO, 'income_tax_after_credits': ZERO})
        result['status'] = 'provisional' if rule.evidence_status == 'verified_secondary' else 'complete'
        if rule.evidence_status == 'verified_secondary':
            result['assumptions'].append({'code': 'secondary_source_only',
                                          'message': 'No-income-tax finding rests on a secondary source.'})
        if rule.evidence_status == 'unverified':
            result['status'] = 'unsupported'
            result['issues'].append('no_tax_finding_unverified')
        return result

    for name, value in values.items():
        if value is None:
            result['issues'].append(name + '_missing')
    for name, value in counts.items():
        if value is None:
            result['issues'].append(name + '_missing')
    for name, value in flags.items():
        if value is not True:
            result['issues'].append(name + '_unresolved')
    if deduction_method is None:
        result['issues'].append('deduction_method_missing')
    if result['issues']:
        if full_year_resident is False:
            result['status'] = 'unsupported'
            result['issues'].append('part_year_or_nonresident_allocation_not_implemented')
        return result

    bands = rule.bands(filing_status)
    if bands is None:
        result['status'] = 'unsupported'
        result['issues'].append('rate_schedule_unavailable_for_filing_status')
        return result
    if rule.evidence_status == 'unverified':
        result['status'] = 'unsupported'
        result['issues'].append('state_parameters_unverified')
        return result
    if (rule.exemptions.model != 'none' and rule.exemptions.per_return
            and personal_exemptions > 1):
        raise ValueError(
            'this jurisdiction publishes one personal exemption allowance per return for each '
            'filing status, already covering both spouses on a joint return; claim it once '
            '(0 or 1) rather than once per person')
    if deduction_method == 'itemized' and not rule.deduction.itemized_allowed:
        result['status'] = 'unsupported'
        result['issues'].append('itemized_deductions_not_allowed_by_jurisdiction')
        return result

    # Every amount is exact or it is refused: the Inexact trap means a value
    # too wide for the 40-digit context raises rather than being rounded into
    # a plausible-looking answer. Report that as a value error, not as a bare
    # decimal exception escaping the public API.
    try:
        with localcontext(Context(prec=40)) as arithmetic:
            arithmetic.traps[Inexact] = True
            state_agi = max(ZERO, starting_income + additions - subtractions)
            bases = {'state_agi': state_agi, 'federal_agi': federal_agi}
            result['state_agi'] = state_agi

            federal_subtraction = ZERO
            if special is not None and (special.get('federal_income_tax_deduction') or {}).get('allowed'):          # Alabama: Form 40 line 12, no cap
                federal_subtraction = federal_income_tax_paid
                result['assumptions'].append({'code': 'alabama_federal_income_tax_deduction', 'message': 'Alabama deducts the federal income tax of Form 1040 line 22 plus the net investment income tax (Form 40 line 12, no cap); the amount passed in is the modelled federal tax (refundable credits are not netted).'})
            elif rule.federal_income_tax_deduction['allowed']:
                caps = rule.federal_income_tax_deduction['caps']
                cap = caps.get(filing_status) if caps else None
                federal_subtraction = federal_income_tax_paid if cap is None else min(federal_income_tax_paid, cap)
                if caps is not None and cap is None:
                    return _refuse(result, 'federal_income_tax_deduction_cap_unavailable')
            elif federal_income_tax_paid > ZERO:
                result['assumptions'].append({
                    'code': 'federal_income_tax_not_deductible',
                    'message': 'No federal income tax deduction is established for this jurisdiction, so the '
                           'supplied amount is not subtracted. Where a state does allow one, this '
                           'overstates tax; the record lists it among the unverified parameters.'})

            if special is not None and special['kind'] in ('utah', 'michigan'):                                                    # Utah: no deduction against income; the federal deduction only enters the base of the taxpayer tax credit
                deduction_allowed, gaps = ZERO, []
            elif deduction_method == 'itemized':
                deduction_allowed = itemized_deduction
            elif deduction_method == 'none':
                deduction_allowed = ZERO
            elif special is not None and special['kind'] == 'alabama':                                              # Alabama: the Form 40 page 9 chart, by Alabama AGI
                deduction_allowed, gap = al_standard_deduction(special, filing_status, state_agi)
                gaps = [gap] if gap else []
                result['assumptions'].append({'code': 'alabama_standard_deduction_chart_tax_year_2025', 'message': 'The Alabama standard deduction is the tax year 2025 chart of the Form 40 booklet (the 2026 booklet does not exist yet), read at the Alabama AGI rounded to whole dollars.'})
            else:
                deduction_allowed, gaps = _standard_deduction(rule, filing_status, bases, age65_or_blind_count)
                result['issues'].extend(gaps)
                if deduction_allowed is None:
                    return _refuse(result)
            result['deduction_allowed'] = deduction_allowed

            use_senior = bool(age65_or_blind_count) and senior_rule is not None and (not senior_rule['needs_split'] or split_given)
            if special is not None and special['kind'] in ('utah', 'michigan'):                                                    # Utah: no personal or dependent exemption against income (the 2,111 per dependent is in the credit base); no age or blindness allowance
                allowance, dependent_credit, gaps = ZERO, ZERO, []
            else:
                allowance, dependent_credit, gaps = _exemption_allowance(
                    rule, filing_status, bases, personal_exemptions,
                    dependent_exemptions, age65_or_blind_count, use_senior)
            result['issues'].extend(gaps)
            if allowance is None:
                return _refuse(result)
            if special is not None and special['kind'] == 'michigan':                                               # Michigan (M-070): the exemption allowance by filing status and dependents, the special exemption per blind filer
                allowance, mi_notes = michigan_allowance(special, filing_status, dependent_exemptions, blind_count, age65_or_blind_count)
                for note in mi_notes:
                    result['assumptions'].append({'code': note, 'message': 'Michigan gives no allowance for age 65; the special exemption of 3,400 for a blind filer needs the age / blind split, which was not passed: none given.'})
            if special is not None and special['kind'] == 'alabama' and dependent_exemptions and rule.exemptions.dependent is not None:          # Alabama: the per-dependent amount falls with the Alabama AGI (page 8 chart)
                allowance += (al_dependent_exemption(special, state_agi) - rule.exemptions.dependent) * dependent_exemptions
            senior_base, senior_credit = ZERO, ZERO
            if use_senior:
                senior_base, senior_credit, notes, sgaps = _senior_effect(
                    senior_rule, filing_status, bases, age65_count or 0, blind_count or 0, age65_or_blind_count, retirement_deduction_claimed,
                    max(ZERO, state_agi - (ZERO if rule.exemptions.model == 'credit' else allowance)))
                if senior_base is None:
                    return _refuse(result, *sgaps)
                result['senior_allowance'], result['senior_credit'] = senior_base, senior_credit
                result['assumptions'].extend(notes)
                result['senior_rule'] = {'dataset': 'state_senior_rules_2026', 'kind': senior_rule['kind'], 'reading': senior_rule['reading']}

            if age65_or_blind_count and _age65_or_blind_inside_starting_point(rule):
                result['assumptions'].append({
                    'code': 'age65_or_blind_allowance_inside_the_starting_point',
                    'message': ('This jurisdiction starts from federal taxable income and states no age or blindness allowance of its own. '
                                'The federal additional standard deduction for age 65 or blindness is already inside the starting figure, so '
                                'nothing is added here. This holds only if the starting income passed in was computed with those additions.')})
            credit_model = rule.exemptions.model == 'credit'
            credits = (allowance if credit_model else ZERO) + dependent_credit + senior_credit
            result['exemption_allowance'] = ZERO if credit_model else allowance
            result['exemption_credits'] = credits
            if special is not None and special['kind'] == 'utah':
                if utah_credit_facts is None:
                    return _refuse(result, 'utah_credit_facts_missing')
                uf = utah_credit_facts
                taxpayer_credit = utah_taxpayer_credit(special, filing_status, state_agi, uf['federal_deduction'], dependent_exemptions, uf.get('state_tax_in_itemized', ZERO))
                if taxpayer_credit is None:
                    return _refuse(result, 'utah_taxpayer_credit_filing_status_unavailable')
                other_credit, which, _notes = utah_other_credits(special, filing_status, state_agi, uf.get('taxable_social_security', ZERO), int(uf.get('retirement_credit_people', 0)), uf.get('military_retirement', ZERO), uf.get('tax_exempt_interest', ZERO))
                credits += taxpayer_credit + other_credit
                result['exemption_credits'] = credits
                result['special_credits'] = {'utah_taxpayer_credit': taxpayer_credit, 'utah_other_credit': other_credit, 'utah_other_credit_is': which}
                result['assumptions'].append({'code': 'utah_credits_tax_year_2025', 'message': 'The Utah taxpayer tax credit, the Social Security and retirement credits are the tax year 2025 rules of the TC-40 instructions; tax-exempt interest is taken as zero unless passed; the Utah taxable income stands for the income lines of the credit worksheets.'})

            taxable = max(ZERO, state_agi - federal_subtraction - deduction_allowed
                          - (ZERO if credit_model else allowance) - senior_base)
            before = _band_tax(taxable, bands)
            if special is not None and special['kind'] == 'utah' and utah_exempt(special, filing_status, federal_agi, senior_deduction=(utah_credit_facts or {}).get('senior_deduction', ZERO)):                    # TC-40 line 21: federal AGI not above the standard deduction of the worksheet
                before = ZERO
                result['assumptions'].append({'code': 'utah_qualified_exempt_taxpayer', 'message': 'Federal AGI is not more than the standard deduction of the TC-40 line 21 worksheet: no Utah income tax.'})
            after = max(ZERO, before - credits - allowed_nonrefundable_credits)

    except DecimalException as exc:
        raise ValueError('supplied amounts exceed the exact arithmetic this calculation supports; no rounded result is produced') from exc

    result.update({'federal_income_tax_deduction_taken': federal_subtraction,
                   'taxable_income': taxable, 'income_tax_before_credits': before,
                   'income_tax_after_credits': after, 'status': 'provisional'})
    result['issues'].append('caller_established_facts_and_filing_rules_not_independently_verified')
    if deduction_method == 'standard' and rule.deduction.already_included_in_starting_point:
        result['assumptions'].append({
            'code': 'standard_deduction_already_inside_the_starting_point',
            'message': ('This jurisdiction starts from federal taxable income, which already '
                        'contains the federal standard or itemized deduction, and the state '
                        'allowance recorded for it is that same federal amount under a state '
                        'name. It is therefore not subtracted a second time. A jurisdiction '
                        'that publishes its own allowance keeps it.'),
            'starting_point': rule.starting_point,
            'amount_not_subtracted_again': rule.deduction.amounts.get(filing_status)
            if rule.deduction.amounts else None})
    if (rule.starting_point_contains_the_federal_deduction and federal_agi > ZERO
            and starting_income == federal_agi):
        # Federal taxable income equals federal AGI only when the federal
        # deduction is zero. Far more often it means the caller passed AGI to a
        # jurisdiction that does not start there, which overstates the base by
        # the whole federal deduction. Say so rather than return the number bare.
        result['issues'].append('starting_income_equals_federal_agi_but_this_jurisdiction_'
                                'starts_from_federal_taxable_income')
    if rule.evidence_status == 'verified_secondary':
        result['assumptions'].append({
            'code': 'secondary_source_parameters',
            'message': 'One or more parameters rest on a secondary source rather than the taxing authority.'})
    if rule.unverified:
        # An amount computed from a partially unverified record is still an
        # amount a caller may act on, so the shortfall belongs in `issues`
        # where gaps are read, not only in `assumptions` where context is.
        result['issues'].append('state_parameters_partially_unverified')
        result['assumptions'].append({
            'code': 'unverified_parameters_present',
            'message': 'The rule record lists parameters that were not confirmed for this tax year. '
                       'Each may change the amount: an unapplied income-based withdrawal of an '
                       'allowance understates tax, and an unapplied deduction overstates it.',
            'parameters': list(rule.unverified)})
    if rule.has_local_income_tax:
        result['issues'].append('local_income_tax_not_calculated')
    # A surtax or benefit recapture is an addition to tax, not to the base: a
    # caller cannot supply it through additions/subtractions, so an unrepresented
    # one understates the liability and must be said out loud.
    for item in result['caller_established_provisions']:
        if item['code'] in SURTAX_CODES:
            result['issues'].append('surtax_or_recapture_not_calculated:' + item['code'])
    return result


def calculate_state_resident_v1(facts, ruleset=None):
    """Validate a versioned public record with exact money and source metadata."""
    from ..annual_federal_v1 import _money

    names = {'schema_version', 'state', 'filing_status', 'starting_income', 'federal_agi',
             'additions', 'subtractions', 'deduction_method', 'itemized_deduction',
             'personal_exemptions', 'dependent_exemptions', 'age65_or_blind_count',
             'federal_income_tax_paid', 'allowed_nonrefundable_credits', 'full_year_resident',
             'eligibility_established', 'adjustments_complete', 'credits_complete', 'source_id'}
    if (not isinstance(facts, dict) or not (names <= set(facts) <= names | OPTIONAL_FACT_KEYS)
            or facts['schema_version'] != 'state_resident_facts_v1'):
        raise ValueError('invalid state resident facts v1 record')
    source = facts['source_id']
    if source is not None and (not isinstance(source, str) or not source.strip() or source != source.strip()):
        raise ValueError('source_id must be a nonempty unpadded string or unknown')
    values = {key: facts[key] for key in names - {'schema_version', 'source_id'}}
    for key in MONEY_FIELDS:
        values[key] = _money(values[key], key, nonnegative=key not in ('starting_income', 'federal_agi'))
    for key in ('age65_count', 'blind_count'):               # optional (18 Nov 2026): the split of the age/blind count, needed by the states whose allowance differs for the two
        if key in facts:
            values[key] = facts[key]
    if 'retirement_deduction_claimed' in facts:
        values['retirement_deduction_claimed'] = _money(facts['retirement_deduction_claimed'], 'retirement_deduction_claimed', nonnegative=True)
    if 'state_special_rules' in facts:                          #: Alabama and Utah special rules (opt-in)
        values['state_special_rules'] = facts['state_special_rules']
    if 'utah_credit_facts' in facts:
        values['utah_credit_facts'] = {k: (int(v) if k == 'retirement_credit_people' else _money(v, k, nonnegative=True)) for k, v in facts['utah_credit_facts'].items()}
    if source is None:
        values['eligibility_established'] = None
    result = calculate_state_resident(ruleset=ruleset, **values)
    if source is None:
        result['issues'].append('source_id_missing')
    result['source_id'] = source
    return result
