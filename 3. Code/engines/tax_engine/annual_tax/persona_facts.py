"""Persona 0.12.0 + CI 0.1.0 -> the facts records the annual calculators take. Added 17 Nov 2026 (integration work).

Why it exists. The annual calculators (`calculate_annual_return_v1`, `calculate_state_resident_v1`) take FACTS: filing
status, income for the year, deduction choice, events, credits. A client is described by a PERSONA (who they are) and a
CI (what they hold). Something has to turn one into the other, and the engine already holds most of the parts:
`persona_ci_bridge` (opening lots, household facts, the attestation gates), the persona income ledger, the senior and
standard-deduction derivations, and `state_pipeline` (state facts from the federal result). This module is the thin,
tested facade over them. It adds only what was missing:

  * a persona version up-converter (0.9.0 -> 0.12.0 is removal-only, so it is lossless);
  * `attestation_template`: what a caller must state, all unset;
  * one call that returns the household, the opening lots, the annual-facts record when it can be built, the issues,
    the missing attestations and a provenance map (each output fact -> the persona / CI field or attestation it came from);
  * `calculate_year`: convert, run the federal assembly, then the state tax, and return all three.

Rules (they are the engine's own, kept):
  * ATTESTATIONS ARE NEVER SET HERE. Coverage complete, wash-sale window covered, income scope, deduction eligibility,
    credits, other taxes, NIIT applicability are statements about the client's tax year that only the caller can make. Without
    them the result is `needs_input` and names each one. A converter that filled them in would defeat the engine's honesty gates.
  * Nothing is invented: an unknown field stays unknown (null), never zero, and the engine then refuses.
  * Inputs are never mutated.
  * The CI snapshot supplies state (lots). Events supply every sale and all investment and account income. Nothing is taken
    from the CI's income shares or yields (ASSUMPTIONS T3-8).

Modes, for the double-counting rule (INTEGRATION_2026-11-17/DOUBLE_COUNT_RULES.md): each tax year has ONE owner.
  'baseline'     a year with no switch: events are the caller's, as given.
  'switch_year'  the year of the switch. The transition engine owns its sale gains, conversion and surrender income and its
                 trade costs, so any events passed are IGNORED and listed; the year is converted from the household alone.
  'post_switch'  a later year: events are the caller's, and `ci` should be the transition engine's `post_transition_record`
                 (new lots, new basis).

`jsonschema` is needed by the validation inside `persona_ci_bridge` (it validates the persona and CI), so this module runs
where that package exists (a laptop), not on the bare cluster desktops. The calculators it feeds run anywhere.
"""
from __future__ import annotations

import copy
from typing import Any

CONVERTER_VERSION = 'persona-ci-facts-v1'
CURRENT_PERSONA_VERSION = '0.12.0'
FILING_CODE = {'single': 'single', 'married_joint': 'mfj', 'married_separate': 'mfs',
               'head_of_household': 'hoh', 'qualifying_surviving_spouse': 'qss'}
MODES = ('baseline', 'switch_year', 'post_switch')
#: fields removed from the persona schema between 0.9.0 and 0.12.0 (15 Nov 2026, at the user's instruction:
#: a client cannot know them). Removal-only, so an older record converts losslessly.
REMOVED_SINCE_0_9_0 = (('household', 'primary', 'life_expectancy_age'), ('household', 'spouse', 'life_expectancy_age'),
                       ('retirement', 'horizon_age'), ('derived', 'funded_ratio'), ('derived', 'funded_label'))
UPGRADABLE_FROM = ('0.9.0', '0.10.0', '0.11.0', '0.12.0')
ANNUAL_GROUPS = ('coverage', 'wash_status', 'prior_carryovers', 'income', 'deduction', 'tax_computation', 'niit',
                 'credits', 'other_taxes')
SWITCH_YEAR_ISSUE = ('switch_year_events_owned_by_transition_engine',
                     'In the switch year the transition engine owns the sale gains, conversion and surrender income and the trade costs; '
                     'events passed to this year were ignored so they are not counted twice.')


