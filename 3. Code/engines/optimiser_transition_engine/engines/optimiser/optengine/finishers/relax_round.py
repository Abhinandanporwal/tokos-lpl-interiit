"""Relax-and-round finisher (default, D7), ported from v4.3 `m3_plugins/relax_round.py` (Moehle, Kochenderfer, Boyd, Ang
2021; Lobo, Fazel, Boyd 2007):
  1. take an option's LP solution (already priced exactly);
  2. round: a partial sale below the $250 minimum becomes no sale, a leftover below the minimum becomes a full sale, a whole
     contract (annuity, CD) or a tiny holding is kept or sold in full, a buy below the minimum is dropped;
  3. fix that trade pattern and re-solve the SAME LP (then the usual exact-tax loop);
  4. drop an option that has become a copy of the CI.
As in v4.3 it finishes the top `top_n` A1 options by expected return (other candidates keep their LP books).
"""
from __future__ import annotations

import cvxpy as cp
import numpy as np

from ..config import get
from ..core.solver import OK, WHOLE_CONTRACT_TYPES, same_book

NAME = "relax_round"


def round_plan(lots, sells, mmin, enforce_locked):
    """{holding_id: (mode, lot_index_array)} with mode 'all' | 'none' | 'part'."""
    hid = lots.holding_id.astype(str).values
    ptype = lots.product_type.astype(str).values
    locked = lots.locked.fillna(False).astype(bool).values if "locked" in lots else np.zeros(len(lots), bool)
    # a lot whose exit charge is unknown or that cannot be surrendered has sales fixed at 0 by the core; selling the whole
    # holding would then be infeasible, so such a holding is kept
    unsellable = (~lots.sellable.fillna(True).astype(bool)).values if "sellable" in lots else np.zeros(len(lots), bool)
    plan = {}
    for h in dict.fromkeys(hid):
        idx = np.where(hid == h)[0]
        Vh = float(lots.value.values[idx].sum())
        Sh = float(sum(sells.get(lots.lot_id.values[i], 0.0) for i in idx))
        whole = ptype[idx[0]] in WHOLE_CONTRACT_TYPES or bool(lots.is_annuity.values[idx[0]])
        if (enforce_locked and locked[idx].any()) or unsellable[idx].any():
            mode = "none"
        elif whole or Vh <= 2 * mmin:
            mode = "all" if Sh >= 0.5 * Vh else "none"
        elif Sh < mmin:
            mode = "none"
        elif Vh - Sh < mmin:
            mode = "all"
        else:
            mode = "part"
        plan[h] = (mode, idx)
    return plan


def partial_whole_sale(lots, sells, tol=1.0) -> bool:
    """: True when the LP book sells PART of a whole-contract holding (an annuity, a CD): the transition engine does not price a partial surrender (D100), so such an option must be finished (rounded to all or none)
    whatever its rank by return. Before  only the first `top_n` options were finished and a held indexed annuity was locked, so a partial annuity sale could not reach a book."""
    hid = lots.holding_id.astype(str).values
    ptype = lots.product_type.astype(str).values
    for h in dict.fromkeys(hid):
        idx = np.where(hid == h)[0]
        if not (ptype[idx[0]] in WHOLE_CONTRACT_TYPES or bool(lots.is_annuity.values[idx[0]])):
            continue
        Vh = float(lots.value.values[idx].sum())
        Sh = float(sum(sells.get(lots.lot_id.values[i], 0.0) for i in idx))
        if tol < Sh < Vh - tol:
            return True
    return False


def flip_partial_whole(plan, lots, sells, tol=1.0):
    """: the same plan with every whole-contract holding that the LP book sells in part turned the OTHER way (sold in full <-> kept), for the retry when the first rounding is infeasible."""
    hid = lots.holding_id.astype(str).values
    ptype = lots.product_type.astype(str).values
    out = dict(plan)
    for h, (mode, idx) in plan.items():
        if not (ptype[idx[0]] in WHOLE_CONTRACT_TYPES or bool(lots.is_annuity.values[idx[0]])):
            continue
        Vh = float(lots.value.values[idx].sum())
        Sh = float(sum(sells.get(lots.lot_id.values[i], 0.0) for i in idx))
        if tol < Sh < Vh - tol and mode in ("all", "none"):
            out[h] = ("none" if mode == "all" else "all", idx)
    return out


