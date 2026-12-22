"""Layer 3: end to end. Same projection (all path rows, run flags, number of tax calls) on one engine copy; compare the outputs of two copies.
    python e2e.py <retirement_engine_dir> <case_dir> <n_paths> <chunked|single> <out.json>"""
import hashlib
import json
import sys
import time
from pathlib import Path

rdir, case, n, mode, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
sys.path.insert(0, str(rdir))
import retirement
from retirement import path_generator as G, rebalance as _rb

_orig = _rb.tradable
_rb.tradable = lambda acc: acc.get("scope", "in_scope") == "in_scope" and _orig(acc)


def sl(scen, p0, p1):
    s = dict(scen); s["class_return"] = scen["class_return"][p0:p1]; s["inflation"] = scen["inflation"][p0:p1]; s["paths"] = p1 - p0
    s["first_path"] = int(scen.get("first_path", 0)) + p0
    return s


persona, ci = retirement.load_json(case / "persona.json"), retirement.load_json(case / "ci.json")
scen = G.generate_for_portfolio(ci, persona, last_age=100, paths=n, seed=20261120)["scenario_set"]
rs = {"last_age": 100, "rebalancing": {"enabled": True}}
tasks = [(p0, min(n, p0 + 4)) for p0 in range(0, n, 4)] if mode == "chunked" else [(0, n)]
rows, flags, calls = [], set(), 0
t0 = time.time()
for p0, p1 in tasks:
    res = retirement.project(persona, ci, rs, scenario_set=sl(scen, p0, p1))
    assert res["status"] == "ok", res.get("reason")
    for r in res["path"]:
        d = dict(r); d["path"] = int(r["path"]) + p0; rows.append(d)
    rr = res.get("run_record") or {}
    flags.update(rr.get("flags") or [])
    calls += int((rr.get("tax_engine_latency") or {}).get("calls") or 0)
wall = time.time() - t0
rows.sort(key=lambda r: (r["path"], r["year"]))
dump = lambda o: json.dumps(o, sort_keys=True, default=str)
rec = {"engine": rdir.name, "case": case.name, "mode": mode, "paths": n, "wall_s": round(wall, 2), "rows": len(rows), "rows_hash": hashlib.sha256(dump(rows).encode()).hexdigest(),
       "flags": len(flags), "flags_hash": hashlib.sha256(dump(sorted(flags)).encode()).hexdigest(), "tax_calls": calls}
json.dump(rec, open(out, "w"), indent=1)
print(rec["case"], mode, rdir.name, rec["wall_s"], "s", rec["rows_hash"][:10], rec["flags_hash"][:10], flush=True)
