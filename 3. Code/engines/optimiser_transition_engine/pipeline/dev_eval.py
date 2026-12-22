"""DEVELOPMENT-WINDOW EVALUATION (PROTOCOL entry 4).  Rows of a job built on data cut at Oct 2022 (arms A = old tax model, C = merged tax model + feedback; C rows also carry the reduced-menu PI) are scored on Nov 2022 to Oct 2024
in the back-test engine: realised after-tax end value of the PI minus the CI's, as a share of the CI's.  The window may be read repeatedly; every run is a counted dev trial (PROTOCOL).

    python pipeline/dev_eval.py ROWS_A_AND_C.jsonl --clients-dir loop/campaign/H61 --out MASTER_ENGINE_2026-11-19/DEV_READ_1.jsonl [--limit N]
Per client: A (PI of arm A), C (PI of arm C), BOTH = the arm whose model advantage is higher (the rule of solve_client_both, D-038), R (reduced-menu PI of arm C), plus ci_feasible.  The summary is cluster-bootstrapped by base client."""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics as st
import sys
from pathlib import Path

os.environ["HOLDOUT_SPAN"] = "2022-11,2024-10"          # the development window (this must be set BEFORE holdout_eval is imported)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import e2e_eval as E  # noqa: E402
import holdout_eval as H  # noqa: E402
import bt_pair_eval as B  # noqa: E402


def base_of(cid, bases):
    return cid if cid.startswith("CL") else bases.get(cid, cid)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", nargs="?")
    ap.add_argument("--clients-dir", default="")
    ap.add_argument("--out")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--summarise")
    a = ap.parse_args()
    bases = {}
    cdir = str(Path(a.clients_dir).resolve()) if a.clients_dir else ""
    if cdir:
        bases = {c["id"]: c["base"] for c in json.load(open(Path(cdir) / "list.json", encoding="utf-8"))}
    if a.summarise:
        summarise(a.summarise, bases)
        return
    outp = Path(a.out).resolve()
    if outp.exists():
        raise SystemExit(f"{outp} exists: choose a new --out (every dev read is a counted trial)")
    rows = [json.loads(line) for line in open(Path(a.rows).resolve(), encoding="utf-8")]
    by = {}
    for r in rows:
        if r.get("kind") == "client" and r.get("ok") and not r.get("unoptimisable") and not r.get("no_alternative"):
            cid, arm = r["client"].rsplit("__", 1)
            by.setdefault(cid, {})[arm] = r
    ids = sorted(c for c, d in by.items() if "A" in d and "C" in d)
    if a.limit:
        ids = ids[: a.limit]
    with open(outp, "w", encoding="utf-8") as f:
        for cid in ids:
            ra, rc = by[cid]["A"], by[cid]["C"]
            try:
                ci, persona = E.load_client(cid, cdir)
                rec = {"client": cid, "ci_feasible": rc.get("ci_feasible"), "adv_A": (ra.get("choice") or {}).get("best_advantage"), "adv_C": (rc.get("choice") or {}).get("best_advantage")}

                def ev(row, key="best_pi", keep_ok=True):
                    if row.get(key):
                        return H.one(B, ci, row[key], persona)
                    if (row.get("choice") or {}).get("best") == "CI (keep)" or (key == "best_pi_reduced" and (row.get("reduced") or {}).get("best") == "CI (keep)"):
                        return {"rel_diff": 0.0, "note": "keep the CI"}
                    return None
                rec["A"], rec["C"], rec["R"] = ev(ra), ev(rc), ev(rc, "best_pi_reduced")
                aa, ca = rec["adv_A"], rec["adv_C"]
                if aa is not None and ca is not None:
                    rec["BOTH"] = rec["A"] if aa > ca else rec["C"]
                    rec["BOTH_pick"] = "A" if aa > ca else "C"
            except Exception as e:  # noqa: BLE001
                rec = {"client": cid, "error": repr(e)[:300]}
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()
    summarise(str(outp), bases)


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

    def get(r, k):
        x = r.get(k)
        return x.get("rel_diff") if isinstance(x, dict) else None
    out = {}
    for name, sel in (("all", rows), ("ci_feasible", [r for r in rows if r.get("ci_feasible") is not False]), ("ci_infeasible", [r for r in rows if r.get("ci_feasible") is False]), ("real", [r for r in rows if r["client"].startswith("CL")])):
        for k in ("A", "C", "BOTH", "R"):
            v = [(r["client"], get(r, k)) for r in sel if get(r, k) is not None]
            if len(v) > 5:
                lo, hi, nc = cboot(v, bases)
                out[f"{name}:{k}"] = {"n": len(v), "clusters": nc, "mean_pct": round(st.fmean([x for _, x in v]) * 100, 3), "ci95_pct": (round(lo * 100, 3), round(hi * 100, 3))}
        for k1, k2 in (("C", "A"), ("BOTH", "C"), ("BOTH", "A"), ("C", "R")):
            v = [(r["client"], get(r, k1) - get(r, k2)) for r in sel if get(r, k1) is not None and get(r, k2) is not None]
            if len(v) > 5:
                lo, hi, nc = cboot(v, bases)
                out[f"{name}:{k1}-{k2}"] = {"n": len(v), "clusters": nc, "mean_pct": round(st.fmean([x for _, x in v]) * 100, 3), "ci95_pct": (round(lo * 100, 3), round(hi * 100, 3))}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
