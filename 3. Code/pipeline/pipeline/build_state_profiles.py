"""Build `state_profiles.json`: one small record per state (51 jurisdictions) of what the tax engine assumes for that state, so that a client's output file can show ONLY its own state (, 2 Dec 2026).

    python pipeline/build_state_profiles.py --tax-data <tax_engine_V14>/annual_tax/state_tax/data --out pipeline/state_profiles.json

Nothing is invented: every field is copied from the tax engine's own data files (state_income_tax_2026.json, state_retirement_rules_2026.json, state_senior_rules_2026.json, state_social_security_rules_2026.json);
the sha256 of each file is stored so the snapshot can be checked against the engine version it came from. The "unverified" list of each state is kept whole; the display step keeps the entries that concern
the client's filing status."""
import argparse
import hashlib
import json
from pathlib import Path

FILES = {
    "income": "state_income_tax_2026.json",
    "retirement": "state_retirement_rules_2026.json",
    "senior": "state_senior_rules_2026.json",
    "social_security": "state_social_security_rules_2026.json",
}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load(d: Path, key: str):
    return json.loads((d / FILES[key]).read_text(encoding="utf-8"))


def retirement_summary(r) -> dict | None:
    if not r:
        return None
    layers = []
    for ly in r.get("layers") or []:
        layers.append({"id": ly.get("id"), "covers": ly.get("covers"), "amount": ly.get("amount"), "pct": ly.get("pct"), "min_age": ly.get("min_age")})
    return {"status": r.get("status"), "layers": layers}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tax-data", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    d = Path(a.tax_data)
    inc, ret, sen, ss = (load(d, k) for k in ("income", "retirement", "senior", "social_security"))
    states = {}
    recs = inc["states"].values() if isinstance(inc["states"], dict) else inc["states"]
    for r in recs:
        s = r["state"]
        states[s] = {
            "state": s, "tax_year": r.get("tax_year"), "has_individual_income_tax": r.get("has_individual_income_tax"), "structure": r.get("structure"),
            "starting_point": r.get("starting_point"), "evidence_status": r.get("evidence_status"), "local_income_tax_applies": (r.get("local_income_tax") or {}).get("applies"),
            "unverified": list(r.get("unverified") or []), "notes": r.get("notes"),
            "retirement_income_rule": retirement_summary((ret.get("states") or {}).get(s)),
            "senior_rule": {k: v for k, v in ((sen.get("states") or {}).get(s) or {}).items() if k in ("kind", "effect", "reading")} or None,
            "social_security_rule": {k: v for k, v in ((ss.get("states") or {}).get(s) or {}).items() if k in ("action", "data_codes", "engine_record_fully_exempt")} or None,
        }
    out = {"schema": "lpl_state_profiles", "version": "1", "law_year": inc.get("law_year"), "built_from": {k: {"file": FILES[k], "sha256": sha(d / FILES[k])} for k in FILES}, "states": states}
    Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    print("%d states written to %s" % (len(states), a.out))


if __name__ == "__main__":
    main()
