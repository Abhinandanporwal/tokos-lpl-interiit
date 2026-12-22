"""Checks of the  state Social Security subtraction (RE-159).  Run from inside the engine folder, on the cluster (it needs no argument besides the mode); prints ONE JSON line.

    python tools/state_ss_check.py smoke                       where the federal result keeps the taxable Social Security figure; the keys the state calculator returns
    python tools/state_ss_check.py sweep                       all 51 jurisdictions x single / married joint: Social Security subtracted or not, and why
    python tools/state_ss_check.py cases CASE SEED MODE [ROWS]  a projection of a test case; MODE = off | subtract (settings.state_social_security); writes the rows to ROWS (json)
    python tools/state_ss_check.py hand                        Oregon and Illinois worked by hand from the state records (own arithmetic, the parameters read from the engine's state dataset)
"""
import copy
import hashlib
import json
import os
import pathlib
import sys
import time
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import retirement                                  # noqa: E402
from retirement import engine as E                 # noqa: E402
from retirement import tax_real                    # noqa: E402


def canon(x):
    return json.dumps(x, sort_keys=True, default=str, separators=(",", ":"))


def facts(year=2027, ss=52000.0, **over):
    f = {"year": year, "wages": 0.0, "pre_tax_contributions": 0.0, "interest": 3000.0, "ordinary_dividends": 2000.0, "qualified_dividends": 4000.0, "other_income_taxable": 0.0,
         "tax_deferred_withdrawals_taxable": 20000.0, "roth_withdrawals_taxable": 0.0, "annuity_income_taxable": 0.0, "excluded_wealth_withdrawals": 0.0, "social_security": ss,
         "tax_exempt_interest": 0.0, "short_term_gain": 0.0, "long_term_gain": 3000.0, "capital_gain_distributions": 0.0, "carry_short_loss": 0.0, "carry_long_loss": 0.0,
         "early_events": [], "self_employment_profit": 0.0, "price_level": 1.0}
    f.update(over)
    return f


def case(name):
    d = ROOT / "test_cases" / name
    return E.load_json(d / "persona.json"), E.load_json(d / "ci.json")


def rt_for(persona, state_ss):
    return tax_real.RealTax(persona, E.load_settings({"tax_part": "real", "last_age": 100, "state_social_security": state_ss}))


def capture(rt):
    """record (state, attested, annual, out) of every call of the state pipeline"""
    calls, orig = [], rt._state.calculate_state

    def spy(engine, group, filing, annual, attested=None):
        out = orig(engine, group, filing, annual, attested)
        calls.append({"group": group, "attested": attested, "annual": annual, "out": out})
        return out
    rt._state.calculate_state = spy
    return calls, orig


def smoke():
    persona, _ = case("case_1_single_retiree")
    rt = rt_for(persona, "subtract")
    calls, _ = capture(rt)
    r = rt._compute(facts())
    c = calls[0]
    ann = c["annual"]
    ss = ann.get("social_security")
    out = {"mode": "smoke", "federal_return_top_keys": sorted(ann), "social_security_key_present": isinstance(ss, dict),
           "social_security_keys": sorted(ss) if isinstance(ss, dict) else None, "taxable_benefits": str(ss.get("taxable_benefits")) if isinstance(ss, dict) else None,
           "taxable_benefits_type": type(ss.get("taxable_benefits")).__name__ if isinstance(ss, dict) else None,
           "calculation_keys": sorted(ann.get("calculation") or {}), "agi": str((ann.get("calculation") or {}).get("adjusted_gross_income")),
           "attested": c["attested"], "state_out_keys": sorted(c["out"]), "state_status": c["out"].get("status"), "state_income_tax": str(c["out"].get("income_tax")),
           "before_state_adjustments": c["out"].get("before_state_adjustments"), "issues": c["out"].get("issues"),
           "detail_keys": sorted((c["out"].get("detail") or {})), "detail_subtractions": str((c["out"].get("detail") or {}).get("subtractions")),
           "detail_state_agi": {k: str(v) for k, v in (c["out"].get("detail") or {}).items() if "agi" in k or "base" in k or "taxable" in k or "starting" in k or "deduction" in k},
           "result_detail": r["detail"], "state_tax": r["state_tax"], "notes": sorted(rt.notes)}
    # the same persona without the subtraction, and the state records of Oregon and Illinois (parameter names for the hand check)
    rt0 = rt_for(persona, "off")
    out["state_tax_off"] = rt0._compute(facts())["state_tax"]
    recs = rt.engine.state_rules()
    out["state_rules_type"] = type(recs).__name__
    out["rule_attrs_OR"] = sorted(a for a in dir(recs.rules["OR"]) if not a.startswith("_"))[:40]
    print(json.dumps(out, default=str))


