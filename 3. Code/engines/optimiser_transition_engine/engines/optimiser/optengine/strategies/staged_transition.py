"""Staged transition over two tax years (v4.3 m3_plugins/staged.py; spec section 7 "Staged"; Boyd et al. 2017; Q&A 12).
For every finished A1 option paying at least `min_tax_usd`:
  bracket room R = largest extra long-term gain whose marginal rate stays within `bracket_tol` of today's, measured on top of
  what year 1 realises anyway (no-tax / loss / non-deferrable sales, annuity income);
  year 1: tax-free and forced sales, then long-term gain lots in increasing gain per dollar, until R is used;
  year 2: the rest (short-term lots are long-term a year later), priced FLAT (owner Q3, 14 Nov: same prices, income, rules;
  no loss carry-over); PV = t1 + t2 / (1 + r_f); kept when the single-year tax - PV >= `min_saving_usd`.
The final book is the option's book plus the saving (interim year-1 book not modelled, disclosed). The saving is added
through the core's settlement seam (owner C1: within caps; v4.3 put it on the largest taxable buy - parity mode only).
"""
from __future__ import annotations

import numpy as np

from ..config import get
from ..contracts import Recipe
from ..core import solver as S
from ._common import candidate, sol_of

NAME = "staged_transition"
KIND = "plan"
NEEDS = "the finished A1 options and TaxModel.bracket_room"


def applies(ctx):
    return True, ""


def must_stay_in_year1(l) -> bool:
    """Lots whose charge, tax treatment or age test would change by deferring are not staged (v4.2 A19)."""
    return (float(l.get("exit_fee_pct") or 0.0) > 0 or float(l.get("annuity_gain_fraction") or 0.0) > 0
            or not bool(l.get("sellable", True)))


def split_years(lots, sells, room):
    """(year1 sells, year2 sells) as {lot_id: dollars}."""
    li = lots.set_index("lot_id")
    y1, y2, long_pos = {}, {}, []
    for lid, s in sells.items():
        if s <= 0.5:
            continue
        l = li.loc[lid]
        taxable = bool(l.taxable_on_sale)
        gf = float(l.gain_fraction) if taxable else 0.0
        if must_stay_in_year1(l) or not taxable or gf <= 0:
            y1[lid] = s
        elif l.term == "long":
            long_pos.append((gf, lid, s))
        else:
            y2[lid] = s                                   # short-term gain: wait, it becomes long-term
    used = 0.0
    for gf, lid, s in sorted(long_pos):
        g = s * gf
        if used + g <= room:
            y1[lid] = s
            used += g
        else:
            frac = max(room - used, 0.0) / g if g > 0 else 0.0
            if frac > 0:
                y1[lid] = s * frac
            y2[lid] = s * (1 - frac)
            used = room
    return y1, y2


def second_year_tickets(core, y1, y2) -> dict:
    """Q-S1: SAM tickets by pot for the holdings (instrument, pot) sold in BOTH years: a holding sold only in year 2 just moves
    its one ticket (already in the option's cost); a split holding is traded twice."""
    lots = core.prob.lots
    key = {l: (t, a) for l, t, a in zip(lots.lot_id, lots.instrument, lots.account_bucket)}
    in1 = {key[l] for l, x in y1.items() if x > 1.0}
    both = {l: x for l, x in y2.items() if x > 1.0 and key[l] in in1}
    return core.ticket_charges_by_pot(np.array([both.get(l, 0.0) for l in lots.lot_id]), {})


