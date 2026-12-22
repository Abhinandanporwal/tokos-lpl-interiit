"""Immutable lot state and pure lot mechanics (Person 1).

Delivery A: purchases, FIFO lot selection, partial sales, basis allocation, conservation.
Delivery B: holding-period term of a lot at sale. (Stock splits were removed: no supplied rule or data, ASSUMPTIONS T1-7.)
No specific identification (user decision 13 Nov 2026), no average-basis election, no ROC.
Nothing here mutates its inputs. See ASSUMPTIONS.md T1-* and docs/team1/SKIPPED_AND_DEFERRED.md.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import groupby
from typing import Any
from .account_events import holding_period   # verified ordinary calendar test (read-only reuse)

D = Decimal
ZERO = D('0')
UNIT_DUST = D('1e-40')     # rounding dust from pro-rata splits (working precision is 60 digits); see select_fifo
HOLDING_RULES = ('L-B0025-V00011', 'L-B0025-V00013', 'L-B0025-V00024')
ORDINARY_ACQUISITIONS = ('purchase', 'reinvested_dividends')
LOT_KEYS = {'lot_id', 'owner_id', 'account_id', 'asset_id', 'units', 'basis', 'acquisition_date',
            'how_acquired', 'provenance', 'holding_start', 'holding_flag'}


class LedgerError(Exception):
    """A refusal with a machine code; the caller turns it into an Issue."""
    def __init__(self, code: str, message: str, status: str = 'invalid', path: str = ''):
        super().__init__(message)
        self.code, self.message, self.status, self.path = code, message, status, path


@dataclass(frozen=True)
class LotState:
    lot_id: str
    owner_id: str
    account_id: str
    asset_id: str
    units: Decimal
    basis: Decimal | None            # adjusted basis of the units still held; None = unknown
    acquisition_date: date
    how_acquired: str = 'unknown'    # never defaulted to 'purchase' (P1-03)
    provenance: tuple[str, ...] = ()
    holding_start: date | None = None   # tacked start (wash sale); None = acquisition_date
    holding_flag: str | None = None     # set when a holding period cannot be stated


def to_decimal(value: Any, name: str) -> Decimal:
    """Finite Decimal from int/str/Decimal. Floats and bools are refused."""
    if isinstance(value, (bool, float)):
        raise LedgerError('invalid_number', f'{name} must be an int, str or Decimal, not {type(value).__name__}', path=name)
    try:
        d = value if isinstance(value, Decimal) else D(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise LedgerError('invalid_number', f'{name} is not a number', path=name)
    if not d.is_finite():
        raise LedgerError('invalid_number', f'{name} must be finite', path=name)
    return d


def parse_date(value: Any, name: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise LedgerError('invalid_date', f'{name} must be an ISO date (YYYY-MM-DD)', path=name)


def require_text(record: dict[str, Any], key: str, where: str) -> str:
    v = record.get(key)
    if not isinstance(v, str) or not v:
        raise LedgerError('missing_field', f'{where}: {key} is required', path=f'{where}/{key}')
    return v


def reject_unknown_keys(record: dict[str, Any], allowed: set[str], where: str) -> None:
    """A misspelt field (for example a fee) must never be silently ignored."""
    extra = sorted(set(record) - allowed)
    if extra:
        raise LedgerError('unknown_field', f'{where}: unrecognised field(s) {extra}', path=where)


def lot_from_dict(record: dict[str, Any], where: str = 'lot') -> LotState:
    reject_unknown_keys(record, LOT_KEYS, where)
    units = to_decimal(record.get('units'), f'{where}/units')
    if units <= 0:
        raise LedgerError('invalid_quantity', f'{where}: units must be positive', path=f'{where}/units')
    raw_basis = record.get('basis')
    basis = None if raw_basis is None else to_decimal(raw_basis, f'{where}/basis')
    if basis is not None and basis < 0:
        raise LedgerError('invalid_amount', f'{where}: basis cannot be negative', path=f'{where}/basis')
    hs = record.get('holding_start')
    flag = record.get('holding_flag')
    if flag is not None and not isinstance(flag, str):
        raise LedgerError('invalid_field', f'{where}/holding_flag must be text or null', path=f'{where}/holding_flag')
    return LotState(
        lot_id=require_text(record, 'lot_id', where), owner_id=require_text(record, 'owner_id', where),
        account_id=require_text(record, 'account_id', where), asset_id=require_text(record, 'asset_id', where),
        units=units, basis=basis, acquisition_date=parse_date(record.get('acquisition_date'), f'{where}/acquisition_date'),
        how_acquired=record.get('how_acquired') or 'unknown', provenance=tuple(record.get('provenance', ())),
        holding_start=None if hs is None else parse_date(hs, f'{where}/holding_start'), holding_flag=flag)


def lot_to_dict(lot: LotState) -> dict[str, Any]:
    return {'lot_id': lot.lot_id, 'owner_id': lot.owner_id, 'account_id': lot.account_id,
            'asset_id': lot.asset_id, 'units': str(lot.units),
            'basis': None if lot.basis is None else str(lot.basis),
            'acquisition_date': lot.acquisition_date.isoformat(), 'how_acquired': lot.how_acquired,
            'holding_start': None if lot.holding_start is None else lot.holding_start.isoformat(),
            'holding_flag': lot.holding_flag, 'provenance': list(lot.provenance)}


def candidates(lots: dict[str, LotState], index: dict[tuple[str, str, str], set[str]], owner_id: str, account_id: str,
               asset_id: str, sale_date: date) -> list[LotState]:
    """Lots a sale may draw from: same owner, account and asset, acquired on/before the sale date (T1-3).
    `index` maps (owner, account, asset) to the lot ids currently held, so a sale does not scan every lot."""
    return [lots[i] for i in index.get((owner_id, account_id, asset_id), ()) if lots[i].acquisition_date <= sale_date]


def select_fifo(cands: list[LotState], units: Decimal) -> tuple[list[tuple[LotState, Decimal]], list[dict[str, Any]]]:
    """FIFO (T1-1). Earliest acquisition date first. If the sale ends inside a group of lots with the
    SAME acquisition date, units are taken pro rata to remaining units (weighted-average basis of the
    group, T1-4). Returns picks and notes."""
    held = sum((l.units for l in cands), ZERO)
    if abs(held - units) <= UNIT_DUST:
        units = held          # selling out the position: pro-rata splits across same-date lots leave rounding dust far below any real quantity
    if held < units:
        raise LedgerError('insufficient_units', 'Sale quantity exceeds units held in the owner/account/asset')
    picks: list[tuple[LotState, Decimal]] = []
    notes: list[dict[str, Any]] = []
    need = units
    ordered = sorted(cands, key=lambda l: (l.acquisition_date, l.lot_id))
    for acquired, grp_iter in groupby(ordered, key=lambda l: l.acquisition_date):
        if need <= 0:
            break
        grp = list(grp_iter)
        total = sum((l.units for l in grp), ZERO)
        if need >= total:
            picks.extend((l, l.units) for l in grp)
            need -= total
            continue
        taken = ZERO
        for i, lot in enumerate(grp):
            take = need - taken if i == len(grp) - 1 else need * lot.units / total
            if take < 0 or take > lot.units:
                raise LedgerError('allocation_rounding', 'Pro-rata allocation left the lot range')
            if take > 0:
                picks.append((lot, take))
                taken += take
        if len(grp) > 1:
            notes.append({'code': 'same_date_lots_prorated', 'acquisition_date': acquired.isoformat(),
                          'lot_ids': [l.lot_id for l in grp], 'how_acquired': sorted({l.how_acquired for l in grp})})
        need = ZERO
    return picks, notes


def holding_term(lot: LotState, sale_date: date, rule_provider: Any, law_year: int | None) -> dict[str, Any]:
    """Short/long term of a lot at a sale date. Only ordinary acquisitions are supported (P1-03):
    gift (donor start unknown), inheritance (section 1014 facts unknown) and unknown acquisitions
    return `unsupported`, never an invented term. Needs the supplied holding-period rules."""
    base = {'holding_start': lot.holding_start or lot.acquisition_date}
    if lot.holding_flag:
        return {**base, 'term': None, 'term_status': 'unsupported', 'term_reason': lot.holding_flag}
    if lot.how_acquired not in ORDINARY_ACQUISITIONS:
        return {**base, 'term': None, 'term_status': 'unsupported',
                'term_reason': f"how_acquired={lot.how_acquired!r}: donor/section 1014/unknown holding-period facts are not supplied"}
    rows = [] if rule_provider is None else [row for fid in HOLDING_RULES for row in rule_provider.find(fact_id=fid)]
    if rule_provider is None or len({r['fact_id'] for r in rows}) < len(HOLDING_RULES):
        return {**base, 'term': None, 'term_status': 'unsupported', 'term_reason': 'holding-period rules unavailable from the rule provider'}
    start = lot.holding_start or lot.acquisition_date
    try:
        term = holding_period(start, sale_date)
    except ValueError:
        return {**base, 'term': None, 'term_status': 'unsupported', 'term_reason': 'sale date precedes holding start'}
    return {**base, 'term': term, 'term_status': 'complete', 'term_reason': 'supplied rules'}


def execute_sale(lots: dict[str, LotState], picks: list[tuple[LotState, Decimal]], units: Decimal,
                 gross_proceeds: Decimal, selling_cost: Decimal) -> list[dict[str, Any]]:
    """Allocate basis and net proceeds per lot. Returns the allocations and UPDATES `lots` IN PLACE: `lots` must be the
    caller's own working map (transactions._run owns it; the opening state is never passed in), which avoids copying every
    lot on every sale.

    gain = (gross proceeds - selling costs) - allocated adjusted basis. Net proceeds are split by
    units sold; the last lot takes the residual so the parts always sum exactly. Remaining basis =
    old basis - allocated basis."""
    net = gross_proceeds - selling_cost
    allocs: list[dict[str, Any]] = []
    spent_net = ZERO
    for i, (lot, take) in enumerate(picks):
        if lot.basis is None:
            raise LedgerError('lot_basis_unknown', f'Basis of lot {lot.lot_id} is unknown; no gain is computed or imputed', 'needs_input')
        basis_part = lot.basis if take == lot.units else lot.basis * take / lot.units
        net_part = net - spent_net if i == len(picks) - 1 else net * take / units
        spent_net += net_part
        left = lot.units - take
        allocs.append({'lot_id': lot.lot_id, 'units': take, 'allocated_basis': basis_part,
                       'net_proceeds': net_part, 'gain': net_part - basis_part,
                       'acquisition_date': lot.acquisition_date, 'how_acquired': lot.how_acquired,
                       'holding_start': lot.holding_start or lot.acquisition_date, 'units_remaining_after': left,
                       '_lot': lot})
        if left == 0:
            del lots[lot.lot_id]
        else:
            lots[lot.lot_id] = LotState(lot.lot_id, lot.owner_id, lot.account_id, lot.asset_id, left,
                                            lot.basis - basis_part, lot.acquisition_date, lot.how_acquired,
                                            lot.provenance, lot.holding_start, lot.holding_flag)
    return allocs

# ---- Person 2 helper API (merged unchanged from branch tax_person2; used by its tests) ----
from dataclasses import replace
from decimal import Context, DecimalException, Inexact, ROUND_HALF_EVEN, Underflow, localcontext


def exact_number(value: Any, name: str, *, positive: bool = False) -> Decimal:
    """Accept only finite Decimal/int values, without converting binary floats."""
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise ValueError(f'{name} must be a finite Decimal or integer')
    number = value if isinstance(value, Decimal) else Decimal(value)
    if not number.is_finite() or number < ZERO or (positive and number == ZERO):
        raise ValueError(f'{name} must be finite and ' + ('positive' if positive else 'nonnegative'))
    return number


def _identity(value: Any, name: str) -> None:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f'{name} must be a nonempty, unpadded string')


def _date(value: Any, name: str) -> None:
    # datetime is a subclass of date; accepting it would create mixed ordering.
    if type(value) is not date:
        raise ValueError(f'{name} must be a calendar date, not a datetime or string')


def arithmetic_context() -> Context:
    """Do not inherit caller rounding, precision, traps or exponent bounds."""
    context = Context(prec=40, rounding=ROUND_HALF_EVEN)
    context.traps[Underflow] = True
    return context


@dataclass(frozen=True)
class Lot:
    lot_id: str
    owner_id: str
    account_id: str
    asset_id: str
    quantity: Decimal
    basis: Decimal
    acquired: date
    acquisition_type: str = 'purchase'

    def __post_init__(self) -> None:
        for name in ('lot_id', 'owner_id', 'account_id', 'asset_id', 'acquisition_type'):
            _identity(getattr(self, name), name)
        _date(self.acquired, 'acquired')
        object.__setattr__(self, 'quantity', exact_number(self.quantity, 'quantity', positive=True))
        object.__setattr__(self, 'basis', exact_number(self.basis, 'basis'))


def sell_lot(lot: Lot, quantity: Decimal, gross_proceeds: Decimal,
             sale_date: date, selling_costs: Decimal = ZERO) -> tuple[Lot | None, dict[str, Any]]:
    """Allocate established basis; return new remaining state and a raw gain.

