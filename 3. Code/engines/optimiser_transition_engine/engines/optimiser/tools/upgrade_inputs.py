"""TEST TOOL (not part of the optengine library): upgrade a generator  household (persona 0.6.0, CI before the 15 Nov
2026 additions) to the FINAL schemas (persona 0.9.0, CI_FINAL), so  can be tested before the updated generator exists.

python tools/upgrade_inputs.py <household_folder> <out_folder> [--fixture plan_fee_qof_indexed]

Fills ONLY the fields the new schemas require, with the documented "none" values (PERSONAS_FINAL PARAMETERS.md last
column: 0 for money and counts, false for the disability flag; null where the schema allows "unknown"), and writes
UPGRADE_LOG.json listing every filled path. Everything filled is SYNTHETIC test data. Validates the result against both new
schemas and the new rules.py; exit 1 if anything fails.
--fixture plan_fee_qof_indexed additionally sets, on purpose (SYNTHETIC): a known plan fee on the first employer-plan
account (0.5% a year), a QOF flag on the first taxable fund holding, and turns the first fixed annuity into an indexed one,
so the new code paths run (generated CIs leave every new field empty).
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT.parents[1]
PERSONA_SCHEMA = DATA / "PERSONAS_FINAL" / "PERSONAS_FINAL" / "schema" / "persona.schema.json"
CI_SCHEMA = DATA / "CI_FINAL" / "CI_FINAL" / "schema" / "ci.schema.json"
RULES = DATA / "CI_FINAL" / "CI_FINAL" / "validators" / "rules.py"
PLAN_TYPES = ("plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental")
ANNUITY_NEW = {"annuitant": None, "income_start_age": None, "annual_income_amount": None, "payout_option": None,
               "period_certain_years": None, "survivor_percent": None, "income_cola": {"kind": None, "fixed_rate": None},
               "rider_rollup_rate": None, "rider_rollup_end_age": None, "payout_rate_by_age": [],
               "guaranteed_minimum_crediting_rate": None, "premium_bonus_rate": None, "indexed_terms": None}


def _setdefault(d: dict, key: str, value, path: str, log: list):
    if key not in d:
        d[key] = copy.deepcopy(value)
        log.append(f"{path}/{key} = {json.dumps(value)}")


def upgrade_persona(p: dict, log: list) -> dict:
    p = copy.deepcopy(p)
    if p.get("schema_version") != "0.9.0":
        log.append(f"/schema_version {p.get('schema_version')!r} -> '0.9.0'")
        p["schema_version"] = "0.9.0"
    hh = p["household"]
    for who in ("primary", "spouse"):
        q = hh.get(who)
        if not q:
            continue
        _setdefault(q, "aotc_years_claimed", 0, f"/household/{who}", log)
        _setdefault(q, "disabled_for_state_purposes", False, f"/household/{who}", log)
        _setdefault(q, "service_connected_disability_rating", None, f"/household/{who}", log)
        c = q.setdefault("contributions", {})
        _setdefault(c, "health_fsa", 0, f"/household/{who}/contributions", log)
        _setdefault(c, "trump_account", 0, f"/household/{who}/contributions", log)
    for i, d in enumerate(hh.get("dependents") or []):
        _setdefault(d, "aotc_years_claimed", 0, f"/household/dependents/{i}", log)
    _setdefault(hh, "other_state_residence_facts", [], "/household", log)
    _setdefault(p.setdefault("tax_inputs", {}), "adoption_expenses", 0, "/tax_inputs", log)
    _setdefault(p["wealth"], "annual_rent_paid", None, "/wealth", log)
    return p


def upgrade_ci(ci: dict, log: list) -> dict:
    ci = copy.deepcopy(ci)
    for i, a in enumerate(ci["accounts"]):
        _setdefault(a, "plan_fee", {"annual_amount": None, "rate": None}, f"/accounts/{i}", log)
        ann = (a.get("account_facts") or {}).get("annuity")
        if ann is not None:
            for k, v in ANNUITY_NEW.items():
                _setdefault(ann, k, v, f"/accounts/{i}/account_facts/annuity", log)
        for j, h in enumerate(a["holdings"]):
            _setdefault(h.setdefault("tax_flags", {}), "qof", {"flag": None, "deferred_gain": None, "investment_date": None},
                        f"/accounts/{i}/holdings/{j}/tax_flags", log)
    return ci


def fixture_plan_fee_qof_indexed(ci: dict, log: list) -> dict:
    ci = copy.deepcopy(ci)
    plan = next((a for a in ci["accounts"] if a["account_type"] in PLAN_TYPES), None)
    if plan:
        plan["plan_fee"] = {"annual_amount": None, "rate": 0.005}
        log.append(f"FIXTURE (SYNTHETIC) {plan['account_id']} plan_fee rate 0.005")
    for a in ci["accounts"]:
        if a["tax_bucket"] != "taxable":
            continue
        h = next((h for h in a["holdings"] if h["product_type"] in ("etf", "mutual_fund")), None)
        if h:
            h["tax_flags"]["qof"] = {"flag": True, "deferred_gain": 10000.0, "investment_date": "2024-03-01"}
            log.append(f"FIXTURE (SYNTHETIC) {h['holding_id']} qof flag true, deferred gain 10,000")
            break
    for a in ci["accounts"]:
        ann = (a.get("account_facts") or {}).get("annuity")
        h = next((h for h in a["holdings"] if h["product_type"] == "fixed_annuity"), None)
        if ann is not None and h is not None:
            ann["annuity_type"] = "fixed_indexed"
            ann["indexed_terms"] = {"index_name": None, "crediting_term_years": None, "cap": None, "participation_rate": None,
                                    "spread": None, "buffer": None, "floor": None, "return_basis": "not_modelled",
                                    "return_modelled_from_data": False}
            log.append(f"FIXTURE (SYNTHETIC) {h['holding_id']} annuity_type fixed -> fixed_indexed (index terms unknown)")
            break
    ci.setdefault("provenance", []).append({"field": "/accounts", "source_type": "synthetic", "confidence": "low",
                                            "source": "optengine test fixture",
                                            "note": "V1.1 fixture: plan fee, QOF flag and an indexed annuity set on purpose"})
    return ci


def _rules():
    spec = importlib.util.spec_from_file_location("ci_rules_final", RULES)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("out")
    ap.add_argument("--fixture", choices=["plan_fee_qof_indexed"], default=None)
    a = ap.parse_args()
    src, out = Path(a.folder), Path(a.out)
    pf, cf = next(src.glob("persona_*.json")), next(src.glob("current_investment_*.json"))
    log = []
    p = upgrade_persona(json.loads(pf.read_text(encoding="utf-8")), log)
    ci = upgrade_ci(json.loads(cf.read_text(encoding="utf-8")), log)
    if a.fixture:
        ci = fixture_plan_fee_qof_indexed(ci, log)
    errs = [f"persona {'/'.join(map(str, e.path))}: {e.message[:120]}"
            for e in Draft202012Validator(json.loads(PERSONA_SCHEMA.read_text(encoding="utf-8"))).iter_errors(p)]
    errs += [f"CI {'/'.join(map(str, e.path))}: {e.message[:120]}"
             for e in Draft202012Validator(json.loads(CI_SCHEMA.read_text(encoding="utf-8"))).iter_errors(ci)]
    if not errs:
        errs += [f"rules.py: {x}" for x in _rules().check(ci, p)]
    out.mkdir(parents=True, exist_ok=True)
    (out / pf.name).write_text(json.dumps(p, indent=1), encoding="utf-8")
    (out / cf.name).write_text(json.dumps(ci, indent=1), encoding="utf-8")
    (out / "UPGRADE_LOG.json").write_text(json.dumps({"source": src.name, "tool": "tools/upgrade_inputs.py (test only)",
                                                      "synthetic": True, "filled": log, "problems": errs}, indent=1),
                                          encoding="utf-8")
    print(f"{src.name} -> {out.name}: {len(log)} fields filled, {len(errs)} problems" + ("".join(f"\n  {e}" for e in errs[:8])))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
