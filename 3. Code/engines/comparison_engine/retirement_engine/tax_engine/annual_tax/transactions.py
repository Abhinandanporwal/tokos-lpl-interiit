"""Event ledger entry point (Person 1, Deliveries A, B and C).

process_events(opening_state, events, run_context, rule_provider=None) -> EventBatchResult

Events: purchase, sale (FIFO only), distribution (taxable account, optional reinvestment), and the account
events ira_distribution, roth_distribution, annuity_withdrawal, annuity_surrender, annuity_exchange, annuity_payment.
Pure and deterministic: inputs are deep-copied and never mutated. Malformed input is refused atomically
(nothing posted). An UNSUPPORTED event (missing rules, an IRA-account distribution, return of capital) is fail-soft:
that event gets an `unsupported` record and the rest of the batch still runs.

Two passes for wash sales. Pass 1 runs the ledger without wash-sale effects. Lot allocation never depends on
basis, so wash_sales.analyze can match losses to replacement acquisitions on pass-1 facts; pass 2 reruns the
ledger with the resulting basis and holding-period adjustments and must allocate identically.
Known limitation: the analysis is not repeated on pass 2, so a loss that exists only because of an earlier wash-sale basis
adjustment is not checked for its own wash sale (manual_test/FINDINGS.md; an iterate-until-settled fix was tried and rejected).

Local TEAM-V1 shapes until Person 3 publishes canonical types. See docs/team1/event_mapping.md.
"""
from __future__ import annotations
import copy
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from typing import Any
from .core import Issue
from . import annuity, retirement, wash_sales
from .rule_cache import for_batch
from .distributions import parse_distribution, post_distribution
from .lot_ledger import (LedgerError, LotState, ZERO, candidates, execute_sale, holding_term, lot_from_dict, lot_to_dict,
                         parse_date, reject_unknown_keys, require_text, select_fifo, to_decimal)

INTERFACE_VERSION = 'team1-v1.2'
LEDGER_EVENTS = ('purchase', 'sale', 'distribution')
ACCOUNT_EVENTS = ('ira_distribution', 'roth_distribution', 'annuity_withdrawal', 'annuity_surrender', 'annuity_exchange', 'annuity_payment')
SUPPORTED_EVENTS = LEDGER_EVENTS + ACCOUNT_EVENTS
PRECISION = 60          # wide working precision: conservation of units/basis stays exact; rounding is not applied here
COMMON = {'event_id', 'event_type', 'owner_id', 'account_id', 'effective_date', 'sequence', 'provenance', 'note'}
EXTRA = {'purchase': {'asset_id', 'units', 'lot_id', 'gross_amount', 'eligible_cost', 'tax_bucket'},
         'sale': {'asset_id', 'units', 'gross_proceeds', 'eligible_selling_cost'},
         'distribution': {'asset_id', 'tax_bucket', 'components', 'reinvestment'}}


