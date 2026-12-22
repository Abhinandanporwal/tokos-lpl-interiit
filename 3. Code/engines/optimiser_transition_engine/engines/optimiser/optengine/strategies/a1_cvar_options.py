"""A1: CVaR options from the memoised gamma x m grid (spec section 7, "A1"; v4.3 m3_optimizer.pareto_options + run_m3).
Keep grid books with CVaR <= L that are Pareto-non-dominated on (return up, CVaR down, one-time cost down), drop near copies
(L1 <= 1%), keep those that beat the CI's gain ("less" clients: also those with lower CVaR), and label up to 5:
Growth (max return), Defensive (min CVaR), Low-cost partial (cheapest that pays tax), Minimal change (min turnover),
Balanced (nearest the normalised centre). The run's finisher is applied by the engine.
"""
from __future__ import annotations

import pandas as pd

from ..config import get
from ..contracts import Recipe
from ..core.solver import OK
from ._common import candidate

NAME = "a1_cvar_options"
KIND = "optimizer"
NEEDS = "the A1 grid (every grid point solved with the exact-tax loop)"
ORDER = ["Minimal change", "Low-cost partial", "Balanced", "Growth", "Defensive"]


def applies(ctx):
    return True, ""


def pareto_options(sols: list, ci_eval: dict, cfg: dict, direction, max_options: int) -> pd.DataFrame:
    """Non-dominated grid solutions on (return up, CVaR down, one-time cost down), deduped, labelled (v4.3, copied)."""
    if not sols:
        return pd.DataFrame(columns=["key", "label", "turnover"])
    df = pd.DataFrame([s["eval"] | {"gamma": s["gamma"], "m": s["m"], "key": i} for i, s in enumerate(sols)])
    df = df[df.meets_risk_limit].copy()
    r, c, k = df.expected_after_tax_return.values, df.CVaR95_pct.values, df.one_time_total.values
    keep = []
    for i in range(len(df)):
        dom = ((r >= r[i] - 1e-9) & (c <= c[i] + 1e-9) & (k <= k[i] + 1e-6) &
               ((r > r[i] + 1e-7) | (c < c[i] - 1e-7) | (k < k[i] - 1)))
        keep.append(not dom.any())
    df = df.loc[pd.Series(keep, index=df.index, dtype=bool)]       # a boolean MASK: `df[[]]` (an empty list) would drop every column when no book survives
    uniq = []
    for _, row in df.sort_values("expected_after_tax_return", ascending=False).iterrows():
        p = sols[row.key]["positions"]
        if all((p.subtract(sols[u]["positions"], fill_value=0).abs().sum() / p.sum()) > cfg["dedupe_l1_share"] for u in uniq):
            uniq.append(row.key)
    df = df[df.key.isin(uniq)].copy()
    df["return_gain_vs_CI"] = df.expected_after_tax_gain_1y - ci_eval["expected_after_tax_gain_1y"]
    keep = df.return_gain_vs_CI > 0
    if cfg.get("v4", {}).get("less_keeps_lower_risk") and direction == "less":
        keep |= df.CVaR95_pct < float(ci_eval["CVaR95_pct"]) - 1e-9
    df = df[keep]
    df["turnover"] = [sum(sols[k]["sells"].values()) + sum(sols[k]["buys"].values()) for k in df.key]
    labels = {}
    if len(df):
        labels[df.expected_after_tax_return.idxmax()] = "Growth"
        free = lambda: df[~df.index.isin(list(labels))]
        if len(free()):
            labels[free().CVaR95_pct.idxmin()] = "Defensive"
        taxed = free()[free().transition_tax >= 1.0]
        if len(taxed):
            labels[taxed.one_time_total.idxmin()] = "Low-cost partial"
        if len(free()):
            labels[free().turnover.idxmin()] = "Minimal change"
        if len(free()) and len(labels) < max_options:
            z = lambda s: (s - s.min()) / (s.max() - s.min() + 1e-12)
            d = (z(df.expected_after_tax_return) - 0.5) ** 2 + (z(df.CVaR95_pct) - 0.5) ** 2 + (z(df.turnover) - 0.5) ** 2
            labels[d.loc[free().index].idxmin()] = "Balanced"
    df["label"] = pd.Series(labels)
    out = df.dropna(subset=["label"]).copy()
    out["o"] = out.label.map({l: i for i, l in enumerate(ORDER)})
    return out.sort_values("o").drop(columns="o")


def build(ctx, deps) -> list:
    g = ctx.a1_grid()
    core, ci_eval = deps.core, deps.ci_eval
    ok = [s for s in g["solutions"] if "eval" in s]
    if not ok:
        deps.notes.append("every grid point is infeasible: no book meets the hard constraints (O4)")
        deps.infeasible = True
        return []
    a1 = get(ctx.config, "strategies.a1_cvar_options")
    opts = pareto_options(ok, ci_eval, core.cfg, core.direction, int(a1["max_options"]))
    out = []
    for _, row in opts.iterrows():
        s = ok[int(row.key)]
        ev = dict(s["eval"], portfolio=row.label, turnover=row.turnover)
        from ..core.solver import break_even_years
        ev["break_even_years"] = break_even_years(ev, ci_eval)
        out.append(candidate(core, ci_eval, row.label, NAME, KIND, s,
                             Recipe(mode="direct", gamma=s["gamma"], m=s["m"], tau_eff_final=s.get("tau_eff_final")),
                             metrics=ev))
    if not out:
        deps.notes.append("no grid book is Pareto-optimal and better than the CI")
    return out


def grid_ok(ctx) -> list:
    return [s for s in ctx.a1_grid()["solutions"] if s["status"] in OK and "eval" in s]
