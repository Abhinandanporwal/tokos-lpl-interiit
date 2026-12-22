"""Latency test of one retirement engine copy on one test case, in harness mode (4-path tasks, one project call each), in a fresh process.
    python latency_test.py <retirement_engine_dir> <case_dir> <n_paths> <out.json>
Measures: import time, first tax call (cold), per-tax-call latency of every computed call (mean, median, p95, p99, max), time of each 4-path task
(the first one pays the cold start), total projection wall time. Same seed, last age and settings as the comparison harness."""
import json
import statistics
import sys
import time
from pathlib import Path

rdir, case, n, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
sys.path.insert(0, str(rdir))
t = time.perf_counter()
import retirement
from retirement import path_generator as G, rebalance as _rb, tax_real as TR
import_s = time.perf_counter() - t

_orig_t = _rb.tradable
_rb.tradable = lambda acc: acc.get("scope", "in_scope") == "in_scope" and _orig_t(acc)
CALLS = []
_orig = TR.RealTax._compute


def _timed(self, f):
    t0 = time.perf_counter()
    r = _orig(self, f)
    CALLS.append(time.perf_counter() - t0)
    return r


TR.RealTax._compute = _timed


def sl(scen, p0, p1):
    s = dict(scen); s["class_return"] = scen["class_return"][p0:p1]; s["inflation"] = scen["inflation"][p0:p1]; s["paths"] = p1 - p0
    s["first_path"] = int(scen.get("first_path", 0)) + p0
    return s


persona, ci = retirement.load_json(case / "persona.json"), retirement.load_json(case / "ci.json")
scen = G.generate_for_portfolio(ci, persona, last_age=100, paths=n, seed=20261120)["scenario_set"]
rs = {"last_age": 100, "rebalancing": {"enabled": True}}
task_s = []
t_all = time.perf_counter()
for p0 in range(0, n, 4):
    t0 = time.perf_counter()
    res = retirement.project(persona, ci, rs, scenario_set=sl(scen, p0, min(n, p0 + 4)))
    task_s.append(time.perf_counter() - t0)
    assert res["status"] == "ok", res.get("reason")
wall = time.perf_counter() - t_all
ms = sorted(1000 * x for x in CALLS)
q = lambda p: ms[min(len(ms) - 1, int(p * len(ms)))]
json.dump({"engine": rdir.name, "case": case.name, "paths": n, "import_s": round(import_s, 3), "wall_s": round(wall, 3), "task_s": [round(x, 3) for x in task_s],
           "first_task_s": round(task_s[0], 3), "later_task_median_s": round(statistics.median(task_s[1:]), 3) if len(task_s) > 1 else None,
           "computed_calls": len(ms), "call_ms_mean": round(statistics.mean(ms), 3), "call_ms_median": round(statistics.median(ms), 3), "call_ms_p95": round(q(0.95), 3),
           "call_ms_p99": round(q(0.99), 3), "call_ms_max": round(ms[-1], 3), "first_call_ms": round(1000 * CALLS[0], 1), "tax_total_s": round(sum(CALLS), 3)},
          open(out, "w"), indent=1)
print(case.name, rdir.name, round(wall, 1), flush=True)