def upgrade_persona(persona: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Return (persona at 0.12.0, notes). Older records lose only the fields the schema removed. Never mutates."""
    if not isinstance(persona, dict):
        raise ValueError('persona must be an object')
    version = persona.get('schema_version')
    if version not in UPGRADABLE_FROM:
        raise ValueError('persona schema_version %r cannot be converted to %s (known: %s)'
                         % (version, CURRENT_PERSONA_VERSION, ', '.join(UPGRADABLE_FROM)))
    out, notes = copy.deepcopy(persona), []
    if version != CURRENT_PERSONA_VERSION:
        for path in REMOVED_SINCE_0_9_0:
            node = out
            for key in path[:-1]:
                node = node.get(key) if isinstance(node, dict) else None
            if isinstance(node, dict) and path[-1] in node:
                del node[path[-1]]
                notes.append('removed /' + '/'.join(path) + ' (not in persona ' + CURRENT_PERSONA_VERSION + ')')
        unknown = out.get('unknown_fields')
        if isinstance(unknown, list):
            gone = {'/' + '/'.join(p) for p in REMOVED_SINCE_0_9_0}
            out['unknown_fields'] = [u for u in unknown if u not in gone]
        out['schema_version'] = CURRENT_PERSONA_VERSION
        notes.append('schema_version %s -> %s' % (version, CURRENT_PERSONA_VERSION))
    return out, notes


def attestation_template() -> dict[str, Any]:
    """Every attestation the engine requires, all unset (None). A caller fills in what is TRUE for the client's year."""
    from .persona_ci_bridge import REQUIRED_ATTESTATIONS
    return {group: {field: None for field in fields} for group, fields in REQUIRED_ATTESTATIONS.items()}


def _provenance(household: dict[str, Any]) -> dict[str, str]:
    p = {'filing_status': '/persona/household/filing_status',
         'event_year': 'argument tax_year (must equal the CI tax_year)',
         'selected_policy_id': 'the engine\'s selected 2026 federal bundle',
         'return_scope_id': '/persona/persona_id',
         'prior_carryovers.short': '/persona/tax_inputs/capital_loss_carryover_short_term',
         'prior_carryovers.long': '/persona/tax_inputs/capital_loss_carryover_long_term',
         'income.noncapital_income': 'persona income ledger: /persona/household/*/earned_income and /persona/retirement/other_income '
                                     '(minus any stream the events cover)',
         'income.adjustments': '/persona/tax_inputs/above_the_line_adjustments',
         'income.qualified_dividends': 'persona income ledger, only if persona_investment_streams = use_persona',
         'deduction': 'attestation deduction; aged, blind, dependent and senior parts derived from /persona/household/*/date_of_birth, is_blind',
         'opening lots': '/ci/accounts/*/holdings/*/lots (taxable brokerage only; a lot without units, basis, date or identity is left out)',
         'state group': '/persona/household/state, full_year_state_resident, dependents; aged/blind count from date_of_birth'}
    for group in ('coverage', 'wash_status', 'tax_computation', 'niit', 'credits', 'other_taxes'):
        if group in household:
            p[group] = 'caller attestation ' + group + ' (never set by the converter)'
    if isinstance(household.get('income'), dict):
        p['income.scope_supported'] = 'caller attestation income.scope_supported'
    return p


def facts_from_persona_ci(persona: dict[str, Any], ci: dict[str, Any], *, tax_year: int = 2026,
                          events: list[dict[str, Any]] | None = None, attestations: dict[str, Any] | None = None,
                          engine: Any = None, mode: str = 'baseline') -> dict[str, Any]:
    """Convert one client-year. Returns a dict; never raises for a client the engine can only partly describe.

    status: 'ready' (annual facts or the event path can be run), 'needs_input' (attestations or facts missing; they are
    named), 'blocked' (the persona or CI is invalid or conflicts with the events). Invalid arguments raise ValueError.
    """
    if mode not in MODES:
        raise ValueError('mode must be one of ' + ', '.join(MODES))
    if type(tax_year) is not int or not 1 <= tax_year <= 9999:
        raise ValueError('tax_year must be a calendar year')
    if events is not None and not isinstance(events, list):
        raise ValueError('events must be a list')
    if attestations is not None and not isinstance(attestations, dict):
        raise ValueError('attestations must be an object')
    from .persona_ci_bridge import build_from_persona_ci
    if engine is None:
        from .engine import AnnualTaxEngine
        engine = AnnualTaxEngine()
    current, notes = upgrade_persona(persona)
    out: dict[str, Any] = {'converter_version': CONVERTER_VERSION, 'mode': mode, 'status': 'blocked', 'tax_year': tax_year,
                           'persona_notes': notes, 'filing_status': FILING_CODE.get(
                               (current.get('household') or {}).get('filing_status')),
                           'household': None, 'opening_state': None, 'run_context': None, 'event_path': None,
                           'annual_federal_facts': None, 'issues': [], 'missing_attestations': [], 'ignored_events': [],
                           'provenance': {}}
    use_events = list(events or [])
    if mode == 'switch_year' and use_events:
        out['ignored_events'] = [e.get('event_id') if isinstance(e, dict) else None for e in use_events]
        out['issues'].append({'code': SWITCH_YEAR_ISSUE[0], 'message': SWITCH_YEAR_ISSUE[1], 'blocking': False, 'path': 'events'})
        use_events = []
    if mode == 'switch_year' and isinstance(attestations, dict) and isinstance(attestations.get('reported_distributions'), dict):
        # In the switch year the transition engine takes the required minimum distribution of an in-base IRA BEFORE it builds its base and counts its tax (moves_tax): the annual side must not add it again.
        # Distributions already reported as taken stay (they are part of the baseline); the top-up to the required amount does not.
        attestations = copy.deepcopy(attestations)
        attestations['reported_distributions']['required_minimum_distribution'] = 'not_modelled'
        out['issues'].append({'code': 'switch_year_rmd_owned_by_transition_engine', 'message': 'In the switch year the transition engine owns the required minimum distribution (its tax is in the moves); only the distributions the CI reports as already taken are counted here.', 'blocking': False, 'path': 'attestations/reported_distributions'})
    run_context = engine.run_context_v1(tax_year)
    out['run_context'] = run_context
    built = build_from_persona_ci(current, ci, use_events, run_context, attestations, engine.policy)
    out['issues'] += built['issues']
    out['reported_distributions'] = built.get('reported_distributions')
    out['holdings_income'] = built.get('holdings_income')
    out['opening_state'] = built['opening_state']
    out['missing_attestations'] = [i['path'] for i in built['issues'] if i['code'] == 'attestation_missing']
    household = built['household']
    if household is None:
        blocking = [i for i in built['issues'] if i['blocking']]
        only_attestations = bool(blocking) and all(i['code'] == 'attestation_missing' for i in blocking)
        out['status'] = 'needs_input' if only_attestations else 'blocked'
        return out
    out['household'] = household
    out['provenance'] = _provenance(household)
    out['event_path'] = {'opening_state': built['opening_state'], 'events': use_events, 'run_context': run_context,
                         'household': household}
    if not use_events:
        facts = {'schema_version': 'annual_federal_facts', 'event_year': tax_year,
                 'selected_policy_id': engine.policy.selected_federal_bundle.identity,
                 'return_scope_id': household['return_scope_id'], 'filing_status': household['filing_status'],
                 'capital_events': [], **{g: copy.deepcopy(household[g]) for g in ANNUAL_GROUPS}}
        out['annual_federal_facts'] = facts
    out['status'] = 'ready'
    return out


def calculate_year(persona: dict[str, Any], ci: dict[str, Any], *, tax_year: int = 2026, events: list[dict[str, Any]] | None = None,
                   attestations: dict[str, Any] | None = None, engine: Any = None, mode: str = 'baseline') -> dict[str, Any]:
    """Convert, then run the federal assembly and the residence-state tax. Returns {'conversion', 'federal', 'state'}.

    The federal figure is the event path's bounded federal tax (it handles events); `state` is the state pipeline's result on
    that federal result, or None when the federal result has no figure. Neither is a filed-return liability.
    """
    if engine is None:
        from .engine import AnnualTaxEngine
        engine = AnnualTaxEngine()
    conversion = facts_from_persona_ci(persona, ci, tax_year=tax_year, events=events, attestations=attestations, engine=engine, mode=mode)
    result: dict[str, Any] = {'conversion': conversion, 'federal': None, 'state': None}
    if conversion['status'] != 'ready':
        return result
    path = conversion['event_path']
    federal = engine.calculate_events_annual_federal_v1(path['opening_state'], path['events'], path['run_context'], path['household'])
    result['federal'] = federal
    group = path['household'].get('state')
    if group:
        from .state_pipeline import calculate_state
        attested = dict(group.get('attested') or {})
        # 18 Nov 2026: the state calculator reads the ANNUAL federal result (`calculation.adjusted_gross_income`), which the events path carries under 'annual_federal'.
        # Until 18 Nov this passed the wrapper itself, so every client got `federal_result_unavailable_for_state_tax` (found when measuring what the 100 clients get).
        result['state'] = calculate_state(engine, {k: v for k, v in group.items() if k != 'attested'}, path['household']['filing_status'],
                                          federal.get('annual_federal') if isinstance(federal, dict) else None, attested)
    return result


ITEMIZED_ROUNDS = 8
ITEMIZED_TOLERANCE = 0.5


def calculate_year_with_itemized(persona: dict[str, Any], ci: dict[str, Any], *, tax_year: int = 2026, events: list[dict[str, Any]] | None = None,
                                 attestations: dict[str, Any] | None = None, engine: Any = None, mode: str = 'baseline', salt_source: str = 'persona') -> dict[str, Any]:
    """`calculate_year` with the deduction chosen: standard or itemized, whichever is larger (added 18 Nov 2026, D-029).

    Pass 1 is `calculate_year` as the caller attested it (the standard deduction). If the persona holds itemized components (`tax_inputs.itemized_components`) the itemized deduction is built from them with
    `itemized_deduction` (the 2026 SALT cap and its phase-down, the medical and charity floors, the mortgage debt limit) using the AGI of pass 1 (AGI does not depend on the deduction), and compared with the
    deduction pass 1 used. If it is larger the year is run again with the `deduction` attestation set to the itemized amount (pass 2) and that result is returned.
    SALT paid is the persona's own `state_local_taxes_paid` (`salt_source='persona'`, the default: the persona schema makes it a required number whenever components exist). With `salt_source='computed'` SALT is the state income tax of THIS return plus the persona's property tax, and the state tax depends on the
    deduction in the states that start from federal taxable income (CO, IA, ND, SC) or deduct the federal amount (MT): the passes are then ITERATED until the itemized amount moves by less than 0.50 (at most 8 rounds).
    The result carries `itemized`: what was done and why, every input, the flags and the rounds. Components the persona leaves unknown stop the itemizing (never zero); investment interest and `other` are not applied (flagged).
    """
    from decimal import Decimal
    from .itemized_deduction import itemized_deduction
    if engine is None:
        from .engine import AnnualTaxEngine
        engine = AnnualTaxEngine()
    base = copy.deepcopy(attestations) if isinstance(attestations, dict) else None
    first = calculate_year(persona, ci, tax_year=tax_year, events=events, attestations=base, engine=engine, mode=mode)
    info: dict[str, Any] = {'applied': False, 'reason': None}
    first['itemized'] = info
    comps = (persona.get('tax_inputs') or {}).get('itemized_components')
    federal = first.get('federal')
    af = (federal or {}).get('annual_federal') if isinstance(federal, dict) else None
    calc = (af or {}).get('calculation') or {}
    if not isinstance(comps, dict):
        info['reason'] = 'the persona holds no itemized components'
        return first
    if calc.get('adjusted_gross_income') is None or calc.get('deduction') is None:
        info['reason'] = 'pass 1 produced no AGI or deduction (the return is not established)'
        return first
    unknown = set(persona.get('unknown_fields') or [])
    names = ('mortgage_interest', 'state_local_taxes_paid', 'charitable_gifts', 'medical_expenses')
    stopped = [n for n in names if '/tax_inputs/itemized_components/' + n in unknown or (n != 'state_local_taxes_paid' and comps.get(n) is None)]
    if stopped:
        info['reason'] = 'an itemized component is unknown (%s): not guessed' % ', '.join(stopped)
        return first
    wealth = persona.get('wealth') or {}
    household = persona.get('household') or {}
    filing = household.get('filing_status')
    agi = Decimal(str(calc['adjusted_gross_income']))
    standard = Decimal(str(calc['deduction']))

    def dec(x):
        return Decimal(str(x)) if x is not None else Decimal(0)
    if salt_source not in ('persona', 'computed'):
        raise ValueError("salt_source must be 'persona' or 'computed'")
    persona_salt = comps.get('state_local_taxes_paid') if (salt_source == 'persona' and '/tax_inputs/itemized_components/state_local_taxes_paid' not in unknown) else None
    property_tax = dec(wealth.get('annual_property_tax')) if '/wealth/annual_property_tax' not in unknown else Decimal(0)
    balance = dec(wealth.get('mortgage_balance')) if wealth.get('mortgage_balance') is not None else None
    flags = []
    for extra in ('investment_interest', 'other'):
        if dec(comps.get(extra)) > 0:
            flags.append('itemized_component_not_applied:%s (%s)' % (extra, comps.get(extra)))

    def build(state_tax):
        taxes, prop = (dec(persona_salt), Decimal(0)) if persona_salt is not None else (state_tax, property_tax)
        return itemized_deduction(filing_status=filing, agi=agi, state_income_tax=taxes, property_tax=prop, mortgage_interest=dec(comps['mortgage_interest']), mortgage_balance=balance,
                                  charitable_gifts=dec(comps['charitable_gifts']), medical_expenses=dec(comps['medical_expenses']))

    state_first = (first.get('state') or {}).get('income_tax')
    if persona_salt is None and state_first is None:
        info['reason'] = 'the persona states no state and local taxes paid (or SALT is asked to be computed) and the state tax of this return is not available: SALT cannot be built'
        return first
    result, last_amount, trace = first, None, []
    state_tax = dec(state_first)
    iterate = persona_salt is None
    converged_ok = False
    for rounds in range(1, ITEMIZED_ROUNDS + 1):
        built = build(state_tax)
        amount = built['amount']
        from .adjustments import itemized_overall_limitation
        limit = itemized_overall_limitation(filing, amount, agi - amount)            # the 2/37 reduction for the 37% bracket (19 Nov 2026, D-031): taxable income after the itemized deduction, before QBI
        if limit['reduction'] > 0:
            built = dict(built, flags=built['flags'] + ['overall_itemized_limitation_applied:%s' % limit['reduction']] + limit['flags'])
            amount = limit['limited_amount']
        trace.append(str(amount))
        if amount <= standard:
            info.update(reason='the standard deduction (%s) is at least the itemized deduction (%s)' % (standard, amount), standard_deduction=str(standard), itemized_deduction=str(amount),
                        components={k: str(v) for k, v in built['components'].items()}, flags=flags + built['flags'], rounds=rounds)
            return first if rounds == 1 else result
        att = copy.deepcopy(base) if base is not None else {}
        att['deduction'] = {'method': 'itemized', 'eligible': True, 'itemized_amount': format(amount.normalize(), 'f'), 'source_id': 'itemized_deduction:modelled-persona-v1'}
        result = calculate_year(persona, ci, tax_year=tax_year, events=events, attestations=att, engine=engine, mode=mode)
        new_state = (result.get('state') or {}).get('income_tax')
        info.update(applied=True, reason='itemized deduction %s is larger than the standard deduction %s' % (amount, standard), standard_deduction=str(standard), itemized_deduction=str(amount),
                    components={k: str(v) for k, v in built['components'].items()}, rounds=rounds, iterated=iterate, trace=trace, agi=str(agi), rows=built['rows'],
                    flags=flags + built['flags'] + (['salt_is_the_persona_state_local_taxes_paid'] if persona_salt is not None else ['salt_is_the_state_tax_of_this_return_plus_the_persona_property_tax']))
        if not iterate:
            converged_ok = True
            break
        if new_state is None:
            info['flags'].append('itemized_iteration_state_tax_unavailable')
            converged_ok = True
            break
        if last_amount is not None and abs(amount - last_amount) <= Decimal(str(ITEMIZED_TOLERANCE)):
            converged_ok = True
            break
        last_amount = amount
        state_tax = dec(new_state)
    if not converged_ok:
        info['flags'].append('itemized_iteration_not_converged_after_%d_rounds' % ITEMIZED_ROUNDS)
    result['itemized'] = info
    return result


def calculate_year_complete(persona: dict[str, Any], ci: dict[str, Any], *, tax_year: int = 2026, events: list[dict[str, Any]] | None = None,
                            attestations: dict[str, Any] | None = None, engine: Any = None, mode: str = 'baseline', salt_source: str = 'persona') -> dict[str, Any]:
    """`calculate_year_with_itemized` plus the taxes and costs that sit beside the income tax (19 Nov 2026, D-031). The result gets `extras`:

      early_distribution_tax   10% of the taxable retirement distribution of an owner under 59 1/2 (`adjustments.early_distribution_tax`, NO exception applied: the persona holds no exception facts)
      local_income_tax         the persona's locality (`local_and_medicare.local_income_tax`) on the state tax base; NOT in `switch_year` mode (the transition engine owns the switch year's local tax)
      medicare_surcharge_usd   a PREMIUM (Part B + D) set by the MAGI of two years ago (`tax_inputs.magi_two_years_ago`) for each person aged 65 or over; reported apart, never inside the tax totals
      total_taxes              federal bounded tax + state income tax + early distribution tax + local income tax; None when the federal or the state figure is missing (never a partial total presented as complete)
    Each piece carries its flags. Nothing in the income tax result is changed."""
    from datetime import date
    from decimal import Decimal
    from .adjustments import early_distribution_tax
    from .local_and_medicare import local_income_tax, medicare_surcharge
    result = calculate_year_with_itemized(persona, ci, tax_year=tax_year, events=events, attestations=attestations, engine=engine, mode=mode, salt_source=salt_source)
    extras: dict[str, Any] = {'flags': []}
    result['extras'] = extras
    household = persona.get('household') or {}
    unknown = set(persona.get('unknown_fields') or [])
    val = date.fromisoformat(str(persona['valuation_date']))

    def age_of(who):
        person = household.get(who)
        if not isinstance(person, dict) or not person.get('date_of_birth'):
            return None
        return Decimal((val - date.fromisoformat(str(person['date_of_birth']))).days) / Decimal('365.25')

    # ---- early distribution tax
    ledger = ((result.get('conversion') or {}).get('reported_distributions') or {}).get('ledger') or []
    early_total, early_lines = Decimal(0), []
    for entry in ledger:
        age = age_of(entry['owner'])
        taxable = Decimal(str(entry.get('taxable', '0')))
        if age is None or taxable <= 0:
            continue
        e = early_distribution_tax(age, taxable)
        if e['applies']:
            early_total += e['amount']
            early_lines.append({'owner': entry['owner'], 'age': str(age.quantize(Decimal('0.01'))), 'taxable_distribution': str(taxable), 'tax': str(e['amount']), 'rows': e['rows'], 'flags': e['flags']})
    extras['early_distribution_tax'] = {'amount': early_total, 'lines': early_lines}
    # ---- local income tax
    state = result.get('state') or {}
    detail = state.get('detail') if isinstance(state.get('detail'), dict) else {}
    filing = (result.get('conversion') or {}).get('filing_status')
    if mode == 'switch_year':
        extras['local_income_tax'] = {'amount': None, 'flags': ['local_tax_of_the_switch_year_is_owned_by_the_transition_engine']}
    elif state.get('income_tax') is None or detail.get('taxable_income') is None:
        extras['local_income_tax'] = {'amount': None, 'flags': ['state_result_unavailable']}
    else:
        locality = household.get('local_jurisdiction')
        amount, flags = local_income_tax(locality, household.get('state'), filing or 'single', Decimal(str(detail['taxable_income'])), Decimal(str(state['income_tax'])))
        extras['local_income_tax'] = {'amount': amount, 'flags': flags, 'locality': locality}
    # ---- Medicare surcharge
    persons = sum(1 for who in ('primary', 'spouse') if (who == 'primary' or filing == 'mfj') and age_of(who) is not None and age_of(who) >= 65)
    magi = persona.get('tax_inputs', {}).get('magi_two_years_ago') if '/tax_inputs/magi_two_years_ago' not in unknown else None
    mfs = household.get('mfs_facts')
    lived_apart = bool(mfs.get('lived_apart_all_year')) if isinstance(mfs, dict) else False
    extras['medicare'] = medicare_surcharge(persons, filing or 'single', lived_apart, Decimal(str(magi)) if magi is not None else None)
    extras['medicare_surcharge_usd'] = extras['medicare']['medicare_surcharge_usd']
    # ---- total
    fed = ((result.get('federal') or {}).get('annual_federal') or {}).get('bounded_federal_tax') if isinstance(result.get('federal'), dict) else None
    st = state.get('income_tax')
    if fed is None or st is None:
        extras['total_taxes'] = None
        extras['flags'].append('total_taxes_not_given: the federal or the state figure is missing')
    else:
        extras['total_taxes'] = Decimal(str(fed)) + Decimal(str(st)) + early_total + (extras['local_income_tax']['amount'] or Decimal(0))
    return result
