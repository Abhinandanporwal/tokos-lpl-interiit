"""Invariants on every FINAL book, after the finishers (PROMPT rule 7). Violations become flags (never silent, never a drop).

book: {positions, sells, buys, tax, cost, cash_used, pot_costs?, settlement?, solver_info?, tax_loop_converged?}
"""
from __future__ import annotations

import numpy as np

from .solver import OK

TOL = 1.0   # dollars


def check_book(core, book: dict, floor: dict | None = None) -> list[str]:
    prob, cfg, hh = core.prob, core.cfg, core.intake.household
    lots, pos, sells, buys = prob.lots, book["positions"], book["sells"], book["buys"]
    tax, cost, cash = float(book["tax"]), float(book["cost"]), float(book.get("cash_used") or 0.0)
    flags = []

    # 1. book = CI + cash for taxes - tax - cost
    gap = float(pos.sum()) - (prob.total_value + cash - tax - cost)
    if abs(gap) > TOL:
        flags.append(f"book total off by {gap:+,.2f} vs CI + cash for taxes - tax - cost")

    # 2. the book follows from its trades: position = held - sold + bought, per (instrument, pot)
    sold = lots.assign(_s=lots.lot_id.map(lambda l: sells.get(l, 0.0))).groupby(["instrument", "account_bucket"])._s.sum()
    keys = set(pos.index) | set(prob.held.stack()[lambda x: x > 0].index) | set(buys)
    worst = max((abs(float(pos.get(k, 0.0)) - (float(prob.held.loc[k] if k[0] in prob.held.index and k[1] in prob.held.columns
                                                     else 0.0) - float(sold.get(k, 0.0)) + float(buys.get(k, 0.0)))), k)
                for k in keys) if keys else (0.0, None)
    if worst[0] > TOL:
        flags.append(f"book differs from held - sold + bought by {worst[0]:,.2f} at {worst[1]} (a change not in the trade list)")

    # 3. per-pot self-financing: each pot's change = - its costs - its tax + cash moved in by a surrender (D4)
    if book.get("pot_costs"):
        for a in prob.held.columns:
            d = float(pos[[k for k in pos.index if k[1] == a]].sum()) - float(prob.held[a].sum())
            moved = sum(float(sells.get(l.lot_id, 0.0)) * ((core.flow_pot(l.account_bucket) == a) - (l.account_bucket == a))
                        for l in lots.itertuples() if core.flow_pot(l.account_bucket) != l.account_bucket)
            resid = d + book["pot_costs"][a]["actual"] + ((tax - cash) if a == "taxable" else 0.0) - moved
            if abs(resid) > TOL:
                flags.append(f"pot {a} not self-financing: {resid:+,.2f} (cash crossing pots)")
    for a, s in (book.get("settlement") or {}).items():
        if s.get("short"):
            flags.append(f"pot {a}: {s['short']:,.2f} of tax / cost could not be settled inside the pot")

    # 4. locked and unsellable lots untouched
    lk = lots.locked.fillna(False).astype(bool) if "locked" in lots else np.zeros(len(lots), bool)
    us = ~lots.sellable.astype(bool) if "sellable" in lots else np.zeros(len(lots), bool)
    bad = [l for l, x, y in zip(lots.lot_id, lk, us) if (x or y) and sells.get(l, 0.0) > 0.5]
    if bad:
        flags.append(f"locked / unsellable lots sold: {', '.join(bad[:5])}")

    # 5. buys only from the shortlist (buyable instrument x pot pairs)
    # cash left by the settlement (C1) may sit in any pot's cash sweep: it is not a fund purchase
    off = [k for k, v in buys.items() if v > 0.5 and tuple(k) not in set(prob.pairs) and k[0] != "CASH_SWEEP"]
    if off:
        flags.append(f"buys outside the shortlist: {off[:5]}")

    # 6. caps: buy per fund, single stock, all stocks, crypto
    inst = core.screen.instruments.set_index("instrument")
    for ti in sorted({k[0] for k in buys}):
        if sum(v for k, v in buys.items() if k[0] == ti) > cfg["max_single_fund_buy"] * prob.total_value + TOL:
            flags.append(f"buy cap broken: {ti}")
    held_by = pos.groupby(level=0).sum()
    stocks = [t for t in held_by.index if t in inst.index and inst.loc[t, "is_stock"]]
    crypto = [t for t in held_by.index if t in inst.index and inst.loc[t, "is_crypto"]]
    for t in stocks:
        if held_by[t] > cfg["max_single_stock"] * prob.total_value + TOL:
            flags.append(f"single-stock cap broken: {t}")
    if stocks and held_by[stocks].sum() > cfg["max_stocks_total"] * prob.total_value + TOL:
        flags.append("all-stocks cap broken")
    if crypto and held_by[crypto].sum() > cfg["max_crypto"] * prob.total_value + TOL:
        flags.append("crypto cap broken")

    # 7. A4 floor
    if floor:
        fg = core.track_groups(list(pos.index), floor.get("group_by", "sleeve"))
        have = sum(v for k, v in pos.items() if fg[k] in set(floor["groups"]))
        if have < floor["dollars"] - TOL:
            flags.append(f"floor broken: {have:,.0f} < {floor['dollars']:,.0f}")

    # 8. max_tax_this_year on the EXACT tax
    mt = hh.get("max_tax_this_year")
    if mt is not None and tax > float(mt) + TOL:
        flags.append(f"exact tax {tax:,.0f} above max_tax_this_year {float(mt):,.0f} (the LP caps the linear bound)")

    # 9. liquidity reserve (A1 audit: a hard floor in the LP, a soft one by default, and nothing re-checked the book)
    need = float(hh.get("near_liquidity_need", 0.0) or 0.0)
    if need > 0:
        have, floor_r = core.reserve_have(pos), core.reserve_floor()
        if have < need - TOL:
            flags.append(f"liquidity reserve short: {have:,.0f} < {need:,.0f}")
        if have < floor_r - TOL:
            flags.append(f"liquidity reserve below its floor {floor_r:,.0f} (hard for new money, the CI's own level if the CI is short): {have:,.0f}")

    # 10. no NaN / inf / negative position
    if not np.isfinite(pos.values.astype(float)).all() or (pos < -TOL).any():
        flags.append("a position is NaN, infinite or negative")

    # 11. a refund was floored at 0 (owner Q-D): visible, never silent
    if (book.get("tax_raw") or 0.0) < -TOL:
        flags.append(f"tax refund {-float(book['tax_raw']):,.2f} not credited (tax floored at 0; raw TaxModel number in tax_raw)")

    # solver honesty (PROMPT rule 5)
    si = book.get("solver_info") or {}
    if si.get("status") not in (None, "optimal"):
        flags.append(f"solver status {si.get('status')}" + (" (accepted)" if si.get("status") in OK else ""))
    if si.get("time_limited"):
        flags.append("MILP stopped at the time limit (incumbent, not proven optimal)")
    if (book.get("tax_linear_excess") or 0.0) > TOL:
        flags.append(f"the LP's tax variable is {book['tax_linear_excess']:,.2f} above its own bound (cash burnt; owner T1)")
    if book.get("tax_loop_converged") is False:
        flags.append("exact-tax loop did not converge within the iteration limit")
    return flags
