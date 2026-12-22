"""The D1 risk rule as one shared function (spec section 7, step 7; decision D5: it marks, never drops).

A book passes when its worst weekly fall stays within the loss limit L and its weekly volatility moves the way the client
asked versus the CI: a paired bootstrap of the same weeks (1,000 resamples, 95% interval) on sigma_candidate - sigma_CI;
"less": the interval lies below 0, "same": it is not wholly above 0, "more": no direction limit. Ported from v4.3
`pipeline._risk_rule` over `lpl_step4/risk_rule.py` (optengine/lib/risk_rule.py).
"""
from __future__ import annotations

import pandas as pd

from ..config import get
from ..lib.risk_rule import annuity_weekly_maps, portfolio_weekly, test


def mark(ctx, positions: pd.Series, ci_positions: pd.Series) -> dict:
    """{feasible, measured, cap_ok, note, vol_weekly, worst_fall_weekly, measured_share} for one final book."""
    wk = ctx.market.weekly
    if wk is None or wk.empty:
        return {"feasible": True, "measured": False, "cap_ok": True, "note": "rule off or no weekly data",
                "vol_weekly": None, "worst_fall_weekly": None, "measured_share": 0.0}
    rr = get(ctx.config, "core.risk_rule")
    hh = ctx.profile.intake.household
    const, drag = annuity_weekly_maps(ctx.profile.intake.annuities, ctx.market.proxies, get(ctx.config, "intake.annuity.crediting_rate_base"))      #: a variable annuity has its funds' history
    if rr.get("deposits_as_constant", True):
        # LOOP D-039 (26 Nov 2026): a bank deposit / CD has no weekly series; it used to be DROPPED and the rest of the book scaled up to 100% as if it were risky (CL032, CL039, CL060: 91-96% deposits measured as 4-9%).
        # Its own 12-month rate (steps/deposits.py: instrument DEP_<holding_id>, volatility 0) now enters as a constant weekly return, like the annuity crediting rate, for the CI and for every candidate.
        from ..steps.deposits import deposit_returns
        const.update({k: float(v["r12"]) for k, v in deposit_returns(ctx.profile.intake).items()})
    ci_r, _ = portfolio_weekly(ci_positions, wk, ctx.market.proxies, const, drag)
    c_r, c_m = portfolio_weekly(positions, wk, ctx.market.proxies, const, drag)
    L_eff = hh.get("L")
    held = None
    if rr.get("no_worse_than_held") and ci_r is not None and L_eff is not None:
        # LOOP D-012 (25 Nov 2026): a book is not held to a loss limit that the CURRENT portfolio already exceeds: its worst weekly fall may be as deep as the CI's (plus a stated tolerance), never deeper.
        # The red flag for the CI's breach is raised downstream. The volatility direction test (less / same) is unchanged.
        from ..lib.risk_rule import stats as _stats
        held = _stats(ci_r)["worst_fall"] if len(ci_r) else None
        if held is not None and held > float(L_eff):
            L_eff = held + float(rr.get("held_tol", 0.005))
    out = test(ci_r, c_r, hh.get("risk_direction") or "same", L_eff, n_boot=rr["n_boot"], interval=rr["interval"],
               min_weeks=rr["min_weeks"], seed=rr["seed"], min_cap_weeks=rr.get("min_cap_weeks", 52))
    note = out["reason"]
    if c_m < 0.95 and out.get("pass") is not None:
        note += f" (only {c_m:.0%} of the book has a weekly series)"
    return {"feasible": out["pass"] is not False, "measured": out["pass"] is not None and out.get("direction_measured", True), "cap_ok": bool(out.get("cap_ok", True)),
            "weeks": out.get("weeks"), "note": note, "vol_weekly": out.get("vol"), "worst_fall_weekly": out.get("worst_fall"), "measured_share": c_m}
