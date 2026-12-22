"""A7: a one-solve risk-matched exact-tax proposal, with alternatives reused from A1's memoised grid."""
from __future__ import annotations

import pandas as pd

from ..config import get
from ..contracts import Recipe
from ..core.solver import OK
from ..core.risk_rule import mark
from ._common import candidate, evaluate

HORIZON_YEARS = 10.0        # = pipeline/scoring.py HORIZON_YEARS (the scoring horizon); a convention, not fitted
NAME = "a7_risk_matched"
KIND = "optimizer"
NEEDS = "one exact-tax solve capped at min(client L, CI model CVaR), plus qualifying A1 grid books"


def applies(ctx):
    cfg = get(ctx.config, "strategies.a7_risk_matched")
    if not cfg["on"]:
        return False, "switched off in the config"
    return True, ""


def risk_cap(client_l: float, ci_cvar_pct: float, enabled: bool = True) -> float:
    """Both inputs are fractions of pre-transition wealth on the same model scenario set."""
    # LOOP D-012: "no worse than what the client holds": the cap is the CI's own model CVaR, also when the CI is above the stated limit L (then the red flag, not a forced de-risking, tells the client about it).
    return float(ci_cvar_pct) if enabled else float(client_l)


def net_gain(metrics: dict) -> float:
    """First-year expected after-tax growth after exact one-time transition tax and costs."""
    return float(metrics["expected_after_tax_gain_1y"]) - float(metrics["one_time_total"])


def _distinct(sol, kept: list, share: float) -> bool:
    p = sol["positions"]
    return all(float(p.subtract(k["positions"], fill_value=0).abs().sum() / max(float(p.sum()), 1.0)) > share
               for k in kept)


def build(ctx, deps) -> list:
    cfg = get(ctx.config, "strategies.a7_risk_matched")
    core, ci_eval = deps.core, deps.ci_eval
    cap = risk_cap(core.L, ci_eval["CVaR95_pct"], bool(cfg["risk_cap_at_ci"]))
    grid = ctx.a1_grid()  # returns the already memoised grid; never starts another grid run
    sources = []
    # Existing A1 points are free candidates for A7 once they satisfy the same CI CVaR cap.
    for s in grid["solutions"]:
        if s.get("status") in OK and "eval" in s:
            sources.append((s, "A1 grid"))

    # A7 adds exactly one full exact-tax LP solve. The same household loss cap is read inside solve_one,
    # so temporarily lower both views and restore them even on solver error.
    hh = core.intake.household
    old_hh_l, old_core_l = hh["L"], core.L
    try:
        hh["L"] = cap
        core.L = cap
        solved = core.solve(0.0, 1.0)
    finally:
        hh["L"] = old_hh_l
        core.L = old_core_l
    if solved.get("status") in OK:
        solved["eval"] = core.evaluate("A7 max net growth", solved["positions"], solved["tax_exact"], solved["trade_cost"])
        sources.append((solved, "A7 capped solve"))
    else:
        deps.notes.append(f"A7 capped LP returned {solved.get('status')}; A1 grid alternatives were still checked")

    # Re-evaluate every source under the restored CI context. This gives one common 10,000-scenario
    # evaluation (CVaR95_pct) for the CI, grid books, and the capped solve.
    qualified = []
    rejected_cap = rejected_d1 = rejected_gain = 0
    best_pre = None
    for sol, source in sources:
        ev = evaluate(core, "A7 candidate", sol, ci_eval)
        if float(ev["CVaR95_pct"]) > cap + 1e-9:
            rejected_cap += 1
            continue
        d1 = mark(ctx, sol["positions"], core.ci_positions())
        if not d1["feasible"]:
            rejected_d1 += 1
            continue
        gd = float(ev["expected_after_tax_gain_1y"]) - float(ci_eval["expected_after_tax_gain_1y"])      # yearly after-tax gain over keeping the CI, before the one-off cost
        if best_pre is None or gd > best_pre[0]:
            best_pre = (gd, float(ev["one_time_total"]))
        ng = gd * HORIZON_YEARS - float(ev["one_time_total"])                                          # LOOP D-015: the same 10-year horizon as the pipeline's scoring (was: one year)
        if ng <= 0.0:
            rejected_gain += 1
            continue
        ev["risk_matched_net_gain_1y"] = ng / HORIZON_YEARS
        qualified.append({"sol": sol, "source": source, "metrics": ev, "mark": d1})

    if not qualified:
        deps.notes.append(
            "no candidate beats the CI on first-year after-tax growth net of exact transition tax and costs "
            f"at CVaR <= {cap:.6g} of pre-transition wealth and passing D1 "
            f"(rejected: CVaR={rejected_cap}, D1={rejected_d1}, no net improvement over {HORIZON_YEARS:.0f} years={rejected_gain}; best yearly gain before cost: " + ("none" if best_pre is None else f"{best_pre[0]:.0f} USD with one-off cost {best_pre[1]:.0f} USD") + ")"
        )
        return []

    # Three adviser-readable choices from the qualified set. Deduplicate by the engine's established
    # portfolio L1 convention; all selection rules are economic objectives, not client-fitted constants.
    choices = [max(qualified, key=lambda x: x["metrics"]["risk_matched_net_gain_1y"]),
               min(qualified, key=lambda x: x["metrics"]["turnover"]),
               min(qualified, key=lambda x: x["metrics"]["one_time_total"])]
    labels = ["Max net growth", "Lowest turnover", "Lowest transition cost"]
    out, kept = [], []
    max_options = min(3, max(0, int(cfg["max_options"])))
    for choice, label in zip(choices, labels):
        sol = choice["sol"]
        if len(out) >= max_options or not _distinct(sol, kept, float(core.cfg["dedupe_l1_share"])):
            continue
        ev = dict(choice["metrics"], portfolio=label)
        recipe = Recipe(mode="direct", gamma=float(sol.get("gamma", 0.0)), m=float(sol.get("m", 1.0)),
                        tau_eff_final=sol.get("tau_eff_final"))
        out.append(candidate(core, ci_eval, label, NAME, KIND, sol, recipe,
                             extras={"risk_cap_cvar95_pct": cap, "risk_mark": choice["mark"],
                                     "candidate_source": choice["source"]}, metrics=ev))
        kept.append(sol)
    return out
