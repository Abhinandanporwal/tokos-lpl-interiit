"""Evidence-backed jurisdiction findings and internal schedule arithmetic.

An available bracket table is not an available state taxable-income contract.
"""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Any
from .core import Component, Context, D, ZERO, Issue

STATUS = {'single': 'single', 'married_joint': 'mfj', 'married_separate': 'mfs',
          'head_of_household': 'hoh', 'qualifying_surviving_spouse': 'qss'}

# Explicit finding IDs, not an inference from absent coverage or a state list.
NO_INCOME_TAX = {
    'AK': ('L-B0451-V00008',),
    'FL': ('T-profiles-STP-FL-2026-individual_income_tax_applicable',),
    'NV': ('L-B0078-V00003',),
    'NH': ('T-profiles-STP-NH-2026-individual_income_tax_applicable', 'L-B0075-V00006'),
    'SD': ('L-B0085-V00003',),
    'TN': ('L-B0086-V00003', 'L-B0086-V00004'),
    'TX': ('L-B0087-V00003',),
    'WY': ('T-profiles-STP-WY-2026-individual_income_tax_applicable',),
}

# Label for a zero-rate band implied by a published schedule's lowest bracket.
DERIVED_ZERO_BAND = 'derived-zero-rate-band-below-lowest-published-bracket'

@dataclass(frozen=True)
class Band:
    lower: Decimal
    upper: Decimal | None
    rate: Decimal
    facts: tuple[str, ...]

def state_schedule(policy: Any, state: str, filing_status: str) -> tuple[list[Band], list[dict[str, str]]]:
    """Internal taxable-base schedule only, excluding surtaxes, deductions and credits.

    Explicit selector: newest <=2026 T-brackets ordinary_income schedule. These
    homogeneous tax-team schedules retain their verification labels. Alternate
    loop schedules are not spliced into them. Cross-source conflicts are reported
    in the annual coverage diagnostics rather than silently resolved.
    """
    rows = [r for r in policy.find(jurisdiction=state, filing_status=filing_status)
            if r['fact_id'].startswith('T-brackets-')
            and r['condition'].startswith('ordinary_income; bracket ')
            and r['param'] in ('bracket_lower', 'bracket_upper', 'bracket_rate')]
    # Bound the selection at the target year and ignore undated rows, rather
    # than taking an unbounded max: a later-year row must not be selected
    # silently, and an undated one must not destroy a complete schedule.
    rows = [r for r in rows if r['tax_year'].isdigit() and int(r['tax_year']) <= policy.target_year]
    if not rows:
        raise ValueError('No homogeneous ordinary-income schedule for this state/status')
    year = max(int(r['tax_year']) for r in rows)
    rows = [r for r in rows if int(r['tax_year']) == year]
    groups: dict[int, dict[str, dict[str, str]]] = {}
    for row in rows:
        index = int(re.search(r'bracket (\d+)', row['condition'])[1])
        group = groups.setdefault(index, {})
        if row['param'] in group:
            raise ValueError('Duplicate schedule field: ' + row['fact_id'])
        group[row['param']] = row
    bands = []
    for index in sorted(groups):
        group = groups[index]
        if 'bracket_lower' not in group or 'bracket_rate' not in group:
            raise ValueError('Incomplete bracket lower/rate pair')
        for param, row in group.items():
            expected_unit = 'fraction' if param == 'bracket_rate' else 'usd'
            if row['unit_std'] != expected_unit or row.get('unit_flag') or not row.get('value_std'):
                raise ValueError('Unsupported bracket unit or flagged numeric value')
            try:
                if not D(row['value_std']).is_finite():
                    raise ValueError('Nonfinite bracket value')
            except ArithmeticError as exc:
                raise ValueError('Invalid bracket numeric value') from exc
        lower = D(group['bracket_lower']['value_std'])
        rate = D(group['bracket_rate']['value_std'])
        upper = D(group['bracket_upper']['value_std']) if 'bracket_upper' in group else None
        if lower < 0 or not ZERO <= rate <= 1 or (upper is not None and upper <= lower):
            raise ValueError('Invalid bracket bounds or rate')
        bands.append(Band(lower, upper, rate, tuple(r['fact_id'] for r in group.values())))
    if bands[0].lower != ZERO:
        # DE, ID, MO, MS, ND, OH and OK publish only their positive bands: base
        # below the lowest published bracket is taxed at zero, not undefined.
        # Make that band explicit and labelled rather than rejecting an
        # otherwise complete schedule as noncontiguous.
        #
        # Only safe when bracket 1 is the lowest one present. If it is missing,
        # the lowest surviving bracket is not the start of the schedule, and
        # treating the gap below it as zero-rated would silently exempt income
        # the state taxes.
        if min(groups) != 1:
            raise ValueError('Schedule is missing its first bracket; the band below the lowest '
                             'surviving bracket cannot be assumed to be zero-rated')
        bands.insert(0, Band(ZERO, bands[0].lower, ZERO, (DERIVED_ZERO_BAND,)))
    if bands[-1].upper is not None:
        raise ValueError('Schedule does not cover nonnegative bases to infinity')
    for left, right in zip(bands, bands[1:]):
        if left.upper != right.lower:
            raise ValueError('Noncontiguous bracket schedule')
    return bands, rows

