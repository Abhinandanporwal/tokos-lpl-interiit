"""Shared helpers of the strategy scripts (not a strategy: the registry skips files starting with "_").

A strategy script defines targets / objectives / variants only; the core (core/solver.py) solves and prices every book. This
module turns a core solution into a frozen Candidate (always from COPIES: the memoised A1 grid is never mutated) and holds the
target helpers v4.3 `allocators.py` shared between the benchmarks, A3, A5 and A4 (copied, owner O1).
"""
from __future__ import annotations

import os
import traceback

import numpy as np
import pandas as pd

from ..contracts import Candidate, Recipe
from ..core.solver import OK, break_even_years

EQUITY_ORDER = ["us_total_market", "us_large_blend", "us_large_cap", "us_large_value", "us_large_growth", "us_factor_dividend",
                "us_mid_cap", "us_small_cap"]
BOND_ORDER = ["us_aggregate", "us_corporate_ig", "treasury_intermediate", "us_short_bond", "treasury_short", "treasury_long"]
# market class -> sleeves that can stand in for its proxy when the proxy sleeve has no buyable fund (first match is used)
CLASS_FALLBACK = {
    "us_equity": EQUITY_ORDER,
    "intl_developed_equity": ["intl_developed", "intl_total"],
    "intl_emerging_equity": ["intl_emerging", "intl_total"],
    "us_taxable_bonds": BOND_ORDER + ["tips"],
    "us_municipal_bonds": ["muni_bonds"],
    "intl_bonds": ["intl_bonds"],
    "us_real_estate": ["us_real_estate"],
    "intl_real_estate": ["intl_real_estate"],
    "gold": ["gold"],
    "bitcoin": ["bitcoin", "crypto"],
}


class Deps:
    """What run / run_all hand to a strategy: the client's Core (shared with the grid), the CI's evaluation, the run's
    finisher, and (for plans and A6) the finished, de-duplicated A1 options and the other candidates so far."""

    def __init__(self, core, ci_eval: dict, finisher: str | None, options: list | None = None, others: list | None = None):
        self.core, self.ci_eval, self.finisher = core, ci_eval, finisher
        self.options, self.others = options, others or []
        self.notes: list = []                 # what the strategy reports (skip reasons, dropped variants)
        self.skipped: str | None = None       # set by a strategy that does not apply: the reason
        self.infeasible = False               # set when it applies but no book meets the hard constraints

    def skip(self, reason: str) -> list:
        self.skipped = reason
        return []


# ---------------------------------------------------------------- candidates
def copy_sol(sol: dict) -> dict:
    out = dict(sol)
    out["positions"] = sol["positions"].astype(float).copy()
    out["sells"], out["buys"] = dict(sol["sells"]), dict(sol["buys"])
    out["solver_info"] = dict(sol.get("solver_info") or {})
    return out


def evaluate(core, label: str, sol: dict, ci_eval: dict) -> dict:
    ev = core.evaluate(label, sol["positions"], sol["tax_exact"], sol["trade_cost"])
    ev["break_even_years"] = break_even_years(ev, ci_eval)
    ev["turnover"] = sum(sol["sells"].values()) + sum(sol["buys"].values())
    return ev


def candidate(core, ci_eval, label: str, strategy: str, kind: str, sol: dict, recipe: Recipe, flags=(), extras=None,
              parent=None, metrics: dict | None = None, synthetic=()) -> Candidate:
    sol = copy_sol(sol)
    ev = metrics if metrics is not None else evaluate(core, label, sol, ci_eval)
    flags = list(flags)
    if not ev["meets_risk_limit"]:
        flags.append("breaks CVaR <= L on the 10,000 scenarios")
    solver = {"info": sol["solver_info"], "tax_iterations": sol.get("m4_iterations") or [],
              "tax_loop_converged": sol.get("tax_loop_converged"), "pot_costs": sol.get("pot_costs"),
              "settlement": sol.get("settlement"), "closed_accounts": sol.get("closed_accounts") or [],
              "tax_detail": sol.get("tax_detail"), "reserve_shortfall": sol.get("reserve_shortfall", 0.0),
              "direction_ok": sol.get("direction_ok", True), "tax_linear_excess": sol.get("tax_linear_excess"), "tax_raw": sol.get("tax_raw")}
    return Candidate(label=label, strategy=strategy, kind=kind, positions=sol["positions"], sells=sol["sells"],
                     buys=sol["buys"], tax=float(sol["tax_exact"]), cost=float(sol["trade_cost"]),
                     cash_for_taxes_used=float(sol.get("cash_for_taxes_used") or 0.0), metrics=ev, recipe=recipe,
                     solver=solver, flags=tuple(flags), extras=extras or {}, parent=parent, synthetic_used=tuple(synthetic))


