"""Every check of optengine in the right order, with RAM-safe parallelism, and one pass / fail table (PROMPT section 6, phase 6).

python tools/run_all_gates.py [--jobs 8] [--skip-gates] [--skip-batch] [--batch 20]

  A  unit tests       every tests/test_*.py, up to --parallel files at once (each is one process, ~0.4-1 GB)
  B  v4.3 gates       compare_grid (phase 3) and compare_strategies main + milp, v4.3's settlement swapped in (test only)
  C  generator batch  tools/robustness.py --batch N: N random generator households, run end to end, every file re-checked

Jobs are single-threaded (OMP / OPENBLAS / MKL = 1); a process starts only while >= 3 GB of RAM is free. Needs the team data
packages next to this folder (the unit tests and gates skip or fail without them: see docs/SHIPPING.md). Exit 1 on any FAIL.
Logs go to tests/_strat/gates/ (internal, never shipped).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from robustness import _free_gb  # noqa: E402

LOGS = ROOT / "tests" / "_strat" / "gates"
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
# heaviest first, so the long files start early
TESTS = ["test_strategies", "test_phase4", "test_phase5", "test_invariants", "test_contracts", "test_phase3", "test_phase2",
         "test_phase1", "test_data", "test_steps", "test_audit_core", "test_audit_intake", "test_audit_strategies",
         "test_audit_outputs", "test_synth", "test_transition_tax", "test_anchors", "test_annuities", "test_interim_quote", "test_schema_version", "test_rmd_social_security", "test_pi_writer_price", "test_a1_no_survivor", "test_cash_reserve_pin"]


def run(name: str, args: list[str]) -> dict:
    while _free_gb() < 3.0:
        time.sleep(15)
    LOGS.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with open(LOGS / f"{name}.log", "w", encoding="utf-8") as log:
        rc = subprocess.run([sys.executable, "-W", "ignore", *args], stdout=log, stderr=subprocess.STDOUT, env=ENV, cwd=ROOT).returncode
    lines = (LOGS / f"{name}.log").read_text(encoding="utf-8", errors="ignore").splitlines()
    key = [x for x in lines if "passed" in x or "PARITY" in x or "MEASURED" in x or "clean" in x]
    return {"name": name, "rc": rc, "secs": round(time.time() - t0), "result": (key[-1] if key else (lines[-1] if lines else ""))[:110]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--parallel", type=int, default=5, help="unit-test files at once")
    ap.add_argument("--batch", type=int, default=20)
    ap.add_argument("--skip-gates", action="store_true")
    ap.add_argument("--skip-batch", action="store_true")
    a = ap.parse_args()
    rows, t0 = [], time.time()

    print(f"A: {len(TESTS)} unit-test files, {a.parallel} at a time", flush=True)
    with ThreadPoolExecutor(a.parallel) as ex:
        rows += list(ex.map(lambda t: run(t, [f"tests/{t}.py"]), TESTS))
    if not a.skip_gates:
        for name, args in [("gate_phase3_grid", ["tools/compare_grid.py", "--v43-settlement", "--isolate", "--jobs", str(a.jobs)]),
                           ("gate_phase4_main", ["tools/compare_strategies.py", "--v43-settlement", "--isolate", "--jobs", str(a.jobs)]),
                           ("gate_phase4_milp", ["tools/compare_strategies.py", "--variant", "milp", "--v43-settlement", "--isolate",
                                                 "--jobs", str(a.jobs)])]:
            print(f"B: {name}", flush=True)
            rows.append(run(name, args))
    if not a.skip_batch:
        print(f"C: generator batch of {a.batch}", flush=True)
        rows.append(run("batch_generator", ["tools/robustness.py", "--batch", str(a.batch), "--jobs", str(a.jobs)]))

    print("\n| check | result | seconds | verdict |\n|---|---|---|---|")
    for r in rows:
        print(f"| {r['name']} | {r['result']} | {r['secs']} | {'PASS' if r['rc'] == 0 else 'FAIL'} |")
    bad = [r["name"] for r in rows if r["rc"]]
    print(f"\n{len(rows) - len(bad)}/{len(rows)} PASS in {time.time() - t0:.0f} s" + (f"; FAIL: {', '.join(bad)}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
