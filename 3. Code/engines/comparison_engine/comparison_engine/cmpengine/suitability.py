"""Suitability gates (pass or fail, from the client's own answers): G1 loss tolerance, G2 risk direction, G3 lock-up, G4 evidence.

 (30 Nov 2026): this is all that is left of the former scoring module. The 0-100 scales, the pillar weights, the weighted
modes (persona, fixed, goals), the incumbency hurdle in points and the weight sweep are REMOVED: the decision has been the
dominance rule (dominance.py) since, and the weighted views only confused readers. Nothing in the engine is weighted.
"""
from __future__ import annotations

from datetime import date

from .dominance import K_SE


def prepare(cands: list[dict], f: dict) -> None:
    """sets c["gate"] on every candidate (the dominance decider reads it)"""
    for c in cands:
        c["gate"] = gates(c, f)


def gates(c: dict, f: dict) -> dict:
    L = f["loss_limit"]
    bt, rt = c["bt"], c["rt"]
    G = {}
    if bt.get("status") == "ok":
        x = abs(bt["max_drawdown"])
        g1 = bt.get("g1")
        if g1 is None:                                      #: no simulated histories (fewer than 24 common months): the client's limit itself, no grace
            G["G1_loss_tolerance"] = {"pass": x <= L, "warn": False, "value": x, "limit": L, "absolute_ok": x <= L,
                                      "text": f"worst back-tested fall {x:.1%} vs the client's limit {L:.0%} (too few months for the resampling: the limit itself, no tolerance)", "violation": max(0.0, (x - L) / L) if L > 0 else (0.0 if x <= 0 else 10.0)}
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
            requested = f.get("risk_direction")
            ok = vs.get("risk_direction_ok") is not False
            ratio = vs.get("volatility_ratio")
            direction_note = ""
            if not requested or (vs.get("risk_direction_ok") is None and requested != "less"):
                ok = ratio is not None and ratio <= 1.0
                direction_note = "; no direction or comparable answer: the proposal must be no riskier than today"
            if requested == "more" and f.get("loss_limit_source") == "derived_from_current_portfolio":
                ok = ratio is not None and ratio <= 1.0
                direction_note = "; no loss limit was stated, so risk is capped at today's level"
            G["G2_risk_direction"] = {"pass": ok, "warn": False, "value": vs.get("risk_level"), "limit": requested,
                                      "text": f"client risk direction '{requested}' vs today; the resampling test says proposal risk is '{vs.get('risk_level')}' ({'consistent' if ok else 'inconsistent'} with the rule){direction_note}",
                                      "violation": 0.0 if ok else 1.0}
        ml = f.get("max_lockup_years")
        if ml is not None and (bt.get("locked_share") or 0) > 0 and bt.get("locked_frees_on"):
            vd = date.fromisoformat((f.get("valuation_date") or "2026-11-07")[:10])
            fo = date.fromisoformat(str(bt["locked_frees_on"])[:10] if len(str(bt["locked_frees_on"])) >= 10 else str(bt["locked_frees_on"]) + "-01")
            yrs = (fo - vd).days / 365.25
            G["G3_lockup"] = {"pass": yrs <= ml, "warn": False, "value": round(yrs, 2), "limit": ml, "violation": 0.0 if yrs <= ml else 1.0,
                              "text": f"{bt['locked_share']:.0%} locked by exit charges for {yrs:.1f} years vs the client's limit {ml} years"}
    ok = bt.get("status") == "ok" and rt.get("status") == "ok" and c.get("status") == "ok"
    trusted = c.get("trusted", True)
    G["G4_evidence"] = {"pass": ok and trusted, "warn": False, "violation": 0.0 if ok and trusted else 10.0,
                        "text": "priced as sent after a refusal: not trusted" if not trusted else ("both engines returned a result" if ok else f"missing evidence: back-test {bt.get('status')}, projection {rt.get('status')}, candidate {c.get('status')}")}
    return {"gates": G, "pass": all(g["pass"] for g in G.values()), "warnings": [g["text"] for g in G.values() if g.get("warn")],
            "violation": sum(g["violation"] for g in G.values())}
