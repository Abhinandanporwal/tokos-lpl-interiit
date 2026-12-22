"""Shared internal interfaces. External contracts remain the supplied Markdown schemas."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

D = Decimal
ZERO = D('0')

def money(value: Decimal) -> str:
    """USD, cents, half-up for presentation only; arithmetic is unrounded Decimal."""
    return str(value.quantize(D('.01'), rounding=ROUND_HALF_UP))

@dataclass
class Issue:
    code: str
    path: str
    message: str
    status: str = 'needs_input'
    source: str = ''

@dataclass
class Component:
    status: str = 'unsupported'
    values: dict[str, Any] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)
    assumptions: list[dict[str, Any]] = field(default_factory=list)

@dataclass
class Context:
    persona: dict[str, Any]
    portfolio: dict[str, Any]
    policy: Any
    validation: Component = field(default_factory=Component)
    realizations: Component = field(default_factory=Component)
    income: Component = field(default_factory=Component)

_PLAIN = frozenset((str, int, float, bool, type(None)))


def serialize(value: Any) -> Any:
    """ (3 Dec 2026): the same result as before, faster. The exact builtin types need none of the four checks below (they are not a Decimal, a dataclass, a dict or list subclass):
    plain values are returned at once, exact dicts, lists and tuples are walked without them; everything else (Decimal, dataclasses, subclasses) takes the original checks."""
    t = type(value)
    if t in _PLAIN:
        return value
    if t is dict:
        return {k: (v if type(v) in _PLAIN else serialize(v)) for k, v in value.items()}
    if t is list or t is tuple:
        return [(v if type(v) in _PLAIN else serialize(v)) for v in value]
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, '__dataclass_fields__'):
        return serialize(asdict(value))
    if isinstance(value, dict):
        return {k: serialize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serialize(v) for v in value]
    return value
