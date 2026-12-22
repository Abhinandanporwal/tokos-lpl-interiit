"""Layer 1: every tax call of a real projection, answered by the fast path and by the reference engine, whole adapter result compared with ==.
    python equiv_logged.py <tax_engine_10x_dir> <case_dir> <n_paths> <out.json>
The reference answer is the same code with the fast path switched off (tax_real.USE_FAST = False), i.e. the unchanged engine call."""
import json
import sys
import time
from pathlib import Path

rdir, case, n, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
sys.path.insert(0, str(rdir))
import retirement
from retirement import fast_federal as FF, path_generator as G, tax_real as TR

LOG = []
_orig = TR.RealTax._compute


def hook(self, f):
    LOG.append((self, dict(f, early_events=[dict(e) for e in (f.get("early_events") or [])])))
    return _orig(self, f)


TR.RealTax._compute = hook
persona, ci = retirement.load_json(case / "persona.json"), retirement.load_json(case / "ci.json")
scen = G.generate_for_portfolio(ci, persona, last_age=100, paths=n, seed=20261120)["scenario_set"]
retirement.project(persona, ci, {"last_age": 100, "rebalancing": {"enabled": True}}, scenario_set=scen)
TR.RealTax._compute = _orig
rt = LOG[0][0]
calls = [f for _, f in LOG]
FF.STATS.update(fast=0, fallback=0)
rt.notes.clear()
TR.USE_FAST = True
t = time.perf_counter()
fast_res = [rt._compute(f) for f in calls]
fast_s = time.perf_counter() - t
fast_notes, st = set(rt.notes), dict(FF.STATS)
rt.notes.clear()
TR.USE_FAST = False
t = time.perf_counter()
ref_res = [rt._compute(f) for f in calls]
ref_s = time.perf_counter() - t
ref_notes = set(rt.notes)
TR.USE_FAST = True
bad = [i for i, (a, b) in enumerate(zip(fast_res, ref_res)) if a != b]
rec = {"case": case.name, "paths": n, "calls": len(calls), "fast_path_calls": st["fast"], "fallback_calls": st["fallback"], "unequal_results": len(bad),
       "notes_equal": fast_notes == ref_notes, "n_notes": len(ref_notes), "fast_ms_per_call": round(1000 * fast_s / len(calls), 4), "reference_ms_per_call": round(1000 * ref_s / len(calls), 4)}
if bad:
    i = bad[0]
    rec["first_difference"] = {k: [fast_res[i][k], ref_res[i][k]] for k in fast_res[i] if fast_res[i][k] != ref_res[i][k]}
json.dump(rec, open(out, "w"), indent=1, default=str)
print(json.dumps(rec, default=str), flush=True)
