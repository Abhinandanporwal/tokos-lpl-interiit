"""Staged half split (owner O2: the 11th strategy; v4.3 run_m3 "Staged 2-year", Q&A 12): the A1 option that pays the most
transition tax, with half of each lot sold now and half next January (whole contracts / CDs in full now), each half priced
exactly in its year; year 2's base income uses the persona's next-year wages. Kept when it saves at least $1 of tax.
The final book is the option's book (shortcut, as v4.3: the half-moved year 1 is not simulated); year 2 trades again, so its
SAM tickets are charged a second time (`second_year_tickets`).
Settlement: through the core's seam (owner P4 per pot, C1 within caps); outside cash for taxes is recomputed on the lower tax
(owner Q3, phase 4: v4.3 settled as if no outside cash had been used; reproduced only by the test-only parity mode).
"""
from __future__ import annotations

import numpy as np

from ..config import get
from ..contracts import Recipe
from ..core import solver as S
from ..core.solver import WHOLE_CONTRACT_TYPES
from ._common import candidate, sol_of

NAME = "staged_half_split"
KIND = "plan"
NEEDS = "the finished A1 options (the one paying the most tax)"


def applies(ctx):
    return True, ""


def build(ctx, deps) -> list:
    core = deps.core
    opts = deps.options or []
    if not opts:
        return deps.skip("staged half split skipped: no A1 option")
    st = get(ctx.config, f"strategies.{NAME}")
    src = max(opts, key=lambda o: o.metrics["transition_tax"])
    lots = core.prob.lots
    li = lots.set_index("lot_id")
    whole = {lid for lid in src.sells if lid in li.index and (bool(li.loc[lid, "is_annuity"])
             or str(li.loc[lid, "product_type"]) in WHOLE_CONTRACT_TYPES)}
    y1 = {k: (x if k in whole else x / 2) for k, x in src.sells.items()}
    y2 = {k: x / 2 for k, x in src.sells.items() if k not in whole}
    hh = core.intake.household
    base = core.tax.base_income()
    base2 = dict(base, wages=float(hh.get("wages_next_year", base.get("wages", 0.0))))
    p1, p2 = core.tax.price(y1), core.tax.price(y2, base=base2)
    tx_raw = p1["tax_increase"]["total_tax"] + p2["tax_increase"]["total_tax"]
    tx = max(tx_raw, 0.0)                               # Q-D: no refund credited as cash
    if not tx < src.metrics["transition_tax"] - 1.0:
        return deps.skip(f"Staged 2-year skipped: splitting {src.label} over two years saves no tax")
    t2_by_pot = (core.ticket_charges_by_pot(np.array([y2.get(lid, 0.0) for lid in lots.lot_id]),
                                            {k: x / 2 for k, x in src.buys.items()}) if st["second_year_tickets"] else {})
    t2 = float(sum(t2_by_pot.values()))
    sol = sol_of(src)
    cash = (float(hh.get("cash_available_for_taxes") or 0.0) if core.cfg.get("v4", {}).get("cash_for_taxes") else 0.0)
    cash_new = min(cash, max(tx, 0.0))
    delta = {a: -f for a, f in t2_by_pot.items()}
    delta["taxable"] = delta.get("taxable", 0.0) + (src.tax - src.cash_for_taxes_used) - (tx - cash_new)
    cost = src.cost + t2
    if sol.get("pot_costs"):                            # the second-year tickets are each pot's own cost (P4)
        sol["pot_costs"] = {a: dict(v, actual=v["actual"] + t2_by_pot.get(a, 0.0)) for a, v in sol["pot_costs"].items()}
    if core.cfg.get("v4", {}).get("settle_book"):
        # v4.3 (parity replay only): settle_book(CI + min(src cash_used -> 0, tx)): outside cash ignored AND a refund
        # (tx < 0) taken back out of the book; optengine keeps both (owner Q3)
        v43_total = core.prob.total_value + min(0.0, tx) - tx - cost - float(sol["positions"].sum())
        # owner F1: takes respect the A4 floor / liquidity reserve / pinned (locked, unsellable, whole-contract) lots
        sol["settlement"] = S.apply_pot_deltas(sol["positions"], sol["buys"], delta, core.cap_room,
                                               v43_rule="settle_book", v43_key=v43_total, out_room=core.out_room(),
                                               cash=core.cash_key)
        short = {a: v["short"] for a, v in sol["settlement"].items() if abs(v.get("short", 0.0)) > 0.01}
        if short:                                       # money that cannot move: the plan would break the book identity
            return deps.skip("Staged 2-year skipped: its settlement is short in " + ", ".join(
                f"{a} by ${abs(x):,.2f}" for a, x in sorted(short.items())) + " (floors / pinned holdings keep the money)")
        core.record_implied_sales(sol)
        sol["positions"] = sol["positions"].clip(lower=0.0)
    lab = f"Staged 2-year ({src.label})"
    sol.update(tax_exact=tx, tax_raw=tx_raw, trade_cost=cost, cash_for_taxes_used=cash_new, tax_detail={"year1": p1, "year2": p2},
               solver_info=dict(sol["solver_info"], finish="staged 2-year re-pricing"))
    ev = core.evaluate(lab, sol["positions"], tx, cost)
    ev["break_even_years"] = S.break_even_years(ev, deps.ci_eval)
    ev["turnover"] = src.metrics.get("turnover")
    flags = [f"half of each lot sold now, half next January; tax {src.metrics['transition_tax']:,.0f} -> {tx:,.0f}; "
             f"second-year tickets {t2:,.0f}"]
    extras = {"staged_plan": {"schema": "staged_plan.v1", "kind": "half_split", "parent": src.label,
                              "year1_sells": y1, "year2_sells": y2, "tax_year1": p1["tax_increase"]["total_tax"],
                              "tax_year2": p2["tax_increase"]["total_tax"], "second_year_tickets": t2,
                              "year2_base": "persona next-year wages", "cash_for_taxes_used": cash_new}}
    return [candidate(core, deps.ci_eval, lab, NAME, KIND, sol,
                      Recipe(mode="plan", gamma=src.recipe.gamma, m=src.recipe.m, tau_eff_final=src.recipe.tau_eff_final,
                             extra={"parent": src.label, "split": "half"}), flags=flags, extras=extras, parent=src.label,
                      metrics=ev)]