def sol_of(c: Candidate) -> dict:
    """A Candidate back as a core-solution dict (copies), for a finisher or a plan built on it."""
    return {"positions": c.positions.astype(float).copy(), "sells": dict(c.sells), "buys": dict(c.buys), "tax_exact": c.tax,
            "trade_cost": c.cost, "cash_for_taxes_used": c.cash_for_taxes_used, "solver_info": dict(c.solver["info"]),
            "m4_iterations": list(c.solver["tax_iterations"]), "tax_loop_converged": c.solver["tax_loop_converged"],
            "pot_costs": c.solver["pot_costs"], "settlement": c.solver["settlement"],
            "closed_accounts": list(c.solver["closed_accounts"]), "tax_detail": c.solver["tax_detail"],
            "tau_eff_final": c.recipe.tau_eff_final, "gamma": c.recipe.gamma, "m": c.recipe.m}


def short_trace(e: BaseException) -> str:
    """'file.py:line in function' frames only, never folders (anonymity rule; v4.3 m3_plugins._short_trace)."""
    fr = [f"{os.path.basename(f.filename)}:{f.lineno} in {f.name}" for f in traceback.extract_tb(e.__traceback__)][-8:]
    return f"{type(e).__name__}: {e} | " + " < ".join(reversed(fr))


# ---------------------------------------------------------------- target helpers (v4.3 allocators.py)
def sleeves(screen) -> pd.Series:
    s = screen.instruments.set_index("instrument")["sleeve"].copy()
    s.loc["CASH_SWEEP"] = "cash"
    return s


def buyable_funds(prob, screen) -> list:
    inst = screen.instruments.set_index("instrument")
    return sorted({t for t, a in prob.pairs if t != "CASH_SWEEP" and t in inst.index and not bool(inst.loc[t, "is_stock"])})


def available_sleeves(core) -> set:
    sl = sleeves(core.screen)
    return {sl[t] for t in buyable_funds(core.prob, core.screen) if t in sl.index}


def _sleeve_of(core):
    uu = core.screen.universe.set_index("instrument")
    inst = core.screen.instruments.set_index("instrument")
    return lambda t: str(uu.sleeve.get(t, inst.sleeve.get(t, "")))


def lookthrough_equity_share(sleeve: str, core) -> tuple[float, str] | None:
    """(share, source) of a sleeve the table leaves open (owner G2b), from the engine's own market model, or None.
    1. the funds' own equity weight where the fund data gives one (columns equity_weight / equity_pct / equity_share);
    2. a target-date fund with a 20xx vintage in its name and no such data: a vintage glide (config
       market_model.sleeve_equity_glide, SYNTHETIC): equity falls linearly from `far` (`years` or more before the vintage)
       to `at_vintage` (at the vintage and after);
    3. else the equity beta of the sleeve's funds to the equal-weighted equity benchmark (the funds whose table share is 1.0)
       from the market model's covariance, clipped to [0, 1]: real estate -> its equity-like exposure, gold / silver /
       commodities / bitcoin -> their beta, multi-asset funds -> their beta."""
    import re
    from .. import sleeves as SLV
    sl = _sleeve_of(core)
    uu = core.screen.universe.set_index("instrument")
    ids = [t for t in core.mi.sigma.index if sl(t) == sleeve]
    if not ids:
        return None
    for col in ("equity_weight", "equity_pct", "equity_share"):
        if col in uu.columns:
            v = [float(uu.loc[t, col]) for t in ids if t in uu.index and uu.loc[t, col] == uu.loc[t, col]]
            if v:
                return float(np.clip(np.mean(v) / (100.0 if max(v) > 1.0 else 1.0), 0.0, 1.0)), "fund data (own equity weight)"
    if sleeve == "target_date":
        from ..config import get
        g = get(core.ctx.config, "market_model.sleeve_equity_glide")
        yr0 = int(str(core.ctx.profile.valuation_date)[:4])
        vals = []
        for t in ids:
            m = re.search(r"(20[2-7]\d)", str(uu.loc[t, "name"]) if (t in uu.index and "name" in uu.columns) else "")
            if m:
                vals.append(g["at_vintage"] + (g["far"] - g["at_vintage"]) * float(np.clip((int(m.group(1)) - yr0) / g["years"], 0, 1)))
        if vals:
            return float(np.mean(vals)), "SYNTHETIC vintage glide (no equity weight in the fund data)"
    eq = [t for t in core.mi.sigma.index if SLV.equity_share(sl(t)) == 1.0]
    if not eq:
        return None
    S = core.mi.sigma
    var_eq = float(S.loc[eq, eq].values.mean())
    if var_eq <= 0:
        return None
    beta = [float(S.loc[t, eq].mean()) / var_eq for t in ids]
    return float(np.clip(np.mean(beta), 0.0, 1.0)), "market-model equity beta, clipped to [0, 1]"


