"""TEAM-V1 shared interface: canonical shapes, checks and the aggregation rule. Owner: Person 3.

This is an internal seam between the event stage (Person 1), the tax stage (Person 2) and the orchestration (Person 3).
It does not change the public AnnualTaxEngine.calculate(...) signature. Nothing here does tax arithmetic except adding
already-computed component amounts. Rules kept everywhere:
  * a missing amount is None and never becomes zero;
  * a total exists only when every requested scope has a usable amount;
  * health amounts are reported beside the income-tax total, never added to it;
  * checks return issue lists instead of raising, so a bad input is reported rather than guessed.
"""
from __future__ import annotations

from decimal import Decimal, DecimalException
from typing import Any, Callable, Protocol, TypedDict

INTERFACE_VERSION = 'team-v1'
# Person 1's event stage reports its own version string; these are the ones this contract accepts.
COMPATIBLE_EVENT_VERSIONS = ('team1-v1.2',)
COMPONENT_STATUSES = ('complete', 'provisional', 'needs_input', 'unsupported')
_RANK = {name: i for i, name in enumerate(COMPONENT_STATUSES)}
BATCH_STATUSES = ('processed', 'invalid', 'needs_input', 'unsupported')
BATCH_KEYS = ('interface_version', 'status', 'finality', 'realized_sales', 'remaining_lots', 'characterized_income',
              'cash_flows', 'account_states', 'pending_windows', 'issues', 'coverage', 'run_context')


class RunContext(TypedDict, total=False):
    event_year: int            # year the events happened
    law_year: int              # year whose law is applied (a historic event can use current law)
    dollar_basis: str          # for example 'nominal_usd'
    policy_id: str             # immutable identity of the selected policy
    supported_scope: list[str]  # scopes this run may total, for example ['federal']
    interface_version: str


class Event(TypedDict, total=False):
    event_id: str
    owner_id: str
    account_id: str
    asset_id: str
    event_type: str
    effective_date: str        # ISO date
    sequence: int              # explicit order where it matters


class LotState(TypedDict, total=False):
    lot_id: str
    owner_id: str
    account_id: str
    asset_id: str
    units: str
    basis: str
    acquisition_date: str


class CharacterizedIncome(TypedDict, total=False):
    event_id: str
    owner_id: str
    period: int
    character: str
    amount: str | None                 # cash or reported amount
    income_inclusion_amount: str | None  # what enters income; distinct from cash flow and basis movement


class EventBatchResult(TypedDict, total=False):
    status: str
    finality: str
    realized_sales: list[dict[str, Any]]
    remaining_lots: list[LotState] | None
    characterized_income: list[CharacterizedIncome]
    pending_windows: list[dict[str, Any]]
    issues: list[dict[str, Any]]
    coverage: dict[str, Any]


class TaxComponent(TypedDict, total=False):
    scope: str                 # 'federal', 'state', 'local'
    status: str                # one of COMPONENT_STATUSES
    amount: str | None
    issues: list[Any]
    policy_id: str | None


class TaxResult(TypedDict, total=False):
    schema_version: str
    status: str
    total: str | None
    scope: list[str]
    components: list[TaxComponent]
    health: dict[str, Any] | None      # reported separately, never in the total
    issues: list[dict[str, Any]]


class PolicyProvider(Protocol):
    def find(self, **filters: Any) -> list[dict[str, Any]]: ...


EventProcessor = Callable[[dict, list, dict, Any], Any]
TaxCalculator = Callable[[dict, dict, dict, Any], list]


def issue(code: str, message: str, *, blocking: bool = True, path: str = '') -> dict[str, Any]:
    return {'code': code, 'message': message, 'blocking': blocking, 'path': path}


def _is_int(value: Any) -> bool:
    return type(value) is int


def make_run_context(event_year: int, policy_id: str, *, law_year: int | None = None, dollar_basis: str = 'nominal_usd',
                     supported_scope: tuple[str, ...] | list[str] = ('federal',), **extra: Any) -> RunContext:
    """Build a full TEAM-V1 run context in one place. `law_year` defaults to the event year; extra keys (for example the
    ledger's `wash_sale_coverage`) are carried unchanged. Pass the result to validate_run_context before use."""
    return {'event_year': event_year, 'law_year': event_year if law_year is None else law_year, 'dollar_basis': dollar_basis,
            'policy_id': policy_id, 'supported_scope': list(supported_scope), 'interface_version': INTERFACE_VERSION, **extra}


