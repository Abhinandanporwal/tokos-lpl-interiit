"""Phase 3 gate: optengine's A1 grid (core solver + exact-tax loop) vs the frozen v4.3 grid, household by household.

python tools/compare_grid.py [household...] [--jobs 4] [--isolate] [--v43-settlement]
  --v43-settlement = THE PARITY GATE: v4.3's settlement (test only) -> every point must match (writes phase3_grid_2.csv);
  without it the owner's P4 / C1 settlement runs and the differences are measured (phase3_grid.csv).
  per (gamma, m): same status; expected after-tax return and CVaR95 within 1 bp; exact tax and cost within $1.
  Every grid book also goes through check_book and placement (their flags are counted, not compared: v4.3 had neither).
  --isolate: for the households whose tax data changed (TAX_CHANGED), swap in 's state-rule file for the run, so the
  remaining difference must be 0 (the file is restored afterwards).
Writes tests/phase3_grid.csv (one row per household x grid point). Exit 1 on an unexpected difference.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from compare_steps import DATA_ROOT, REF, TAX_CHANGED, inputs_of  # noqa: E402

BP, USD = 1e-4, 1.0
RULES = ROOT / "optengine" / "data" / "reference" / "state_rules" / "rules"
V10_RULES = ROOT.parent / "Optimization_Engine_V1.0" / "optengine" / "data" / "reference" / "state_rules" / "rules"
STATE_OF = {"GEN_4306": "AR", "GEN_4307": "DC", "GEN_4309": "WI"}


def one(h: str, out: Path) -> None:
    import os
    if os.environ.get("OPTENGINE_V43_SETTLEMENT"):
        import _parity
        _parity.install()
    from optengine import Engine
    from optengine.config import from_v43
    from optengine.core.check_book import check_book
    from optengine.core.placement import place
    from optengine.core.solver import OK
    R = REF / "main" / h
    cfg, _ = from_v43(json.loads((R / "reference.json").read_text(encoding="utf-8"))["config"])
    ctx = Engine(DATA_ROOT, full_config=cfg).prepare(*inputs_of(h))
    g = ctx.a1_grid()
    core, ref = g["core"], pd.read_csv(R / "r" / "m3" / "grid.csv", index_col=0)
    rows = []
    for s, (_, r) in zip(g["solutions"], ref.iterrows()):
        row = {"household": h, "gamma": s["gamma"], "m": s["m"], "status_ref": r.status, "status": s["status"]}
        if s["status"] in OK and r.status in OK:
            e = s["eval"]
            row.update(d_return_bp=(e["expected_after_tax_return"] - r.expected_after_tax_return) / BP,
                       d_cvar_bp=(e["CVaR95_pct"] - r.CVaR95_pct) / BP,
                       d_tax=e["transition_tax"] - r.transition_tax, d_cost=e["transition_cost"] - r.transition_cost,
                       tax_iters=r.m4_iters, tax_iters_new=len(s["m4_iterations"]), converged=s["tax_loop_converged"])
            book = {"positions": s["positions"], "sells": s["sells"], "buys": s["buys"], "tax": s["tax_exact"],
                    "cost": s["trade_cost"], "cash_used": s.get("cash_for_taxes_used"), "pot_costs": s["pot_costs"],
                    "settlement": s.get("settlement"), "solver_info": s["solver_info"],
                    "tax_loop_converged": s["tax_loop_converged"], "closed_accounts": s.get("closed_accounts")}
            cb = check_book(core, book)
            pl = place(core, book)
            row.update(check_flags=" | ".join(f for f in cb if not f.startswith("solver status")),
                       placement_flags=" | ".join(pl["flags"]), placement_feasible=pl["feasible"],
                       settled=json.dumps({a: round(v.get("gap_settled", 0.0), 2) for a, v in (s.get("settlement") or {}).items()}))
        rows.append(row)
    pd.DataFrame(rows).to_csv(out, index=False)


def run_all(hs, jobs: int, tag: str) -> pd.DataFrame:
    tmp = ROOT / "tests" / "_grid"
    tmp.mkdir(exist_ok=True)
    procs, done = [], []
    queue = list(hs)
    while queue or procs:
        while queue and len(procs) < jobs:
            h = queue.pop(0)
            o = tmp / f"{h}{tag}.csv"
            procs.append((h, o, subprocess.Popen([sys.executable, __file__, "--one", h, str(o)], stdout=subprocess.DEVNULL,
                                                 stderr=open(tmp / f"{h}{tag}.err", "w"))))
        for p in list(procs):
            if p[2].poll() is not None:
                procs.remove(p)
                if p[2].returncode:
                    print(f"FAIL {p[0]}: see tests/_grid/{p[0]}{tag}.err")
                else:
                    done.append(pd.read_csv(p[1]))
        if procs:
            procs[0][2].wait(timeout=None) if len(procs) >= jobs or not queue else None
    return pd.concat(done, ignore_index=True) if done else pd.DataFrame()


def verdict(d: pd.DataFrame) -> pd.DataFrame:
    ok = d.dropna(subset=["d_tax"])
    g = d.groupby("household")
    return pd.DataFrame({
        "points": g.size(), "status_same": g.apply(lambda x: int((x.status == x.status_ref).sum())),
        "max_return_bp": ok.groupby("household").d_return_bp.apply(lambda x: x.abs().max()),
        "max_cvar_bp": ok.groupby("household").d_cvar_bp.apply(lambda x: x.abs().max()),
        "max_tax_usd": ok.groupby("household").d_tax.apply(lambda x: x.abs().max()),
        "max_cost_usd": ok.groupby("household").d_cost.apply(lambda x: x.abs().max()),
        "books_flagged": ok.groupby("household").check_flags.apply(lambda x: int(x.fillna("").astype(bool).sum())),
        "placement_infeasible": ok.groupby("household").placement_feasible.apply(lambda x: int((~x.astype(bool)).sum())),
    }).fillna(0)


def passes(r) -> bool:
    return (r.status_same == r.points and r.max_return_bp <= 1 and r.max_cvar_bp <= 1 and r.max_tax_usd <= USD
            and r.max_cost_usd <= USD)


def main() -> int:
    if sys.argv[1:2] == ["--one"]:
        one(sys.argv[2], Path(sys.argv[3]))
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("households", nargs="*")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--isolate", action="store_true")
    ap.add_argument("--v43-settlement", action="store_true", help="test only: v4.3's settlement (tools/_parity.py)")
    a = ap.parse_args()
    if a.v43_settlement:
        import os
        os.environ["OPTENGINE_V43_SETTLEMENT"] = "1"
    hs = a.households or sorted(p.name for p in (REF / "main").iterdir() if (p / "reference.json").exists())
    tag = "_v43" if a.v43_settlement else ""
    d = run_all(hs, a.jobs, tag)
    d.to_csv(ROOT / "tests" / f"phase3_grid{tag}.csv", index=False)
    v = verdict(d)
    print(v.round(4).to_string())
    bad = [h for h, r in v.iterrows() if not passes(r) and h not in TAX_CHANGED]
    if a.isolate:
        iso = [h for h in hs if h in TAX_CHANGED]
        for h in iso:                                  # one at a time: the swapped rule file is shared package data
            st = STATE_OF[h]
            keep = RULES / f"{st}.json.v11"
            shutil.copy2(RULES / f"{st}.json", keep)
            try:
                shutil.copy2(V10_RULES / f"{st}.json", RULES / f"{st}.json")
                vi = verdict(run_all([h], 1, tag + "_iso"))
            finally:
                shutil.move(keep, RULES / f"{st}.json")
            r = vi.loc[h]
            print(f"isolation {h} ({st} rule file from V1.0): " + ("PASS" if passes(r) else "FAIL") + "  " +
                  r.round(4).to_dict().__repr__())
            if not passes(r):
                bad.append(h)
    print(("PARITY (v4.3 settlement): " if a.v43_settlement else "MEASURED (owner P4 / C1 settlement): ")
          + f"{len(hs) - len(bad)}/{len(hs)} households: grid within 1 bp / $1 of v4.3"
          + ("" if a.isolate else f" (tax-changed households {sorted(set(hs) & set(TAX_CHANGED))} reported, run --isolate)"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