def make_extra(plan, active_buys, mmin):
    def extra(v):
        s, b, cols, lots = v["s"], v["b"], v["cols"], v["lots"]
        out = []
        for mode, idx in plan.values():
            if mode == "all":
                out.append(s[idx] == lots.value.values[idx])
            elif mode == "none":
                out.append(s[idx] == 0)
            else:
                out.append(cp.sum(s[idx]) >= mmin)
        for k, c in enumerate(cols):
            if v["buyable"][k] > 0:
                out.append(b[k] >= mmin if c in active_buys else b[k] == 0)
        return out
    return extra


def finish_options(core, ci_eval, options: list, grid_ok: list) -> tuple[list, list]:
    """options: A1 Candidates (labelled). Returns (finished options, notes)."""
    from ..strategies._common import candidate
    st = get(core.ctx.config, "finishers.relax_round")
    mmin, thr = float(st["min_trade_usd"]), float(core.cfg["dedupe_l1_share"])
    enforce = bool(core.cfg.get("v4", {}).get("enforce_locked"))
    ci_pos = core.ci_positions()
    notes, out, dropped = [], list(options), set()
    ranked = sorted(options, key=lambda o: -o.metrics["expected_after_tax_return"])
    order = ranked[: int(st["top_n"])]
    for o in ranked[int(st["top_n"]):]:                    #: an option below the top N that sells part of an annuity is finished too (all or none)
        lp0 = next((s for s in grid_ok if s["gamma"] == o.recipe.gamma and s["m"] == o.recipe.m), None)
        if lp0 is not None and partial_whole_sale(core.prob.lots, lp0["sells"]):
            order.append(o)
    for o in order:
        lp = next((s for s in grid_ok if s["gamma"] == o.recipe.gamma and s["m"] == o.recipe.m), None)
        if lp is None:
            continue
        plan = round_plan(core.prob.lots, lp["sells"], mmin, enforce)
        active = {k for k, v in lp["buys"].items() if v >= mmin}
        sol = core.solve(o.recipe.gamma, o.recipe.m, tau_eff=lp.get("tau_eff_final"), extra=make_extra(plan, active, mmin))
        i = next(j for j, x in enumerate(out) if x is o)      # identity: Candidates hold pandas objects
        if sol["status"] not in OK and partial_whole_sale(core.prob.lots, lp["sells"]):
            alt = flip_partial_whole(plan, core.prob.lots, lp["sells"])              #: the LP book partly surrenders an annuity (not priced, D100): try the other whole-contract choice
            sol2 = core.solve(o.recipe.gamma, o.recipe.m, tau_eff=lp.get("tau_eff_final"), extra=make_extra(alt, active, mmin))
            if sol2["status"] in OK:
                sol = sol2
                notes.append(f"{o.label}: rounding the annuity the first way was infeasible; the other whole-contract choice was used")
            else:
                dropped.add(o.label)
                notes.append(f"{o.label} removed: its LP book surrenders only part of an annuity (not priced, D100) and neither selling nor keeping the whole contract is feasible")
                continue
        if sol["status"] not in OK:
            out[i] = _note(o, f"lp kept (relax-and-round {sol.get('status')})")
            notes.append(f"{o.label}: relax-and-round infeasible ({sol.get('status')}); LP book kept")
            continue
        if not sol.get("direction_ok", True):
            out[i] = _note(o, "lp kept (relax-and-round book breaks the risk direction)")
            notes.append(f"{o.label}: relax-and-round book breaks the risk direction; LP book kept")
            continue
        if st["drop_ci_copies"] and same_book(sol["positions"], ci_pos, thr):
            dropped.add(o.label)
            notes.append(f"{o.label} removed: after rounding it is the CI (trades below ${mmin:,.0f})")
            continue
        sol["solver_info"] = dict(sol.get("solver_info") or {}, finish="relax_round")
        c = candidate(core, ci_eval, o.label, o.strategy, o.kind, sol,
                      type(o.recipe)(**{**o.recipe.__dict__, "tau_eff_final": sol.get("tau_eff_final")}), flags=o.flags)
        out[i] = c
    if st["drop_ci_copies"]:                       # also options outside the top N that are CI copies (v4.3 review flaw M1)
        for o in out:
            if o.label not in dropped and same_book(o.positions, ci_pos, thr):
                dropped.add(o.label)
                notes.append(f"{o.label} removed: its book is the CI")
    return [o for o in out if o.label not in dropped], notes


def _note(c, finish: str):
    import dataclasses
    return dataclasses.replace(c, solver=dict(c.solver, info=dict(c.solver["info"], finish=finish)))
