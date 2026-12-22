"""HOLDOUT READ of the master-strategy test (PROTOCOL.md entry 2).  Reads rows of the truncated-data job (arm C; fields best_pi = full menu, best_pi_reduced = reduced menu) and compares CI against each rule's PI in the back-test engine over the
HOLDOUT months Nov 2024 to Oct 2026.  ONE READ: the output file must not exist; a second read is a new trial and needs --trial N (and a line in the PROTOCOL trial log).

    python pipeline/holdout_eval.py ROWS.jsonl --clients-dir loop/campaign/H61 --out MASTER_ENGINE_2026-11-19/HOLDOUT_READ_1.jsonl [--trial 1] [--limit N]
    python pipeline/holdout_eval.py --summarise MASTER_ENGINE_2026-11-19/HOLDOUT_READ_1.jsonl        (numbers + bootstrap intervals; reading the summary is not a new read)
Per client and rule: (after-tax end value of the PI - that of the CI) / that of the CI.  K (keep the CI) is 0 by definition."""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics as st
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
HOLD = tuple(os.environ.get("HOLDOUT_SPAN", "2024-11,2026-10").split(","))      # HOLDOUT_SPAN is only for a code smoke test on DESIGN months (for example 2023-01,2024-10); the real read leaves it unset


def one(bt_mod, ci, pi, persona):
    cmp = bt_mod.pair(ci, pi, persona, span=HOLD, _allow_holdout=True)
    if "after_tax_end" not in cmp:
        return {"error": str(cmp)[:200]}
    a = cmp["after_tax_end"]
    out = {"ci_end": a["CI"], "pi_end": a["PI"], "rel_diff": (a["PI"] - a["CI"]) / a["CI"] if a["CI"] else None, "window": (cmp.get("window") or {}).get("label")}
    rc = cmp.get("risk_answer_check") or {}                                   # read 2 (PROTOCOL entry 3): the risk numbers of the same runs
    out["risk"] = {"status": rc.get("status"), "answer": rc.get("answer"), "max_tolerable_loss": rc.get("max_tolerable_loss"), "worst_fall_within_limit_PI": rc.get("worst_fall_within_limit"),
                   "vol": rc.get("volatility"), "max_dd": rc.get("max_drawdown"), "risk_delta": cmp.get("risk_delta"), "risk_level": {k: (cmp.get("risk_level") or {}).get(k) for k in ("verdict", "volatility_ratio")}}
    return out


def boot(vals, n=10000, seed=7):
    rnd = random.Random(seed)
    m = [st.fmean(rnd.choices(vals, k=len(vals))) for _ in range(n)]
    m.sort()
    return m[int(0.025 * n)], m[int(0.975 * n)]


def summarise(path):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    out = {}
    for rule in ("F", "R"):
        v = [r[rule]["rel_diff"] for r in rows if isinstance(r.get(rule), dict) and r[rule].get("rel_diff") is not None]
        if v:
            lo, hi = boot(v)
            out[rule] = {"n": len(v), "mean": st.fmean(v), "median": st.median(v), "share_positive": sum(1 for x in v if x > 0) / len(v), "ci95_mean": (lo, hi)}
    both = [(r["F"]["rel_diff"], r["R"]["rel_diff"]) for r in rows if isinstance(r.get("F"), dict) and isinstance(r.get("R"), dict) and r["F"].get("rel_diff") is not None and r["R"].get("rel_diff") is not None]
    if both:
        d = [f - r for f, r in both]
        lo, hi = boot(d)
        out["F_minus_R"] = {"n": len(d), "mean": st.fmean(d), "ci95": (lo, hi)}
    print(json.dumps(out, indent=1, default=str))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", nargs="?")
    ap.add_argument("--clients-dir", default="")
    ap.add_argument("--out")
    ap.add_argument("--trial", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--summarise")
    a = ap.parse_args()
    if a.summarise:
        summarise(a.summarise)
        return
    outp = Path(a.out).resolve()
    if outp.exists():
        raise SystemExit(f"REFUSED: {outp} exists. The holdout is read once per trial (PROTOCOL entry 2); a new read needs a new --out and a trial-log line.")
    import e2e_eval as E                                  # client loading
    import bt_pair_eval as B
    rows = [json.loads(line) for line in open(Path(a.rows).resolve(), encoding="utf-8")]
    rows = [r for r in rows if r.get("kind") == "client" and r.get("ok") and not r.get("unoptimisable") and not r.get("no_alternative") and (r.get("best_pi") or (r.get("choice") or {}).get("best") == "CI (keep)")]
    if a.limit:
        rows = rows[: a.limit]
    cdir = str(Path(a.clients_dir).resolve()) if a.clients_dir else ""
    with open(outp, "w", encoding="utf-8") as f:
        for r in rows:
            base = r["client"].rsplit("__", 1)[0]
            try:
                ci, persona = E.load_client(base, cdir)
                rec = {"client": base, "trial": a.trial, "choice_F": (r.get("choice") or {}).get("best"), "choice_R": (r.get("reduced") or {}).get("best")}
                rec["F"] = one(B, ci, r["best_pi"], persona) if r.get("best_pi") else {"rel_diff": 0.0, "note": "keep the CI"}
                if r.get("best_pi_reduced"):
                    rec["R"] = one(B, ci, r["best_pi_reduced"], persona)
                elif (r.get("reduced") or {}).get("best") == "CI (keep)":
                    rec["R"] = {"rel_diff": 0.0, "note": "keep the CI"}
                if (r.get("choice") or {}).get("best") == "CI (keep)":
                    rec["F"] = {"rel_diff": 0.0, "note": "keep the CI"}
            except Exception as e:  # noqa: BLE001
                rec = {"client": base, "trial": a.trial, "error": repr(e)[:300]}
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()
    summarise(outp)


if __name__ == "__main__":
    main()
