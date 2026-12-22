"""MILP finisher (spec section 7, "MILP"): binaries per holding (sell all / sell part) and per buy, $250 minimum trades,
whole contracts kept or sold in full, SAM tickets inside the objective; HiGHS with a 30 s limit and a 0.5% gap; one MILP at
the LP's learned tax rate, then one exact pricing (v4.3 run_m3 "MILP finish", `cfg1 = engine_max_iter 1`). With
`finishers.milp.relax_first` (v4.3 relax_and_round) the binaries are relaxed, rounded and fixed first (timed MILP only if
the rounding is infeasible). A time-limited incumbent is flagged by the core, not hidden (PROMPT rule 5).
"""
from __future__ import annotations

from ..config import get
from ..core.solver import OK, same_book

NAME = "milp"


def finish_sol(core, lp: dict, recipe, check_ci: bool = False, ci_positions=None) -> dict:
    """The finished solution for one LP solution, or the LP solution with the reason it was kept."""
    n = int(get(core.ctx.config, "finishers.milp.scenarios"))
    kw = {}
    if recipe.mode == "track":
        kw = dict(mode="track", target=recipe.target, lam=recipe.lam)
    if recipe.floor:
        kw["floor"] = recipe.floor
    sol = core.solve(recipe.gamma if recipe.gamma is not None else 0.0, recipe.m if recipe.m is not None else 1.0,
                     tau_eff=lp.get("tau_eff_final"), max_iter=1, milp=True, R=core.mi.scen[:n], **kw)

    def kept(why):
        return dict(lp, solver_info=dict(lp.get("solver_info") or {}, finish=f"lp kept ({why})"))
    if sol["status"] not in OK:
        return kept("milp failed")
    if not sol.get("direction_ok", True):
        return kept("milp book breaks the risk direction")
    if check_ci and same_book(sol["positions"], ci_positions, core.cfg["dedupe_l1_share"]):
        return kept("milp returned the CI")
    sol["solver_info"] = dict(sol.get("solver_info") or {}, finish="milp")
    return sol