def validate_run_context(ctx: Any) -> list[dict[str, Any]]:
    """Issues for a TEAM-V1 run context; empty when it is usable."""
    if not isinstance(ctx, dict):
        return [issue('run_context_invalid', 'run_context must be an object')]
    out = []
    for key in ('event_year', 'law_year'):
        if not _is_int(ctx.get(key)):
            out.append(issue('run_context_field', f'{key} must be an integer year', path=key))
    for key in ('dollar_basis', 'policy_id'):
        value = ctx.get(key)
        if not isinstance(value, str) or not value.strip():
            out.append(issue('run_context_field', f'{key} must be a non-empty string', path=key))
    scope = ctx.get('supported_scope')
    if not isinstance(scope, list) or not scope or any(not isinstance(s, str) or not s for s in scope) or len(set(scope)) != len(scope):
        out.append(issue('run_context_field', 'supported_scope must be a non-empty list of unique scope names', path='supported_scope'))
    if ctx.get('interface_version') != INTERFACE_VERSION:
        out.append(issue('interface_version_mismatch', f"interface_version must be {INTERFACE_VERSION!r}, got {ctx.get('interface_version')!r}",
                         path='interface_version'))
    return out


def validate_event_batch(batch: Any) -> list[dict[str, Any]]:
    """Issues for an event-stage result (the dict form). Empty when it has every required part and a known version."""
    if not isinstance(batch, dict):
        return [issue('batch_invalid', 'the event result must be an object')]
    out = [issue('batch_field_missing', f'event result is missing {k!r}', path=k) for k in BATCH_KEYS if k not in batch]
    if out:
        return out
    if batch['interface_version'] not in COMPATIBLE_EVENT_VERSIONS:
        out.append(issue('event_version_unknown', f"event interface {batch['interface_version']!r} is not one of {COMPATIBLE_EVENT_VERSIONS}",
                         path='interface_version'))
    if batch['status'] not in BATCH_STATUSES:
        out.append(issue('batch_status_unknown', f"status {batch['status']!r} is not one of {BATCH_STATUSES}", path='status'))
    if batch['finality'] not in ('final', 'provisional'):
        out.append(issue('batch_finality_unknown', f"finality {batch['finality']!r} must be final or provisional", path='finality'))
    return out


def _amount(value: Any) -> tuple[Decimal | None, bool]:
    """(Decimal or None, ok). None is a legitimate 'unavailable'; floats, bools and junk are not ok."""
    if value is None:
        return None, True
    if isinstance(value, bool) or isinstance(value, float) or not isinstance(value, (str, int, Decimal)):
        return None, False
    try:
        number = Decimal(value)
    except (DecimalException, ValueError):
        return None, False
    return (number, True) if number.is_finite() else (None, False)


