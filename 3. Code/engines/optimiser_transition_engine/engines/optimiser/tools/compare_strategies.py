"""Phase 4 gate: every strategy's candidates (Engine.run_all, the reference's own config and finisher) vs the frozen v4.3
candidates, household by household (PROMPT section 6: metrics within 1 bp, tax within $1, the same labels; books need not
be identical: LPs have tied optima).

python tools/compare_strategies.py [household...] [--variant main|milp|deposits] [--jobs 4] [--v43-settlement] [--isolate]
  --v43-settlement  THE PARITY GATE: v4.3's settlement at the core's seam (tools/_parity.py, test only)
  --isolate         households with an approved tax-data change run with 's state-rule file (restored afterwards)
Writes tests/phase4_<variant>[_v43].csv (one row per reference or optengine candidate). Exit 1 on an unexpected difference.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from compare_grid import RULES, STATE_OF, V10_RULES  # noqa: E402
from compare_steps import DATA_ROOT, REF, TAX_CHANGED, inputs_of  # noqa: E402

BP = 1e-4
METRICS = ["expected_after_tax_return", "CVaR95_pct", "VaR95_pct", "prob_loss_gt_L"]


def one(h: str, variant: str, out: Path) -> None:
    if os.environ.get("OPTENGINE_V43_SETTLEMENT"):
        import _parity
        _parity.install()
    from optengine import Engine
    from optengine.config import from_v43
    from optengine.core.check_book import check_book
    R = REF / variant / h
    cfg, _ = from_v43(json.loads((R / "reference.json").read_text(encoding="utf-8"))["config"])
    eng = Engine(DATA_ROOT, full_config=cfg)
    ctx = eng.prepare(*inputs_of(h))
    run = eng.run_all(ctx)
    core = ctx.a1_grid()["core"]
    ref = pd.read_csv(R / "candidates.csv")
    ref = ref[ref.source.isin(["option", "allocator"])]
    mine = {c.label: (r.strategy, c) for r in run.results for c in r.candidates}
    status = {r.strategy: f"{r.status}" + (f": {r.reason[:120]}" if r.reason else "") for r in run.results}
    rows = []
    for _, x in ref.iterrows():
        row = {"household": h, "label": x.label, "in_ref": True, "in_new": x.label in mine}
        if x.label in mine:
            st, c = mine[x.label]
            row["strategy"] = st
            for k in METRICS:
                row[f"d_{k}_bp"] = (float(c.metrics[k]) - float(x[k])) / BP
            row["d_tax"] = c.tax - float(x.transition_tax)
            row["d_cost"] = c.cost - float(x.transition_cost)
            book = {"positions": c.positions, "sells": c.sells, "buys": c.buys, "tax": c.tax, "cost": c.cost,
                    "cash_used": c.cash_for_taxes_used, "pot_costs": c.solver.get("pot_costs"),
                    "settlement": c.solver.get("settlement"), "solver_info": c.solver.get("info"),
                    "tax_loop_converged": c.solver.get("tax_loop_converged"), "tax_linear_excess": c.solver.get("tax_linear_excess")}
            row["check_flags"] = " | ".join(f for f in check_book(core, book, c.recipe.floor)
                                            if not f.startswith(("solver status", "exact-tax loop", "liquidity reserve short", "tax refund")))
        rows.append(row)
    for lab, (st, c) in mine.items():
        if lab not in set(ref.label):
            rows.append({"household": h, "label": lab, "in_ref": False, "in_new": True, "strategy": st})
    d = pd.DataFrame(rows)
    d["statuses"] = json.dumps(status)
    d.to_csv(out, index=False, encoding="utf-8")


def _free_gb() -> float:
    """Free physical RAM in GB (Windows; elsewhere / on failure: inf, no gate)."""
    try:
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullAvailPhys / 2**30
    except Exception:  # noqa: BLE001
        return float("inf")


def run_set(hs, variant, jobs, tag) -> pd.DataFrame:
    tmp = ROOT / "tests" / "_strat"
    tmp.mkdir(exist_ok=True)
    th = os.environ.get("COMPARE_THREADS", "1")           # owner 16 Nov: many single-thread jobs (jobs are single-threaded)
    env = dict(os.environ, OMP_NUM_THREADS=th, OPENBLAS_NUM_THREADS=th, MKL_NUM_THREADS=th)
    procs, done, queue = [], [], list(hs)
    while queue or procs:
        while queue and len(procs) < jobs and (not procs or _free_gb() >= 3.0):   # RAM gate per launch (>= 3 GB free)
            h = queue.pop(0)
            o = tmp / f"{variant}_{h}{tag}.csv"
            err = open(tmp / f"{variant}_{h}{tag}.err", "w", encoding="utf-8")
            procs.append((h, o, subprocess.Popen([sys.executable, "-W", "ignore", __file__, "--one", h, variant, str(o)],
                                                 stdout=subprocess.DEVNULL, stderr=err, env=env)))
        procs[0][2].wait()
        for p in [p for p in procs if p[2].poll() is not None]:
            procs.remove(p)
            if p[2].returncode:
                print(f"FAIL {p[0]}: see tests/_strat/{variant}_{p[0]}{tag}.err")
            else:
                done.append(pd.read_csv(p[1], encoding="utf-8"))
    return pd.concat(done, ignore_index=True) if done else pd.DataFrame()


def verdict(d: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for h, g in d.groupby("household"):
        both = g[g.in_ref & g.in_new]
        mx = lambda c: float(both[c].abs().max()) if len(both) else 0.0
        rows.append({"household": h, "ref": int(g.in_ref.sum()), "new": int(g.in_new.sum()),
                     "missing": "; ".join(g[g.in_ref & ~g.in_new].label), "extra": "; ".join(g[~g.in_ref & g.in_new].label),
                     "max_metric_bp": max(mx(f"d_{k}_bp") for k in METRICS), "max_tax": mx("d_tax"), "max_cost": mx("d_cost"),
                     "flagged": int(both.check_flags.fillna("").astype(str).str.len().gt(0).sum()) if len(both) else 0})
    return pd.DataFrame(rows).set_index("household")


def passes(r) -> bool:
    return not r.missing and not r.extra and r.max_metric_bp <= 1.0 and r.max_tax <= 1.0


def main() -> int:
    if sys.argv[1:2] == ["--one"]:
        one(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("households", nargs="*")
    ap.add_argument("--variant", default="main")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--v43-settlement", action="store_true")
    ap.add_argument("--isolate", action="store_true")
    a = ap.parse_args()
    if a.v43_settlement:
        os.environ["OPTENGINE_V43_SETTLEMENT"] = "1"
    tag = "_v43" if a.v43_settlement else ""
    hs = a.households or sorted(p.name for p in (REF / a.variant).iterdir() if (p / "reference.json").exists())
    d = run_set(hs, a.variant, a.jobs, tag)
    if a.isolate:
        iso = []
        for h in [h for h in hs if h in TAX_CHANGED]:
            st = STATE_OF[h]
            keep = RULES / f"{st}.json.v11"
            shutil.copy2(RULES / f"{st}.json", keep)
            try:
                shutil.copy2(V10_RULES / f"{st}.json", RULES / f"{st}.json")
                iso.append(run_set([h], a.variant, 1, tag + "_iso"))
            finally:
                shutil.move(keep, RULES / f"{st}.json")
        if iso:
            di = pd.concat(iso, ignore_index=True)
            d = pd.concat([d[~d.household.isin(di.household)], di], ignore_index=True)
    d.to_csv(ROOT / "tests" / f"phase4_{a.variant}{tag}.csv", index=False, encoding="utf-8")
    v = verdict(d)
    with pd.option_context("display.width", 250, "display.max_colwidth", 60):
        print(v.round(4).to_string())
    bad = [h for h, r in v.iterrows() if not passes(r) and (a.isolate or h not in TAX_CHANGED)]
    print(("PARITY (v4.3 settlement)" if a.v43_settlement else "MEASURED (owner P4 / C1 settlement)")
          + f" {a.variant}: {len(v) - len(bad)}/{len(v)} households match v4.3 (labels, metrics <= 1 bp, tax <= $1)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