def persona_from(path_or_none, default_case):
    """a persona file given on the command line (--single FILE / --mfj FILE), else the engine's own test case"""
    if path_or_none:
        return E.load_json(path_or_none)
    return case(default_case)[0]


def sweep(single_file=None, mfj_file=None):
    p1 = persona_from(single_file, "case_1_single_retiree")
    p2 = persona_from(mfj_file, "case_2_working_couple")
    states = sorted(rt_for(p1, "off").engine.state_rules().rules)
    rows = []
    for label, persona, f_ss in (("single", p1, facts(ss=52000.0)), ("mfj", p2, facts(ss=60000.0, tax_deferred_withdrawals_taxable=40000.0))):
        off, on = rt_for(persona, "off"), rt_for(persona, "subtract")
        calls_on, _ = capture(on)
        for st in states:
            rec = {"state": st, "filing": off.filing}
            try:
                for x in (off, on):
                    x.persona["household"]["state"] = st
                a = off._compute(f_ss)
                b = on._compute(f_ss)
                if b["state_tax"] is None and calls_on:
                    rec["why"] = {"status": calls_on[-1]["out"].get("status"), "issues": [str(i)[:120] for i in calls_on[-1]["out"].get("issues", [])][:4]}
                twin = off._compute(dict(f_ss, social_security=0.0))        # the same household without Social Security ( behaviour is right for it)
                d = b["detail"]
                rec.update(off=a["state_tax"], sub=b["state_tax"], twin=twin["state_tax"], action=d["state_social_security"]["action"], subtracted=d["state_social_security"]["subtracted"], outcome=d.get("state_social_security_outcome"),
                           status_off=a["detail"]["state_status"], status_sub=d["state_status"], fed_equal=(a["federal_income_tax"] == b["federal_income_tax"]))
            except Exception as exc:  # noqa: BLE001
                rec["error"] = repr(exc)[:300]
            rows.append(rec)
    buckets = {"subtracted": [], "unchanged_not_in_data": [], "unchanged_no_tax": [], "unchanged_taxed_as_federal": [], "unchanged_conditional": [], "conflict": [], "refused_by_the_calculator": [], "error": []}
    mismatch = []
    for r in rows:
        key = (r["state"], r["filing"])
        if "error" in r:
            buckets["error"].append(key)
        elif r["sub"] is None or r["off"] is None:
            buckets["refused_by_the_calculator"].append(key)
        elif r["subtracted"] > 0:                         # a plain exemption  or a conditional rule that applied (, RE-161)
            buckets["subtracted"].append(key)
            if r["twin"] is None or abs(r["sub"] - r["twin"]) > 0.01:
                mismatch.append({"state": r["state"], "filing": r["filing"], "sub": r["sub"], "twin": r["twin"], "off": r["off"]})
            if r["sub"] > r["off"] + 1e-9:
                mismatch.append({"state": r["state"], "filing": r["filing"], "problem": "state tax rose", "sub": r["sub"], "off": r["off"]})
        elif r["action"] == "no_tax":
            buckets["unchanged_no_tax"].append(key)
        elif r["action"] == "conflict":
            buckets["conflict"].append(key)
        elif r["action"] in ("taxed_as_federal", "subtract_if_agi_at_or_below_limit", "subtract_if_all_filers_at_or_above_age", "conditional_not_modelled", "subtract"):
            buckets["unchanged_taxed_as_federal" if r["action"] == "taxed_as_federal" else "unchanged_conditional"].append(key)       # includes a plain 'subtract' with nothing taxed federally
            if r["off"] != r["sub"]:
                mismatch.append({"state": r["state"], "filing": r["filing"], "problem": "changed although nothing was subtracted", "sub": r["sub"], "off": r["off"]})
        else:
            buckets["unchanged_not_in_data"].append(key)
            if r["off"] != r["sub"]:
                mismatch.append({"state": r["state"], "filing": r["filing"], "problem": "changed although nothing was subtracted", "sub": r["sub"], "off": r["off"]})
    print(json.dumps({"mode": "sweep", "states": len(states), "buckets": {k: [list(x) for x in v] for k, v in buckets.items()}, "counts": {k: len(v) for k, v in buckets.items()},
                      "twin_or_other_mismatches": mismatch, "federal_always_equal": all(r.get("fed_equal", True) for r in rows), "rows": rows}, default=str))


