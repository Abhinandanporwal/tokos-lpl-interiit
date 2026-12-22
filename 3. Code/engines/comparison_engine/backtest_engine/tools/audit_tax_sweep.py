"""Tax check sweep: random households in every state (tax profiles, nothing typed by hand) x random portfolio events.
The fallback model (the transition engine's) against the provider, the team's tax engine v2 (B52), by component: how far
the fallback can be where the back-test uses it. Writes results/tax_audit_sweep.json and prints a summary.
python tools/audit_tax_sweep.py [N_HOUSEHOLDS] [SEED]"""
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import tax_v2 as audit_tax, taxes, te  # noqa: E402

FS = ["single", "married_joint", "married_separate", "head_of_household"]


def household(rng, states):
    fs = rng.choice(FS)
    age = rng.uniform(25, 85)
    prof = {"state": rng.choice(states), "filing_status": fs, "age": round(age, 1),
            "earned_income": 0.0 if age > 67 and rng.random() < 0.7 else round(rng.lognormvariate(11.3, 0.8), -2),
            "dependents": rng.choice([0, 0, 1, 2, 3]) if fs != "single" else 0}
    if fs == "married_joint":
        prof["spouse"] = {"age": round(max(20, age + rng.uniform(-8, 8)), 1), "earned_income": 0.0 if rng.random() < 0.4 else round(rng.lognormvariate(11, 0.8), -2)}
    if age >= 62 and rng.random() < 0.8:
        prof["social_security"] = {"annual_benefit": round(rng.uniform(12000, 45000), -2), "claim_age": round(min(age, rng.choice([62, 67, 70])), 1)}
    if rng.random() < 0.4:
        prof["other_income"] = [{"type": rng.choice(["pension", "interest", "qualified_dividends", "rental"]), "annual_amount": round(rng.uniform(2000, 90000), -2)}]
    return prof


def events(rng):
    e = {"q": rng.choice([0, rng.uniform(0, 40000)]), "o": rng.choice([0, rng.uniform(0, 30000)]),
         "st": rng.choice([0, rng.uniform(-40000, 40000)]), "lt": rng.choice([0, rng.uniform(-60000, 250000)])}
    return {k: round(v, 2) for k, v in e.items()}


def main(n=300, seed=7):
    rng = random.Random(seed)
    got, why = audit_tax.engine()
    if got is None:
        print("not_run:", why)
        return
    states = sorted(te.gateway.state_codes())
    rows, by = [], defaultdict(list)
    for i in range(n):
        prof = household(rng, states)
        p, probs = te.gateway.profile_persona(prof, {"valuation_date": "2026-11-06"})
        if probs:
            continue
        b = te.baseline(p)
        for j in range(3):
            ev = events(rng)
            carry = (round(rng.choice([0, 0, rng.uniform(0, 20000)]), 2), round(rng.choice([0, 0, rng.uniform(0, 20000)]), 2))
            ours = taxes.fast_incremental_tax(b, ev, carry_in=carry)
            th = audit_tax.incremental(b, ev, carry=carry)
            r = audit_tax._cmp("sweep", ours, th)
            if th.get("status") == "ok":
                r["carry_difference"] = [round(ours["carry_st"] - th["carry_st"], 2), round(ours["carry_lt"] - th["carry_lt"], 2)]
            if b.n65 > 0:
                sn = audit_tax.incremental(b, ev, carry=carry, senior=True)
                if sn.get("status") == "ok" and th.get("status") == "ok":
                    r["senior_effect_on_incremental_federal"] = round(sn["federal"] - th["federal"], 2)
            r.update({"state": b.state, "fs": b.fs, "age": round(b.age, 1), "n65": b.n65, "ss": b.ss, "ordinary": b.ordinary, "events": ev, "carry": carry})
            rows.append(r)
            by[r.get("status")].append(r)
    ok = [r for r in rows if r.get("status") in ("agree", "differs")]
    summ = {"cases": len(rows), "status": dict(Counter(r.get("status") for r in rows)),
            "state_status": dict(Counter((r.get("state_status") or "").split(":")[0] for r in ok))}
    for comp in ("federal", "niit", "state"):
        d = [abs(r["difference"][comp]) for r in ok if r["difference"][comp] is not None]
        summ[comp] = {"checked": len(d), "within_1": sum(x <= 1 for x in d), "max_abs": max(d) if d else None,
                      "states_over_1": dict(Counter(r["state"] for r in ok if r["difference"][comp] is not None and abs(r["difference"][comp]) > 1).most_common(15)),
                      "fs_over_1": dict(Counter(r["fs"] for r in ok if r["difference"][comp] is not None and abs(r["difference"][comp]) > 1))}
    cd = [max(abs(x) for x in r["carry_difference"]) for r in rows if r.get("carry_difference")]
    summ["carryover_character"] = {"checked": len(cd), "within_1": sum(x <= 1 for x in cd), "max_abs": max(cd) if cd else None}
    se = [r["senior_effect_on_incremental_federal"] for r in rows if "senior_effect_on_incremental_federal" in r]
    summ["senior_deduction_effect_on_event_tax"] = {"cases_65_plus": len(se), "nonzero": sum(abs(x) > 1 for x in se),
                                                   "max_abs": max(map(abs, se)) if se else None,
                                                   "median_abs": sorted(map(abs, se))[len(se) // 2] if se else None}
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / "tax_audit_sweep.json").write_text(json.dumps({"summary": summ, "rows": rows}, indent=1, default=str))
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main(*(int(x) for x in sys.argv[1:3]))
