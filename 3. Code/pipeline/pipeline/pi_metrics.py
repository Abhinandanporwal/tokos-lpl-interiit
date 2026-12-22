"""PI METRICS (D-048): the colleague PI_METRICS_SPECIFICATION (M1-M8, C1-C8) computed from the retirement engine's per-path rows, with the corrections found in the review (MASTER_ENGINE_2026-11-19/PI_METRICS_REVIEW.md).

Input = `retirement.project(...)["path"]` for the CI and for the PI on the SAME scenario set: rows with path, age_primary, wealth_end, shortfall, target_amount_after_tax.
    from pi_metrics import vectors, single, paired
    vc, vp = vectors(res_ci["path"]), vectors(res_pi["path"])
    single(vc, ages=(80, 90)); paired(vc, vp, ages=(80, 90))
Differences from the specification (each is a reviewed correction, not a new metric): the Dominance score counts a metric only when the PAIRED interval excludes zero (otherwise 0, so noise does not make a PI 'dominate'); the success gate is RELATIVE
(pipeline/gates.py: no fixed floor); goal completion with no stated need is null, not 1; wealth is real and BEFORE liquidation tax (labelled in the output)."""
from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Sequence

SHORT_TOL = 0.5                                   # dollars, as in the engine's own failure test


def vectors(rows: Sequence[dict]) -> Dict[str, list]:
    """per-path vectors, ordered by path index"""
    by: Dict[int, List[dict]] = {}
    for r in rows:
        by.setdefault(r["path"], []).append(r)
    paths = sorted(by)
    dep, wt, short, need = [], [], [], []
    for p in paths:
        rs = sorted(by[p], key=lambda r: r["year"])
        d = next((r["age_primary"] for r in rs if r["shortfall"] > SHORT_TOL), None)
        dep.append(d)
        wt.append(rs[-1]["wealth_end"])
        short.append(sum(r["shortfall"] for r in rs))
        need.append(sum(r.get("target_amount_after_tax") or 0.0 for r in rs))
    return {"paths": paths, "depletion_age": dep, "wealth_T": wt, "short": short, "need": need}


def quantile(xs: Sequence[float], q: float) -> float:
    s = sorted(xs)
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def wilson(k: int, n: int, z: float = 1.96):
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def lasts(d: Optional[float], age: float) -> bool:
    return d is None or d > age


def single(v: Dict[str, list], ages: Sequence[float] = (80, 90)) -> dict:
    n = len(v["paths"])
    out = {"n_paths": n, "basis": "real 2026 dollars, before liquidation tax"}
    for a in ages:
        k = sum(lasts(d, a) for d in v["depletion_age"])
        lo, hi = wilson(k, n)
        out[f"success_to_{int(a)}"] = {"value": k / n, "wilson95": (lo, hi)}
    fails = [d for d in v["depletion_age"] if d is not None]
    out["median_depletion_age_given_failure"] = {"value": quantile(fails, 0.5) if fails else None, "status": "ok" if fails else "no_failures"}
    w = v["wealth_T"]
    out["wealth_T"] = {"p5": quantile(w, 0.05), "p10": quantile(w, 0.10), "median": quantile(w, 0.5), "p90": quantile(w, 0.90), "mean": sum(w) / n,
                       "note": "p5/p10 are 0 when more than 5%/10% of paths deplete; the mean is skewed (advisor view only)"}
    out["goal_completion_mean"] = (sum(1 - s / nd for s, nd in zip(v["short"], v["need"]) if nd > 0) / sum(1 for nd in v["need"] if nd > 0)) if any(nd > 0 for nd in v["need"]) else None
    return out


def _boot_median_diff(delta: Sequence[float], n_boot: int = 2000, seed: int = 11):
    r = random.Random(seed)
    m = len(delta)
    xs = sorted(quantile([delta[r.randrange(m)] for _ in range(m)], 0.5) for _ in range(n_boot))
    return xs[int(0.025 * n_boot)], xs[int(0.975 * n_boot)]