The gain is before wash adjustments or other special rules. Partial-sale
division uses precision 40 and leaves its remainder in the unsold lot. Selling
the whole remaining lot consumes its entire remaining basis. No cent or return
rounding is introduced. A missing holding_period is not an ordinary/LT default.
"""
    if not isinstance(lot, Lot):
        raise ValueError('lot must be a validated Lot')
    quantity = exact_number(quantity, 'quantity', positive=True)
    gross_proceeds = exact_number(gross_proceeds, 'gross_proceeds')
    selling_costs = exact_number(selling_costs, 'selling_costs')
    _date(sale_date, 'sale_date')
    if sale_date < lot.acquired:
        raise ValueError('sale_date cannot precede acquisition')
    if quantity > lot.quantity:
        raise ValueError('sale quantity exceeds lot quantity')
    if selling_costs > gross_proceeds:
        raise ValueError('selling_costs cannot exceed gross_proceeds in this supported scope')
    try:
        with localcontext(arithmetic_context()):
            full_sale = quantity == lot.quantity
            basis_sold = lot.basis if full_sale else lot.basis * quantity / lot.quantity
            if full_sale:
                remaining = None
            else:
                # A rounded-away quantity would sell units without removing them.
                # Basis division is intentionally rounded; unit subtraction is not.
                with localcontext() as quantity_context:
                    quantity_context.traps[Inexact] = True
                    remaining_quantity = lot.quantity - quantity
                remaining = replace(lot, quantity=remaining_quantity, basis=lot.basis - basis_sold)
            net_proceeds = gross_proceeds - selling_costs
            gain = net_proceeds - basis_sold
    except DecimalException as exc:
        raise ValueError('sale amounts exceed supported Decimal arithmetic range') from exc
    term = (holding_period(lot.acquired, sale_date)
            if lot.acquisition_type in ('purchase', 'reinvested_dividends') else None)
    return remaining, {
        'lot_id': lot.lot_id, 'owner_id': lot.owner_id,
        'account_id': lot.account_id, 'asset_id': lot.asset_id,
        'quantity': quantity, 'sale_date': sale_date,
        'basis_sold': basis_sold, 'gross_proceeds': gross_proceeds,
        'selling_costs': selling_costs, 'net_proceeds': net_proceeds,
        'gain': gain, 'holding_period': term,
    }


def split_lot(lot: Lot, numerator: Decimal, denominator: Decimal) -> Lot:
    """Pure share split with unchanged total basis; excludes cash in lieu."""
    if not isinstance(lot, Lot):
        raise ValueError('lot must be a validated Lot')
    numerator = exact_number(numerator, 'numerator', positive=True)
    denominator = exact_number(denominator, 'denominator', positive=True)
    try:
        with localcontext(arithmetic_context()):
            return replace(lot, quantity=lot.quantity * numerator / denominator)
    except DecimalException as exc:
        raise ValueError('split ratio exceeds supported Decimal arithmetic range') from exc
