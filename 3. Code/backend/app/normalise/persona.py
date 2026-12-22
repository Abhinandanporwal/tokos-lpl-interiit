"""Expand the form's answers into a persona schema 0.13.0 record.

The frontend emits 13 of the 22 required roots and about 17 of 216 leaves --
which is the right design for a form, not a defect. `docs/PERSONA_FIELDS.md`
in the web project states the contract plainly: the form's job is to collect
what the client knows, write null for the rest, and list those pointers in
`unknown_fields`.

The complication is that the persona schema marks roughly 150 leaves
*non-nullable*, so "write null for the rest" is not literally available. Those
leaves get a typed stand-in (false, 0, "") and every one is published in
`unknown_fields`, which keeps the honesty where the schema can carry it.

The leaves the form does collect are supplied for real, and we refuse to build
a record without them rather than let a zero masquerade as an answer.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

from .skeleton import skeleton

SCHEMA_PATH = Path(__file__).resolve().parent.parent.parent / "reference" / "persona.schema.json"
_SCHEMA: dict | None = None


def schema() -> dict:
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return _SCHEMA


class PersonaIncomplete(ValueError):
    """The form did not give us something no default can stand in for."""


# What the form actually collects -> where it lives in the record. A value of
# None in the draft means the advisor left it blank.
REQUIRED_FROM_FORM = (
    "date_of_birth", "filing_status", "state", "employment_status",
    "annual_gross", "retirement_age", "withdrawal_start_age",
    "income_need", "income_need_basis", "investable_wealth",
    "risk_change", "max_tolerable_loss",
)

FLAGS = (
    "employer_stock", "concentrated_position", "equity_compensation",
    "expected_inheritance", "business_sale_expected", "planned_state_move",
    "dependent_care", "widowed_or_divorced", "phased_retirement",
    "health_driven_early_retirement", "short_life_expectancy",
    "foreign_income_or_assets",
)

# The schema's own conditional rules (persona.schema.json, household.allOf):
#   married_joint          -> spouse is an object
#   single|hoh|qss         -> spouse is null
#   married_separate       -> mfs_facts is an object; anything else -> null
#   hoh|qss                -> dependents has at least one entry
HAS_SPOUSE = {"married_joint", "married_separate"}
NEEDS_DEPENDENT = {"head_of_household", "qualifying_surviving_spouse"}


def _num(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", "").replace("$", ""))
    except ValueError:
        return None


def _withdrawal_rate(draft: dict) -> float:
    """The share of investable wealth withdrawn in the first year.

    The advisor's own figure when they gave one, otherwise need / wealth.
    Raises rather than guessing when neither is available: a rate of 0 means
    the client never spends a penny, which the engine will happily project and
    report as a 100% success.

    The derivation is deliberately crude -- it ignores other income, inflation
    and the gap between retiring and drawing. It is a starting value the
    advisor is expected to correct, not an estimate of anything.
    """
    stated = _num(draft.get("withdrawal_rate"))
    if stated is not None and stated > 0:
        return stated / 100.0 if stated > 1 else stated

    need = _num(draft.get("income_need"))
    wealth = _num(draft.get("investable_wealth"))
    if not need or not wealth:
        raise PersonaIncomplete(
            "a withdrawal rate is needed: give one, or give both the annual "
            "spending need and the investable wealth so it can be derived")
    return round(need / wealth, 6)


def build_persona(draft: dict, *, persona_id: str | None = None,
                  valuation_date: str | None = None) -> dict:
    """`draft` is the frontend's flat all-strings Draft (src/lib/store.ts)."""
    missing = [k for k in REQUIRED_FROM_FORM if not str(draft.get(k) or "").strip()]
    if missing:
        raise PersonaIncomplete(f"the form left these unanswered: {', '.join(missing)}")

    vdate = valuation_date or date.today().isoformat()
    filing = draft["filing_status"]

    given: dict[str, Any] = {
        # 0.12.0, not 0.13.0. The vendored schema accepts either, but the
        # optimiser validates against the schema inside its DATA package, and
        # the 2026-11-15 packages pin `const: "0.12.0"`. 0.13.0 only adds
        # optional fields (stated net profit, QBI, rental detail) that this
        # form does not collect, so nothing is lost by declaring the older one.
        "/schema_version": "0.12.0",
        # WEB-39. Python's hash() is salted per process, so the same client
        # got a different id after every restart -- a run could not be
        # repeated by id and no cached result survived a restart.
        "/persona_id": persona_id or ("P_" + hashlib.sha256(
            json.dumps(draft, sort_keys=True, default=str).encode()
        ).hexdigest()[:10].upper()),
        "/label": "advisor entry",
        "/origin": "curated",
        "/generation/tier": "hand_specified",
        "/valuation_date": vdate,
        "/tax_year": int(vdate[:4]),

        "/household/filing_status": filing,
        "/household/state": draft["state"],
        "/household/primary/date_of_birth": draft["date_of_birth"],
        "/household/primary/retirement_age": _num(draft["retirement_age"]),
        "/household/primary/employment_status": draft["employment_status"],
        "/household/primary/earned_income/annual_gross": _num(draft["annual_gross"]),

        # No horizon_age: 0.12.0 removed it because the client cannot know how
        # long they will live. The engine applies a stated convention instead
        # (INTEGRATED D-001: age 100, then the later of that, life expectancy
        # and 90). Sending it back would be rejected -- `retirement` is
        # additionalProperties: false.
        "/retirement/withdrawal_start_age": _num(draft["withdrawal_start_age"]),
        "/retirement/income_need/annual_amount": _num(draft["income_need"]),
        "/retirement/income_need/basis": draft["income_need_basis"],

        # WEB-01. Without this the schema's typed default made it 0, the
        # retirement engine withdrew nothing for the client's whole life
        # (engine.py: yearly amount = withdrawal_rate x balance -- it reports
        # income_need but does not spend to it), and every portfolio came back
        # at 100% success. A projection where nobody spends anything is not a
        # projection.
        #
        # Derived from the two figures the form already collects, and shown on
        # the form so the advisor can see and change it. Deriving it silently
        # here would hide the arithmetic from the person answerable for it.
        "/retirement/withdrawal_rate": _withdrawal_rate(draft),

        # WEB-02. The skeleton's typed defaults made these 0 and 62 for every
        # client, including anyone who had told us otherwise on an upload.
        **({"/household/primary/social_security/annual_benefit_at_claim_age":
            _num(draft.get("social_security"))}
           if _num(draft.get("social_security")) is not None else {}),
        **({"/household/primary/social_security/claim_age":
            _num(draft.get("ss_claim_age"))}
           if _num(draft.get("ss_claim_age")) is not None else {}),

        "/wealth/investable_wealth": _num(draft["investable_wealth"]),

        "/risk/change_vs_current": draft["risk_change"],
        # The form asks for a percentage; the schema wants a fraction. The
        # frontend does the same division at src/lib/store.ts:198.
        "/risk/max_tolerable_loss": (_num(draft["max_tolerable_loss"]) or 0.0) / 100,

    }

    # The one field the form deliberately lets the advisor leave blank
    # (src/lib/store.ts:92 "blank means unknown"). The schema types it as a
    # plain number, so a blank cannot be written as null -- it becomes a
    # recorded stand-in like any other leaf we had to invent.
    cash = _num(draft.get("cash_for_taxes"))
    if cash is not None:
        given["/liquidity/cash_available_for_taxes"] = cash

    for flag in FLAGS:
        given[f"/flags/{flag}"] = flag in (draft.get("flags") or [])

    # A spouse block for a single filer would be a fabricated person, and the
    # schema forbids it outright for single / head of household / qualifying
    # surviving spouse.
    if filing not in HAS_SPOUSE:
        given["/household/spouse"] = None
    else:
        # A married filer needs a spouse block, and the spouse's date of birth
        # is a non-nullable string -- so the skeleton's stand-in for "not
        # collected" is "", which passes the schema and then breaks the first
        # engine that parses it. Use the primary's date instead: it is a real
        # date, it is recorded below as an assumption, and it is the least
        # distorting guess when nothing is known. The form should ask for it.
        given["/household/spouse/date_of_birth"] = (
            draft.get("spouse_date_of_birth") or draft["date_of_birth"])
    if filing != "married_separate":
        given["/household/mfs_facts"] = None

    assumed: list[str] = []
    if filing in HAS_SPOUSE and not draft.get("spouse_date_of_birth"):
        assumed.append("/household/spouse/date_of_birth")
    doc = skeleton(schema(), schema(), given, "", assumed)

    # Head of household and qualifying surviving spouse both require at least
    # one dependant. The form does not collect dependants, so we stand one up
    # and say so -- the alternative is a record the schema rejects outright.
    if filing in NEEDS_DEPENDENT and not doc["household"]["dependents"]:
        item = schema()["properties"]["household"]["properties"]["dependents"]["items"]
        doc["household"]["dependents"] = [skeleton(item, schema(), {}, "/household/dependents/0", assumed)]
        assumed.append("/household/dependents/0")

    doc["unknown_fields"] = sorted(set(assumed))
    return doc
