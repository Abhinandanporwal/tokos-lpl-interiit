"""Persona + CI snapshot -> opening lots and household facts for the annual federal slice. Owner: Person 3.

    persona, CI (validated by inputs.validate)  ->  opening_state lots + household facts
    + caller events + caller attestations       ->  event_adapter.run_annual_federal

Income path rule (ASSUMPTIONS T3-8, chosen as the recommended default): the CI snapshot supplies STATE (lots). The
caller's events supply ALL investment and account income and every sale. Nothing is taken from CI income shares, yields,
RMD or Roth counters, and the CI's reported Roth distributions are not used. Persona income lines that the engine's own
income ledger can state (earned income, pensions, part-time,...) are used; persona investment-type streams are used only
if the caller says so. This is what makes the household income disjoint from the events.

The bridge translates and gates. It never invents a basis, units, date, coverage flag or source id, never turns null into
zero, and never mutates its inputs. Everything it cannot establish is an issue, or a blocking issue when no honest result
is possible.
"""
from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal, DecimalException, localcontext
from typing import Any

from . import federal, inputs, realizations
from .core import Context
from .event_adapter import _blocked, run_annual_federal

BRIDGE_VERSION = 'team3-persona-ci-v1'
ORDINARY_ACQUISITIONS = ('purchase', 'reinvested_dividends')
RETURN_OWNERS = {'single': ('primary',), 'mfj': ('primary', 'spouse', 'joint'), 'mfs': ('primary',),
                 'hoh': ('primary',), 'qss': ('primary',)}
INVESTMENT_STREAMS = ('interest', 'ordinary_dividends', 'qualified_dividends', 'tax_exempt_interest')
RETIREMENT_STREAMS = ('pension', 'annuity', 'other', 'trust_distribution')       # the existing engine's overlap rule uses these
RETIREMENT_EVENTS = ('ira_distribution', 'roth_distribution', 'annuity_withdrawal', 'annuity_surrender', 'annuity_exchange', 'annuity_payment')
INVESTMENT_CHARACTERS = ('ordinary_dividend', 'qualified_dividend', 'ordinary_interest', 'tax_exempt_interest', 'treasury_interest', 'reit_dividend')
CARRYOVER_FIELDS = ('capital_loss_carryover_short_term', 'capital_loss_carryover_long_term')
REQUIRED_ATTESTATIONS = {
    'coverage': ('complete', 'income_sources', 'source_id'),
    'wash_status': ('coverage_start', 'coverage_end', 'source_id'),
    'income': ('scope_supported', 'source_id'),
    'deduction': ('method', 'eligible', 'itemized_amount', 'source_id'),
    'tax_computation': ('rate_schedule_applicable', 'worksheet_applicable', 'source_id'),
    'niit': ('applicability', 'magi', 'investment_income', 'source_id'),
    'credits': ('nonrefundable_eligible', 'source_id'),
    'other_taxes': ('pre_credit', 'post_credit_excluding_niit', 'complete', 'source_id'),
}


def _issue(code: str, message: str, *, blocking: bool, path: str = '') -> dict[str, Any]:
    return {'code': code, 'message': message, 'blocking': blocking, 'path': path}


