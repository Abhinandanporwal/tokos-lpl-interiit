"""Isolated capital loss carryover worksheet on already-established return lines.

This does not assemble a return, determine eligible trades, or establish law-year
applicability. IRS Schedule D instructions, capital loss carryover worksheet:
https://www.irs.gov/instructions/i1040sd. Caller supplies the applicable year's
Schedule D lines 7, 15 and positive loss from line 21, and Form 1040 line 15
computed allowing a negative value. Amounts are unrounded Decimal dollars.
"""
from decimal import Context, Decimal, Inexact, ROUND_HALF_EVEN, localcontext
from datetime import date


def carryover_worksheet(short_net, long_net, loss_deduction, taxable_income,
                        *, adjustments_final, loss_limit=None):
    """Return positive next-year loss balances, not integrated annual tax.

    Inputs are already-netted Schedule D line 7 and line 15 (signed), the
    positive line 21 loss and the signed Form 1040 line 15 worksheet amount.
    The caller must supply the applicable law-year/filing-status loss_limit from
    a verified policy, and establish completeness, all adjustments, the signed
    taxable income and worksheet eligibility. No law year is inferred here.
    """
    values = (short_net, long_net, loss_deduction, taxable_income, loss_limit)
    if any(isinstance(v, bool) or not isinstance(v, (Decimal, int)) for v in values):
        raise ValueError('worksheet amounts and policy limit must be Decimal or int')
    values = tuple(Decimal(v) for v in values)
    if any(not v.is_finite() for v in values):
        raise ValueError('worksheet amounts and policy limit must be finite')
    short_net, long_net, loss_deduction, taxable_income, loss_limit = values
    if adjustments_final is not True:
        raise ValueError('complete and final capital adjustments are required')
    with localcontext(Context(prec=40, rounding=ROUND_HALF_EVEN)) as ctx:
        ctx.traps[Inexact] = True
        zero = Decimal(0)
        net_loss = max(zero, -(short_net + long_net))
        if loss_limit < zero or loss_deduction != min(net_loss, loss_limit):
            raise ValueError('line 21 loss must match net loss and the selected policy limit')
        used = min(loss_deduction, max(zero, taxable_income + loss_deduction))
        short_loss = max(zero, -short_net)
        long_loss = max(zero, -long_net)
        short = max(zero, short_loss - used - max(zero, long_net))
        long = max(zero, long_loss - max(zero, short_net) - max(zero, used - short_loss))
        return {'short_term': short, 'long_term': long}


