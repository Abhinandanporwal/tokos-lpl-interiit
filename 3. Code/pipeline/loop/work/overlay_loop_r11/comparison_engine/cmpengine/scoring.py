"""Scales, gates, the three decision modes, the incumbency hurdle, the weight sweep and the confidence grade.
docs/DECISION_DESIGN.md is the design; docs/METRICS.md lists every scale. Every constant here is a stated convention (DECISIONS.md).
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np

from .dominance import K_SE
from .persona import BLOCK_OF, PILLAR_NAMES, PILLARS, persona_weights

HURDLE_POINTS = 3.0                 # a PI must beat the CI by this many points out of 100 (FIXED and PERSONA modes)
TIE_POINTS = 1.0                    # two PIs within this many points: the lower Day-0 cost wins
FIXED_BACKTEST_WEIGHT = 0.40
FIXED_INSIDE = {"B1": 0.40, "B2": 0.40, "B3": 0.20, "R1": 0.50, "R2": 0.30, "R3": 0.20}
GATE_LOSS_GRACE = 1.25              # DESCRIPTION ONLY since  (the descriptive B1 scale below); the G1 gate no longer uses it: the client's own limit plus the measured noise of the fall
GOALS_SUCCESS_MARGIN = 0.025        # GOALS mode: 2.5 points of probability, or 2 paired standard errors if larger
GOALS_DRAWDOWN_MARGIN = 0.03
GOALS_WEALTH_TIE = 0.01
MODES = ("persona", "fixed", "goals")

# metric -> (pillar, weight inside the pillar, plain-language scale)
SCALE_TEXT = {
    "max_drawdown": ("B1", 0.40, "100 if the worst fall is half the client's loss limit or less; 0 at 1.25 x the limit"),
    "cvar_95_monthly": ("B1", 0.20, "100 at 0; 0 when the average of the worst 5% of months loses half the client's loss limit"),
    "worst_12m": ("B1", 0.20, "100 if no 12-month loss; 0 when the worst 12 months lose the full loss limit"),
    "months_to_recover": ("B1", 0.20, "100 if recovered at once; 0 at 36 months or never recovered"),
    "after_tax_cagr_real": ("B2", 0.30, "50 = the CI; +/-25 points per 1% a year of real after-tax growth above / below the CI"),
    "sharpe": ("B2", 0.20, "0 at 0, 100 at a Sharpe ratio of 1.0"),
    "sortino": ("B2", 0.15, "0 at 0, 100 at a Sortino ratio of 1.5"),
    "m2": ("B2", 0.20, "50 = the CI; +/-25 points per 1% a year of return at equal risk (M2) above / below the CI"),
    "win_share": ("B2", 0.15, "the share of rolling windows (longest length) in which the candidate ended ahead of the CI after tax; the CI = 50"),
    "tax_drag": ("B3", 0.35, "100 at no tax drag; 0 at 2% a year"),
    "fee_and_cost_drag": ("B3", 0.35, "100 at no fee or trade-cost drag; 0 at 2% a year"),
    "break_even": ("B3", 0.30, "100 if no Day-0 cost or it is earned back at once; 0 if not earned back within 10 years (historical, else forward formula)"),
    "success_probability": ("R1", 0.50, "0 at a 50% chance the plan is fully funded to the last age; 100 at 95% or more"),
    "unfunded_share_mean": ("R1", 0.25, "100 when no spending is left unfunded; 0 when 10% of lifetime spending is unfunded on average"),
    "depletion_age_p10": ("R1", 0.25, "bad-case (10th percentile) age the money runs out, from the withdrawal start age (0) to beyond the last age (100)"),
    "terminal_wealth_median": ("R2", 0.45, "100 = the best candidate; 0 at half the best candidate's median real wealth at the last age"),
    "terminal_wealth_p10": ("R2", 0.30, "100 = the best candidate; 0 at half the best candidate's bad-case (10th percentile) wealth"),
    "legacy_probability": ("R2", 0.25, "0 at a 50% chance of meeting the legacy goal, 100 at 95% (used only when the client has a goal)"),
    "lifetime_tax_and_costs_median": ("R3", 1.00, "100 = the cheapest candidate; 0 when 50% more than the cheapest (median lifetime tax plus costs)"),
}


def _clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


# ---------------------------------------------------------------------------------------------- metric values
def metric_values(c: dict, ci: dict, cands: list[dict], f: dict) -> dict:
    """-> {metric: {"raw", "value" 0..1 or None}} for one candidate"""
    L = f["loss_limit"]
    bt, rt = c["bt"], c["rt"]
    ci_bt = ci["bt"]
    out = {}

    def put(k, raw, val):
        out[k] = {"raw": raw, "value": None if val is None else round(_clip(val), 4)}

    if bt.get("status") == "ok":
        x = abs(bt["max_drawdown"])
        put("max_drawdown", bt["max_drawdown"], (GATE_LOSS_GRACE * L - x) / ((GATE_LOSS_GRACE - 0.5) * L))
        put("cvar_95_monthly", bt["cvar_95_monthly"], 1 - bt["cvar_95_monthly"] / (L / 2))
        put("worst_12m", bt["worst_12m"], 1 - max(0.0, -bt["worst_12m"]) / L)
        m = bt.get("months_to_recover")
        put("months_to_recover", m, (1.0 if x < 0.02 else 0.0) if m is None else 1 - m / 36)
        if ci_bt.get("status") == "ok":
            put("after_tax_cagr_real", bt["after_tax_cagr_real"], 0.5 + (bt["after_tax_cagr_real"] - ci_bt["after_tax_cagr_real"]) / 0.04)
            put("m2", bt.get("m2"), None if bt.get("m2") is None or ci_bt.get("m2") is None else 0.5 + (bt["m2"] - ci_bt["m2"]) / 0.04)
        put("sharpe", bt.get("sharpe"), None if bt.get("sharpe") is None else bt["sharpe"] / 1.0)   # LOOP D-045 (r11): a back-test with no downside months (an all-cash portfolio) has no Sharpe / Sortino ratio: missing, not a crash
        put("sortino", bt.get("sortino"), None if bt.get("sortino") is None else bt["sortino"] / 1.5)
        if c is ci:
            put("win_share", None, 0.5)
        else:
            ws = (bt.get("vs_ci") or {}).get("win_share_after_tax")
            put("win_share", ws, ws)
        put("tax_drag", bt["tax_drag"], 1 - (bt["tax_drag"] or 0.0) / 0.02)
        put("fee_and_cost_drag", bt["fee_and_cost_drag"], 1 - (bt["fee_and_cost_drag"] or 0.0) / 0.02)
        share = (c.get("day0_cost") or {}).get("share_of_value") or 0.0
        vs = bt.get("vs_ci") or {}
        if c is ci or share < 0.0005:
            put("break_even", 0.0, 1.0)
        elif vs.get("break_even_months") is not None:
            put("break_even", vs["break_even_months"] / 12.0, 1 - vs["break_even_months"] / 120.0)
        elif vs.get("break_even_forward_years") is not None and math.isfinite(vs["break_even_forward_years"]):
            put("break_even", vs["break_even_forward_years"], 1 - vs["break_even_forward_years"] / 10.0)
        else:
            put("break_even", None, 0.0)
    if rt.get("status") == "ok":
        put("success_probability", rt["success_probability"], (rt["success_probability"] - 0.5) / 0.45)
        put("unfunded_share_mean", rt["unfunded_share_mean"], 1 - rt["unfunded_share_mean"] / 0.10)
        la, ws = rt["last_age"], f["withdrawal_start_age"]
        a10 = rt["depletion_age_p10"]
        put("depletion_age_p10", None if a10 > la else a10, 1.0 if a10 > la else ((a10 - ws) / (la - ws) if la > ws else 1.0))
        ok = [k["rt"] for k in cands if k["rt"].get("status") == "ok"]
        for key in ("terminal_wealth_median", "terminal_wealth_p10"):
            best = max(o[key] for o in ok)
            put(key, rt[key], 1.0 if best <= 0 else 1 - (best - rt[key]) / (0.5 * best))
        if rt.get("legacy_probability") is not None:
            put("legacy_probability", rt["legacy_probability"], (rt["legacy_probability"] - 0.5) / 0.45)
        lo = min(o["lifetime_tax_and_costs_median"] for o in ok)
        denom = 0.5 * max(lo, 0.02 * max(1.0, f["investable_wealth"]))
        put("lifetime_tax_and_costs_median", rt["lifetime_tax_and_costs_median"], 1 - (rt["lifetime_tax_and_costs_median"] - lo) / denom)
    return out


def pillar_scores(mv: dict) -> dict:
    """-> {pillar: score 0..100 or None}; a metric that could not be computed is left out and the others re-weighted"""
    acc = {p: [0.0, 0.0] for p in PILLARS}
    for k, d in mv.items():
        if d["value"] is None or k not in SCALE_TEXT:
            continue
        p, w, _ = SCALE_TEXT[k]
        acc[p][0] += w * d["value"]
        acc[p][1] += w
    return {p: (round(100 * s / w, 2) if w > 0 else None) for p, (s, w) in acc.items()}


# ---------------------------------------------------------------------------------------------- gates
def gates(c: dict, f: dict) -> dict:
    L = f["loss_limit"]
    bt, rt = c["bt"], c["rt"]
    G = {}
    if bt.get("status") == "ok":
        x = abs(bt["max_drawdown"])
        g1 = bt.get("g1")
        if g1 is None:                                      #: no simulated histories (fewer than 24 common months): the client's limit itself, no grace
            G["G1_loss_tolerance"] = {"pass": x <= L, "warn": False, "value": x, "limit": L, "absolute_ok": x <= L,
                                      "text": f"worst back-tested fall {x:.1%} vs the client's limit {L:.0%} (too few months for the resampling: the limit itself, no tolerance)", "violation": max(0.0, (x - L) / L)}
        elif c["kind"] == "current":                      #  (user, 23 Nov 2026): the current portfolio is judged against the limit alone, on the simulated histories
            ok = g1["absolute_ok"]
            G["G1_loss_tolerance"] = {"pass": ok, "warn": (x > L) and ok, "value": x, "limit": L, "absolute_ok": ok, "breach_share": g1["breach_share"],
                                      "text": f"worst back-tested fall {x:.1%} vs the client's limit {L:.0%}: it exceeds the limit in {g1['breach_share']:.0%} of resampled histories (the current portfolio fails when that is a majority)",
                                      "violation": max(0.0, g1["breach_share"] - 0.5)}
        else:                                               # a proposal: relative to the current portfolio, the paired form (no fixed grace)
            pr = g1.get("paired") or {"d": 0.0, "se": 0.0}
            fall = pr.get("fall")                                       #: AND its real worst fall is deeper than the current portfolio's beyond the bootstrap error of that difference (a Monte-Carlo-sized breach difference alone no longer fails)
            ok = not (pr["d"] > K_SE * pr["se"] + 1e-12 and (fall is None or fall["deeper_beyond_noise"]))
            G["G1_loss_tolerance"] = {"pass": ok, "warn": (x > L) and ok, "value": x, "limit": L, "absolute_ok": g1["absolute_ok"], "breach_share": g1["breach_share"], "paired": pr,
                                      "text": f"worst back-tested fall {x:.1%} vs the client's limit {L:.0%}: it exceeds the limit in {g1['breach_share']:.0%} of resampled histories against {g1.get('ci_breach_share', 0.0):.0%} for the current portfolio (fails only if it breaches on more histories beyond one standard error of the paired difference, {pr['se']:.1%}, AND its real worst fall is deeper than the current portfolio's beyond the bootstrap error of that difference)",
                                      "violation": max(0.0, pr["d"] - K_SE * pr["se"])}
        vs = bt.get("vs_ci") or {}
        if c["kind"] != "current":
            ok = vs.get("risk_direction_ok") is not False
            G["G2_risk_direction"] = {"pass": ok, "warn": False, "value": vs.get("risk_level"), "limit": f.get("risk_direction"),
                                      "text": f"client asked for '{f.get('risk_direction')}' risk vs today; the resampling test says the proposal's risk is '{vs.get('risk_level')}' ({'consistent' if ok else 'inconsistent'} with the answer)",
                                      "violation": 0.0 if ok else 1.0}
        ml = f.get("max_lockup_years")
        if ml is not None and (bt.get("locked_share") or 0) > 0 and bt.get("locked_frees_on"):
            vd = date.fromisoformat((f.get("valuation_date") or "2026-11-07")[:10])
            fo = date.fromisoformat(str(bt["locked_frees_on"])[:10] if len(str(bt["locked_frees_on"])) >= 10 else str(bt["locked_frees_on"]) + "-01")
            yrs = (fo - vd).days / 365.25
            G["G3_lockup"] = {"pass": yrs <= ml, "warn": False, "value": round(yrs, 2), "limit": ml, "violation": 0.0 if yrs <= ml else 1.0,
                              "text": f"{bt['locked_share']:.0%} locked by exit charges for {yrs:.1f} years vs the client's limit {ml} years"}
    ok = bt.get("status") == "ok" and rt.get("status") == "ok" and c.get("status") == "ok"
    G["G4_evidence"] = {"pass": ok, "warn": False, "violation": 0.0 if ok else 10.0,
                        "text": "both engines returned a result" if ok else f"missing evidence: back-test {bt.get('status')}, projection {rt.get('status')}, candidate {c.get('status')}"}
    return {"gates": G, "pass": all(g["pass"] for g in G.values()), "warnings": [g["text"] for g in G.values() if g.get("warn")],
            "violation": sum(g["violation"] for g in G.values())}


# ---------------------------------------------------------------------------------------------- weights per mode
def fixed_weights(backtest_weight: float = FIXED_BACKTEST_WEIGHT) -> dict:
    w = {p: (backtest_weight if BLOCK_OF[p] == "backtest" else 1 - backtest_weight) * FIXED_INSIDE[p] for p in PILLARS}
    return {"weights": w, "blocks": {"backtest": backtest_weight, "retirement": 1 - backtest_weight}, "drivers": [],
            "rule": f"fixed: back-test {backtest_weight:.0%} (B1 40 / B2 40 / B3 20 inside), projection {1 - backtest_weight:.0%} (R1 50 / R2 30 / R3 20 inside)"}


def total(ps: dict, w: dict) -> float | None:
    s, ww = 0.0, 0.0
    for p, x in ps.items():
        if x is not None:
            s += w[p] * x
            ww += w[p]
    return round(s / ww, 2) if ww > 0 else None


def contributions(win: dict, ref: dict, w: dict) -> list[dict]:
    """weighted points each pillar adds to (or takes from) the winner against the reference candidate"""
    rows = []
    for p in PILLARS:
        a, b = win["pillars"].get(p), ref["pillars"].get(p)
        if a is None or b is None:
            continue
        rows.append({"pillar": p, "name": PILLAR_NAMES[p], "weight": round(w[p], 4), "winner": a, "reference": b, "points": round(w[p] * (a - b), 2)})
    return sorted(rows, key=lambda r: -abs(r["points"]))


# ---------------------------------------------------------------------------------------------- decision, weighted modes
def decide_weighted(cands: list[dict], w: dict, hurdle: float = HURDLE_POINTS) -> dict:
    ci = cands[0]
    for c in cands:
        c["_score"] = total(c["pillars"], w)
    elig = [c for c in cands if c["gate"]["pass"] and c["_score"] is not None]
    ranking = [{"label": c["label"], "score": c["_score"], "eligible": c["gate"]["pass"]} for c in sorted(cands, key=lambda c: -(c["_score"] or -1))]
    if not elig:
        least = min(cands, key=lambda c: (c["gate"]["violation"], -(c["_score"] or 0)))
        return {"verdict": "no_suitable_candidate", "winner": least["label"], "ranking": ranking, "margin": None,
                "reason": f"no candidate passes every suitability gate; the least unsuitable is {least['label']} - present the trade-off to the client"}
    pis = sorted([c for c in elig if c is not ci], key=lambda c: -c["_score"])
    best = None
    if pis:
        top = pis[0]["_score"]
        near = [c for c in pis if top - c["_score"] <= TIE_POINTS]
        best = min(near, key=lambda c: ((c.get("day0_cost") or {}).get("amount") or 0.0, -c["_score"]))
    if ci in elig:
        if best is not None and best["_score"] >= ci["_score"] + hurdle:
            return {"verdict": "switch", "winner": best["label"], "ranking": ranking, "margin": round(best["_score"] - ci["_score"] - hurdle, 2), "reference": ci["label"],
                    "reason": f"{best['label']} scores {best['_score']:.1f} vs {ci['_score']:.1f} for the current portfolio, clearing the {hurdle:.0f}-point switching hurdle"}
        gap = None if best is None else round(best["_score"] - ci["_score"], 2)
        return {"verdict": "keep", "winner": ci["label"], "ranking": ranking, "margin": None if gap is None else round(hurdle - gap, 2),
                "reference": best["label"] if best else None,
                "reason": ("no proposal passes the suitability gates" if best is None else
                           f"the best proposal ({best['label']}, {best['_score']:.1f}) does not beat the current portfolio ({ci['_score']:.1f}) by the {hurdle:.0f}-point hurdle: switching is not worth its cost and uncertainty")}
    return {"verdict": "switch", "winner": best["label"], "ranking": ranking, "margin": None,
            "reference": ci["label"], "reason": f"the current portfolio fails a suitability gate ({'; '.join(g['text'] for g in ci['gate']['gates'].values() if not g['pass'])}); {best['label']} passes and scores highest"}


# ---------------------------------------------------------------------------------------------- decision, goals-priority mode
def _paired_se(a: dict, b: dict, key: str, fn) -> float:
    ks = sorted(set(a) & set(b))
    if len(ks) < 2:
        return 0.0
    d = np.array([float(fn(b[k])) - float(fn(a[k])) for k in ks])
    return float(d.std(ddof=1) / math.sqrt(len(ks)))


def decide_goals(cands: list[dict], f: dict) -> dict:
    ci = cands[0]
    steps = []
    alive = [c for c in cands if c["gate"]["pass"]]
    steps.append({"rung": "1 Suitability gates", "kept": [c["label"] for c in alive], "dropped": [c["label"] for c in cands if c not in alive],
                  "why": "a portfolio the client cannot hold is never chosen"})
    if not alive:
        least = min(cands, key=lambda c: c["gate"]["violation"])
        return {"verdict": "no_suitable_candidate", "winner": least["label"], "ladder": steps, "reason": "no candidate passes every suitability gate"}

    def rung(name, key_fn, se_fn, margin, why, higher=True):
        nonlocal alive
        vals = {c["label"]: key_fn(c) for c in alive}
        best_c = max(alive, key=lambda c: vals[c["label"]] if higher else -vals[c["label"]])
        bv = vals[best_c["label"]]
        keep, detail = [], {}
        for c in alive:
            m = max(margin, 2 * se_fn(best_c, c)) if se_fn else margin
            gap = (bv - vals[c["label"]]) if higher else (vals[c["label"]] - bv)
            detail[c["label"]] = {"value": vals[c["label"]], "gap_to_best": round(gap, 5), "margin": round(m, 5)}
            if gap <= m + 1e-12:
                keep.append(c)
        steps.append({"rung": name, "kept": [c["label"] for c in keep], "dropped": [c["label"] for c in alive if c not in keep], "best": best_c["label"], "detail": detail, "why": why})
        alive = keep

    pp = lambda c: c["rt"]["_per_path"]  # noqa: E731
    rung("2 Retirement income security", lambda c: c["rt"]["success_probability"], lambda a, b: _paired_se(pp(a), pp(b), "funded", lambda x: x["funded"]),
         GOALS_SUCCESS_MARGIN, "needs first: the chance the plan funds every year's spending to the last age (margin: 2.5 points or 2 paired standard errors)")
    if len(alive) > 1 and f.get("legacy_goal", 0) > 0 and f.get("legacy_importance") in ("nice_to_have", "essential"):
        g = f["legacy_goal"]
        rung("3 Legacy goal", lambda c: c["rt"]["legacy_probability"], lambda a, b: _paired_se(pp(a), pp(b), "t", lambda x: x["terminal"] >= g),
             GOALS_SUCCESS_MARGIN, f"the chance of leaving at least ${g:,.0f} (2026 dollars)")
    if len(alive) > 1:
        rung("4 Downside protection", lambda c: c["bt"]["max_drawdown"], None, GOALS_DRAWDOWN_MARGIN,
             "the worst back-tested fall after fees (margin: 3 points of drawdown)")
    if len(alive) > 1:
        # paired on the same paths: the best candidate (highest mean end wealth) drops another only if its mean path-by-path lead is more than
        # 1% of that candidate's mean end wealth AND more than two paired standard errors; the survivors go to the lowest Day-0 cost (the CI wins true ties)
        mean_t = {c["label"]: float(np.mean([x["terminal"] for x in pp(c).values()])) for c in alive}
        best_c = max(alive, key=lambda c: mean_t[c["label"]])
        keep, detail = [], {}
        for c in alive:
            a, b = pp(c), pp(best_c)
            ks = sorted(set(a) & set(b))
            d = np.array([b[k]["terminal"] - a[k]["terminal"] for k in ks]) if ks else np.zeros(1)
            lead = float(d.mean())
            se = float(d.std(ddof=1) / math.sqrt(len(d))) if len(d) > 1 else 0.0
            margin = max(GOALS_WEALTH_TIE * abs(mean_t[c["label"]]), 2 * se)
            detail[c["label"]] = {"value": mean_t[c["label"]], "gap_to_best": round(lead, 2), "margin": round(margin, 2),
                                  "best_richer_share": float(np.mean(d > 0)) if c is not best_c else None}
            if lead <= margin:
                keep.append(c)
        win = min(keep, key=lambda c: ((c.get("day0_cost") or {}).get("amount") or 0.0, -mean_t[c["label"]]))
        steps.append({"rung": "5 Efficiency (wealth)", "kept": [win["label"]], "dropped": [c["label"] for c in alive if c is not win], "best": best_c["label"],
                      "detail": detail, "within_margin": [c["label"] for c in keep],
                      "why": "mean real wealth at the last age, paired on the same paths: a lead counts only above 1% and two paired standard errors; among candidates within that margin, the lowest Day-0 cost wins (keeping the CI costs nothing)"})
        alive = [win]
    win = alive[0]
    verdict = "keep" if win is ci else "switch"
    last = steps[-1]
    reason = (f"{win['label']} is the only candidate left after the rung '{last['rung']}'" if verdict == "switch" else
              f"the current portfolio is still standing after every rung: no proposal is materially better on what matters most to this client")
    return {"verdict": verdict, "winner": win["label"], "ladder": steps, "reason": reason}


# ---------------------------------------------------------------------------------------------- sweep and confidence
def sweep(cands: list[dict], step: float = 0.05) -> dict:
    rows = []
    for i in range(int(round(1 / step)) + 1):
        bw = round(i * step, 4)
        d = decide_weighted([dict(c) for c in cands], fixed_weights(bw)["weights"])
        rows.append({"backtest_weight": bw, "winner": d["winner"], "verdict": d["verdict"]})
    ranges = {}
    for r in rows:
        ranges.setdefault(r["winner"], []).append(r["backtest_weight"])
    return {"rows": rows, "ranges": {k: {"from": min(v), "to": max(v), "share_of_range": round(len(v) / len(rows), 3)} for k, v in ranges.items()}}


def confidence(selected: dict, others: dict, sw: dict, mode: str) -> dict:
    winners = [selected["winner"]] + [o["winner"] for o in others.values()]
    agree = sum(1 for w in winners if w == selected["winner"])
    margin = selected.get("margin")
    stab = (sw["ranges"].get(selected["winner"]) or {}).get("share_of_range", 0.0)
    if selected["verdict"] == "no_suitable_candidate":
        grade = "LOW"
    elif agree == len(winners) and (margin is None or margin >= HURDLE_POINTS) and stab >= 0.6:
        grade = "HIGH"
    elif agree >= 2 and (margin is None or margin >= 0.5 * HURDLE_POINTS or stab >= 0.5):
        grade = "MEDIUM"
    else:
        grade = "LOW"
    return {"grade": grade, "modes_agreeing": f"{agree} of {len(winners)}", "clearance_points": margin,
            "clearance_meaning": "points between the selected mode's best score and its decision line (the CI's score plus the hurdle): how far the weights would have to move the scores to flip the answer", "weight_stability": stab,
            "meaning": {"HIGH": "the same answer under every mode and most weightings, with a clear margin: present it as the recommendation",
                        "MEDIUM": "the answer holds under most views but the margin or agreement is partial: present it with the main trade-off",
                        "LOW": "the answer depends on how the evidence is weighted: present the trade-off to the client rather than a single answer"}[grade]}


def score_all(cands: list[dict], f: dict, mode: str, backtest_weight: float, backtest_months: int | None) -> dict:
    ci = cands[0]
    for c in cands:
        c["metric_values"] = metric_values(c, ci, cands, f)
        c["pillars"] = pillar_scores(c["metric_values"])
        c["gate"] = gates(c, f)
    W = {"persona": persona_weights(f, backtest_months), "fixed": fixed_weights(backtest_weight)}
    D = {"persona": decide_weighted(cands, W["persona"]["weights"]), "fixed": decide_weighted(cands, W["fixed"]["weights"])}
    for m in ("persona", "fixed"):
        D[m]["scores"] = {c["label"]: total(c["pillars"], W[m]["weights"]) for c in cands}
        win = next(c for c in cands if c["label"] == D[m]["winner"])
        ref = next((c for c in cands if c["label"] == D[m].get("reference")), None) if D[m].get("reference") else None
        if ref is not None and ref is not win:
            D[m]["contributions"] = contributions(win, ref, W[m]["weights"])
    D["goals"] = decide_goals(cands, f)
    sw = sweep(cands)
    sel = D[mode]
    conf = confidence(sel, {m: D[m] for m in MODES if m != mode}, sw, mode)
    for c in cands:
        c.pop("_score", None)
    return {"mode": mode, "weights": W, "decisions": D, "sweep": sw, "confidence": conf, "selected": sel}