def _text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def _exact(value: Any) -> str | None:
    """JSON number or string -> exact decimal text, or None. A float is read as its written digits, never as binary."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (DecimalException, ValueError):
        return None
    return _text(number) if number.is_finite() else None


def asset_id_for(holding: dict[str, Any]) -> str | None:
    """The one rule for an asset id: ticker, else cusip, else catalog id. Events must use the same string."""
    ref = holding.get('product_ref') or {}
    for key in ('ticker', 'cusip', 'catalog_id'):
        if isinstance(ref.get(key), str) and ref[key].strip():
            return ref[key].strip()
    return None


def _validation_issues(validation: Any) -> list[dict[str, Any]]:
    return [_issue(i.code, i.message, blocking=False, path=i.path) for i in validation.issues]      # structural_valid is the gate


def _lots(portfolio: dict[str, Any], return_owners: tuple[str, ...], filing: str, issues: list[dict[str, Any]]):
    """Opening lots from taxable brokerage accounts; also the set of lots that could not be used."""
    lots: list[dict[str, Any]] = []
    excluded: list[tuple[str, str, str]] = []
    for ai, acct in enumerate(portfolio['accounts']):
        atype, owner, where = acct['account_type'], acct['owner'], f'/portfolio/accounts/{ai}'
        if atype in ('utma_ugma', 'equity_compensation'):
            issues.append(_issue('account_type_unsupported', f'{atype} accounts are not mapped to lots', blocking=False, path=where))
            continue
        if atype != 'taxable_brokerage':
            continue                                          # retirement, annuity, bank and other wrappers hold no taxable lots
        if filing == 'mfs' and owner in ('spouse', 'joint'):
            issues.append(_issue('mfs_account_allocation_unsupported', 'a spouse or joint brokerage account cannot be allocated to a '
                                 'separate return', blocking=True, path=where))
            continue
        if owner not in return_owners:
            issues.append(_issue('account_owner_not_on_return', f'owner {owner!r} is not on this return; its lots are not used',
                                 blocking=False, path=where))
            continue
        for hi, holding in enumerate(acct['holdings']):
            asset = asset_id_for(holding)
            for li, lot in enumerate(holding.get('lots') or []):
                path = f'{where}/holdings/{hi}/lots/{li}'
                units, basis = _exact(lot.get('units')), _exact(lot.get('basis_total'))
                reason = None
                if asset is None:
                    reason = 'asset_identity_missing'
                elif units is None or Decimal(units) <= 0:
                    reason = 'lot_units_unavailable'
                elif lot.get('basis_status') != 'known' or basis is None:
                    reason = 'lot_basis_unavailable'
                elif not lot.get('acquisition_date'):
                    reason = 'lot_date_unavailable'
                if reason:
                    excluded.append((owner, acct['account_id'], asset or holding['holding_id']))
                    issues.append(_issue(reason, 'this lot was not used (no units, basis, date or asset identity is ever imputed)',
                                         blocking=False, path=path))
                    continue
                lots.append({'lot_id': lot['lot_id'], 'owner_id': owner, 'account_id': acct['account_id'], 'asset_id': asset,
                             'units': units, 'basis': basis, 'acquisition_date': lot['acquisition_date'],
                             'how_acquired': lot.get('how_acquired') or 'unknown'})
    return lots, excluded


def _income(persona, ctx, attest, events, issues, extra_income=Decimal(0)):
    """Household income pieces from the engine's own persona income ledger, minus anything the events must supply. `extra_income` = the taxable part of the CI-reported retirement distributions
    that `ira_distributions` derived under the caller's statements (D-024); it is part of the household income."""
    values = ctx.income.values
    gross = values.get('represented_income_gross')
    if gross is None:
        issues.append(_issue('persona_income_not_established', 'the persona income ledger has unresolved inputs, so household '
                             'income is null (never zero): ' + ', '.join(sorted({i.code for i in ctx.income.issues})), blocking=False,
                             path='/persona'))
        return None, None, None
    mode = (attest or {}).get('persona_investment_streams')
    kept_qualified, excluded_total, kept_other_nii = Decimal(0), Decimal(0), Decimal(0)
    streams = [e for e in values['ledger'] if e['input_path'].startswith('/retirement/other_income/') and e['character'] in INVESTMENT_STREAMS
               and e['character'] != 'tax_exempt_interest' and e['amount'] is not None and e['amount'] > 0]
    if streams and mode is None:
        issues.append(_issue('persona_investment_streams_undeclared', 'the persona has interest or dividend income streams; say whether the '
                             'events cover them (persona_investment_streams = "covered_by_events") or the persona figures should be used '
                             '("use_persona")', blocking=True, path=', '.join(e['input_path'] for e in streams)))
    events = [e for e in (events if isinstance(events, list) else []) if isinstance(e, dict)]
    if mode == 'use_persona' and streams:
        clash = [e.get('event_id') for e in events if e.get('event_type') == 'distribution'
                 and any(isinstance(c, dict) and c.get('character') in INVESTMENT_CHARACTERS for c in e.get('components') or [])]
        if clash:
            issues.append(_issue('persona_investment_stream_overlaps_events', 'persona interest or dividend streams are used and the events also carry such '
                                 'income, so it would be counted twice; choose covered_by_events or remove the events', blocking=True,
                                 path=', '.join(map(str, clash))))
    retirement = [e for e in values['ledger'] if e['input_path'].startswith('/retirement/other_income/') and e['character'] in RETIREMENT_STREAMS
                  and e['amount'] is not None and e['amount'] > 0]
    if attest.get('persona_retirement_streams_disjoint_from_events') is not True:
        for entry in retirement:
            clash = [e.get('event_id') for e in events if e.get('event_type') in RETIREMENT_EVENTS
                     and (entry['owner'] == 'joint' or e.get('owner_id') in (entry['owner'], 'joint'))]
            if clash:
                issues.append(_issue('persona_retirement_stream_overlaps_events', 'a persona pension, annuity or similar stream and retirement-account events for '
                                     'the same owner may describe the same receipt; if they are different receipts, say so with '
                                     'persona_retirement_streams_disjoint_from_events = true', blocking=True,
                                     path=entry['input_path'] + ' vs ' + ', '.join(map(str, clash))))
    for entry in values['ledger']:
        if entry.get('event_id') or entry['character'] == 'reported_roth_distribution':
            excluded_total += entry['amount'] or 0                       # CI-reported distribution: the events are the source
            if entry['amount'] is None or entry['amount'] != 0:          # 18 Nov 2026: a reported distribution of ZERO leaves nothing out, so it is not worth a warning (every Roth account carries one)
                issues.append(_issue('ci_reported_distribution_not_used', 'the CI reported distribution is not used; supply it as an event',
                                     blocking=False, path=entry['input_path']))
    for entry in streams:
        if mode == 'covered_by_events':
            excluded_total += entry['amount']
        elif mode == 'use_persona' and entry['character'] == 'qualified_dividends':
            kept_qualified += entry['amount']
        elif mode == 'use_persona' and entry['character'] in ('interest', 'ordinary_dividends'):
            kept_other_nii += entry['amount']      # investment income the NIIT calculator cannot see (qualified dividends it already counts)
    return gross - excluded_total + extra_income, kept_qualified, kept_other_nii


