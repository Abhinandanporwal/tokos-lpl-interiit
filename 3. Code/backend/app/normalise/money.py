"""Money crosses three boundaries with three different representations.

    browser  -> server    JSON string   "125000.00"    (the form's medium)
    server   -> engine    JSON number   125000.0       (ci.schema.json says number)
    engine   -> browser   JSON string   "125000.00"    (types.ts: Decimal strings)

They are not a mistake to be unified -- each is correct for its contract. What
would be a mistake is doing arithmetic in float and handing the result back as
if it were exact, so every sum here runs in Decimal and only the final
serialisation picks a representation.

`None` means *not computable* and never zero. `total()` propagates it on
purpose: a total that silently treats an unknown lot as $0 is a lie the
frontend cannot detect.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Iterable

CENT = Decimal("0.01")


def parse(v: str | int | float | None) -> Decimal | None:
    """Read a money value from anything the browser might send.

    Floats are accepted but routed through `str` first: Decimal(0.1) is
    0.1000000000000000055511151231257827, Decimal("0.1") is not.
    """
    if v is None:
        return None
    if isinstance(v, Decimal):
        return v
    s = str(v).strip().replace(",", "").replace("$", "")
    if not s:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def to_schema_number(d: Decimal | None) -> float | None:
    """For a document that goes to an engine: ci.schema.json types money as a
    JSON number, so this is the one place a float is allowed to appear."""
    return None if d is None else float(d.quantize(CENT))


def to_wire(d: Decimal | None) -> str | None:
    """For a response the browser reads: types.ts wants a string."""
    return None if d is None else str(d.quantize(CENT))


def total(values: Iterable[Decimal | None]) -> Decimal | None:
    """Sum, or None if any part is unknown."""
    out = Decimal("0")
    for v in values:
        if v is None:
            return None
        out += v
    return out