def apply_schedule(taxable_base: Decimal, bands: list[Band]) -> Decimal:
    """Exact unrounded ordinary schedule tax on an established internal base."""
    if not taxable_base.is_finite() or taxable_base < 0:
        raise ValueError('Taxable base cannot be negative')
    return sum((max(ZERO, min(taxable_base, b.upper) - b.lower) * b.rate
                if b.upper is not None else max(ZERO, taxable_base-b.lower) * b.rate
                for b in bands), ZERO)

def _references(ctx: Context, ids: tuple[str, ...]) -> list[dict[str, Any]]:
    return [ctx.policy.reference(row) for fid in ids for row in ctx.policy.find(fact_id=fid)]

def _source_states(persona: dict[str, Any]) -> set[str]:
    household = persona.get('household', {})
    unknown = set(persona.get('unknown_fields', []))
    states = set(household.get('other_state_income_states', [])) if '/household/other_state_income_states' not in unknown else set()
    for index,item in enumerate(persona.get('retirement', {}).get('other_income', [])):
        if item.get('source_state') and f'/retirement/other_income/{index}/source_state' not in unknown:
            states.add(item['source_state'])
    return states

def _sourced_rule_summary(state: str | None) -> dict[str, Any]:
    """What the sourced state dataset holds for this jurisdiction, if anything.

    Reporting that a rule record exists is not a claim that this scenario's
    state taxable base has been established; it says where the facts-based
    calculation would read its parameters from.
    """
    from .state_tax.rules import StateRuleError, load_state_rules
    try:
        rule = load_state_rules().rules.get(state) if state else None
    except (StateRuleError, OSError, ValueError):
        rule = None
    if rule is None:
        return {'sourced_state_rule': None}
    return {'sourced_state_rule': {
        'structure': rule.structure, 'starting_point': rule.starting_point,
        'has_individual_income_tax': rule.has_individual_income_tax,
        'evidence_status': rule.evidence_status,
        'filing_statuses_with_schedule': sorted(rule.brackets),
        'unverified_parameters': list(rule.unverified),
        'authorities': list(rule.authorities)},
        'resident_calculation_entry_point': 'AnnualTaxEngine.calculate_state_resident_v1'}