def build(ctx, deps) -> list:
    core = deps.core
    st = get(ctx.config, f"strategies.{NAME}")
    lots, prob = core.prob.lots, core.prob
    if st["year2"] != "flat":                             # only the flat year 2 is implemented: say so, never ignore the switch
        deps.notes.append(f"config year2 = {st['year2']!r} is not implemented: year 2 priced flat (owner Q3)")
    ann = set(getattr(core.intake, "annuities", {}) or {})
    rf = float(core.mi.rf)
    year2_terms = {lid: "long" for lid in lots.lot_id[lots.term == "short"]}      # one year later
    cash = (float(core.intake.household.get("cash_available_for_taxes") or 0.0)
            if core.cfg.get("v4", {}).get("cash_for_taxes") else 0.0)
    out = []
    for o in deps.options or []:
        single = float(o.metrics["transition_tax"])
        if single < st["min_tax_usd"]:
            continue
        lt_total = float(sum(o.sells.get(l.lot_id, 0.0) * l.gain_fraction for l in lots.itertuples()
                             if l.taxable_on_sale and l.term == "long" and l.gain_fraction > 0))
        forced, _ = split_years(lots, o.sells, 0.0)
        fp = core.tax.price(forced)
        base1 = core.tax.base_income()
        base1["st_gain"] = base1.get("st_gain", 0.0) + fp["realised_st"]
        base1["lt_gain"] = base1.get("lt_gain", 0.0) + fp["realised_lt"]
        base1["interest"] = base1.get("interest", 0.0) + fp.get("annuity_ordinary", 0.0)
        room = core.tax.bracket_room(0.0, st["bracket_tol"], base=base1, cap=lt_total)
        y1, y2 = split_years(lots, o.sells, room)
        if not y2:
            deps.notes.append(f"Staged ({o.label}): nothing to defer (all gains fit in year 1)")
            continue
        t1 = max(float(core.tax.price(y1)["tax_increase"]["total_tax"]), 0.0)         # Q-D: no refund credited as cash
        t2 = max(float(core.tax.price(y2, terms=year2_terms)["tax_increase"]["total_tax"]), 0.0)
        pv = t1 + t2 / (1.0 + rf)
        tick_by_pot = second_year_tickets(core, y1, y2)
        tick = float(sum(tick_by_pot.values()))
        saving = single - pv - tick                          # Q-S1: a holding sold in both years pays its SAM ticket twice
        if saving < st["min_saving_usd"]:
            deps.notes.append(f"Staged ({o.label}) dropped: saves ${saving:,.0f} (< ${st['min_saving_usd']:,.0f})")
            continue
        pairs = [(t, a) for t, a in prob.pairs if a == "taxable" and t not in ann]
        tb = {k: v for k, v in o.buys.items() if k[1] == "taxable" and k in prob.pairs}
        key = max(tb, key=tb.get) if tb else (sorted(pairs)[0] if pairs else None)
        if key is None:
            deps.notes.append(f"Staged ({o.label}) dropped: no taxable fund to hold the saving")
            continue
        cu_one, cu_pv = min(cash, max(single, 0.0)), min(cash, max(pv, 0.0))
        add_v = (single - pv) - (cu_one - cu_pv)          # outside cash pays less of a lower tax
        sol = sol_of(o)
        delta = {a: -f for a, f in tick_by_pot.items()}
        delta["taxable"] = delta.get("taxable", 0.0) + add_v
        if sol.get("pot_costs"):                          # the second tickets are each pot's own cost (P4)
            sol["pot_costs"] = {a: dict(v, actual=v["actual"] + tick_by_pot.get(a, 0.0)) for a, v in sol["pot_costs"].items()}
        sol["settlement"] = S.apply_pot_deltas(sol["positions"], sol["buys"], delta, core.cap_room,
                                               v43_rule="largest_taxable_buy", v43_key=key, out_room=core.out_room(),
                                               cash=core.cash_key)
        short = {a: v["short"] for a, v in sol["settlement"].items() if abs(v.get("short", 0.0)) > 0.01}
        if short:
            deps.notes.append(f"Staged ({o.label}) dropped: settlement short by ${sum(abs(x) for x in short.values()):,.2f}")
            continue
        core.record_implied_sales(sol)
        sol.update(tax_exact=pv, trade_cost=o.cost + tick, cash_for_taxes_used=cu_pv,
                   tax_detail=dict(o.solver["tax_detail"] or {}, staged={"tax_year1": t1, "tax_year2": t2, "tax_pv": pv}))
        lab = f"Staged 2y ({o.label})"
        flags = [f"2-year plan of option '{o.label}': tax ${single:,.0f} in one year -> ${t1:,.0f} now + ${t2:,.0f} next year "
                 f"(present value ${pv:,.0f}, second-year tickets ${tick:,.0f}, saving ${saving:,.0f})",
                 f"year 1 sells {len(y1)} lots (bracket room ${room:,.0f} of long-term gain); year 2 sells {len(y2)} lots",
                 "year 2 assumed flat: same prices, income, rules; no loss carry-over; interim book not modelled (owner decision Q3)",
                 "the exported trade list shows both years together; the year-by-year split is in the staged plan"]
        extras = {"staged_plan": {"schema": "staged_plan.v1", "kind": "bracket", "parent": o.label, "year1_sells": y1,
                                  "year2_sells": y2, "tax_year1": t1, "tax_year2": t2, "second_year_tickets": tick, "discount_rate": rf,
                                  "assumption": st["year2"], "bracket_room": room, "cash_for_taxes_used": cu_pv}}
        out.append(candidate(core, deps.ci_eval, lab, NAME, KIND, sol,
                             Recipe(mode="plan", gamma=o.recipe.gamma, m=o.recipe.m, tau_eff_final=o.recipe.tau_eff_final,
                                    extra={"parent": o.label, "split": "bracket"}),
                             flags=flags, extras=extras, parent=o.label))
    if not out and not deps.notes:
        deps.notes.append("no A1 option pays at least the minimum tax to stage")
    return out