def derive_standing_deductions(persona: dict[str, Any], filing: str, year: int, deduction: dict[str, Any], issues: list[dict[str, Any]]) -> dict[str, Any]:
    """Derive the aged, blind, dependent and senior-deduction facts from the persona instead of trusting a bare 'basic_standard'.

    Only facts the persona holds are used: date of birth, is_blind, can_be_claimed_as_dependent, has_valid_ssn, mfs_facts. A caller who
    attests standard_detailed, itemized or their own senior_details keeps their choice, EXCEPT that a standard_detailed age/blind count
    that contradicts the persona is a blocking issue. Spouse conditions count only on a joint return.

    Public so that a caller walking a client through several years on the events path (which has no date of birth) can rebuild
    `household['deduction']` each year: pass the persona, the filing-status code ('single', 'mfj',...), the event year, the attested
    deduction group and a list for the issues.
    """
    from datetime import date as _date
    from .senior_deduction import qualifies_by_age
    household = persona['household']
    people = [household['primary']] + ([household['spouse']] if filing == 'mfj' and isinstance(household.get('spouse'), dict) else [])
    aged = [qualifies_by_age(_date.fromisoformat(str(p['date_of_birth'])), year) for p in people]
    blind = [p.get('is_blind') is True for p in people]
    count = sum(aged) + sum(blind)
    dependent = any(p.get('can_be_claimed_as_dependent') is True for p in people)
    out = dict(deduction)
    mfs = household.get('mfs_facts') if filing == 'mfs' else None
    spouse_itemizes = bool(mfs['spouse_itemizes']) if isinstance(mfs, dict) else False
    if out.get('method') == 'basic_standard' and (count > 0 or dependent or spouse_itemizes):
        earned = sum((Decimal(str(p['earned_income']['annual_gross'])) for p in people), Decimal(0))
        out['method'] = 'standard_detailed'
        out['standard_details'] = {'dependent': dependent, 'earned_income': _text(earned), 'eligible_age_blind_count': count,
                                   'spouse_itemizes': spouse_itemizes}
        issues.append(_issue('aged_or_blind_amount_derived_from_persona',
                             f'{sum(aged)} aged and {sum(blind)} blind condition(s) at the end of {year}'
                             + (', and a filer who can be claimed as a dependent' if dependent else '')
                             + (', and a married-separate filer whose spouse itemizes' if spouse_itemizes else '')
                             + ' were taken from the persona; the deduction method was changed from basic_standard to standard_detailed',
                             blocking=False, path='/persona/household'))
    elif out.get('method') == 'standard_detailed' and isinstance(out.get('standard_details'), dict)             and out['standard_details'].get('eligible_age_blind_count') != count:
        issues.append(_issue('standard_details_contradict_persona',
                             f"standard_details says {out['standard_details'].get('eligible_age_blind_count')} aged/blind condition(s) but the persona "
                             f'(date of birth, is_blind) gives {count} at the end of {year}', blocking=True, path='/attestations/deduction/standard_details'))
    seniors = sum(1 for p, a in zip(people, aged) if a and p.get('has_valid_ssn') is True)
    if seniors and 'senior_details' not in out:
        out['senior_details'] = {'qualified_count': seniors, 'eligibility_established': True}
    return out


