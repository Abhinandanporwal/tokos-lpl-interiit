"""A4 floor and upside (v4.3 allocators.build_targets; spec section 7 "A4"; Scott & Watson 2013): yearly essential gap =
max(essential share x need - Social Security - other income, 0) from the withdrawal start to the horizon; PV at the 5-year
TIPS real yield; TIPS holdings >= f x PV (f in {100%, 80%}, capped at 95% of the tradable value), the rest optimised with
the A1 objective at gamma = 2, m = 1. The income-annuity floor is not built (no payout rates in the annuity data; flagged).
"""
from __future__ import annotations

import numpy as np

from ..config import get
from ..contracts import Recipe
from ..core.solver import OK
from ..finishers import milp_finish
from ..lib.synthetic import val
from ..lib.social_security import income as social_security_income, missing_claim_age_note
from ._common import available_sleeves, candidate

NAME = "a4_tips_floor"
KIND = "allocator"
NEEDS = "a buyable TIPS fund, the TIPS real yield and an essential-spending gap"


def applies(ctx):
    return True, ""


def build(ctx, deps) -> list:
    core = deps.core
    st = get(ctx.config, f"strategies.{NAME}")
    hh = core.intake.household
    no_claim_note = missing_claim_age_note(hh)
    if no_claim_note:
        deps.notes.append(no_claim_note)
    ess, src = hh.get("essential_spending_share"), "persona"
    if ess is None:
        ess = val(ctx.data.synthetic["main"], "m5_m6_persona_gaps")["essential_spending_share"]
        src = "SYNTHETIC (synthetic_data.json, owner D1)"
    need = float(getattr(ctx.models.tax, "income_need_pretax", None) or hh["income_need"])     # owner Q2 (16 Nov): an after-tax need is grossed up for the floor
    wsa = float(hh.get("withdrawal_start_age") or hh["retirement_age_primary"])
    age, hz = float(hh["age_primary"]), float(hh["horizon_age"])
    sgap = (age - float(hh["age_spouse"])) if hh.get("age_spouse") is not None else None
    years = np.arange(max(wsa - age, 0.0), max(hz - age, 0.0), 1.0)
    infl = float(val(ctx.data.synthetic["extra"], "goals_dp_inflation"))      # as A6: a non-indexed amount loses value in real terms
    use_oi = bool(core.cfg.get("v4", {}).get("other_income"))                  # the switch A6 and the intake honour

    def guaranteed(t):    # Social Security from each claim age + persona other income (real, today's $)
        a = age + t
        g = social_security_income(hh, a, sgap)
        for oi in (hh.get("other_income") or []) if use_oi else []:
            a_own = (a - sgap) if (oi.get("owner") == "spouse" and sgap is not None) else a
            if float(oi.get("annual_amount") or 0) > 0 and a_own >= float(oi.get("start_age") or 0) and \
                    (oi.get("end_age") is None or a_own < float(oi["end_age"])):
                g += float(oi["annual_amount"]) if oi.get("inflation_indexed") else float(oi["annual_amount"]) / (1.0 + infl) ** t
        return g
    gaps = [max(ess * need - guaranteed(t), 0.0) for t in years]
    gap = max(gaps) if gaps else 0.0
    ry = ctx.market.tips_real_yield
    pv = float(sum(gp / (1 + ry) ** t for gp, t in zip(gaps, years))) if ry is not None else 0.0
    ss = guaranteed(years[-1]) if len(years) else 0.0
    if ry is None:
        return deps.skip("A4 skipped: the TIPS real yield is missing from the asset data (no 0% stand-in)")
    if gap <= 0:
        return deps.skip(f"A4 skipped: Social Security covers the essential spending ({ess:.0%} of need, {src})")
    if "tips" not in available_sleeves(core):
        return deps.skip("A4 skipped: no buyable TIPS fund in the shortlist")
    ann = sum(v for v, a in zip(core.intake.lots.value, core.intake.lots.is_annuity) if bool(a))
    cap = 0.95 * (core.prob.total_value - ann)          # the floor cannot exceed the money that can move
    out = []
    for f in st["floor_shares"]:
        dollars = min(f * pv, cap)
        capped = ([f"floor capped at 95% of tradable value (${cap:,.0f}): the essential gap cannot be fully funded"]
                  if f * pv > cap else [])
        floor = {"group_by": "sleeve", "groups": ["tips"], "dollars": dollars}
        recipe = Recipe(mode="direct", gamma=float(st["gamma"]), m=float(st["m"]), floor=floor, extra={"allocator": "A4"})
        sol = core.solve(float(st["gamma"]), float(st["m"]), floor=floor)
        if deps.finisher == "milp" and sol["status"] in OK:
            sol = milp_finish.finish_sol(core, sol, recipe)
        lab = f"A4 floor TIPS {int(round(f * 100))}%"
        if sol["status"] not in OK:
            deps.notes.append(f"{lab}: no feasible book ({sol['status']}); e.g. the target cannot meet CVaR <= L")
            continue
        claim_notes = [no_claim_note] if no_claim_note else []
        flags = [f"essential gap up to ${gap:,.0f}/yr ({ess:.0%} of need, {src}), year by year after Social Security from the "
                 f"claim ages and other income (${ss:,.0f}/yr once all started); PV ${pv:,.0f} at TIPS real yield {ry:.2%}; "
                 f"floor {f:.0%} = ${f * pv:,.0f}", "income-annuity floor not built: V2 annuity data has no payout rates",
                 f"other income: {'non-indexed amounts deflated at ' + format(infl, '.1%') + ' SYNTHETIC (as A6)' if use_oi else 'off (switch)'}"] + claim_notes + capped
        out.append(candidate(core, deps.ci_eval, lab, NAME, KIND, sol,
                             Recipe(**{**recipe.__dict__, "tau_eff_final": sol.get("tau_eff_final")}), flags=flags))
    return out
