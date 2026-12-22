"""The CI we build must satisfy the engines' own schema, not our reading of it.

Run: .venv-api/Scripts/python.exe tests/test_ci.py
"""

from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import jsonschema

from app.normalise.ci import build_ci, schema

# Exactly what the browser holds: CiAccount[], money as strings.
ACCOUNTS = [
    {
        "account_id": "A1", "account_type": "taxable_brokerage", "tax_bucket": "taxable",
        "owner": "primary", "scope": "in_scope", "value": "112,200.00",
        "holdings": [
            {
                "holding_id": "A1H0", "holding_name": "Vanguard Total Market",
                "product_type": "etf", "ticker": "VTI", "market_value": "112200.00",
                "lots": [
                    {"lot_id": "A1H0L0", "acquisition_date": "2019-04-02",
                     "how_acquired": "purchase", "units": "400",
                     "market_value": "112200.00", "basis_total": "60000.00",
                     "basis_status": "known"},
                ],
            },
        ],
    },
    {
        "account_id": "A2", "account_type": "traditional_ira", "tax_bucket": "tax_deferred",
        "owner": "primary", "scope": "in_scope", "value": "50000.00",
        "holdings": [
            {
                "holding_id": "A2H0", "holding_name": "Core Bond", "product_type": "mutual_fund",
                "ticker": "AGG", "market_value": "50000.00",
                "lots": [
                    {"lot_id": "A2H0L0", "acquisition_date": None, "how_acquired": None,
                     "units": None, "market_value": "50000.00", "basis_total": None,
                     "basis_status": "not_applicable"},
                ],
            },
        ],
    },
    {
        "account_id": "A3", "account_type": "annuity_nonqualified",
        "tax_bucket": "after_tax_deferred_growth", "owner": "primary", "scope": "in_scope",
        "value": "25000.00",
        "holdings": [
            {
                "holding_id": "A3H0", "holding_name": "Guardian FTA", "product_type": "fixed_annuity",
                "ticker": None, "market_value": "25000.00",
                "lots": [
                    {"lot_id": "A3H0L0", "acquisition_date": "2015-06-01",
                     "how_acquired": "purchase", "units": None, "market_value": "25000.00",
                     "basis_total": "20000.00", "basis_status": "known"},
                ],
            },
        ],
    },
]


def main() -> int:
    doc = build_ci(ACCOUNTS, persona_id="P_TEST", valuation_date="2026-11-17",
                   investable_wealth="187200.00")

    jsonschema.Draft202012Validator(schema()).validate(doc)
    print("PASS  validates against ci.schema.json 0.1.0")

    required = schema()["required"]
    missing = [k for k in required if k not in doc]
    assert not missing, f"missing roots: {missing}"
    print(f"PASS  all {len(required)} required roots present")

    assert doc["total_value"] == 187200.0, doc["total_value"]
    assert doc["value_by_scope"]["in_scope"] == 187200.0
    assert doc["wealth_reconciliation"]["pass"] is True
    print("PASS  totals roll up from the lots and reconcile")

    # The annuity account carries its own facts block and nothing else.
    annuity = next(a for a in doc["accounts"] if a["account_type"] == "annuity_nonqualified")
    assert annuity["account_facts"]["annuity"] is not None
    assert annuity["account_facts"]["retirement"] is None
    taxable = next(a for a in doc["accounts"] if a["account_type"] == "taxable_brokerage")
    assert all(v is None for v in taxable["account_facts"].values())
    print("PASS  account_facts carries exactly the block its type owns")

    assert doc["unknown_fields"] == sorted(set(doc["unknown_fields"]))
    assert any(p["source_type"] == "derived" for p in doc["provenance"])
    print(f"PASS  {len(doc['unknown_fields'])} unknown pointers, "
          f"{len(doc['provenance'])} provenance entries")

    # Determinism is what makes a run cacheable.
    again = build_ci(ACCOUNTS, persona_id="P_TEST", valuation_date="2026-11-17",
                     investable_wealth="187200.00")
    assert again["ci_id"] == doc["ci_id"], "ci_id must be deterministic"
    print(f"PASS  ci_id deterministic ({doc['ci_id']})")

    pathlib.Path("tests/_built_ci.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