def _plain(number: Decimal) -> str:
    text = format(number, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def aggregate_tax(components: list[TaxComponent], requested_scopes: list[str], health: dict[str, Any] | None = None) -> TaxResult:
    """Combine component amounts into a requested total, or into null.

    A total exists only if every requested scope has exactly one component with a usable amount and a status of complete or
    provisional. Otherwise total is None, the status is the worst one found, and every supplied component is still returned.
    The status is complete only when every requested component is complete. Health is returned beside the total, never in it.
    """
    issues: list[dict[str, Any]] = []
    by_scope: dict[str, list[TaxComponent]] = {}
    for comp in components:
        by_scope.setdefault(comp.get('scope', ''), []).append(comp)
    worst = 'complete'
    amounts: list[Decimal] = []
    usable = True
    for scope in requested_scopes:
        found = by_scope.get(scope, [])
        if not found:
            issues.append(issue('component_missing', f'no component for requested scope {scope!r}', path=scope))
            worst, usable = max(worst, 'needs_input', key=_RANK.get), False
            continue
        if len(found) > 1:
            issues.append(issue('component_duplicate', f'{len(found)} components for scope {scope!r}', path=scope))
            worst, usable = max(worst, 'needs_input', key=_RANK.get), False
            continue
        comp = found[0]
        status = comp.get('status')
        if status not in COMPONENT_STATUSES:
            issues.append(issue('component_status_unknown', f'scope {scope!r} has status {status!r}', path=scope))
            worst, usable = max(worst, 'needs_input', key=_RANK.get), False
            continue
        worst = max(worst, status, key=_RANK.get)
        number, ok = _amount(comp.get('amount'))
        if not ok:
            issues.append(issue('component_amount_invalid', f'scope {scope!r} amount must be an exact decimal string, integer or null', path=scope))
            worst, usable = max(worst, 'needs_input', key=_RANK.get), False
        elif number is None or status in ('needs_input', 'unsupported'):
            usable = False
        else:
            amounts.append(number)
    total = _plain(sum(amounts, Decimal(0))) if usable and requested_scopes else None
    if not requested_scopes:
        issues.append(issue('no_scope_requested', 'requested_scopes is empty, so there is nothing to total'))
        worst = 'needs_input'
    status = worst if total is not None else max(worst, 'needs_input', key=_RANK.get)     # no total means at least needs_input
    return {'schema_version': 'tax_result_team_v1', 'status': status,
            'total': total, 'scope': list(requested_scopes), 'components': [dict(c) for c in components],
            'health': dict(health) if health is not None else None, 'issues': issues}


def component_from_annual_federal(result: dict[str, Any]) -> TaxComponent:
    """Map Person 2's annual federal result to a federal TaxComponent.

    The calculator never emits a final federal total (`federal_total` is None by design), so the bounded figure is used with
    the calculator's own status, which is provisional when it is usable.
    """
    return {'scope': 'federal', 'status': result.get('status', 'needs_input'), 'amount': result.get('bounded_federal_tax'),
            'issues': list(result.get('issues') or []), 'policy_id': result.get('policy_id')}


def run_pipeline(processor: EventProcessor, calculator: TaxCalculator, opening_state: dict, events: list, run_context: dict,
                 tax_inputs: dict, policy: Any, requested_scopes: list[str] | None = None) -> dict[str, Any]:
    """Wire the stages together: check context, run events, check the batch, calculate, aggregate, report finality.

    `processor` and `calculator` are passed in, so tests can use stand-ins and the real stages can be plugged in later.
    The calculator is never called when the context or the event result is unusable.
    """
    base = {'interface_version': INTERFACE_VERSION, 'policy_id': run_context.get('policy_id') if isinstance(run_context, dict) else None}
    issues = validate_run_context(run_context)
    if issues:
        return {**base, 'status': 'needs_input', 'final': False, 'tax': None, 'event_status': None, 'issues': issues}
    scopes = requested_scopes if requested_scopes is not None else list(run_context['supported_scope'])
    outside = [s for s in scopes if s not in run_context['supported_scope']]
    if outside:
        return {**base, 'status': 'unsupported', 'final': False, 'tax': None, 'event_status': None,
                'issues': [issue('scope_not_supported', f'scope(s) {outside} are outside the run context supported_scope')]}
    raw = processor(opening_state, events, run_context, policy)
    batch = raw.to_dict() if hasattr(raw, 'to_dict') else raw
    problems = validate_event_batch(batch)
    if problems or batch['status'] != 'processed':
        reason = problems or [issue('event_batch_not_processed', f"the event stage returned {batch['status']!r}; no tax was calculated")]
        return {**base, 'status': 'needs_input', 'final': False, 'tax': None,
                'event_status': batch.get('status') if isinstance(batch, dict) else None, 'issues': reason}
    components = calculator(batch, tax_inputs, run_context, policy)
    tax = aggregate_tax(components, scopes, tax_inputs.get('health') if isinstance(tax_inputs, dict) else None)
    final = batch['finality'] == 'final' and not batch['pending_windows'] and tax['status'] == 'complete'
    status = tax['status'] if tax['status'] != 'complete' or final else 'provisional'
    return {**base, 'status': status, 'final': final, 'tax': tax, 'event_status': batch['status'],
            'issues': list(batch['issues']) + tax['issues']}
