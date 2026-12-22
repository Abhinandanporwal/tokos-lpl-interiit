"""The persona we build must satisfy persona.schema.json 0.12.0.

Run: .venv-api/Scripts/python.exe tests/test_persona.py
"""

from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import jsonschema

from app.normalise.persona import PersonaIncomplete, build_persona, schema

# The frontend's Draft, verbatim in shape: flat, all strings.
DRAFT = {
    "date_of_birth": "1968-03-14",
    "filing_status": "single",
    "state": "TX",
    "employment_status": "employee",
    "annual_gross": "140000",
    "retirement_age": "65",
    "horizon_age": "92",
    "withdrawal_start_age": "66",
    "income_need": "72000",
    "income_need_basis": "after_tax",
    "investable_wealth": "187200",
    "risk_change": "same",
    "max_tolerable_loss": "18",
    "cash_for_taxes": "",
    "flags": ["employer_stock", "concentrated_position"],
}


def main() -> int:
    doc = build_persona(DRAFT, persona_id="P_TEST", valuation_date="2026-11-17")

    jsonschema.Draft202012Validator(schema()).validate(doc)
    print("PASS  validates against persona.schema.json 0.12.0")

    required = schema()["required"]
    assert not [k for k in required if k not in doc]
    print(f"PASS  all {len(required)} required roots present")

    # The answers the advisor actually gave must survive intact.
    assert doc["household"]["state"] == "TX"
    assert doc["household"]["primary"]["date_of_birth"] == "1968-03-14"
    assert doc["household"]["primary"]["earned_income"]["annual_gross"] == 140000.0
    # WEB-51/WEB-13. Persona 0.12.0 removed horizon_age and `retirement` is
    # additionalProperties:false, so sending it back would be rejected. The
    # withdrawal rate is what the engine actually spends against (WEB-01).
    assert "horizon_age" not in doc["retirement"]
    assert doc["retirement"]["withdrawal_rate"] > 0
    assert doc["wealth"]["investable_wealth"] == 187200.0
    print("PASS  collected answers survive unchanged")

    # Percentage in the form, fraction in the record.
    assert doc["risk"]["max_tolerable_loss"] == 0.18, doc["risk"]["max_tolerable_loss"]
    print("PASS  max_tolerable_loss converted 18 -> 0.18")

    assert doc["flags"]["employer_stock"] is True
    assert doc["flags"]["short_life_expectancy"] is False
    print("PASS  flags set from the form, unset flags are false")

    # A single filer gets no fabricated spouse.
    assert doc["household"]["spouse"] is None
    print("PASS  no spouse block for a single filer")

    # Everything we stood in for is published, including the blank cash field.
    uf = doc["unknown_fields"]
    assert uf == sorted(set(uf))
    assert "/liquidity/cash_available_for_taxes" in uf
    assert "/household/state" not in uf, "a real answer must not be listed as unknown"
    print(f"PASS  {len(uf)} assumed leaves published in unknown_fields")

    # A married filer does get one.
    married = build_persona({**DRAFT, "filing_status": "married_joint"},
                            persona_id="P_M", valuation_date="2026-11-17")
    jsonschema.Draft202012Validator(schema()).validate(married)
    assert married["household"]["spouse"] is not None
    print("PASS  married filer gets a spouse block, still valid")

    # Refuse rather than invent.
    try:
        build_persona({**DRAFT, "state": ""})
    except PersonaIncomplete as e:
        print(f"PASS  refuses an incomplete form ({e})")
    else:
        raise AssertionError("should have refused a blank state")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