def calculate_state(ctx: Context) -> Component:
    household = ctx.persona.get('household', {})
    state = household.get('state')
    out = Component(values={'jurisdiction': state, 'annual_income_tax': None,
                            'other_jurisdictions': sorted(_source_states(ctx.persona)-{state})})
    unknown = ctx.persona.get('unknown_fields', [])
    for path in ('/household/state', '/household/full_year_state_resident', '/household/other_state_income_states'):
        if path in unknown or path.split('/')[-1] not in household:
            out.issues.append(Issue('missing_residency_fact', path, 'Supply the documented residency/source-income fact.'))
    if out.issues:
        out.status = 'needs_input'
        return out
    for index, item in enumerate(ctx.persona.get('retirement', {}).get('other_income', [])):
        path = f'/retirement/other_income/{index}/source_state'
        if path in unknown:
            out.issues.append(Issue('state_income_source_unknown', path,
                'Unknown source jurisdiction prevents complete state coverage; any residence-state amount remains a separate subtotal.'))
    if not household.get('full_year_state_resident'):
        out.issues.append(Issue('part_year_allocation_unrepresented', '/household/full_year_state_resident',
            'The schema identifies part-year residence but has no residence-period dates and no income allocated by resident/nonresident period.',
            'unsupported', 'Persona/PERSONA_SCHEMA.md household; TAX_DATA_STANDARD ST-09'))
    other = _source_states(ctx.persona)-{state}
    if other:
        out.issues.append(Issue('source_allocation_unrepresented', '/household/other_state_income_states',
            'Other-state names and some stream source states exist, but wages lack source-state amounts/days and the contract lacks taxes paid to each state for credits.',
            'unsupported', 'Persona/PERSONA_SCHEMA.md household and other_income_item'))
    if state in NO_INCOME_TAX:
        ids = NO_INCOME_TAX[state]
        if not all(ctx.policy.find(fact_id=fid) for fid in ids):
            out.issues.append(Issue('missing_negative_finding', '/policy/state', 'The explicit no-tax evidence record is missing.', 'unsupported'))
        else:
            out.trace += _references(ctx, ids)
            if household.get('full_year_state_resident'):
                # Residence-state component remains separable from another state.
                out.values['annual_income_tax'] = ZERO
                out.values['scope'] = 'Residence-state individual income tax only; source-state components remain separate.'
                out.status = 'provisional' if any(r['source']=='tax_team' for r in (ctx.policy.find(fact_id=fid)[0] for fid in ids)) else 'complete'
                if out.status == 'provisional':
                    out.assumptions.append({'code': 'tax_team_not_independently_verified', 'fact_ids': list(ids),
                        'message': '2026 tax-team no-tax finding is retained with its supplied verification label.'})
                if out.issues:
                    out.status = 'needs_input' if any(i.status=='needs_input' for i in out.issues) else 'unsupported'
                return out
    if state == 'WA':
        evidence = _references(ctx, ('L-B0091-V00002',))
        out.trace += evidence
        out.values['general_individual_income_tax'] = ZERO if evidence else None
        out.issues.append(Issue('wa_capital_gains_excise_not_covered', '/portfolio/holdings',
            'Washington no-individual-income-tax evidence does not establish zero capital-gains excise tax. Annual realized gains, location and exclusions are not represented.',
            'unsupported', 'TAX_DATA_STANDARD L-B0091-V00002; ST-10'))
    filing = STATUS.get(household.get('filing_status'))
    if state and filing:
        try:
            bands, rows = state_schedule(ctx.policy, state, filing)
            out.values['ordinary_schedule_available'] = True
            out.values['schedule_scope'] = 'Internal arithmetic on an established state taxable base, not an annual tax calculation.'
            out.trace += [ctx.policy.reference(r) for r in rows]
            if any(DERIVED_ZERO_BAND in band.facts for band in bands):
                out.assumptions.append({'code': 'derived_zero_rate_band', 'fact_ids': [],
                    'message': 'The published schedule states only its positive brackets. The zero-rate band below the '
                               'lowest published bracket is made explicit here and carries no source fact ID of its own.'})
        except ValueError as exc:
            out.values['ordinary_schedule_available'] = False
            out.issues.append(Issue('state_schedule_unavailable', '/policy/state', str(exc), 'unsupported'))
    out.values.update(_sourced_rule_summary(state))
    out.issues.append(Issue('state_tax_base_and_credits_not_established_from_snapshot', '/tax_inputs',
        'A federal AGI or holdings snapshot is not a state taxable base. State-specific additions, subtractions, '
        'deduction eligibility, surtaxes and credits have not been established for this scenario, so annual state '
        'income tax is unavailable here. The sourced per-state schedules, deductions, exemptions and credits are '
        'applied by AnnualTaxEngine.calculate_state_resident_v1 once those facts are established; see docs/STATE_TAX.md.',
        'unsupported', 'TAX_DATA_STANDARD ST-02 through ST-11; Persona/PERSONA_SCHEMA.md'))
    out.status = 'needs_input' if any(i.status=='needs_input' for i in out.issues) else 'unsupported'
    return out

def calculate_local(ctx: Context) -> Component:
    household = ctx.persona.get('household', {})
    state = household.get('state')
    out = Component(values={'annual_income_tax': None, 'residence_locality': household.get('local_jurisdiction'),
                            'school_district': household.get('school_district')})
    unknown = set(ctx.persona.get('unknown_fields', []))
    required = ('state', 'full_year_state_resident', 'other_state_income_states')
    for field in required:
        path = '/household/' + field
        if field not in household or path in unknown:
            out.issues.append(Issue('local_residency_unknown', path, 'Local jurisdiction determination needs the documented residence/source fact.'))
    for index, item in enumerate(ctx.persona.get('retirement', {}).get('other_income', [])):
        path = f'/retirement/other_income/{index}/source_state'
        if path in unknown:
            out.issues.append(Issue('local_income_source_unknown', path, 'Unknown income-source state cannot establish no source locality tax.'))
    if out.issues:
        out.status = 'needs_input'
        return out
    if state == 'TX' and household.get('full_year_state_resident') and not _source_states(ctx.persona)-{'TX'} and ctx.policy.find(fact_id='L-B0087-V00003'):
        out.values['annual_income_tax'] = ZERO
        out.trace += _references(ctx, ('L-B0087-V00003',))
        out.status = 'complete'
        return out
    localities = {household.get('local_jurisdiction'), household.get('school_district')}
    for owner in ('primary', 'spouse'):
        person = household.get(owner)
        if person:
            localities.add(person.get('work_locality'))
    out.values['identified_localities'] = sorted(x for x in localities if x)
    out.issues.append(Issue('local_tax_base_unrepresented', '/household/local_jurisdiction',
        'Locality/school-district names and work localities exist, but local taxable wages, resident/work-day allocations, city deductions, credits and taxes paid by locality are not represented. A null locality does not prove no local tax.',
        'unsupported', 'Persona/PERSONA_SCHEMA.md household and person; TAX_DATA_STANDARD LOC-01'))
    for locality in out.values['identified_localities']:
        jurisdiction = f'{state}:{locality}'
        records = ctx.policy.find(jurisdiction=jurisdiction, topic_id='LOC-01')
        out.trace += [ctx.policy.reference(r) for r in records]
    out.status = 'unsupported'
    return out
