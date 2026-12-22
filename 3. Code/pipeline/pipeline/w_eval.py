"""FALLING-MARKET CONFIRMATION WINDOW (PROTOCOL entry 4, amendment 4): PIs built on data cut at 31 Oct 2020 (arm C only; fields best_pi = full menu, best_pi_reduced = reduced menu), replayed over Nov 2020 to Oct 2022
(contains the 2022 sell-off) in the back-test engine, after tax and costs, PI against CI.  Same measures as dev_eval / holdout reads, plus the three risk criteria of PROTOCOL entry 3.

    python pipeline/w_eval.py ROWS.jsonl --clients-dir loop/campaign/H61 --out MASTER_ENGINE_2026-11-19/W2020_READ_1.jsonl [--workers 4]
    python pipeline/w_eval.py --summarise MASTER_ENGINE_2026-11-19/W2020_READ_1.jsonl --clients-dir loop/campaign/H61
The window may be read repeatedly but every read is a counted trial; the output file must not exist."""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics as st
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ["HOLDOUT_SPAN"] = "2020-11,2022-10"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))


def one_client(args):
    row, cdir = args
    import e2e_eval as E
    import holdout_eval as H
    import bt_pair_eval as B
    cid = row["client"].rsplit("__", 1)[0]
    rec = {"client": cid, "ci_feasible": row.get("ci_feasible")}
    try:
        ci, persona = E.load_client(cid, cdir)

        def ev(key, label):
            if row.get(key):
                return H.one(B, ci, row[key], persona)
            if (row.get("choice") or {}).get("best") == "CI (keep)" and key == "best_pi" or (key == "best_pi_reduced" and (row.get("reduced") or {}).get("best") == "CI (keep)"):
                return {"rel_diff": 0.0, "note": "keep the CI"}
            return None
        rec["F"], rec["R"] = ev("best_pi", "F"), ev("best_pi_reduced", "R")
    except Exception as e:  # noqa: BLE001
        rec["error"] = repr(e)[:300]
    return rec


def base_of(cid, bases):
    return cid if cid.startswith("CL") else bases.get(cid, cid)


def cboot(items, bases, n=5000, seed=5):
    cl = {}
    for cid, v in items:
        cl.setdefault(base_of(cid, bases), []).append(v)
    keys = list(cl)
    r = random.Random(seed)
    ms = sorted(st.fmean([x for k in r.choices(keys, k=len(keys)) for x in cl[k]]) for _ in range(n))
    return ms[int(0.025 * n)], ms[int(0.975 * n)], len(keys)


def summarise(path, bases):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [r for r in rows if not r.get("error")]
    get = lambda r, k: (r.get(k) or {}).get("rel_diff") if isinstance(r.get(k), dict) else None
    out = {"n_rows": len(rows)}
    for name, sel in (("all", rows), ("ci_feasible", [r for r in rows if r.get("ci_feasible") is not False]), ("ci_infeasible", [r for r in rows if r.get("ci_feasible") is False]), ("real", [r for r in rows if r["client"].startswith("CL")])):
        for k in ("F", "R"):
            v = [(r["client"], get(r, k)) for r in sel if get(r, k) is not None]
            if len(v) > 5:
                lo, hi, nc = cboot(v, bases)
                out[f"{name}:{k}"] = {"n": len(v), "clusters": nc, "mean_pct": round(st.fmean([x for _, x in v]) * 100, 3), "ci95_pct": (round(lo * 100, 3), round(hi * 100, 3))}
        v = [(r["client"], get(r, "F") - get(r, "R")) for r in sel if get(r, "F") is not None and get(r, "R") is not None]
        if len(v) > 5:
            lo, hi, nc = cboot(v, bases)
            out[f"{name}:F-R"] = {"n": len(v), "clusters": nc, "mean_pct": round(st.fmean([x for _, x in v]) * 100, 3), "ci95_pct": (round(lo * 100, 3), round(hi * 100, 3))}
    # risk criteria of PROTOCOL entry 3 on the full menu F
    c1_breach = c1_fixed = c2_ok = c2_harm = 0
    ratios = []
    for r in rows:
        f = r.get("F")
        rk = (f or {}).get("risk") if isinstance(f, dict) else None
        if not rk or rk.get("max_tolerable_loss") is None:
            continue
        lim = float(rk["max_tolerable_loss"])
        dd_ci, dd_pi = (rk.get("max_dd") or {}).get("CI"), (rk.get("max_dd") or {}).get("PI")
        if dd_ci is None or dd_pi is None:
            continue
        dd_ci, dd_pi = abs(dd_ci), abs(dd_pi)
        if dd_ci > lim:
            c1_breach += 1
            c1_fixed += dd_pi <= lim
        else:
            c2_ok += 1
            c2_harm += dd_pi > lim
        vol = rk.get("vol") or {}
        if r.get("ci_feasible") is False and vol.get("CI") and vol.get("PI") is not None:
            ratios.append(vol["PI"] / vol["CI"])
    out["risk_criteria_F"] = {"c1_ci_breaches": c1_breach, "c1_fixed": c1_fixed, "c1_share_fixed": (c1_fixed / c1_breach) if c1_breach else None, "c1_needs": ">= 0.5",
                              "c2_ci_within_limit": c2_ok, "c2_newly_breached": c2_harm, "c2_share": (c2_harm / c2_ok) if c2_ok else None, "c2_needs": "<= 0.10",
                              "c3_n_infeasible": len(ratios), "c3_median_vol_ratio": st.median(ratios) if ratios else None, "c3_needs": "<= 1.0"}
    print(json.dumps(out, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", nargs="?")
    ap.add_argument("--clients-dir", default="")
    ap.add_argument("--out")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--summarise")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    cdir = str(Path(a.clients_dir).resolve()) if a.clients_dir else ""
    bases = {c["id"]: c["base"] for c in json.load(open(Path(cdir) / "list.json", encoding="utf-8"))} if cdir else {}
    if a.summarise:
        summarise(a.summarise, bases)
        return
    outp = Path(a.out).resolve()
    if outp.exists():
        raise SystemExit(f"{outp} exists: every read is a counted trial; choose a new --out")
    rows = [json.loads(line) for line in open(Path(a.rows).resolve(), encoding="utf-8")]
    rows = [r for r in rows if r.get("kind") == "client" and r.get("ok") and not r.get("unoptimisable") and not r.get("no_alternative") and (r.get("best_pi") or (r.get("choice") or {}).get("best") == "CI (keep)")]
    if a.limit:
        rows = rows[: a.limit]
    with ProcessPoolExecutor(max_workers=a.workers) as ex, open(outp, "w", encoding="utf-8") as f:
        for rec in ex.map(one_client, [(r, cdir) for r in rows], chunksize=4):
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()
    summarise(str(outp), bases)


if __name__ == "__main__":
    main()
