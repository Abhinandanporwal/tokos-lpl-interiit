"""LOCAL single-client run, for DEBUGGING only (the loop's batch work runs on the cluster).

    _venv\\Scripts\\python.exe pipeline\\run_local.py CL001 [--strategies a,b] [--out DIR]
"""
import argparse
import json
import os
import shutil
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJECT = ROOT.parent
sys.path[:0] = [str(HERE), str(ROOT / "engines" / "optimiser"), str(ROOT / "engines" / "transition" / "src")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("client")
    ap.add_argument("--strategies", default="")
    ap.add_argument("--out", default=str(ROOT / "loop" / "local_runs"))
    ap.add_argument("--data-root", default=str(PROJECT / "INTEGRATION_2026-11-17" / "data" / "unzipped"))
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    import optengine as oe
    import integrated
    persona = json.load(open(PROJECT / "CLIENTS_100_2026-11-16" / "personas" / f"{a.client}.json", encoding="utf-8"))
    ci = json.load(open(PROJECT / "CLIENTS_100_2026-11-16" / "ci" / f"{a.client}_ci.json", encoding="utf-8"))
    eng = oe.Engine(a.data_root)
    work = Path(a.out) / a.client
    if work.exists():
        shutil.rmtree(work)
    t = time.time()
    row = integrated.solve_client(eng, persona, ci, work, a.client, strategies=[s for s in a.strategies.split(",") if s] or None)
    row["wall_s"] = round(time.time() - t, 1)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / f"{a.client}_row.json").write_text(json.dumps(row, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: row.get(k) for k in ("client", "ok", "stages", "errors", "n_pis", "choice", "rss_mb")}, indent=1, default=str)[:3000])
    for p in row.get("pis", []):
        print(f"{p['label'][:34]:34} feas={p['feasible']!s:5} r={p['r_net']:.4f} cvar={p['cvar']:.3f} cost={p.get('cost')} status={p.get('status')} trusted={p.get('trusted')} adv10={(p.get('advantage') or {}).get('10')}")
    if not a.keep:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
