"""OFFLINE SELECTION-RULE COMPARISON on the development window (PROTOCOL entry 4, question D3).  Input: rows of a local dev run made with LPL_STORE_ALL=1 (every eligible PI document is in `all_pi_docs`).  Every eligible PI is replayed ONCE in the back-test engine
over Nov 2022 to Oct 2024 (cached per client and label); then selection rules are applied to the stored model fields (cost, r_net, cvar, advantage) and scored with the realised numbers.

    python pipeline/rule_eval.py ROWS.jsonl --out MASTER_ENGINE_2026-11-19/DEV_RULES_1.jsonl [--limit N]
    python pipeline/rule_eval.py --summarise MASTER_ENGINE_2026-11-19/DEV_RULES_1.jsonl
Rules: MODEL = the pipeline's own choice (highest model advantage, keep the CI when the CI is feasible and nothing beats it); CHEAP = the eligible PI with the smallest exact transition cost (keep the CI when it is feasible);
LOWVOL = the eligible PI with the smallest tail risk (cvar); KEEPFEAS = keep the CI when it is feasible, otherwise MODEL; ORACLE = the best REALISED PI (an upper bound, descriptive only, never a rule).  Result per client and rule = realised (PI end - CI end) / CI end."""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics as st
import sys
from pathlib import Path

os.environ["HOLDOUT_SPAN"] = "2022-11,2024-10"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import e2e_eval as E  # noqa: E402
import holdout_eval as H  # noqa: E402
import bt_pair_eval as B  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--summarise")
    a = ap.parse_args()
    if a.summarise:
        summarise(a.summarise)
        return
    outp = Path(a.out).resolve()
    if outp.exists():
        raise SystemExit(f"{outp} exists: every dev read is a counted trial; choose a new --out")
    rows = [json.loads(line) for line in open(Path(a.rows).resolve(), encoding="utf-8")]
    rows = [r for r in rows if r.get("kind") == "client" and r.get("ok") and r.get("all_pi_docs")]
    if a.limit:
        rows = rows[: a.limit]
    with open(outp, "w", encoding="utf-8") as f:
        for r in rows:
            cid = r["client"].rsplit("__", 1)[0]
            try:
                ci, persona = E.load_client(cid, "")
                real, riskd = {}, {}
                keep = {}                                                      # near-duplicate books (same expected return, tail risk and cost) are replayed once
                seen = {}
                pmeta = {p_["label"]: p_ for p_ in r["pis"]}
                for lab, doc in r["all_pi_docs"].items():
                    m = pmeta.get(lab) or {}
                    sig = (round(m.get("r_net") or 0, 4), round(m.get("cvar") or 0, 4), round((m.get("cost") or 0) / 100.0))
                    if sig in seen:
                        continue
                    seen[sig] = lab
                    keep[lab] = doc
                res = B.pair_many(ci, keep, persona, span=H.HOLD, _allow_holdout=False)
                for lab, cmp in res.items():
                    if "after_tax_end" in cmp:
                        a_ = cmp["after_tax_end"]
                        real[lab] = (a_["PI"] - a_["CI"]) / a_["CI"] if a_["CI"] else None
                        rk = (cmp.get("risk_answer_check") or {})
                        riskd[lab] = {"vol": (rk.get("volatility") or {}).get("PI"), "vol_ci": (rk.get("volatility") or {}).get("CI"), "dd": (rk.get("max_drawdown") or {}).get("PI"), "dd_ci": (rk.get("max_drawdown") or {}).get("CI")}
                real = {k: v for k, v in real.items() if v is not None}
                pis = {p["label"]: p for p in r["pis"] if p.get("eligible") and p["label"] in real}
                if not pis:
                    f.write(json.dumps({"client": cid, "note": "no eligible PI with a realised result", "ci_feasible": r.get("ci_feasible")}) + "\n")
                    continue
                feas = r.get("ci_feasible") is not False
                adv = lambda p: (p.get("advantage") or {}).get("10", float("-inf"))
                model_best = max(pis.values(), key=adv)
                model = 0.0 if (feas and adv(model_best) <= 0.0) else real[model_best["label"]]
                cheap_p = min(pis.values(), key=lambda p: p.get("cost") if p.get("cost") is not None else 1e18)
                cheap = 0.0 if feas else real[cheap_p["label"]]
                low_p = min(pis.values(), key=lambda p: p.get("cvar") if p.get("cvar") is not None else 1e18)
                lowvol = real[low_p["label"]]
                keepfeas = 0.0 if feas else real[model_best["label"]]
                oracle = max([0.0] + list(real.values())) if feas else max(real.values())
                def rk(lab, key):                                                # the realised risk of the rule's pick (the CI's own when the rule keeps the CI)
                    d_ = riskd.get(lab) or {}
                    return d_.get(key)
                picks = {"MODEL": None if (feas and adv(model_best) <= 0.0) else model_best["label"], "CHEAP": None if feas else cheap_p["label"], "LOWVOL": low_p["label"], "KEEPFEAS": None if feas else model_best["label"]}
                any_lab = next(iter(riskd), None)
                risk_by_rule = {}
                for k, lab in picks.items():
                    if lab is None:
                        risk_by_rule[k] = {"vol": (riskd.get(any_lab) or {}).get("vol_ci"), "dd": (riskd.get(any_lab) or {}).get("dd_ci")}
                    else:
                        risk_by_rule[k] = {"vol": rk(lab, "vol"), "dd": rk(lab, "dd")}
                rec = {"client": cid, "ci_feasible": r.get("ci_feasible"), "n_eligible": len(pis), "MODEL": model, "CHEAP": cheap, "LOWVOL": lowvol, "KEEPFEAS": keepfeas, "ORACLE": oracle,
                       "model_pick": model_best["label"], "cheap_pick": cheap_p["label"], "risk": risk_by_rule}
            except Exception as e:  # noqa: BLE001
                rec = {"client": cid, "error": repr(e)[:300]}
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()
    summarise(str(outp))