def cases(name, seed, mode, rows_path=None):
    from retirement import path_generator as G
    persona, ci = case(name)
    settings = {"tax_part": "real", "last_age": 100, "tax_thresholds": "indexed_by_law", "state_social_security": mode}
    scen = G.generate_for_portfolio(ci, persona, last_age=100, paths=5, seed=int(seed))["scenario_set"]
    t0 = time.time()
    res = retirement.project(persona, ci, settings, scenario_set=scen)
    out = {"mode": "cases", "case": name, "seed": int(seed), "setting": mode, "status": res.get("status"), "seconds": round(time.time() - t0, 1), "engine": ROOT.name}
    if res.get("status") != "ok":
        out["reason"] = res.get("reason") or res.get("problems")
        print(json.dumps(out, default=str))
        return
    rows = res["path"]
    out.update(n_rows=len(rows), digest=hashlib.sha256(canon(rows).encode()).hexdigest(), first_row_keys=sorted(rows[0]),
               tax_federal_sum=round(sum(float(r.get("tax_federal") or 0) for r in rows), 2), tax_state_sum=round(sum(float(r.get("tax_state") or 0) for r in rows), 2),
               wealth_end_sum=round(sum(float(r.get("wealth_end") or 0) for r in rows if r.get("wealth_end") is not None), 2), shortfall_rows=sum(1 for r in rows if float(r.get("shortfall") or 0) > 0),
               flags=sorted(set((res.get("run_record") or {}).get("flags") or []))[:40])
    if rows_path:
        os.makedirs(os.path.dirname(rows_path) or ".", exist_ok=True)
        with open(rows_path, "w", encoding="utf-8") as fh:
            fh.write(canon(rows))
    print(json.dumps(out, default=str))


def bracket_tax(base, brackets):
    tax = Decimal(0)
    for lo, hi, rate in brackets:
        lo, rate = Decimal(lo), Decimal(rate)
        if base > lo:
            top = Decimal(hi) if hi is not None else base
            tax += (min(base, top) - lo) * rate
    return tax


def hand():
    """Own arithmetic for Oregon (graduated, deduction + exemption credit) from the state record; compare with the tax engine's answer."""
    import json as _json
    persona, _ = case("case_1_single_retiree")
    rt = rt_for(persona, "subtract")
    calls, _ = capture(rt)
    r = rt._compute(facts())
    c = calls[0]
    ann, grp = c["annual"], c["group"]
    data = _json.loads((ROOT / "tax_engine" / "annual_tax" / "state_tax" / "data" / "state_income_tax_2026.json").read_text(encoding="utf-8"))
    S = data["states"]
    rec = S["OR"] if isinstance(S, dict) else [x for x in S if x.get("state") == "OR"][0]
    agi = Decimal(str(ann["calculation"]["adjusted_gross_income"]))
    taxable_ss = Decimal(str(ann["social_security"]["taxable_benefits"]))
    sd = rec["standard_deduction"]
    n65 = int(grp.get("age65_or_blind_count") or 0)
    std = Decimal(sd["amounts"]["single"]) + (Decimal(sd["age65_or_blind_by_status"]["single"]) * n65 if sd.get("age65_or_blind_by_status") else Decimal(0))
    base_v5 = max(Decimal(0), agi - taxable_ss - std)
    base_v4 = max(Decimal(0), agi - std)
    br = rec["brackets"]["single"]
    credit = Decimal(rec["exemptions"]["personal"]["single"])
    tax_v5 = max(Decimal(0), bracket_tax(base_v5, br) - credit)
    tax_v4 = max(Decimal(0), bracket_tax(base_v4, br) - credit)
    rt0 = rt_for(persona, "off")
    engine_off = rt0._compute(facts())["state_tax"]
    print(json.dumps({"mode": "hand", "state": "OR", "agi": str(agi), "taxable_social_security": str(taxable_ss), "standard_deduction_used": str(std), "age65_or_blind_count": n65,
                      "hand_base_v5": str(base_v5), "hand_tax_v5": str(tax_v5), "engine_state_tax_v5": r["state_tax"], "hand_base_v4": str(base_v4), "hand_tax_v4": str(tax_v4), "engine_state_tax_off": engine_off,
                      "v5_matches_to_the_cent": abs(float(tax_v5) - r["state_tax"]) < 0.005, "v4_matches_to_the_cent": abs(float(tax_v4) - engine_off) < 0.005,
                      "record_keys": sorted(rec), "brackets_single": br, "credit": str(credit)}, default=str))


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "smoke":
        smoke()
    elif mode == "sweep":
        args = sys.argv[2:]
        sweep(args[args.index("--single") + 1] if "--single" in args else None, args[args.index("--mfj") + 1] if "--mfj" in args else None)
    elif mode == "cases":
        cases(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else None)
    elif mode == "hand":
        hand()
    else:
        raise SystemExit(__doc__)
