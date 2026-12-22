"""PROJECTION OF THE SUGGESTED PIs (D-052): for each client whose pipeline row has a chosen PI (not 'keep the CI'), project the CI and the PI on the SAME generator-V2 paths with the merged retirement engine and store the paired success numbers and the relative longevity gate.
Joined later with the back-test reads (HOLDOUT_READ_1 etc.) to answer: of the PIs we suggest that look good on the projection, how many are also better than the CI in the back-test.

    python pipeline/proj_eval.py ROWS.jsonl --out MASTER_ENGINE_2026-11-19/PROJ_HOLD_1.jsonl --paths 20 --workers 5 [--limit N] [--real-only]
Engine = engines/retirement_merged (pinned merged branch commit 9e8a2e2 plus the tax-lookup index, CHANGES_LOCAL.md).  The generator is calibrated on 2016-11 to 2026-10, so this is DESCRIPTIVE on past windows (it has seen them): never a validation."""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENG = ROOT / "engines" / "retirement_merged"
sys.path.insert(0, str(ROOT / "pipeline"))


def one(args):
    row, n_paths, seed = args
    sys.path.insert(0, str(ENG))
    import e2e_eval as E
    import retirement
    from retirement import path_generator as G
    import pi_metrics as M
    import gates
    cid = row["client"].rsplit("__", 1)[0]
    rec = {"client": cid, "ci_feasible": row.get("ci_feasible"), "choice": (row.get("choice") or {}).get("best"), "advantage10": (row.get("choice") or {}).get("best_advantage")}
    t0 = time.time()
    try:
        ci, persona = E.load_client(cid, "")
        persona = E.to_0120(persona)
        pi = row["best_pi"]
        scen = G.generate_for_portfolio(ci, persona, last_age=100, paths=n_paths, seed=seed)["scenario_set"]
        res = {}
        for name, port in (("CI", ci), ("PI", pi)):
            r = retirement.project(persona, port, {"last_age": 100}, scenario_set=scen)
            if r.get("status") != "ok":
                raise RuntimeError(f"{name}: {r.get('status')} {str(r.get('reason') or r.get('problems') or r.get('missing'))[:160]}")
            res[name] = r
        vc, vp = M.vectors(res["CI"]["path"]), M.vectors(res["PI"]["path"])
        rec["paired"] = M.paired(vc, vp, ages=(80, 90))
        rec["single_ci"], rec["single_pi"] = M.single(vc, (80, 90)), M.single(vp, (80, 90))
        rec["gate"] = gates.relative_longevity_gate(vc["depletion_age"], vp["depletion_age"], gates.gate_ages(((res.get("CI") or {}).get("run_record") or {}).get("settings") or {}))      #: 80, 90 and the client's own last age (later of 100 and the mortality horizon)
        rec["seconds"] = round(time.time() - t0, 1)
    except Exception as e:  # noqa: BLE001
        rec["error"] = repr(e)[:300]
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows")
    ap.add_argument("--out", required=True)
    ap.add_argument("--paths", type=int, default=20)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--real-only", action="store_true")
    a = ap.parse_args()
    outp = Path(a.out).resolve()
    if outp.exists():
        raise SystemExit(f"{outp} exists: choose a new --out")
    rows = [json.loads(line) for line in open(Path(a.rows).resolve(), encoding="utf-8")]
    seen = set()
    sel = []
    for r in rows:
        if r.get("kind") == "client" and r.get("ok") and r.get("best_pi") and r["client"].endswith("__C"):
            cid = r["client"].rsplit("__", 1)[0]
            if cid in seen or (a.real_only and not cid.startswith("CL")):
                continue
            seen.add(cid)
            sel.append(r)
    if a.limit:
        sel = sel[: a.limit]
    print(f"{len(sel)} clients with a suggested PI", flush=True)
    with ProcessPoolExecutor(max_workers=a.workers) as ex, open(outp, "w", encoding="utf-8") as f:
        for rec in ex.map(one, [(r, a.paths, a.seed) for r in sel], chunksize=1):
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()


if __name__ == "__main__":
    main()