def sign_if_resolved(lo: float, hi: float) -> int:
    return 1 if lo > 0 else (-1 if hi < 0 else 0)


def paired(vc: Dict[str, list], vp: Dict[str, list], ages: Sequence[float] = (80, 90)) -> dict:
    """PI minus CI on the same paths (C1-C8)"""
    if vc["paths"] != vp["paths"]:
        raise ValueError("CI and PI must be projected on the same paths")
    n = len(vc["paths"])
    out = {"n_paths": n}
    for a in ages:
        b = sum(1 for dc, dp in zip(vc["depletion_age"], vp["depletion_age"]) if lasts(dc, a) and not lasts(dp, a))     # CI lasts, PI does not
        c = sum(1 for dc, dp in zip(vc["depletion_age"], vp["depletion_age"]) if lasts(dp, a) and not lasts(dc, a))     # PI lasts, CI does not
        ds = 100.0 * (c - b) / n
        se = 100.0 * math.sqrt(b + c) / n                                       # the SAME standard error as pipeline/gates.py: the noise of the difference if the PI made no difference (McNemar null form; 20 Nov: the paired-variance form of the specification was dropped in both modules, see REVIEW_LOG M-040)
        out[f"d_success_points_{int(a)}"] = {"value": ds, "se_null": se, "ci95": (ds - 1.96 * se, ds + 1.96 * se), "b_only_ci": b, "c_only_pi": c,
                                              "reading": "no clear difference" if ds - 1.96 * se <= 0 <= ds + 1.96 * se else ("PI better" if ds > 0 else "PI worse")}
    wc, wp = vc["wealth_T"], vp["wealth_T"]
    delta = [x - y for x, y in zip(wp, wc)]
    untied = [(x, y) for x, y in zip(wp, wc) if x != y]
    pwin = sum(1 for x, y in untied if x > y) / len(untied) if untied else None
    out["prob_pi_beats_ci"] = {"value": pwin, "n_untied": len(untied), "se": math.sqrt(pwin * (1 - pwin) / len(untied)) if untied else None,
                               "note": "always read next to d_success_points: a gamble also wins on many paths"}
    mlo, mhi = _boot_median_diff(delta)
    out["d_wealth_median"] = {"value": quantile(delta, 0.5), "ci95_bootstrap": (mlo, mhi)}
    out["d_wealth_p10"] = quantile(wp, 0.10) - quantile(wc, 0.10)
    out["d_wealth_mean"] = sum(delta) / n
    cut = quantile(delta, 0.10)
    tail = [d for d in delta if d <= cut]
    out["cvar10_of_delta_wealth"] = sum(tail) / len(tail)
    gcs = lambda v: [1 - s / nd for s, nd in zip(v["short"], v["need"]) if nd > 0]
    gc_c, gc_p = gcs(vc), gcs(vp)
    out["d_goal_completion"] = (sum(gc_p) / len(gc_p) - sum(gc_c) / len(gc_c)) if gc_c else None          # null when no need is stated (the specification said 1.0)
    a90 = int(ages[-1])
    s_sign = sign_if_resolved(*out[f"d_success_points_{a90}"]["ci95"])
    m_sign = sign_if_resolved(mlo, mhi)
    p10_sign = (1 if out["d_wealth_p10"] > 0 else -1 if out["d_wealth_p10"] < 0 else 0)
    dom = s_sign + m_sign + p10_sign
    out["dominance_score"] = {"value": dom, "parts": {"success": s_sign, "median_wealth": m_sign, "p10_wealth": p10_sign},
                              "label": "dominates" if dom == 3 else "dominated" if dom == -3 else "trade-off / not resolved",
                              "rule": "a part counts only when its paired interval excludes zero (success, median); P10 counts by sign (a tie at 0 counts 0)"}
    return out
