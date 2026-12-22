"""Wash-sale matching on a completed first-pass ledger (Person 1, Delivery B).

Supplied rules: window L-B0025-V00047 (30 days before to 30 days after), triggers 
(buying, a contract/option, or the same stock in an IRA/Roth IRA), acquired-by-purchase,
basis V00049/V00064, holding period V00021/V00065, spouse, IRA ruling V00089/V00090.
Matching ORDER between several loss and replacement shares is not in the supplied rules; the
convention used is ASSUMPTIONS T1-9.

Design for a working engine (user decision 13 Nov): common cases are computed; rare ones use a
documented simple rule instead of refusing. The sale becomes `pending` only when something is
genuinely missing: the rules are unavailable, a replacement lot's basis is unknown, or a caller
who asserted explicit coverage left the window uncovered. With no coverage assertion the events
supplied are ASSUMED to be the complete record (ASSUMPTIONS T1-10).

Replacement candidates:
  * lots/purchases/reinvestments acquired within the window by a covered owner/account;
  * purchases made in a tax-advantaged account (IRA/Roth IRA): the loss is disallowed and, per
    the IRA ruling, nothing is added to any basis;
  * units still held after the sale from a lot bought within the previous 30 days (the same-lot
    remainder), which receive the basis addition after the sale (T1-15).
Gift, inheritance and unknown-origin lots are not purchases and never count (T1-12).
"""
from __future__ import annotations
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from .lot_ledger import ORDINARY_ACQUISITIONS, ZERO, parse_date

WASH_RULES = ('L-B0025-V00047', 'L-B0025-V00049', 'L-B0025-V00056', 'L-B0025-V00058', 'L-B0025-V00064',
              'L-B0025-V00065', 'L-B0025-V00021')
WINDOW_DAYS = 30
BLOCKING = ('wash_sale_rules_unavailable', 'wash_sale_replacement_basis_unknown')


def check_coverage(coverage: Any) -> tuple[dict[str, Any] | None, list[str]]:
    """An EXPLICIT coverage assertion must be complete; None means 'not supplied' (default assumption)."""
    if coverage is None:
        return None, []
    need = ('asserted_by', 'owner_ids', 'account_ids', 'complete_from', 'complete_through', 'tax_advantaged_purchases_checked')
    if not isinstance(coverage, dict) or any(k not in coverage for k in need) or not coverage.get('asserted_by'):
        return None, ['wash_sale_coverage_incomplete']
    try:
        cov = {'owner_ids': set(coverage['owner_ids']), 'account_ids': set(coverage['account_ids']),
               'complete_from': parse_date(coverage['complete_from'], 'complete_from'),
               'complete_through': parse_date(coverage['complete_through'], 'complete_through'),
               'tax_advantaged_checked': coverage['tax_advantaged_purchases_checked'] is True}
    except Exception:
        return None, ['wash_sale_coverage_incomplete']
    return cov, []


def _take(used: list[tuple[Decimal, Decimal]], lo: Decimal, hi: Decimal, need: Decimal) -> Decimal:
    """Mark the EARLIEST free units of [lo, hi) of a lot as matched, up to `need`; returns the amount taken.
    `used` holds the already-matched unit intervals of that lot (shares of a lot are used in order, each once)."""
    free, cur = [], lo
    for a, b in sorted(used):
        if b <= cur:
            continue
        if a >= hi:
            break
        if a > cur:
            free.append((cur, min(a, hi)))
        cur = max(cur, b)
        if cur >= hi:
            break
    if cur < hi:
        free.append((cur, hi))
    taken = ZERO
    for a, b in free:
        step = min(b - a, need - taken)
        if step > 0:
            used.append((a, a + step))
            taken += step
        if taken == need:
            break
    return taken


