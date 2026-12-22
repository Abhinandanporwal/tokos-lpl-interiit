"""Bridge from the event ledger (Person 1) to the annual federal calculator (Person 2). Owner: Person 3.

    opening lots + events -> process_events -> build_annual_facts -> AnnualTaxEngine.calculate_annual_federal_v1

The bridge only translates and gates. It does no tax arithmetic and edits neither side. Rules:
  * A ledger batch that is not 'processed' never reaches the tax calculator.
  * A missing (null) amount stays null; it is never turned into zero.
  * Household income must be declared to EXCLUDE income that the events produce, or there is no total
    (duplicate-income guard). Coverage and wash-sale coverage dates are the caller's assertions.
  * Only items dated in the event year are used. Other-year items are reported, not silently dropped.
  * Amounts are rounded once, to 6 decimal places, half-even, because the tax calculator traps inexact
    arithmetic at 40 digits and the ledger carries 60-digit fractions (ASSUMPTIONS T3-1).
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal, DecimalException, ROUND_HALF_EVEN, localcontext
from typing import Any

from .team_contracts import INTERFACE_VERSION, make_run_context, validate_run_context
from .transactions import process_events

ADAPTER_VERSION = 'team3-adapter-v1'
FACTS_VERSION = 'annual_federal_facts'
MICRO = Decimal('0.000001')
ORDINARY = ('ordinary_dividend', 'ordinary_interest', 'reit_dividend', 'treasury_interest', 'ordinary')
HOUSEHOLD_GROUPS = ('return_scope_id', 'filing_status', 'coverage', 'wash_status', 'prior_carryovers', 'income',
                    'deduction', 'tax_computation', 'niit', 'credits', 'other_taxes')
OPTIONAL_GROUPS = ('event_income_disjoint', 'additional_taxes', 'state')
# Event income that is net investment income (section 1411): used only to catch an attestation that NIIT is not applicable.
NII_CHARACTERS = ('ordinary_interest', 'ordinary_dividend', 'qualified_dividend', 'reit_dividend', 'treasury_interest', 'capital_gain_distribution')


def _issue(code: str, message: str, *, blocking: bool, path: str = '') -> dict[str, Any]:
    return {'code': code, 'message': message, 'blocking': blocking, 'path': path}


def _dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _micro(value: Decimal | None, rounded: list[Decimal]) -> Decimal | None:
    """Round once to 6 places; remember the size of any change so the output can report it."""
    if value is None:
        return None
    with localcontext() as ctx:
        ctx.prec = 80
        q = value.quantize(MICRO, rounding=ROUND_HALF_EVEN)
        if q != value:
            rounded.append(abs(q - value))
        return q


def _text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def _total(parts: list[Decimal | None]) -> Decimal | None:
    """Sum that is None as soon as any part is None."""
    return None if any(p is None for p in parts) else sum(parts, Decimal(0))


def build_annual_facts(batch: dict[str, Any], household: dict[str, Any], run_context: dict[str, Any],
                       policy_id: str, policy: Any = None) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, Any]]:
    """Return (facts or None, issues, event_derived). `batch` is EventBatchResult.to_dict."""
    issues: list[dict[str, Any]] = []
    derived: dict[str, Any] = {}
    year = run_context.get('event_year')
    if type(year) is not int:
        return None, [_issue('event_year_missing', 'run_context.event_year must be an integer year', blocking=True,
                             path='run_context/event_year')], derived
    if batch['status'] != 'processed':
        return None, [_issue('ledger_not_processed', f"the event ledger returned status {batch['status']!r}; "
                             'no annual calculation was attempted (see ledger issues)', blocking=True)], derived
    if not isinstance(household, dict):
        return None, [_issue('household_invalid', 'household facts must be an object', blocking=True)], derived
    missing = [g for g in HOUSEHOLD_GROUPS if g not in household]
    unknown = [g for g in household if g not in HOUSEHOLD_GROUPS + OPTIONAL_GROUPS]
    if missing or unknown:
        return None, [_issue('household_fields', f'missing groups {missing}; unknown groups {unknown}', blocking=True)], derived
    if household.get('event_income_disjoint') is not True:
        issues.append(_issue('possible_duplicate_income',
            'household income must be declared to exclude income produced by the events '
            "(set event_income_disjoint to true); without it the same income could be counted twice", blocking=True,
            path='household/event_income_disjoint'))
    income_in, coverage = household['income'], household['coverage']
    wash_in = household['wash_status']
    if not isinstance(income_in, dict) or not {'noncapital_income', 'qualified_dividends'} <= set(income_in):
        return None, [_issue('household_fields', 'income must hold noncapital_income and qualified_dividends '
                             '(both excluding event income)', blocking=True, path='household/income')], derived
    if not isinstance(wash_in, dict) or not {'coverage_start', 'coverage_end', 'source_id'} <= set(wash_in):
        return None, [_issue('wash_coverage_dates_missing', 'wash_status must give coverage_start, coverage_end and '
                             'source_id (the caller asserts how far the event history reaches)', blocking=True,
                             path='household/wash_status')], derived

    rounded: list[Decimal] = []
    capital: list[dict[str, Any]] = []
    ordinary: list[Decimal | None] = []
    qualified: list[Decimal | None] = []
    exempt: list[Decimal | None] = []
    other_year: list[str] = []
    people: set[tuple[str, str]] = set()
    additional_tax: list[dict[str, Any]] = []
    early_events: set[str] = set()
    annuity_events: set[str] = set()
    annuity_info: dict[str, tuple[Any, Any]] = {}
    nii_events: list[Decimal | None] = []
    nii_beyond_calculator: list[Decimal | None] = []
    nii_by_event: list[tuple[str, Decimal | None, bool]] = []

    for sale in batch['realized_sales']:
        if sale['period'] != year:
            other_year.append(sale['event_id'])
            continue
        people.add((sale['owner_id'], sale['account_id']))
        for alloc in sale['lot_allocations']:
            if alloc.get('term_status') != 'complete' or alloc.get('term') not in ('short_term', 'long_term'):
                issues.append(_issue('term_not_established', f"sale {sale['event_id']} lot {alloc['lot_id']}: holding term unknown",
                                     blocking=True, path=sale['event_id']))
                continue
            capital.append({'event_id': f"{sale['event_id']}:{alloc['lot_id']}", 'scope_id': household['return_scope_id'],
                            'owner_id': sale['owner_id'], 'account_id': sale['account_id'], 'date': sale['effective_date'],
                            'character': alloc['term'], 'adjusted_gain': _text(_micro(_dec(alloc.get('adjusted_gain')), rounded)),
                            'source_id': sale['event_id'],
                            'wash_not_applicable': sale.get('wash_sale_status') == 'not_applicable_no_loss'})

    for rec in batch['characterized_income']:
        if rec['period'] != year:
            other_year.append(rec['event_id'])
            continue
        people.add((rec['owner_id'], rec['account_id']))
        char = rec.get('character')
        if char == 'tax_exempt_interest':        # a separate fact: its inclusion amount is null by design, so use the reported amount
            exempt.append(_micro(_dec(rec.get('amount')), rounded))
            continue
        amount = _micro(_dec(rec.get('income_inclusion_amount', rec.get('amount'))), rounded)
        if char in NII_CHARACTERS or (str(rec.get('event_type', '')).startswith('annuity_') and char not in ('tax_exempt_interest',)):
            nii_events.append(amount)
            if char not in ('qualified_dividend', 'capital_gain_distribution'):
                nii_beyond_calculator.append(amount)      # the annual calculator already counts qualified dividends and gains
                nii_by_event.append((rec['event_id'], amount, str(rec.get('event_type', '')).startswith('annuity_')))
        taxable_part = amount is None or amount > 0          # a tax-free return of basis or a direct 1035 exchange has nothing to add a tax to
        if rec.get('event_type') in ('ira_distribution', 'roth_distribution') and taxable_part:
            early_events.add(rec['event_id'])
        if str(rec.get('event_type', '')).startswith('annuity_') and taxable_part:
            annuity_events.add(rec['event_id'])
            annuity_info[rec['event_id']] = (rec.get('owner_id'), rec.get('effective_date'))
        if rec.get('additional_tax_base') is not None or rec.get('event_type') in ('ira_distribution', 'annuity_withdrawal'):
            additional_tax.append({'event_id': rec['event_id'], 'base': rec.get('additional_tax_base'),
                                   'status': rec.get('additional_tax_status')})
        if char == 'capital_gain_distribution':
            capital.append({'event_id': rec['event_id'], 'scope_id': household['return_scope_id'], 'owner_id': rec['owner_id'],
                            'account_id': rec['account_id'], 'date': rec['effective_date'], 'character': 'long_term',
                            'adjusted_gain': _text(amount), 'source_id': rec['event_id']})
        elif char == 'qualified_dividend':
            qualified.append(amount)
            ordinary.append(amount)      # qualified dividends are part of AGI as well as preferential income
        elif char in ORDINARY or (char is None and amount is None):
            ordinary.append(amount)        # a record the ledger could not state has no character: its null total blocks the sum
        else:
            issues.append(_issue('income_character_not_mapped', f"event {rec['event_id']}: character {char!r} has no mapping",
                                 blocking=True, path=rec['event_id']))
        if amount is None:
            issues.append(_issue('income_amount_unavailable', f"event {rec['event_id']}: amount could not be stated (null, not zero)",
                                 blocking=False, path=rec['event_id']))

    if other_year:
        issues.append(_issue('other_year_items_excluded', f'{len(other_year)} ledger item(s) are dated outside {year} and were '
                             f'not used: {sorted(set(other_year))}', blocking=False))
    owners = set(coverage.get('owners') or [])
    accounts = set(coverage.get('accounts') or [])
    for owner, account in sorted(people):
        if (owners and owner not in owners) or (accounts and account not in accounts):
            issues.append(_issue('event_outside_declared_coverage', f'owner {owner!r} / account {account!r} has events but is not '
                                 'in the declared return coverage', blocking=True, path=f'{owner}/{account}'))
    niit_in = household['niit']
    if isinstance(niit_in, dict) and niit_in.get('applicability') == 'applies' and (ordinary or capital):
        issues.append(_issue('niit_inputs_must_include_event_income', 'NIIT magi and investment_income are passed through unchanged and '
                             'must INCLUDE the income and gains the events produced; the adapter does not add them', blocking=False,
                             path='household/niit'))
    if batch.get('wash_sale_coverage_basis') == 'assumed_complete':
        issues.append(_issue('wash_coverage_assumed_complete', 'wash-sale coverage rests on the assumption that the supplied events '
                             'are complete (ASSUMPTIONS T1-10)', blocking=False))
    if early_events:
        issues.append(_issue('early_distribution_additional_tax_not_computed',
                             f'retirement-account distribution(s) {sorted(early_events)}: the section 72(t) additional tax is NOT computed on this path; '
                             'if the owner is under 59 1/2 and no exception applies, other_taxes must include it '
                             '(calculate_early_distribution_additional_tax_v1 or calculate_annual_return_v1 compute it)', blocking=False))
    other_taxes_group = dict(household['other_taxes'])
    extra_72q = None
    group = household.get('additional_taxes')
    if annuity_events and isinstance(group, dict) and policy is not None:
        # Section 72(q): the rate is in the supplied tables (verbatim statute text); its exceptions are not, so the caller must state per event
        # whether one applies. Age is never used.
        from .federal_taxes.early_distribution import early_distribution_additional_tax
        stated = group.get('annuity_exceptions') or {}
        births = group.get('birth_dates') or {}
        records, missing_stmt = [], []
        for item in additional_tax:
            if item['event_id'] not in annuity_events:
                continue
            owner, when = annuity_info[item['event_id']]
            st = stated.get(item['event_id'])
            exc = st.get('exception_applies') if isinstance(st, dict) and isinstance(st.get('exception_applies'), bool) else None
            birth = births.get(owner)
            if birth is None and exc is None:
                missing_stmt.append(item['event_id'])
                continue
            records.append({'event_id': item['event_id'], 'kind': 'annuity_surrender', 'additional_tax_base': _dec(item['base']),
                            'exception_applies': exc, 'exception_code': (st or {}).get('exception_code') if isinstance(st, dict) else None,
                            'birth_date': birth, 'distribution_date': str(when) if when is not None else None})
        if missing_stmt:
            issues.append(_issue('annuity_age_or_exception_statement_required',
                                 f'for annuity event(s) {sorted(missing_stmt)} give the owner birth date (household.additional_taxes.birth_dates) so the age 59 1/2 '
                                 'exception can be tested, or state household.additional_taxes.annuity_exceptions[event] = {"exception_applies": false/true}', blocking=True, path='household/additional_taxes'))
        elif records:
            res = early_distribution_additional_tax(policy, records)
            if res.get('total_additional_tax') is None:
                issues.append(_issue('annuity_additional_tax_unresolved', f"{res.get('unresolved_event_ids')}", blocking=True, path='household/additional_taxes'))
            else:
                extra_72q = Decimal(str(res['total_additional_tax']))
                issues.append(_issue('annuity_additional_tax_72q_added_by_engine',
                                     f'section 72(q) additional tax {extra_72q} was added to other_taxes.post_credit_excluding_niit; do not include it there too',
                                     blocking=False, path='household/other_taxes'))
                derived['annuity_additional_tax_72q'] = _text(extra_72q)
    if extra_72q is not None:
        base_post = _dec(other_taxes_group.get('post_credit_excluding_niit'))
        other_taxes_group['post_credit_excluding_niit'] = _text(None if base_post is None else base_post + extra_72q)
    if annuity_events and extra_72q is None and not any(i['code'] == 'annuity_exception_statement_required' for i in issues):
        issues.append(_issue('annuity_additional_tax_72q_not_computed',
                             f'annuity event(s) {sorted(annuity_events)}: the 10% additional tax of section 72(q) is NOT computed anywhere in the engine '
                             '(its exceptions are not in the supplied tables); other_taxes must include it if it applies', blocking=False))
    if rounded:
        issues.append(_issue('amounts_rounded_to_micro_dollar', f'{len(rounded)} amount(s) were rounded to 6 decimal places; '
                             f'largest change {max(rounded)}', blocking=False))
    for window in batch.get('pending_windows') or []:
        issues.append(_issue('wash_window_pending', f'replacement window still open: {window}', blocking=False))
    if any(i['blocking'] for i in issues):
        return None, issues, derived

    ev_ord, ev_qual = _total(ordinary), _total(qualified)
    try:
        base_income = _dec(income_in['noncapital_income'])
        base_qual = _dec(income_in['qualified_dividends'])
    except (DecimalException, ValueError):
        return None, [_issue('household_money_invalid', 'income.noncapital_income and income.qualified_dividends must be numbers or '
                             'decimal strings (no booleans, thousands separators or text)', blocking=True, path='household/income')], derived
    income = dict(income_in)
    if isinstance(income.get('social_security'), dict):
        # tax-exempt interest raises provisional income for the Social Security test; the events know some of it
        ev_exempt = _total(exempt)
        ss_group = dict(income['social_security'])
        base_tei = _dec(ss_group.get('tax_exempt_interest'))
        ss_group['tax_exempt_interest'] = _text(None if base_tei is None or ev_exempt is None else base_tei + ev_exempt)
        income['social_security'] = ss_group
    income['noncapital_income'] = _text(None if base_income is None or ev_ord is None else base_income + ev_ord)
    income['qualified_dividends'] = _text(None if base_qual is None or ev_qual is None else base_qual + ev_qual)
    wash = {'final': batch['finality'] == 'final', 'pending': bool(batch.get('pending_windows')),
            'coverage_start': wash_in['coverage_start'], 'coverage_end': wash_in['coverage_end'], 'source_id': wash_in['source_id']}
    niit_group = household['niit']
    if isinstance(niit_group, dict) and niit_group.get('applicability') == 'computed':
        # One pass: the calculator derives MAGI and the gain/dividend part itself. Add what only the events can see: interest, ordinary and REIT
        # dividends, Treasury interest and NON-QUALIFIED annuity income (events named in qualified_annuity_events are excluded).
        excluded = set(niit_group.get('qualified_annuity_events') or [])
        base_other = _dec(niit_group.get('investment_income'))
        parts = [amt for eid, amt, is_ann in nii_by_event if not (is_ann and eid in excluded)]
        total_other = None if base_other is None or any(a is None for a in parts) else base_other + sum(parts, Decimal(0))
        niit_group = {'applicability': 'computed', 'magi': None, 'investment_income': _text(total_other), 'source_id': niit_group.get('source_id')}
    facts = {'schema_version': FACTS_VERSION, 'event_year': year, 'selected_policy_id': policy_id,
             'return_scope_id': household['return_scope_id'], 'filing_status': household['filing_status'],
             'coverage': coverage, 'wash_status': wash, 'capital_events': capital,
             'prior_carryovers': household['prior_carryovers'], 'income': income, 'deduction': household['deduction'],
             'tax_computation': household['tax_computation'], 'niit': niit_group, 'credits': household['credits'],
             'other_taxes': other_taxes_group}
    derived = {'ordinary_income_from_events': _text(ev_ord), 'qualified_dividends_from_events': _text(ev_qual),
               'tax_exempt_interest_from_events': _text(_total(exempt)), 'capital_event_count': len(capital),
               'investment_income_from_events': _text(_total(nii_events)),
               'investment_income_beyond_annual_calculator': _text(_total(nii_beyond_calculator)),
               'additional_tax_bases_not_computed': additional_tax}
    if extra_72q is not None:
        derived['annuity_additional_tax_72q'] = _text(extra_72q)
    return facts, issues, derived


def context_for_engine(engine: Any, event_year: int, **options: Any) -> dict[str, Any]:
    """Full run context for this engine: its policy identity is filled in, so a caller cannot mismatch it.
    Options: law_year (default: the engine's target law year), dollar_basis, supported_scope, wash_sale_coverage."""
    options.setdefault('law_year', engine.policy.target_year)
    return make_run_context(event_year, engine.policy.selected_federal_bundle.identity, **options)


def _blocked(run_context: Any, issues: list[dict[str, Any]], policy_id: str) -> dict[str, Any]:
    return {'adapter_version': ADAPTER_VERSION, 'contract_version': INTERFACE_VERSION, 'status': 'needs_input', 'policy_id': policy_id,
            'input_hash': None, 'issues': issues, 'event_derived': {}, 'annual_federal': None, 'ledger': None, 'carry_out': None}


def check_run_context(run_context: Any, engine: Any) -> list[dict[str, Any]]:
    """Full TEAM-V1 checks plus: the policy id must be this engine's, the law year its target year, and federal must be in scope."""
    problems = validate_run_context(run_context)
    if problems:
        return problems
    if run_context['policy_id'] != engine.policy.selected_federal_bundle.identity:
        problems.append(_issue('policy_id_mismatch', 'run_context.policy_id is not the identity of the policy this engine uses',
                               blocking=True, path='run_context/policy_id'))
    if run_context['law_year'] != engine.policy.target_year:
        problems.append(_issue('law_year_mismatch', f"run_context.law_year must be the engine's law year {engine.policy.target_year}",
                               blocking=True, path='run_context/law_year'))
    if 'federal' not in run_context['supported_scope']:
        problems.append(_issue('scope_not_supported', 'this slice calculates the federal scope; it must be in supported_scope',
                               blocking=True, path='run_context/supported_scope'))
    return problems


def input_digest(opening_state: Any, events: Any, run_context: Any, household: Any) -> str:
    """Hash of everything a result depends on (the policy identity is stored beside it in the result)."""
    return hashlib.sha256(json.dumps({'o': opening_state, 'e': events, 'r': run_context, 'h': household},
                                     sort_keys=True, default=str).encode()).hexdigest()


def is_stale(result: dict[str, Any], opening_state: Any, events: Any, run_context: Any, household: Any, engine: Any) -> bool:
    """True when a saved result no longer matches the opening state, events, context, household or policy it was made from."""
    return (result.get('input_hash') != input_digest(opening_state, events, run_context, household)
            or result.get('policy_id') != engine.policy.selected_federal_bundle.identity)


def run_annual_federal(opening_state: dict[str, Any], events: list[dict[str, Any]], run_context: dict[str, Any],
                       household: dict[str, Any], engine: Any) -> dict[str, Any]:
    """Run the whole slice. `engine` is an AnnualTaxEngine (its policy supplies the rules and policy identity)."""
    policy_id = engine.policy.selected_federal_bundle.identity
    problems = check_run_context(run_context, engine)
    if problems:
        return _blocked(run_context, problems, policy_id)
    batch_obj = process_events(opening_state, events, run_context, engine.policy)
    batch = batch_obj.to_dict()
    facts, issues, derived = build_annual_facts(batch, household, run_context, policy_id, engine.policy)
    annual = None
    status = 'needs_input'
    if facts is not None:
        try:
            annual = engine.calculate_annual_federal_v1(facts)
            status = annual['status']
            if status not in ('provisional', 'complete'):
                # Surface WHY at the top level: the reasons otherwise sit only inside annual_federal.issues.
                for code in annual.get('issues') or []:
                    issues.append(_issue(str(code), 'reported by the annual federal calculator, which did not produce a figure', blocking=True,
                                         path='annual_federal/issues'))
        except (ValueError, DecimalException) as exc:       # the calculator refuses or cannot be exact: report, do not guess
            issues.append(_issue('annual_calculator_refused', f'{type(exc).__name__}: {exc}', blocking=True))
    if (status == 'needs_input' and isinstance(annual, dict) and annual.get('niit_inputs')
            and (household.get('niit') or {}).get('applicability') in ('not_applicable', 'unknown')):
        # The calculator saw only qualified dividends and gains. Add the interest, ordinary dividends and annuity income the events produced,
        # so that attesting this figure cannot understate net investment income.
        extra = _dec(derived.get('investment_income_beyond_annual_calculator')) or Decimal(0)
        if extra:
            annual = dict(annual)
            niit_inputs = dict(annual['niit_inputs'])
            niit_inputs['known_investment_income'] = _text(_dec(niit_inputs['known_investment_income']) + extra)
            annual['niit_inputs'] = niit_inputs
    if status == 'provisional' and isinstance(household, dict) and (household.get('niit') or {}).get('applicability') == 'not_applicable':
        # Interest, dividends and annuity gains from the events are net investment income the annual calculator cannot see.
        calc = (annual or {}).get('calculation') or {}
        agi = calc.get('adjusted_gross_income')
        known = _dec(derived.get('investment_income_from_events'))
        if agi is not None and known is not None and known > 0:
            threshold = engine.policy.selected_federal_bundle.require('niit_threshold', 'FED', household['filing_status'], 'usd').value
            if _dec(agi) > threshold:
                issues.append(_issue('niit_not_applicable_contradicts_agi_over_threshold',
                                     f'AGI {agi} is over the {threshold} NIIT threshold and the events produced {known} of interest, dividends or '
                                     'annuity income, so net investment income tax may apply: attest niit.applicability="applies" with magi and '
                                     'investment_income', blocking=True, path='household/niit'))
                status = 'needs_input'
                annual = dict(annual)                      # never leave a tax figure beside a needs_input status
                annual.update(status='needs_input', bounded_federal_tax=None, calculation=None,
                              niit_inputs={'adjusted_gross_income': _text(_dec(agi)), 'niit_threshold': _text(threshold),
                                           'known_investment_income': _text(known),
                                           'note': 'Attest niit.applicability "applies" with magi = adjusted_gross_income and investment_income '
                                                   'at least known_investment_income (it counts only investment income from the events).'})
    state_part = {}
    if isinstance(household, dict) and isinstance(household.get('state'), dict):
        # State tax is its own component: its status never changes the federal one; the two are added only when both are numbers.
        from .state_pipeline import calculate_state
        group = dict(household['state'])
        attested = group.pop('attested', None)
        try:
            state_result = calculate_state(engine, group, household.get('filing_status'), annual, attested)
        except (ValueError, DecimalException) as exc:
            state_result = {'status': 'needs_input', 'state': group.get('state'), 'income_tax': None, 'before_state_adjustments': None,
                            'provisions_needing_caller_facts': [], 'issues': ['state_calculation_raised:' + str(exc)[:120]], 'detail': None}
        for code in state_result['issues']:
            if code == 'state_adjustments_not_supplied':
                issues.append(_issue(code, 'the state figure is BEFORE state additions and subtractions (provisions needing caller facts: '
                                     + ', '.join(state_result['provisions_needing_caller_facts']) + '); supply household.state.attested.additions/subtractions', blocking=False, path='state'))
        total = None
        fed = (annual or {}).get('bounded_federal_tax')
        if state_result['status'] in ('provisional', 'complete') and state_result['income_tax'] is not None and fed is not None and status == 'provisional':
            total = _text(_dec(fed) + _dec(state_result['income_tax']))
        state_part = {'state': state_result, 'federal_plus_state_bounded': total}
    digest = input_digest(opening_state, events, run_context, household)
    return {**state_part, 'adapter_version': ADAPTER_VERSION, 'contract_version': INTERFACE_VERSION, 'status': status, 'policy_id': policy_id, 'input_hash': digest,
            'issues': issues, 'event_derived': derived, 'annual_federal': annual,
            'ledger': {'status': batch['status'], 'finality': batch['finality'], 'issues': batch['issues'],
                       'interface_version': batch['interface_version']},
            'carry_out': {'account_states': batch['account_states'], 'remaining_lots': batch['remaining_lots'],
                          'pending_windows': batch['pending_windows']}}