def calculate_capital_year(*, events, event_year, return_scope_id, prior_short_loss,
                           prior_long_loss, taxable_income, filing_status, policy,
                           coverage_complete, wash_adjustments_final, pending_wash_sales,
                           worksheet_applicability_confirmed):
    """Calculate ordinary ST/general LT netting and individual carryovers.

    Events must already be correctly classified and wash-adjusted. Each has a
    unique event_id, return scope_id, calendar date, character ('short_term',
    'long_term', or 'section_1256_gain') and signed adjusted_gain. A section
    1256 gain must already be recognized and eligible for the 60/40 treatment;
    losses and unresolved hedge/straddle elections are outside this scope.
    The caller establishes that coverage
    includes all relevant events/accounts, proper ownership and opening losses,
    and that special-rate capital items and other unsupported situations are
    excluded. The caller also confirms worksheet applicability for the selected
    law; this function does not independently verify any of those assertions.
    taxable_income is the signed worksheet amount *after* the loss deduction.
    An empty event list alone is not a coverage attestation. Results describe
    this bounded calculation, not a complete return or public engine result.
    """
    if type(event_year) is not int or not 1 <= event_year <= 9999:
        raise ValueError('event_year must be a calendar year')
    if not isinstance(return_scope_id, str) or not return_scope_id.strip():
        raise ValueError('return_scope_id must be a nonempty string')
    flags = (coverage_complete, wash_adjustments_final, pending_wash_sales,
             worksheet_applicability_confirmed)
    if any(flag is not None and type(flag) is not bool for flag in flags):
        raise ValueError('coverage and adjustment flags must be booleans or unknown')

    def money(value, label, *, nonnegative=False):
        if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
            raise ValueError(label + ' must be a finite Decimal or integer')
        number = Decimal(value)
        if not number.is_finite() or (nonnegative and number < 0):
            raise ValueError(label + ' must be finite' + (' and nonnegative' if nonnegative else ''))
        return number

    if prior_short_loss is not None:
        prior_short_loss = money(prior_short_loss, 'prior short loss', nonnegative=True)
    if prior_long_loss is not None:
        prior_long_loss = money(prior_long_loss, 'prior long loss', nonnegative=True)
    if taxable_income is not None:
        taxable_income = money(taxable_income, 'taxable income')
    if events is not None and not isinstance(events, (list, tuple)):
        raise ValueError('events must be a list or tuple')

    result = {'status': 'needs_input', 'issues': [], 'event_year': event_year,
              'law_year': policy.law_year, 'policy_id': policy.identity,
              'return_scope_id': return_scope_id, 'short_net': None, 'long_net': None,
              'net_capital': None, 'ordinary_gain': None, 'preferential_gain': None,
              'loss_deduction': None, 'carryovers': None,
              'scope': 'Caller-established final ordinary short-term, general long-term and eligible section 1256 gain facts only.'}
    if events is None:
        result['issues'].append('annual_events_missing')
    if prior_short_loss is None or prior_long_loss is None:
        result['issues'].append('prior_carryovers_missing')
    if coverage_complete is not True:
        result['issues'].append('annual_coverage_incomplete')
    if wash_adjustments_final is not True or pending_wash_sales is not False:
        result['issues'].append('wash_adjustments_unresolved')
    if worksheet_applicability_confirmed is not True:
        result['issues'].append('worksheet_applicability_unconfirmed')
    if result['issues']:
        return result

    limit = policy.require('capital_loss_limit', 'FED', filing_status, 'usd').value
    if limit < 0:
        raise ValueError('capital loss policy limit must be nonnegative')
    seen = set()
    with localcontext(Context(prec=40, rounding=ROUND_HALF_EVEN)) as ctx:
        ctx.traps[Inexact] = True
        short, long = -prior_short_loss, -prior_long_loss
        for item in events:
            if not isinstance(item, dict) or set(item) != {'event_id', 'scope_id', 'date', 'character', 'adjusted_gain'}:
                raise ValueError('event requires only the documented adjusted capital fields')
            event_id = item['event_id']
            if not isinstance(event_id, str) or not event_id.strip() or event_id in seen:
                raise ValueError('event IDs must be unique nonempty strings')
            seen.add(event_id)
            if item['scope_id'] != return_scope_id:
                raise ValueError('event belongs to a different return scope')
            if type(item['date']) is not date or item['date'].year != event_year:
                raise ValueError('event date must be in the specified event year')
            gain = money(item['adjusted_gain'], 'adjusted gain')
            if item['character'] == 'short_term':
                short += gain
            elif item['character'] == 'long_term':
                long += gain
            elif item['character'] == 'section_1256_gain':
                if gain < 0:
                    raise ValueError('section 1256 losses require a carryback-election determination')
                short_share = policy.require('section1256_short_share', 'FED', 'all', 'fraction').value
                long_share = policy.require('section1256_long_share', 'FED', 'all', 'fraction').value
                if (short_share < 0 or long_share < 0 or short_share + long_share != Decimal(1)):
                    raise ValueError('invalid section 1256 policy shares')
                short += gain * short_share
                long += gain * long_share
            else:
                raise ValueError('unsupported capital character')
        total = short + long
        preferential = max(Decimal(0), min(long, total))
        deduction = min(limit, max(Decimal(0), -total))
        result.update({'short_net': short, 'long_net': long, 'net_capital': total,
                       'ordinary_gain': max(Decimal(0), total - preferential),
                       'preferential_gain': preferential, 'loss_deduction': deduction})
        if taxable_income is None:
            result['issues'].append('signed_taxable_income_missing')
        else:
            result['carryovers'] = carryover_worksheet(short, long, deduction, taxable_income,
                                                        adjustments_final=True, loss_limit=limit)
            result['status'] = 'complete'
    return result
