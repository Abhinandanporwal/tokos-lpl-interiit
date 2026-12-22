"""SCORING: which PI is "the best" for a client (INTEGRATED D-002, decided by me on 17 Nov 2026 under the user's total autonomy; the user: "decide that by yourself").

A client's PIs come from the optimiser (each with its own expected after-tax return, tail risk and risk-rule mark) and are PRICED by the transition engine (the exact Day-0 cost). The score is computed
offline from stored numbers, so the rule can be changed and every stored run re-scored without re-running anything.

Rule v2 (= v1 + keep as a candidate; this file, `RULE`):
  1. A PI is ELIGIBLE if the optimiser marked it feasible under the client's own risk rule (`feasible`), the transition engine priced it with a trusted verdict, and nothing refused it.
  2. Among eligible PIs, the best is the one with the highest ADVANTAGE after H years over keeping the CI:
        advantage = ( - C) * (1 + r_pi)^H  -   * (1 + r_ci)^H
      = the value of the tradable portfolio, C = the transition engine's exact Day-0 cost (tax + trade costs + fees: `grand_total_cost`), r = the optimiser's expected after-tax NET yearly return of that book
     (net of fund costs, advisory and plan fees and tax drag; the one-off cost is NOT in r, so C is not counted twice), H = HORIZON_YEARS.
  3. If no PI is eligible the choice falls back to the PI with the smallest tail-risk excess (CVaR over the client's limit), tie broken by advantage; the answer says `fallback: no PI meets the risk rule`.
  4. The CI itself (keep, cost 0) is always a candidate with advantage 0; the answer says whether "keep" beats every PI at this horizon.
H = 10 years is a stated CONVENTION (a middle planning horizon; the answer also carries the break-even year and the advantage at 5 and 20 years so the reader can see the sensitivity).
"""
from __future__ import annotations

import math

HORIZON_YEARS = 10.0
RULE = "v2"
KEEP_LABEL = "CI (keep)"


def advantage(v0: float, cost: float, r_pi: float, r_ci: float, years: float) -> float:
    if v0 <= 0 or cost >= v0:
        return float("-inf")
    return (v0 - cost) * (1.0 + r_pi) ** years - v0 * (1.0 + r_ci) ** years


def break_even_years(v0: float, cost: float, r_pi: float, r_ci: float) -> float:
    """years until the PI's wealth catches up with keeping the CI (inf = never, 0 = no cost)"""
    if cost <= 0:
        return 0.0
    if r_pi <= r_ci or v0 <= cost:
        return math.inf
    # (v0 - cost)(1 + r_pi)^t = v0 (1 + r_ci)^t  ->  t = ln(v0 / (v0 - cost)) / ln((1 + r_pi) / (1 + r_ci))
    return math.log(v0 / (v0 - cost)) / math.log((1.0 + r_pi) / (1.0 + r_ci))


def score_client(row: dict, years: float = HORIZON_YEARS) -> dict:
    """row = {"v0", "r_ci", "cvar_limit"?, "pis": [{"label", "r_net", "feasible", "cvar", "cost" (exact), "trusted", "status",...}]} -> adds `advantage`, `eligible` per PI and the choice."""
    v0, r_ci = float(row["v0"]), float(row["r_ci"])
    best, best_adv = None, -math.inf
    for p in row["pis"]:
        ok = p.get("cost") is not None and p.get("status") == "ok" and bool(p.get("trusted"))
        p["eligible"] = bool(ok and p.get("feasible"))
        if p.get("cost") is None:
            p["advantage"] = None
            continue
        p["advantage"] = {str(int(y)): advantage(v0, p["cost"], p["r_net"], r_ci, y) for y in (5, years, 20)}
        p["break_even_years"] = break_even_years(v0, p["cost"], p["r_net"], r_ci)
        a = p["advantage"][str(int(years))]
        if p["eligible"] and a > best_adv:
            best, best_adv = p, a
    out = {"rule": RULE, "horizon_years": years}
    if row.get("ci_feasible", True) is not False and (best is None or best_adv < 0.0):
        # v2: doing nothing (cost 0, advantage 0) is always a candidate when the CI itself passes the client's risk rule: never recommend a PI that is worse than keeping the CI
        out.update(best=KEEP_LABEL, best_advantage=0.0, fallback=None, keep_beats_all=True, best_pi_beats_keep=None if best is None else best_adv)
        return out
    if best is not None:
        out.update(best=best["label"], best_advantage=best_adv, fallback=None, keep_beats_all=best_adv <= 0.0)
        return out
    cand = [p for p in row["pis"] if p.get("cost") is not None and p.get("status") == "ok" and p.get("trusted")]
    if cand:
        b = min(cand, key=lambda p: (max(0.0, (p.get("cvar") or 0.0) - (row.get("cvar_limit") or 0.0)), -p["advantage"][str(int(years))]))
        if row.get("cvar_ci") is not None and max(0.0, float(row["cvar_ci"]) - (row.get("cvar_limit") or 0.0)) <= max(0.0, (b.get("cvar") or 0.0) - (row.get("cvar_limit") or 0.0)) and b["advantage"][str(int(years))] < 0:
            out.update(best=KEEP_LABEL, best_advantage=0.0, fallback="no PI meets the risk rule and the CI is not riskier than any of them: the CI stays", keep_beats_all=True)
            return out
        out.update(best=b["label"], best_advantage=b["advantage"][str(int(years))], fallback="no PI meets the risk rule: the smallest tail-risk excess is chosen", keep_beats_all=None)
    else:
        out.update(best=None, best_advantage=None, fallback="no PI could be priced with a trusted verdict", keep_beats_all=None)
    return out