def growth_share(sleeve: str, dfn: set, core=None, used: dict | None = None) -> float:
    """Equity share of a sleeve, the ONE implementation A5 and A6 share (owner G2 / G2b): a value in the sleeve table wins;
    the defensive set is 0; else the market-model look-through (`lookthrough_equity_share`); with no `core` (or no data) v4.3's
    rule (1). Sleeves resolved by look-through are recorded in `used` {sleeve: (share, source)} (also its cache)."""
    from .. import sleeves as SLV
    e = SLV.equity_share(sleeve)
    if e is not None:
        return float(e)
    if sleeve in dfn:
        return 0.0
    if used is not None and sleeve in used:
        return used[sleeve][0]
    r = lookthrough_equity_share(sleeve, core) if core is not None else None
    if r is None:
        return 1.0
    if used is not None:
        used[sleeve] = r
    return r[0]


def equity_share_notes(used: dict) -> list:
    return [f"{s}: equity share {v:.0%} from {src}" for s, (v, src) in sorted(used.items())]


def defensive_sleeves(cfg: dict) -> set:
    return set(cfg["vol_cap_exempt_sleeves"]) | {"cash"}


def lambdas(ctx, strategy: str) -> list:
    """The tracking lambda grid (v4.3 v4.tracking_lambdas, kept per strategy in optengine's config)."""
    from ..config import get
    return list(get(ctx.config, f"strategies.{strategy}.lambdas"))


def track(core, ci_eval, strategy: str, kind: str, label: str, target: dict, lams: list, flags=(), finisher=None,
          allocator: str = "", synthetic=()) -> tuple[list, list]:
    """v4.3 run_m3 allocator loop for one tracking spec: one book per lambda (tracking mode, gamma 0, m 1), the MILP finish
    when the run uses it, a book equal to a smaller lambda's dropped. Labels get "(λx)" when there are several lambdas."""
    from ..finishers import milp_finish
    kept, notes = [], []
    for lam in lams:
        recipe = Recipe(mode="track", gamma=0.0, m=1.0, target=target, lam=lam, extra={"allocator": allocator})
        sol = core.solve(0.0, 1.0, mode="track", target=target, lam=lam)
        if finisher == "milp" and sol["status"] in OK:
            sol = milp_finish.finish_sol(core, sol, recipe)
        lab = label + (f" (λ{lam:g})" if len(lams) > 1 else "")
        if sol["status"] not in OK:
            notes.append(f"{lab}: no feasible book ({sol['status']}); e.g. the target cannot meet CVaR <= L")
            continue
        if any(float(sol["positions"].subtract(k.positions, fill_value=0).abs().sum() / sol["positions"].sum())
               <= core.cfg["dedupe_l1_share"] for k in kept):
            continue
        kept.append(candidate(core, ci_eval, lab, strategy, kind, sol, Recipe(**{**recipe.__dict__,
                                                                                 "tau_eff_final": sol.get("tau_eff_final")}),
                              flags=flags, synthetic=synthetic))
    return kept, notes
