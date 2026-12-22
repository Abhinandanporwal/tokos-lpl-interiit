"""Project every candidate through the retirement engine on ONE scenario set (RE-16: same market paths for every portfolio).

The monthly set is made once by the path generator  (retirement_engine/retirement/path_generator.py), then cut into chunks of
paths; each (candidate, chunk) is one task for a pool of worker processes (the real tax engine makes a path cost ~5-15 s).
Path p of every candidate sees the same returns and inflation, so differences are paired and the standard error of a
difference is computed path by path (metrics.py).
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

from . import paths

ROW_KEYS = ("path", "year", "age_primary", "age_spouse", "phase", "inflation_index", "wages", "contributions", "social_security", "other_income", "annuity_income",
            "required_distribution", "target_amount_after_tax", "one_off_needs", "withdrawn_from_portfolio_gross", "tax_on_withdrawal", "withdrawn_from_portfolio_net",
            "withdrawn_by_pool", "shortfall", "costs", "rebalance_costs", "tax_federal", "tax_state", "tax_total", "net_spendable_after_tax", "balance_taxable", "balance_tax_deferred",
            "balance_roth", "balance_annuity_nonqualified", "balance_other_tax_free", "balance_excluded", "wealth_end")
DEFAULT_REBALANCING = {"enabled": True, "calendar_months": 12, "band_relative": None, "band_absolute": None}


def _slice(scen: dict, p0: int, p1: int) -> dict:
    s = dict(scen)
    s["class_return"] = scen["class_return"][p0:p1]
    s["inflation"] = scen["inflation"][p0:p1]
    s["paths"] = p1 - p0
    return s


def apply_scope_guard() -> None:
    """D-025 (loop round 5): annual rebalancing may only trade accounts whose scope is "in_scope".

    CI schema: held-away assets count in the projection (wealth, withdrawals) but are "kept as it is". The retirement engine's
    rebalance.tradable excludes only "restricted" accounts, so held-away money was rebalanced too, and the default target (the
    starting class mix of everything tradable) moved when a proposal added a few small positions -> a spurious end-wealth gain
    (CL016: +$26k on a $1.5k change). Applied once per worker process; the same rule is used for the CI and every proposal.
    """
    paths.retirement()
    from retirement import rebalance as _rb
    if getattr(_rb, "_lpl_scope_guard", False):
        return
    _orig = _rb.tradable
    _rb.tradable = lambda acc: acc.get("scope", "in_scope") == "in_scope" and _orig(acc)
    _rb._lpl_scope_guard = True


def _task(args):
    """worker: one candidate on one chunk of paths -> compact rows (path index made global)"""
    label, persona, record, rsettings, scen, p0 = args
    paths.retirement()
    import retirement
    apply_scope_guard()
    t = time.time()
    res = retirement.project(persona, record, rsettings, scenario_set=scen)
    out = {"label": label, "p0": p0, "status": res.get("status"), "seconds": time.time() - t}
    if res.get("status") != "ok":
        out["problem"] = res.get("problems") or res.get("missing") or res.get("reason")
        return out
    rows = []
    for r in res["path"]:
        d = {k: r.get(k) for k in ROW_KEYS}
        d["path"] = int(r["path"]) + p0
        rows.append(d)
    rr = res.get("run_record") or {}
    out.update(rows=rows, flags=sorted(set(rr.get("flags") or [])), checks=res.get("checks"),
               tax_latency=(rr.get("tax_engine_latency") or rr.get("tax_latency")), settings_used=rr.get("settings"))
    return out


def scenario_set(ci: dict, persona: dict, last_age: float, n_paths: int, seed: int) -> tuple[dict, dict]:
    paths.retirement()
    from retirement import path_generator as G
    out = G.generate_for_portfolio(ci, persona, last_age=last_age, paths=n_paths, seed=seed)
    scen = out["scenario_set"]
    h = hashlib.sha256(json.dumps({"cr": scen["class_return"][:2], "seed": seed, "paths": n_paths, "months": scen.get("months")}, sort_keys=True, default=str).encode()).hexdigest()[:16]
    info = {"model": scen.get("model"), "paths": n_paths, "months": scen.get("months"), "seed": seed, "first_month": scen.get("first_month"), "key": h,
            "notes": list(scen.get("notes") or [])[:12], "horizon": out.get("horizon")}
    return scen, info


def run_all(persona: dict, cands: list[dict], settings: dict, log=print) -> dict:
    t0 = time.time()
    la = int(round(float(settings.get("last_age", 95))))
    n = int(settings.get("paths", 100))
    seed = int(settings.get("seed", 20261120))
    chunk = max(1, int(settings.get("chunk_paths", 4)))
    workers = int(settings.get("workers") or max(1, min(8, (os.cpu_count() or 2) - 2)))
    rsettings = {"last_age": la, "rebalancing": dict(DEFAULT_REBALANCING, **(settings.get("rebalancing") or {}))}
    ci = cands[0]["record"]
    scen, info = scenario_set(ci, persona, la, n, seed)
    live = [c for c in cands if c.get("status") == "ok" and c.get("record") is not None]
    tasks = [(c["label"], persona, c["record"], rsettings, _slice(scen, p0, min(n, p0 + chunk)), p0) for c in live for p0 in range(0, n, chunk)]
    log(f"  retirement: {len(live)} candidates x {n} paths to age {la:.0f} = {len(tasks)} tasks on {workers} workers")
    per = {c["label"]: {"rows": [], "flags": set(), "status": "ok", "problems": [], "seconds": 0.0, "checks": None} for c in live}
    done, errors = 0, []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_task, t) for t in tasks]
        for f in as_completed(futs):
            try:
                r = f.result()
            except Exception as e:  # noqa: BLE001 - a worker crash is reported, never raised
                r = {"label": None, "status": "failed", "problem": f"{type(e).__name__}: {e}"}
            done += 1
            if r.get("label") is None:
                errors.append(r.get("problem"))
                log(f"    worker failed: {r.get('problem')}")
                continue
            P = per[r["label"]]
            P["seconds"] += r.get("seconds") or 0.0
            if r.get("status") != "ok":
                P["status"] = r.get("status") or "failed"
                P["problems"].append(r.get("problem"))
                continue
            P["rows"] += r["rows"]
            P["flags"].update(r.get("flags") or [])
            if r["p0"] == 0:
                P["checks"] = r.get("checks")
            if done % max(1, len(tasks) // 10) == 0:
                log(f"    {done}/{len(tasks)} tasks, {time.time() - t0:.0f}s")
    for P in per.values():
        if not P["rows"] and P["status"] == "ok":
            P["status"], P["problems"] = "failed", (P["problems"] or []) + errors[:3]
        P["flags"] = sorted(P["flags"])
        P["rows"].sort(key=lambda r: (r["path"], r["year"]))
        P["problems"] = [str(p)[:400] for p in P["problems"]][:5]
    return {"scenario": info, "settings": rsettings, "per": per, "workers": workers, "seconds": round(time.time() - t0, 1)}