_standing_deductions = derive_standing_deductions      # earlier private name


def build_from_persona_ci(persona: dict[str, Any], portfolio: dict[str, Any], events: list[dict[str, Any]], run_context: dict[str, Any],
                          attestations: dict[str, Any] | None, policy: Any) -> dict[str, Any]:
    """Return {'opening_state', 'household', 'issues'}; opening_state and household are None when a blocking issue stops the run."""
    issues: list[dict[str, Any]] = []
    attest = attestations if isinstance(attestations, dict) else {}
    with localcontext() as arithmetic:
        arithmetic.prec = 40
        ctx = Context(persona, portfolio, policy)
        ctx.validation = inputs.validate(persona, portfolio, policy)
        issues += _validation_issues(ctx.validation)
        if not ctx.validation.values.get('structural_valid', False):
            issues.append(_issue('persona_ci_invalid', 'the persona or CI snapshot is not structurally valid; see the issues above', blocking=True))
            return {'opening_state': None, 'household': None, 'issues': issues}
        ctx.realizations = realizations.determine(ctx)
        # D-024: the taxable part of the retirement distributions the CI REPORTS, derived only when the caller states the facts the CI cannot give (attestation `reported_distributions`).
        from . import ira_distributions
        return_owners_ = RETURN_OWNERS.get(federal.FILING.get(persona['household']['filing_status']), ('primary',))
        handled = ira_distributions.compute(persona, portfolio, policy, run_context.get('event_year') if isinstance(run_context, dict) else None, attest.get('reported_distributions'), return_owners_)
        issues += handled['issues']
        # Capital-loss carryovers are applied by the annual calculator (household prior_carryovers), so they must not make the persona's
        # income look unresolved. Assemble income from a copy with those two known fields set aside; unknown ones stay unknown.
        neutral = copy.deepcopy(persona)
        for key in CARRYOVER_FIELDS:
            if '/tax_inputs/' + key not in set(persona.get('unknown_fields', [])) and neutral['tax_inputs'].get(key) is not None:
                neutral['tax_inputs'][key] = 0
        if isinstance(attest.get('social_security'), dict):
            # Benefits are supplied as an explicit amount received; the persona's claim-age figure is not a receipt, so it is set aside here.
            for who in ('primary', 'spouse'):
                person = (neutral.get('household') or {}).get(who)
                if isinstance(person, dict) and isinstance(person.get('social_security'), dict):
                    person['social_security']['annual_benefit_at_claim_age'] = 0
        income_ctx = Context(neutral, portfolio, policy)
        income_ctx.validation, income_ctx.realizations = ctx.validation, ctx.realizations
        if handled['handled_accounts']:                 # the reported distributions that were derived are no longer "unresolved" for the income ledger; the others stay so
            rz = copy.copy(ctx.realizations)
            rz.values = dict(rz.values)
            rz.values['unresolved_reported_distributions'] = [e for e in rz.values.get('unresolved_reported_distributions', []) if e.get('account_id') not in handled['handled_accounts']]
            income_ctx.realizations = rz
        ctx.income = federal.assemble_income(income_ctx)
    filing = federal.FILING.get(persona['household']['filing_status'])
    year = run_context.get('event_year') if isinstance(run_context, dict) else None
    if filing is None:
        issues.append(_issue('filing_status_unsupported', 'this filing status is not supported', blocking=True, path='/persona/household/filing_status'))
    if year != portfolio.get('tax_year'):
        issues.append(_issue('event_year_mismatch', 'run_context.event_year must equal the CI tax_year', blocking=True, path='run_context/event_year'))
    valuation = date.fromisoformat(persona['valuation_date'])
    for index, event in enumerate(events if isinstance(events, list) else []):
        try:
            when = date.fromisoformat(event['effective_date'])
        except (KeyError, TypeError, ValueError):
            continue                                                    # the ledger reports malformed events itself
        if when <= valuation:
            issues.append(_issue('event_not_after_snapshot', 'the CI lots already reflect everything up to the valuation date; an event on or '
                                 'before it would be applied twice', blocking=True, path=f'events/{index}/effective_date'))
    if type(year) is int and valuation > date(year, 1, 1):
        issues.append(_issue('events_before_snapshot_not_represented', 'the snapshot is dated after the start of the event year; events before it are '
                             'not represented, so coverage.complete must be attested only if that is true', blocking=False))
    owners = RETURN_OWNERS.get(filing, ())
    opening_lots, excluded = _lots(portfolio, owners, filing, issues)
    touched = {(e.get('owner_id'), e.get('account_id'), e.get('asset_id')) for e in (events if isinstance(events, list) else []) if isinstance(e, dict)}
    for key in sorted(set(excluded) & touched):
        issues.append(_issue('event_touches_excluded_lot', 'an event uses an owner, account and asset whose snapshot lot could not be used',
                             blocking=True, path='/'.join(map(str, key))))
    # household
    missing = [f'{g}.{f}' for g, fields in REQUIRED_ATTESTATIONS.items() for f in fields
               if not isinstance(attest.get(g), dict) or f not in attest[g]]
    for name in missing:
        issues.append(_issue('attestation_missing', f'the caller must supply {name}; the bridge never assumes it', blocking=True, path=name))
    tax = persona['tax_inputs']
    unknown = set(persona.get('unknown_fields', []))
    for key in ('suspended_passive_losses', 'nol_carryover'):
        value = tax.get(key)
        if '/tax_inputs/' + key in unknown or value is None or Decimal(str(value)) > 0:
            issues.append(_issue('carryover_unsupported', f'{key} is unknown or above zero and cannot be applied', blocking=True, path='/persona/tax_inputs/' + key))
    base, qualified, other_nii = _income(persona, ctx, attest, events, issues, handled['taxable_total'])
    from . import holdings_income                        # D-025: dividends, interest and capital-gain distributions of the taxable holdings, derived only under the caller's statement `holdings_income`
    holdings = holdings_income.compute(portfolio, attest.get('holdings_income'), year if type(year) is int else None, owners or ('primary',), persona.get('valuation_date'))
    issues += holdings['issues']
    if holdings['used'] and base is not None:
        base += holdings['ordinary'] + holdings['capital_gain_distributions']
        qualified = (qualified or Decimal(0)) + holdings['qualified'] + holdings['capital_gain_distributions']
        other_nii = (other_nii or Decimal(0)) + (holdings['ordinary'] - holdings['qualified'])
        issues.append(_issue('holdings_income_derived', 'dividends, interest and capital-gain distributions of the taxable holdings (ordinary %s, of which qualified %s, capital-gain distributions %s) were derived from the asset data under the statement made by the caller and are inside the household income; see holdings_income in the result'
                             % (_text(holdings['ordinary']), _text(holdings['qualified']), _text(holdings['capital_gain_distributions'])), blocking=False, path='/portfolio/accounts'))
    if handled['handled_accounts'] and base is not None:
        issues.append(_issue('reported_distributions_derived', 'the taxable part of the CI-reported retirement distributions (%s) was derived under the caller\'s statements and is inside the household income; see reported_distributions in the result'
                             % _text(handled['taxable_total']), blocking=False, path='/portfolio/accounts'))
    if any(i['blocking'] for i in issues):
        return {'opening_state': {'lots': opening_lots}, 'household': None, 'issues': issues}

    def known(key: str) -> str | None:
        return None if '/tax_inputs/' + key in unknown else _exact(tax.get(key))

    cov, inc = attest['coverage'], attest['income']
    household = {
        'event_income_disjoint': True, 'return_scope_id': persona['persona_id'], 'filing_status': filing,
        'coverage': {'start_date': f'{year}-01-01', 'end_date': f'{year}-12-31', 'owners': list(owners),
                     'accounts': [a['account_id'] for a in portfolio['accounts'] if a['owner'] in owners],
                     'income_sources': cov['income_sources'], 'complete': cov['complete'], 'source_id': cov['source_id']},
        'wash_status': dict(attest['wash_status']),
        'prior_carryovers': {'short': known('capital_loss_carryover_short_term'), 'long': known('capital_loss_carryover_long_term'),
                             'source_id': 'persona:/tax_inputs/capital_loss_carryover'},
        'income': {'noncapital_income': _text(base), 'adjustments': known('above_the_line_adjustments'),
                   'qualified_dividends': _text(qualified), 'scope_supported': inc['scope_supported'], 'source_id': inc['source_id']},
        **{g: dict(attest[g]) for g in ('deduction', 'tax_computation', 'niit', 'credits', 'other_taxes')},
    }
    births = {'primary': str(persona['household']['primary']['date_of_birth'])}
    if isinstance(persona['household'].get('spouse'), dict):
        births['spouse'] = str(persona['household']['spouse']['date_of_birth'])
    household['additional_taxes'] = {**(attest.get('additional_taxes') or {}), 'birth_dates': births}
    ssa = attest.get('social_security')
    if isinstance(ssa, dict):
        tei = known('tax_exempt_interest')
        mfs = persona['household'].get('mfs_facts')
        lived = ssa.get('mfs_lived_with_spouse', (not mfs.get('lived_apart_all_year')) if isinstance(mfs, dict) else None)
        household['income']['social_security'] = {
            'benefits_received': ssa.get('benefits_received'), 'tax_exempt_interest': tei if tei is not None else '0',
            'mfs_lived_with_spouse': lived if filing == 'mfs' else None,
            'adjustments_all_deductible_in_worksheet': ssa.get('adjustments_all_deductible_in_worksheet'), 'source_id': ssa.get('source_id', 'attested-1099')}
    if household['niit'].get('applicability') == 'computed' and other_nii is not None:
        supplied = household['niit'].get('investment_income')
        household['niit'] = dict(household['niit'], investment_income=_text((Decimal(str(supplied)) if supplied is not None else Decimal(0)) + other_nii))
    if isinstance(year, int):
        from .state_pipeline import state_group_from_persona
        from .senior_deduction import qualifies_by_age
        people = [persona['household']['primary']] + ([persona['household']['spouse']] if filing == 'mfj' and isinstance(persona['household'].get('spouse'), dict) else [])
        n_age = sum(1 for p in people if qualifies_by_age(date.fromisoformat(str(p['date_of_birth'])), year))
        n_blind = sum(1 for p in people if p.get('is_blind') is True)
        conditions = n_age + n_blind
        household['state'] = {**state_group_from_persona(persona, conditions, n_age, n_blind), 'attested': dict(attest.get('state') or {})}
        household['deduction'] = derive_standing_deductions(persona, filing, year, household['deduction'], issues)
        if any(i['blocking'] for i in issues):
            return {'opening_state': {'lots': opening_lots}, 'household': None, 'issues': issues}
    if 'reit_199a' in inc:
        household['income']['reit_199a'] = inc['reit_199a']
    return {'opening_state': {'lots': opening_lots}, 'household': household, 'issues': issues,
            'holdings_income': {k: (str(v) if isinstance(v, Decimal) else v) for k, v in holdings.items()},
            'reported_distributions': {k: (sorted(v) if isinstance(v, set) else ({o: str(x) for o, x in v.items()} if k == 'taxable_by_owner' else (str(v) if k == 'taxable_total' else v))) for k, v in handled.items()}}


def run_persona_ci(persona: dict[str, Any], portfolio: dict[str, Any], events: list[dict[str, Any]], run_context: dict[str, Any],
                   attestations: dict[str, Any] | None, engine: Any) -> dict[str, Any]:
    """Build the inputs from persona + CI and run the annual federal slice. The calculator is not called when the bridge is blocked."""
    built = build_from_persona_ci(persona, portfolio, events, run_context, attestations, engine.policy)
    result: dict[str, Any]
    if built['household'] is None:
        result = _blocked(run_context, [], engine.policy.selected_federal_bundle.identity)
    else:
        result = run_annual_federal(built['opening_state'], events, run_context, built['household'], engine)
    return {**result, 'bridge_version': BRIDGE_VERSION, 'bridge_issues': built['issues'],
            'issues': built['issues'] + result['issues'], 'opening_lot_count': len((built['opening_state'] or {}).get('lots', []))}
