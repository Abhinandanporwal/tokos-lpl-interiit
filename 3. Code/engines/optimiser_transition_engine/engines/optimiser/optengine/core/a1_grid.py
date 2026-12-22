"""A1's gamma x m grid (decision D4): solved once per client, memoised on the Context (`ctx.a1_grid`), shared by A1, the
staged strategies and A6. Each grid point runs the core's exact-tax loop and is scored on the 10,000 evaluation scenarios
(v4.3 run_m3, "A1 LP grid").
"""
from __future__ import annotations

import time

import pandas as pd

from ..config import get
from .solver import OK, Core


def solve_grid(ctx) -> dict:
    core = Core(ctx)
    if core.intake.household.get("loss_limit_source") == "derived_from_current_portfolio":
        ci_eval = core.evaluate("CI (retain)", core.ci_positions(), 0.0, 0.0)
        from ..lib.loss_limit import apply_current_portfolio_cap
        apply_current_portfolio_cap(core, ci_eval)
    a1 = get(ctx.config, "strategies.a1_cvar_options")
    warm = bool(get(ctx.config, "core.warm_start_repricing"))
    t0 = time.time()
    sols, tau_prev = [], None
    for g in a1["gamma_grid"]:
        for m in a1["m_grid"]:
            sol = core.solve(g, m, tau_eff=tau_prev if warm else None)
            if warm and sol.get("tau_eff_final") is not None:
                tau_prev = sol["tau_eff_final"]
            if sol["status"] in OK:
                sol["eval"] = core.evaluate(f"g{g}_m{m}", sol["positions"], sol["tax_exact"], sol["trade_cost"])
            sols.append(sol)
    ci_eval = core.evaluate("CI (retain)", core.ci_positions(), 0.0, 0.0)
    table = pd.DataFrame([{"gamma": s["gamma"], "m": s["m"], "status": s["status"],
                           **({k: s["eval"][k] for k in ("expected_after_tax_return", "CVaR95_pct", "transition_tax",
                                                        "transition_cost")} if "eval" in s else {}),
                           "m4_iters": len(s.get("m4_iterations", [])),
                           "tax_loop_converged": s.get("tax_loop_converged")} for s in sols])
    return {"solutions": sols, "table": table, "ci_eval": ci_eval, "core": core,
            "seconds": round(time.time() - t0, 2), "timers": dict(core.timers)}