def boot(v, n=5000, seed=3):
    r = random.Random(seed)
    ms = sorted(st.fmean(r.choices(v, k=len(v))) for _ in range(n))
    return ms[int(0.025 * n)], ms[int(0.975 * n)]


def summarise(path):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [r for r in rows if "MODEL" in r]
    rows = [r for r in rows if not r["client"].startswith("CL") or int(r["client"][-1]) <= 6]       # amendment to D3: the decision uses real ids 0 to 6 only
    out = {}
    for k in ("MODEL", "CHEAP", "LOWVOL", "KEEPFEAS"):                                              # risk guard: mean realised volatility and maximum drawdown of the picks
        vv = [r["risk"][k]["vol"] for r in rows if (r.get("risk") or {}).get(k, {}).get("vol") is not None]
        dd = [abs(r["risk"][k]["dd"]) for r in rows if (r.get("risk") or {}).get(k, {}).get("dd") is not None]
        if vv:
            out[f"risk:{k}"] = {"n": len(vv), "mean_vol": round(st.fmean(vv), 4), "mean_abs_maxdd": round(st.fmean(dd), 4) if dd else None}
    for name, sel in (("all", rows), ("ci_feasible", [r for r in rows if r.get("ci_feasible") is not False]), ("ci_infeasible", [r for r in rows if r.get("ci_feasible") is False])):
        for k in ("MODEL", "CHEAP", "LOWVOL", "KEEPFEAS", "ORACLE"):
            v = [r[k] for r in sel]
            if len(v) > 4:
                lo, hi = boot(v)
                out[f"{name}:{k}"] = {"n": len(v), "mean_pct": round(st.fmean(v) * 100, 3), "ci95_pct": (round(lo * 100, 3), round(hi * 100, 3))}
        for k in ("CHEAP", "LOWVOL", "KEEPFEAS"):
            v = [r[k] - r["MODEL"] for r in sel]
            if len(v) > 4:
                lo, hi = boot(v)
                out[f"{name}:{k}-MODEL"] = {"n": len(v), "mean_pct": round(st.fmean(v) * 100, 3), "ci95_pct": (round(lo * 100, 3), round(hi * 100, 3))}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