@dataclass
class EventBatchResult:
    status: str                                   # processed | invalid | needs_input | unsupported
    realized_sales: list[dict[str, Any]] = field(default_factory=list)
    remaining_lots: list[LotState] | None = None  # None = unavailable (opening state unusable), never "holds nothing"
    characterized_income: list[dict[str, Any]] = field(default_factory=list)
    cash_flows: list[dict[str, Any]] = field(default_factory=list)
    account_states: list[dict[str, Any]] = field(default_factory=list)
    pending_windows: list[dict[str, Any]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    coverage: dict[str, Any] = field(default_factory=dict)
    run_context: dict[str, Any] = field(default_factory=dict)
    wash_sale_coverage_basis: str = 'not_evaluated'
    unresolved: list[dict[str, Any]] = field(default_factory=list)   # record-level unsupported items (a term or income that could not be stated)
    finality: str = 'provisional'                 # final only when processed with nothing pending, unsupported or unresolved

    def to_dict(self) -> dict[str, Any]:
        def conv(v):
            if isinstance(v, Decimal): return str(v)
            if hasattr(v, 'isoformat'): return v.isoformat()
            if isinstance(v, dict): return {k: conv(x) for k, x in v.items()}
            if isinstance(v, (list, tuple, set)): return [conv(x) for x in v]
            return v
        return {'interface_version': INTERFACE_VERSION, 'status': self.status, 'finality': self.finality,
                'wash_sale_coverage_basis': self.wash_sale_coverage_basis, 'unresolved': conv(self.unresolved), 'realized_sales': conv(self.realized_sales),
                'remaining_lots': None if self.remaining_lots is None else [lot_to_dict(l) for l in self.remaining_lots],
                'characterized_income': conv(self.characterized_income), 'cash_flows': conv(self.cash_flows),
                'account_states': conv(self.account_states), 'pending_windows': conv(self.pending_windows),
                'issues': [vars(i).copy() for i in self.issues], 'coverage': conv(self.coverage), 'run_context': conv(self.run_context)}


def _parse_event(ev: Any, index: int) -> dict[str, Any]:
    where = f'events/{index}'
    if not isinstance(ev, dict):
        raise LedgerError('invalid_event', f'{where} must be an object', path=where)
    if 'lot_selection' in ev:
        raise LedgerError('specific_identification_not_supported',
            f'{where}: specific identification / lot selection is not supported; sales use FIFO only (ASSUMPTIONS T1-2)', 'unsupported', f'{where}/lot_selection')
    kind = ev.get('event_type')
    if kind not in SUPPORTED_EVENTS:
        raise LedgerError('unsupported_event_type', f'{where}: event_type {kind!r} is not supported ({", ".join(SUPPORTED_EVENTS)})', 'unsupported', where)
    p = {'event_id': require_text(ev, 'event_id', where), 'event_type': kind, 'owner_id': require_text(ev, 'owner_id', where),
         'account_id': require_text(ev, 'account_id', where), 'asset_id': None,
         'effective_date': parse_date(ev.get('effective_date'), f'{where}/effective_date'), 'index': index}
    seq = ev.get('sequence')
    if seq is not None and (isinstance(seq, bool) or not isinstance(seq, int)):
        raise LedgerError('invalid_sequence', f'{where}/sequence must be an integer', path=f'{where}/sequence')
    p['sequence'] = seq
    if kind in LEDGER_EVENTS:
        reject_unknown_keys(ev, COMMON | EXTRA[kind], where)
        p['asset_id'] = require_text(ev, 'asset_id', where)
    if kind in ('purchase', 'sale'):
        p['units'] = to_decimal(ev.get('units'), f'{where}/units')
        if p['units'] <= 0:
            raise LedgerError('invalid_quantity', f'{where}: units must be positive', path=f'{where}/units')
        amount_key, cost_key = ('gross_amount', 'eligible_cost') if kind == 'purchase' else ('gross_proceeds', 'eligible_selling_cost')
        p['amount'] = to_decimal(ev.get(amount_key), f'{where}/{amount_key}')
        p['cost'] = to_decimal(ev.get(cost_key, 0), f'{where}/{cost_key}')
        if p['amount'] < 0 or p['cost'] < 0:
            raise LedgerError('invalid_amount', f'{where}: amounts and costs cannot be negative', path=where)
        if kind == 'purchase':
            p['lot_id'] = require_text(ev, 'lot_id', where)
            p['tax_bucket'] = ev.get('tax_bucket', 'taxable')
            if p['tax_bucket'] not in ('taxable', 'tax_advantaged'):
                raise LedgerError('invalid_event', f'{where}/tax_bucket must be taxable or tax_advantaged', path=f'{where}/tax_bucket')
    elif kind == 'distribution':
        try:
            p['dist'], p['dist_issue'] = parse_distribution(ev, where), None
        except LedgerError as e:
            if e.status != 'unsupported':      # malformed input stays atomic; an unsupported kind of distribution is fail-soft
                raise
            p['dist'], p['dist_issue'] = None, e
    elif kind == 'ira_distribution':
        p['ira'] = retirement.parse_ira(ev, where)
    elif kind == 'roth_distribution':
        p['roth'] = retirement.parse_roth(ev, where)
    else:
        p['ann'] = annuity.parse_annuity(ev, where)
    return p


def _order(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """Order = (effective_date, sequence if given, input position). Same-day events keep their input order unless a
    `sequence` says otherwise (ASSUMPTIONS T1-25). Returns the ordered events and info notes for same-day sale groups."""
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for e in events:
        groups.setdefault((e['owner_id'], e['account_id'], e['asset_id'], e['effective_date']), []).append(e)
    notes = []
    for key, grp in groups.items():
        if len(grp) > 1 and any(e['event_type'] == 'sale' for e in grp):
            seqs = [e['sequence'] for e in grp]
            if any(s is None for s in seqs) or len(set(seqs)) != len(seqs):
                notes.append((f"events/{grp[0]['event_id']}", f"Same-day events for {key[1]}/{key[2]} on {key[3]} include a sale and were processed in input order: {[e['event_id'] for e in grp]}"))
    return sorted(events, key=lambda e: (e['effective_date'], e['sequence'] if e['sequence'] is not None else 0, e['index'])), notes


def _with_adjust(lot: LotState, adj: dict[str, Any] | None) -> LotState:
    if not adj:
        return lot
    basis = None if lot.basis is None else lot.basis + adj['basis']
    return LotState(lot.lot_id, lot.owner_id, lot.account_id, lot.asset_id, lot.units, basis, lot.acquisition_date,
                    lot.how_acquired, lot.provenance, adj['holding_start'] or lot.holding_start, adj['holding_flag'] or lot.holding_flag)


def _bump_basis(lot: LotState, amount: Decimal) -> LotState:
    return LotState(lot.lot_id, lot.owner_id, lot.account_id, lot.asset_id, lot.units, None if lot.basis is None else lot.basis + amount,
                    lot.acquisition_date, lot.how_acquired, lot.provenance, lot.holding_start, lot.holding_flag)


def _acq(lot: LotState, tax_advantaged: bool = False) -> dict[str, Any]:
    return {'lot_id': lot.lot_id, 'owner_id': lot.owner_id, 'account_id': lot.account_id, 'asset_id': lot.asset_id,
            'acquisition_date': lot.acquisition_date, 'units': lot.units, 'how_acquired': lot.how_acquired,
            'basis_known': lot.basis is not None, 'tax_advantaged': tax_advantaged}


def _run(opening: dict[str, LotState], ordered: list[dict[str, Any]], adjust: dict[str, Any], post_sale: dict[str, dict[str, Decimal]],
         rule_provider: Any, law_year: int | None) -> dict[str, Any]:
    lots = {k: _with_adjust(l, adjust.get(k)) for k, l in opening.items()}
    index: dict[tuple[str, str, str], set[str]] = {}
    for l in lots.values():
        index.setdefault((l.owner_id, l.account_id, l.asset_id), set()).add(l.lot_id)
    out: dict[str, Any] = {'sales': [], 'income': [], 'cash': [], 'states': [], 'issues': [], 'acquisitions': [_acq(l) for l in opening.values()]}
    used_lot_ids = set(opening)
    ira_years: set[tuple[str, int]] = set()

    def add_lot(lot: LotState, where: str) -> None:
        if lot.lot_id in used_lot_ids:
            raise LedgerError('duplicate_lot_id', f'lot_id {lot.lot_id} already exists', path=where)
        used_lot_ids.add(lot.lot_id)
        lots[lot.lot_id] = _with_adjust(lot, adjust.get(lot.lot_id))
        index.setdefault((lot.owner_id, lot.account_id, lot.asset_id), set()).add(lot.lot_id)
        out['acquisitions'].append(_acq(lot))

    p = None
    try:
        for p in ordered:
            where = f"events/{p['index']}"
            kind = p['event_type']
            meta = {'event_id': p['event_id'], 'owner_id': p['owner_id'], 'account_id': p['account_id'], 'period': p['effective_date'].year,
                    'effective_date': p['effective_date']}
            if kind == 'purchase':
                lot = LotState(p['lot_id'], p['owner_id'], p['account_id'], p['asset_id'], p['units'], p['amount'] + p['cost'],
                               p['effective_date'], 'purchase', (p['event_id'],))
                if p['tax_bucket'] == 'tax_advantaged':       # IRA/Roth IRA purchase: a wash-sale trigger only, no taxable lot
                    if lot.lot_id in used_lot_ids:
                        raise LedgerError('duplicate_lot_id', f'lot_id {lot.lot_id} already exists', path=f'{where}/lot_id')
                    used_lot_ids.add(lot.lot_id)
                    out['acquisitions'].append(_acq(lot, True))
                else:
                    add_lot(lot, f'{where}/lot_id')
            elif kind == 'distribution' and p['dist'] is None:
                e = p['dist_issue']
                out['income'].append({**meta, 'asset_id': p['asset_id'], 'event_type': 'distribution', 'amount': None, 'income_inclusion_amount': None,
                                      'inclusion_status': 'unsupported', 'reason': e.code})
                out['issues'].append(Issue(e.code, e.path or where, e.message, 'unsupported'))
            elif kind == 'distribution':
                inc, cash = post_distribution(p['dist'], p['event_id'], p['owner_id'], p['account_id'], p['asset_id'], p['effective_date'], rule_provider)
                out['income'].extend(inc)
                out['cash'].append(cash)
                r = p['dist']['reinvestment']
                if r:
                    add_lot(LotState(r['lot_id'], p['owner_id'], p['account_id'], p['asset_id'], r['units'], r['amount'], p['effective_date'],
                                     'reinvested_dividends', (p['event_id'],)), f'{where}/reinvestment/lot_id')
            elif kind == 'sale':
                cands = candidates(lots, index, p['owner_id'], p['account_id'], p['asset_id'], p['effective_date'])
                if not cands:
                    raise LedgerError('unknown_holding', f"Sale {p['event_id']}: no lots held by this owner/account/asset on or before the sale date", path=where)
                try:
                    picks, notes = select_fifo(cands, p['units'])
                    allocs = execute_sale(lots, picks, p['units'], p['amount'], p['cost'])
                except LedgerError as e:
                    held = sum((c.units for c in cands), ZERO)
                    e.path = e.path or where
                    e.message = (f"event #{p['index']} (event_id={p['event_id']!r}, event_type='sale', date {p['effective_date']}): {e.message}. "
                                 f"Asked to sell {p['units']} of {p['asset_id']} in {p['account_id']}; {held} units held on or before that date in lots {[c.lot_id for c in cands]}")
                    raise
                for a in allocs:
                    if a['lot_id'] not in lots:
                        index[(p['owner_id'], p['account_id'], p['asset_id'])].discard(a['lot_id'])
                for a in allocs:
                    a.update(holding_term(a.pop('_lot'), p['effective_date'], rule_provider, law_year))
                for n in notes:
                    out['issues'].append(Issue(n['code'], where,
                        f"Sale {p['event_id']} ended inside lots with the same acquisition date; units taken pro rata (ASSUMPTIONS T1-4). Detail: {n}", 'info'))
                for lot_id, amt in post_sale.get(p['event_id'], {}).items():      # same-lot remainder receives the disallowed loss after the sale
                    if lot_id in lots:
                        lots[lot_id] = _bump_basis(lots[lot_id], amt)
                out['sales'].append({'event_id': p['event_id'], 'owner_id': p['owner_id'], 'account_id': p['account_id'], 'asset_id': p['asset_id'],
                    'effective_date': p['effective_date'], 'period': p['effective_date'].year, 'units': p['units'], 'gross_proceeds': p['amount'],
                    'selling_costs': p['cost'], 'net_proceeds': p['amount'] - p['cost'],
                    'allocated_basis': sum((a['allocated_basis'] for a in allocs), ZERO), 'gain': sum((a['gain'] for a in allocs), ZERO),
                    'lot_selection_method': 'fifo_default', 'lot_allocations': allocs, 'provenance': [p['event_id']],
                    '_seq': p['sequence'] if p['sequence'] is not None else 0, '_index': p['index']})
            else:
                if kind == 'ira_distribution':
                    key = (p['owner_id'], meta['period'])
                    if key in ira_years:
                        raise LedgerError('duplicate_aggregate', f"Second ira_distribution for owner {p['owner_id']} in {meta['period']}: all IRAs and all distributions of a year are one aggregate (L-B0032-V00015/16)", path=where)
                    ira_years.add(key)
                    inc, state, issues = retirement.post_ira(p['ira'], meta, rule_provider, law_year)
                elif kind == 'roth_distribution':
                    inc, state, issues = retirement.post_roth(p['roth'], meta), None, []
                else:
                    inc, state, issues = annuity.post_annuity(kind, p['ann'], meta, rule_provider, law_year)
                out['income'].extend(inc)
                if state:
                    out['states'].append(state)
                out['issues'].extend(Issue(code, where, msg, 'unsupported') for code, msg in issues)
    except LedgerError as e:
        if p is not None and 'event #' not in e.message:
            e.path = e.path or f"events/{p['index']}"
            e.message = f"event #{p['index']} (event_id={p['event_id']!r}, event_type={p['event_type']!r}, date {p['effective_date']}): {e.message}"
        raise
    out['lots'] = lots
    return out


def process_events(opening_state: dict[str, Any], events: list[dict[str, Any]], run_context: dict[str, Any],
                   rule_provider: Any = None) -> EventBatchResult:
    rule_provider = for_batch(rule_provider)      # one memo per batch, never shared (annual_tax/rule_cache.py)
    opening = copy.deepcopy(opening_state)
    events = copy.deepcopy(list(events))
    ctx = copy.deepcopy(run_context) if isinstance(run_context, dict) else {}
    opening_lots: dict[str, LotState] | None = None
    result = EventBatchResult('invalid', run_context=ctx, coverage={
        'events_received': len(events), 'events_posted': 0, 'event_ids_posted': [],
        'completeness': {'status': 'unknown', 'asserted_by': None,
                         'note': 'No coverage assertion was supplied for events; an empty event list does not prove nothing happened.'}})
    try:
        with localcontext() as c:
            c.prec = PRECISION
            lots: dict[str, LotState] = {}
            for i, rec in enumerate(opening.get('lots', [])):
                lot = lot_from_dict(rec, f'opening_state/lots/{i}')
                if lot.lot_id in lots:
                    raise LedgerError('duplicate_lot_id', f'Duplicate lot_id {lot.lot_id} in opening state', path=f'opening_state/lots/{i}')
                lots[lot.lot_id] = lot
            opening_lots = lots
            parsed, seen = [], set()
            for i, ev in enumerate(events):
                try:
                    p = _parse_event(ev, i)
                except LedgerError as e:
                    d = ev if isinstance(ev, dict) else {}
                    e.message = f"event #{i} (event_id={d.get('event_id')!r}, event_type={d.get('event_type')!r}): {e.message}"
                    raise
                if p['event_id'] in seen:
                    raise LedgerError('duplicate_event_id', f"event_id {p['event_id']} appears more than once; it is not double-posted", path=f'events/{i}/event_id')
                seen.add(p['event_id'])
                parsed.append(p)
            ordered, order_notes = _order(parsed)
            law_year = ctx.get('law_year')
            first = _run(opening_lots, ordered, {}, {}, rule_provider, law_year)
            wash = wash_sales.analyze(first['sales'], first['acquisitions'], ctx, rule_provider)
            final = first
            if wash['adjust'] or wash['post_sale']:
                final = _run(opening_lots, ordered, wash['adjust'], wash['post_sale'], rule_provider, law_year)
                same = [(s['event_id'], [(a['lot_id'], a['units']) for a in s['lot_allocations']]) for s in first['sales']] == \
                       [(s['event_id'], [(a['lot_id'], a['units']) for a in s['lot_allocations']]) for s in final['sales']]
                if not same:
                    raise LedgerError('internal_allocation_mismatch', 'Pass 2 allocated lots differently from pass 1; refusing to return results')
            links: dict[tuple[str, str], list[dict[str, Any]]] = {}
            ta_notes: set[str] = set()
            for m in wash['matches']:
                links.setdefault((m['sale_event_id'], m['source_lot_id']), []).append(
                    {'replacement_lot_id': m['replacement_lot_id'], 'replacement_kind': m['kind'], 'units': m['units'], 'disallowed_loss': m['disallowed_loss']})
                if m['kind'] == 'tax_advantaged':
                    ta_notes.add(m['sale_event_id'])
            for s in final['sales']:
                total_dis = ZERO
                for a in s['lot_allocations']:
                    ls = links.get((s['event_id'], a['lot_id']), [])
                    dis = sum((l['disallowed_loss'] for l in ls), ZERO)
                    a['wash_sale_links'], a['disallowed_loss'], a['adjusted_gain'] = ls, dis, a['gain'] + dis
                    total_dis += dis
                st = wash['status'][s['event_id']]
                s['disallowed_loss'], s['adjusted_gain'] = total_dis, s['gain'] + total_dis
                s['wash_sale_status'], s['wash_sale_pending_reasons'] = st['status'], st['reasons']
                del s['_seq'], s['_index']
            issues = list(final['issues']) + [Issue('same_day_input_order', path, msg, 'info') for path, msg in order_notes]
            for sid in sorted(ta_notes):
                issues.append(Issue('wash_sale_loss_not_recoverable_in_tax_advantaged_account', f'events/{sid}',
                    'Part of the loss is disallowed because the replacement was bought in an IRA/Roth IRA (L-B0025-V00062/V00089/V00090). Nothing is added to any basis.', 'info'))
            for lot_id, adj in sorted(wash['adjust'].items()):
                if adj['holding_flag']:
                    issues.append(Issue('wash_sale_partial_replacement_approximation', f'lots/{lot_id}',
                        f'Replacement lot {lot_id} is only partly matched or has mixed loss sources: its basis adjustment is spread over the whole lot and its holding period is reported unsupported (ASSUMPTIONS T1-11).', 'info'))
            for w in wash['pending_windows']:
                issues.append(Issue('wash_sale_pending', f"events/{w['sale_event_id']}",
                    f"Sale {w['sale_event_id']} has a loss whose wash-sale window {w['window_start']} to {w['window_end']} cannot be closed: {', '.join(w['reasons'])}. The loss is not final.", 'pending'))
            unresolved = [{'kind': 'holding_term', 'event_id': s['event_id'], 'lot_id': a['lot_id'], 'reason': a['term_reason']}
                          for s in final['sales'] for a in s['lot_allocations'] if a['term_status'] == 'unsupported']
            unresolved += [{'kind': 'income_record', 'event_id': r['event_id'], 'reason': r.get('reason') or 'term unsupported'}
                           for r in final['income'] if r.get('inclusion_status') == 'unsupported' or r.get('term_status') == 'unsupported']
            result.unresolved = unresolved
            result.status = 'processed'
            result.realized_sales = final['sales']
            result.remaining_lots = sorted(final['lots'].values(), key=lambda l: l.lot_id)
            result.characterized_income = final['income']
            result.cash_flows = final['cash']
            result.account_states = final['states']
            result.pending_windows = wash['pending_windows']
            result.issues = issues
            result.wash_sale_coverage_basis = wash['coverage_basis']
            result.finality = 'provisional' if (wash['pending_windows'] or unresolved or any(i.status == 'unsupported' for i in issues)) else 'final'
            result.coverage['events_posted'] = len(parsed)
            result.coverage['event_ids_posted'] = [p['event_id'] for p in ordered]
    except LedgerError as e:
        result.status = e.status
        verb = 'Batch rejected' if e.status == 'invalid' else 'Batch not processed'
        result.issues = [Issue(e.code, e.path, f"{verb}; nothing was posted and the opening lots are unchanged. Reason [{e.code}] at {e.path or 'batch'}: {e.message}", e.status)]
        result.realized_sales, result.characterized_income, result.cash_flows, result.account_states, result.pending_windows = [], [], [], [], []
        result.remaining_lots = None if opening_lots is None else sorted(opening_lots.values(), key=lambda l: l.lot_id)
        result.finality = 'provisional'
    return result