def analyze(sales: list[dict[str, Any]], acquisitions: list[dict[str, Any]], ctx: dict[str, Any], rule_provider: Any) -> dict[str, Any]:
    groups = ctx.get('identity_groups') or {}
    ident = lambda a: groups.get(a, a)
    explicit = ctx.get('wash_sale_coverage')
    cov, cov_reasons = check_coverage(explicit)
    assumed = explicit is None
    rules_ok = rule_provider is not None and all(rule_provider.find(fact_id=f) for f in WASH_RULES)
    acq_by_lot = {a['lot_id']: a for a in acquisitions}
    by_group: dict[str, list[dict[str, Any]]] = defaultdict(list)       # acquisitions per identity group, sorted by date
    for a in sorted(acquisitions, key=lambda a: (a['acquisition_date'], a['lot_id'])):
        by_group[ident(a['asset_id'])].append(a)
    group_dates = {g: [a['acquisition_date'] for a in lst] for g, lst in by_group.items()}
    matched: dict[str, list[tuple[Decimal, Decimal]]] = defaultdict(list)
    matches: list[dict[str, Any]] = []
    matched_sales: set[str] = set()
    status: dict[str, dict[str, Any]] = {}
    pending: list[dict[str, Any]] = []
    for s in sorted(sales, key=lambda x: (x['effective_date'], x['_seq'], x['_index'])):
        losses = [a for a in s['lot_allocations'] if a['gain'] < 0]
        if not losses:
            status[s['event_id']] = {'status': 'not_applicable_no_loss', 'reasons': []}
            continue
        d0, d1 = s['effective_date'] - timedelta(days=WINDOW_DAYS), s['effective_date'] + timedelta(days=WINDOW_DAYS)
        reasons = list(cov_reasons)
        if not rules_ok:
            reasons.append('wash_sale_rules_unavailable')
        if cov is not None:
            if s['owner_id'] not in cov['owner_ids'] or s['account_id'] not in cov['account_ids']:
                reasons.append('wash_sale_coverage_excludes_sale_owner_or_account')
            if cov['complete_from'] > d0 or cov['complete_through'] < d1:
                reasons.append('wash_sale_window_not_fully_covered')
            if not cov['tax_advantaged_checked']:
                reasons.append('wash_sale_tax_advantaged_purchases_unchecked')
        owners = cov['owner_ids'] if cov else None          # None = every owner in the batch (assumed coverage)
        accts = cov['account_ids'] if cov else None
        own = {a['lot_id'] for a in s['lot_allocations']}   # shares sold in this sale are never their own replacement
        g = ident(s['asset_id'])
        window = by_group[g][bisect_left(group_dates[g], d0):bisect_right(group_dates[g], d1)] if g in by_group else []
        cands = [dict(a, kind='tax_advantaged' if a.get('tax_advantaged') else 'lot') for a in window
                 if a['lot_id'] not in own and (owners is None or a['owner_id'] in owners) and (accts is None or a['account_id'] in accts)]
        for a in s['lot_allocations']:        # same-lot remainder: units still held from a lot bought within the window
            lot_acq = acq_by_lot.get(a['lot_id'])
            if lot_acq and d0 <= lot_acq['acquisition_date'] <= s['effective_date'] and a['units_remaining_after'] > 0 \
                    and not any(c['lot_id'] == a['lot_id'] for c in cands):
                cands.append(dict(lot_acq, units=a['units_remaining_after'], kind='remainder'))
        cands = [c for c in cands if c['how_acquired'] in ORDINARY_ACQUISITIONS]     # only purchases count 
        for c in cands:
            if c['kind'] != 'tax_advantaged' and not c['basis_known']:
                reasons.append('wash_sale_replacement_basis_unknown')
        reasons = sorted(set(reasons))
        if not any(r in BLOCKING for r in reasons):
            for a in losses:
                need, loss = a['units'], -a['gain']
                for c in sorted(cands, key=lambda c: (c['acquisition_date'], c['lot_id'])):
                    acq_units = acq_by_lot[c['lot_id']]['units']
                    # a lot bought earlier: every unit counts; the same-lot remainder: only units still held after the sale (T1-15/T1-16)
                    lo = acq_units - c['units'] if c['kind'] == 'remainder' else ZERO
                    m = _take(matched[c['lot_id']], lo, acq_units, need)
                    if m <= 0:
                        continue
                    matches.append({'sale_event_id': s['event_id'], 'source_lot_id': a['lot_id'], 'replacement_lot_id': c['lot_id'],
                                    'kind': c['kind'], 'units': m, 'disallowed_loss': loss * m / a['units'],
                                    'source_holding_start': a['holding_start']})
                    matched_sales.add(s['event_id'])
                    need -= m
                    if need == 0:
                        break
        if reasons:
            status[s['event_id']] = {'status': 'pending', 'reasons': reasons}
            pending.append({'sale_event_id': s['event_id'], 'window_start': d0, 'window_end': d1, 'reasons': reasons})
        else:
            status[s['event_id']] = {'status': 'final_adjusted' if s['event_id'] in matched_sales else 'final_no_wash', 'reasons': []}
    adjust: dict[str, dict[str, Any]] = {}
    post_sale: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    by_rep: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in matches:
        if m['kind'] == 'remainder':
            post_sale[m['sale_event_id']][m['replacement_lot_id']] += m['disallowed_loss']
        elif m['kind'] == 'lot':
            by_rep[m['replacement_lot_id']].append(m)
    for lot_id, ms in by_rep.items():
        acq = acq_by_lot[lot_id]
        starts = {m['source_holding_start'] for m in ms}
        entry: dict[str, Any] = {'basis': sum((m['disallowed_loss'] for m in ms), ZERO), 'holding_start': None, 'holding_flag': None}
        if sum((m['units'] for m in ms), ZERO) == acq['units'] and len(starts) == 1:
            entry['holding_start'] = min(next(iter(starts)), acq['acquisition_date'])
        else:
            entry['holding_flag'] = 'wash_sale_partial_or_mixed_holding_tacking_unsupported'
        adjust[lot_id] = entry
    return {'matches': matches, 'adjust': adjust, 'post_sale': {k: dict(v) for k, v in post_sale.items()}, 'status': status,
            'pending_windows': pending, 'coverage_basis': 'assumed_complete' if assumed else 'caller_asserted'}
