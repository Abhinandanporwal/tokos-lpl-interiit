"""PARAM verification task for the tax-engine swap in the projection engine (RE-157).  Runs on a compute node, prints ONE JSON line.

    python verify_case.py --engine TREE --case case_1_single_retiree --paths 5 --seed 20261120 --rows OUT/rows.json          # project: one projection (path generator, real tax, indexed_by_law)
    python verify_case.py --engine TREE --case case_1_single_retiree --mode poison                                          # tax at price level 1.0 after a high level must equal a fresh 1.0

The tax engine v3 switches (ANNUAL_TAX_POLICY_CACHE, ANNUAL_TAX_POLICY_INDEX) are read from the environment of the process, so the two modes are two processes (set in the task).
The line holds: digest of every path-year row (sha256 of the rows as sorted JSON), totals, latency, and which engine and switches were actually in force."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
import time


def canon(x):
    return json.dumps(x, sort_keys=True, default=str, separators=(",", ":"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--case", default="case_1_single_retiree")
    ap.add_argument("--paths", type=int, default=5)
    ap.add_argument("--seed", type=int, default=20261120)
    ap.add_argument("--last-age", type=int, default=100)
    ap.add_argument("--thresholds", default="indexed_by_law")
    ap.add_argument("--mode", default="project", choices=["project", "poison"])
    ap.add_argument("--rows")
    a = ap.parse_args()
    sys.path.insert(0, a.engine)
    os.chdir(a.engine)
    import retirement
    from retirement import path_generator as G
    from retirement import tax_real

    cdir = os.path.join(a.engine, "test_cases", a.case)
    persona = retirement.load_json(os.path.join(cdir, "persona.json"))
    ci = retirement.load_json(os.path.join(cdir, "ci.json"))
    settings = {"tax_part": "real", "last_age": a.last_age, "tax_thresholds": a.thresholds}
    scen = G.generate_for_portfolio(ci, persona, last_age=a.last_age, paths=a.paths, seed=a.seed)["scenario_set"]
    info = {"case": a.case, "mode": a.mode, "paths": a.paths, "seed": a.seed, "last_age": a.last_age, "thresholds": a.thresholds,
            "env": {k: os.environ.get(k) for k in ("ANNUAL_TAX_POLICY_CACHE", "ANNUAL_TAX_POLICY_INDEX")}}

    if a.mode == "poison":
        captured = []
        orig = tax_real.RealTax._compute

        def spy(self, f):
            captured.append(copy.deepcopy(f))
            return orig(self, f)
        tax_real.RealTax._compute = spy
        res = retirement.project(persona, ci, settings, scenario_set=scen)
        tax_real.RealTax._compute = orig
        info["status"] = res.get("status")
        if res.get("status") != "ok" or not captured:
            print(json.dumps(dict(info, ok=False, why="projection did not run", reason=res.get("reason"))))
            return
        hi = max(captured, key=lambda f: float(f.get("price_level", 1.0)))
        lo = min(captured, key=lambda f: float(f.get("price_level", 1.0)))
        lo1 = dict(lo, price_level=1.0)
        hi_level = float(hi.get("price_level", 1.0))
        rt = tax_real.RealTax(persona, settings)
        r_hi_1 = canon(rt._compute(hi))        # high level first, then level 1.0, then the high level again, then level 1.0 again, all on ONE engine object
        r_lo_1 = canon(rt._compute(lo1))
        r_hi_2 = canon(rt._compute(hi))
        r_lo_2 = canon(rt._compute(lo1))
        fresh = tax_real.RealTax(persona, settings)
        r_lo_fresh = canon(fresh._compute(lo1))
        fresh2 = tax_real.RealTax(persona, settings)
        r_hi_fresh = canon(fresh2._compute(hi))
        checks = {"hi_repeat_equal": r_hi_1 == r_hi_2, "lo_after_hi_equal_lo_before": r_lo_1 == r_lo_2, "lo_after_hi_equal_fresh": r_lo_1 == r_lo_fresh, "hi_equal_fresh": r_hi_1 == r_hi_fresh,
                  "levels_really_differ": r_hi_1 != r_lo_1}
        print(json.dumps(dict(info, ok=all(checks.values()), checks=checks, hi_level=hi_level, n_calls_seen=len(captured), engine_path=os.path.dirname(tax_real.__file__))))
        return

    t0 = time.time()
    res = retirement.project(persona, ci, settings, scenario_set=scen)
    sec = time.time() - t0
    info.update(status=res.get("status"), seconds=round(sec, 2))
    if res.get("status") != "ok":
        print(json.dumps(dict(info, reason=res.get("reason") or res.get("problems"))))
        return
    rows = res["path"]
    rr = res.get("run_record") or {}
    import annual_tax.policy as pm
    pol_cls = next((c for c in vars(pm).values() if isinstance(c, type) and c.__name__ == "Policy"), None)
    info.update(digest=hashlib.sha256(canon(rows).encode()).hexdigest(), n_rows=len(rows),
                tax_total_sum=round(sum(float(r.get("tax_total") or 0.0) for r in rows), 2), tax_federal_sum=round(sum(float(r.get("tax_federal") or 0.0) for r in rows), 2),
                tax_state_sum=round(sum(float(r.get("tax_state") or 0.0) for r in rows), 2), wealth_end_sum=round(sum(float(r.get("wealth_end") or 0.0) for r in rows if r.get("wealth_end") is not None), 2),
                shortfall_rows=sum(1 for r in rows if float(r.get("shortfall") or 0.0) > 0), tax_latency=rr.get("tax_engine_latency"), engine_flags=sorted(set(rr.get("flags") or []))[:12],
                policy_module=getattr(pm, "__file__", None), index_on=getattr(pm, "_INDEX_ON", None), has_cache_api=hasattr(pm, "_PARSE_CACHE"), policy_class=bool(pol_cls))
    if a.rows:
        os.makedirs(os.path.dirname(a.rows) or ".", exist_ok=True)
        with open(a.rows, "w", encoding="utf-8") as fh:
            fh.write(canon(rows))
    print(json.dumps(info, default=str))


if __name__ == "__main__":
    main()
