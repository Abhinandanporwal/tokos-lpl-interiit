"""Additional Medicare Tax (Form 8959) as a component of the annual federal total (added 18 Nov 2026, "we are the tax team now").

What was there: `federal.additional_medicare_from_tax_bases` (the 0.9% rate and the filing-status thresholds, both 2026 tier 1 rows of FED-11 / LAW-04) and its tests, but nothing connected it to
`calculate_annual_return_v1`, so the annual total silently left the tax out. `self_employment_tax_v1` even says so in its result (`additional_medicare_tax_not_included`).

Form 8959, in the order the form takes it:
    Part I   wages:   0.9% x max(0, Medicare wages - threshold)
    Part II  self-employment:  the SE net earnings (Schedule SE, after the 92.35% factor), counted only if positive (a loss is entered as zero), reduced by the amount
             by which the threshold EXCEEDS the Medicare wages, then 0.9% of what is left.
    Together this equals 0.9% x max(0, wages + max(0, SE) - threshold): the helper's own formula, provided SE is floored at zero first. The helper does NOT floor it: a self-employment
    loss would wrongly reduce the tax on wages (300,000 of wages and a 50,000 loss would be taxed on 50,000 instead of on 100,000). This module floors it and says so.
Placement: Schedule 2 Part II (with self-employment tax, the section 72(t) tax and the SEPP recapture): it is NOT reduced by nonrefundable credits ("post_credit").
Joint returns use the COMBINED wages of both spouses against the 250,000 threshold; separate returns use 125,000 for the filer's own wages.

Facts record (`additional_medicare_facts_v1`, exactly these keys):
    schema_version                'additional_medicare_facts_v1'
    tax_year                      2026 (the only law year the tables hold)
    medicare_wages                exact decimal >= 0 (Form W-2 box 5, summed over the return's earners; elective deferrals are INCLUDED in Medicare wages), or null = unknown
    se_net_earnings               exact decimal (negative allowed, treated as 0), or null = unknown, or the string 'from_self_employment' = take it from the `self_employment` component of the same return
    railroad_compensation         0 / '0' only: railroad (RRTA) compensation is outside this helper's scope and is refused when above zero
A null is never read as zero: it makes the result `needs_input` and the annual total None.
"""
from __future__ import annotations

from decimal import Context, Decimal, DecimalException, Inexact, localcontext

ZERO = Decimal(0)
LAW_YEAR = 2026


class AdditionalMedicareError(ValueError):
    """A supplied record is structurally invalid, not merely incomplete."""


def _money(value, name):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise AdditionalMedicareError(name + ' must be an exact decimal string, integer or null')
    try:
        out = Decimal(value)
    except ArithmeticError as exc:
        raise AdditionalMedicareError(name + ' is not a decimal') from exc
    if not out.is_finite():
        raise AdditionalMedicareError(name + ' must be finite')
    return out


def additional_medicare_tax_v1(facts, policy, filing, se_net_earnings_from_return=None):
    """-> dict with `additional_medicare_tax` (Decimal, or None when something is unknown) and the working. `filing` is the annual facts' filing status ('single', 'mfj', 'mfs', 'hoh', 'qss')."""
    from ..federal import additional_medicare_from_tax_bases
    names = {'schema_version', 'tax_year', 'medicare_wages', 'se_net_earnings', 'railroad_compensation'}
    if not isinstance(facts, dict) or set(facts) != names or facts['schema_version'] != 'additional_medicare_facts_v1':
        raise AdditionalMedicareError('invalid additional medicare facts v1 record')
    if facts['tax_year'] != LAW_YEAR or isinstance(facts['tax_year'], bool):
        raise AdditionalMedicareError('only ' + str(LAW_YEAR) + ' law is supported')
    wages = _money(facts['medicare_wages'], 'medicare_wages')
    if wages is not None and wages < 0:
        raise AdditionalMedicareError('medicare_wages must be nonnegative')
    rrta = _money(facts['railroad_compensation'], 'railroad_compensation')
    out = {'schema_version': 'additional_medicare_tax_v1', 'status': 'needs_input', 'additional_medicare_tax': None, 'issues': [], 'assumptions': [], 'trace': [],
           'filing_status': filing, 'medicare_wages': wages}
    if rrta is None or rrta != ZERO:
        out['status'] = 'unsupported'
        out['issues'].append('railroad_compensation_unknown_or_present_not_supported')
        return out
    raw_se = facts['se_net_earnings']
    if raw_se == 'from_self_employment':
        if se_net_earnings_from_return is None:
            out['issues'].append('se_net_earnings_from_self_employment_unavailable')   # no self_employment record, or its net earnings were not established
            return out
        se = Decimal(se_net_earnings_from_return)
    else:
        se = _money(raw_se, 'se_net_earnings')
    if wages is None:
        out['issues'].append('medicare_wages_unknown')
        return out
    if se is None:
        out['issues'].append('se_net_earnings_unknown')
        return out
    try:
        with localcontext(Context(prec=40)) as arithmetic:
            arithmetic.traps[Inexact] = True
            se_counted = max(ZERO, se)
            comp = additional_medicare_from_tax_bases(wages, se_counted, filing, policy)
            tax = comp.values.get('tax')
    except DecimalException as exc:
        raise AdditionalMedicareError('supplied amounts exceed the exact arithmetic this calculation supports; no rounded result is produced') from exc
    out.update({'se_net_earnings': se, 'se_net_earnings_counted': se_counted, 'threshold': comp.values.get('threshold'), 'wages_over_threshold': max(ZERO, wages - comp.values['threshold']) if tax is not None else None,
                'tax_base': comp.values.get('tax_base'), 'additional_medicare_tax': tax, 'trace': comp.trace, 'assumptions': list(comp.assumptions)})
    out['issues'] += [getattr(i, 'code', str(i)) for i in comp.issues]
    if tax is None:
        out['status'] = 'needs_input'
        return out
    if se < ZERO:
        out['assumptions'].append({'code': 'se_loss_counted_as_zero', 'message': 'Form 8959 line 8: a self-employment loss is entered as zero, so it does not reduce the tax on wages.'})
    out['status'] = 'provisional'
    out['issues'].append('caller_established_bases_not_independently_verified')
    out['assumptions'].append({'code': 'liability_not_withholding', 'message': 'Liability on the established bases (Form 8959); employer withholding at 0.9% above 200,000 per employee is not modelled.'})
    return out
