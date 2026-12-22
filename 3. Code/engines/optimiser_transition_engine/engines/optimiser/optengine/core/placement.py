"""Safe placement (decision D6; owner rules P3, 15 Nov 2026): the LP decides buys per tax pot; this puts them into REAL
accounts so that, for every account, buys = its own sale proceeds - its share of tax - its own costs. No dollar crosses
accounts or owners; what cannot be placed that way is flagged, never forced. Placement changes only the account split of
the export, never the book.

Rules (P3):
- tax: outside cash for taxes pays first; the rest is split over the accounts that sold, pro rata to each account's
  positive rate-weighted gain (tau_st x short gain + tau_lt x long gain + annuity ordinary gain x its rate), floored at 0
  (a loss account is never credited: that would be cash crossing accounts); no gain anywhere -> pro rata to proceeds;
- costs: each account pays its own sale costs (spread, exit charge, SAM ticket) and its closure fee; a pot's buy costs are
  shared pro rata to the accounts' net budgets (= pro rata to their buys);
- a surrendered non-qualified annuity: its proceeds, net of its own tax share and costs, go to a taxable account of the
  same owner (the largest); none -> flag "new taxable account needed" for that owner;
- the pot's buy mix is split pro rata to the accounts' budgets (every account of a pot can hold every buyable instrument
  of that pot today: eligibility is per pot, `screening.plan_menu_401k_restricted` is off);
- an account that cannot hold funds (bank deposit, annuity; OQ1): its net proceeds go to the largest fund-capable account of
  the same owner and pot (flagged, listed in "moved"); none -> placement_infeasible;
- an account whose budget is negative: the PI is marked placement_infeasible with the shortfall; nothing is moved.
shortcut: proportional split only; a transport LP is needed once plan menus restrict eligibility (upgrade then).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .solver import is_cash



def holds_funds(table: dict, account_type) -> tuple[bool, bool]:
    """(can hold a fund, type is in the owner's table config core.account_types; G1). Unknown type: fund-capable, flagged."""
    row = (table or {}).get(str(account_type))
    return (True, False) if row is None else (bool(row["holds_funds"]), True)


def place(core, book: dict) -> dict:
    prob, lots = core.prob, core.prob.lots
    sells, buys = book["sells"], book["buys"]
    tax, cash = float(book["tax"]), float(book.get("cash_used") or 0.0)
    rates = core.rates
    lin = core.tax.linearise(lots)
    acct = (lots.drop_duplicates("account_id").set_index("account_id")[["account_bucket", "owner", "account_type"]])
    acct["account_type"] = acct.account_type.astype(str)
    value_of = lambda b: float(lots.value[lots.account_id == b].sum())
    can_hold = lambda b: holds_funds(core.account_types, acct.account_type.get(b))[0]
    flags = [f"account type {t!r} is not in the account-type table (core.account_types): treated as able to hold funds (G1)"
             for t in sorted(set(acct.account_type)) if not holds_funds(core.account_types, t)[1]]
    s = lots.lot_id.map(lambda l: float(sells.get(l, 0.0))).values

    # per-lot sale costs (as the solver prices them) and SAM tickets per holding sold
    is_cash_l = lots.instrument.map(is_cash).values.astype(bool)
    in_plan = lots.account_type.astype(str).str.startswith("plan_").values
    exit_fee = np.array([core.costs.exit_fee(l) for _, l in lots.iterrows()])
    rate = np.array([0.0 if (c or p) else core.costs.per_dollar(t) for t, c, p in zip(lots.instrument, is_cash_l, in_plan)])
    sale_cost = pd.Series((rate + exit_fee) * s, index=lots.index).groupby(lots.account_id).sum()
    tick = {}
    for (h, a, t, c, p), x in zip(zip(lots.holding_id, lots.account_id, lots.instrument, is_cash_l, in_plan),
                                  lots.lot_id.map(lambda l: float(sells.get(l, 0.0)))):
        if x > 1.0 and not c and not p:
            tick[(h, a)] = core.costs.ticket(t)
    tickets = pd.Series(tick, dtype=float).groupby(level=1).sum() if tick else pd.Series(dtype=float)
    closed = book.get("closed_accounts") or []
    proceeds = pd.Series(s, index=lots.index).groupby(lots.account_id).sum()

    # tax share
    w = (lin.gain.values * s * np.where(lin.short.values.astype(bool), rates["st_gain"], rates["lt_gain"])
         + lin.ordinary.values * s)
    # the tax is paid by the taxable pot only (the LP's self-financing): only accounts whose sale cash lands there share it
    in_tax_pot = {a for a, r in acct.iterrows() if core.flow_pot(r.account_bucket) == "taxable"}
    wsum = pd.Series(w, index=lots.index).groupby(lots.account_id).sum()
    wsum = wsum[wsum.index.isin(in_tax_pot)]
    to_pay = max(tax, 0.0) - cash      # owner Q-D: tax is floored at 0, no refund branch
    wa = wsum.clip(lower=0.0)
    pr_tax = proceeds[proceeds.index.isin(in_tax_pot)]
    if wa.sum() > 0:
        tax_share = to_pay * wa / wa.sum()
    elif pr_tax.sum() > 0:                      # gains net to zero or a loss while the exact tax is not: by proceeds
        tax_share = to_pay * pr_tax / pr_tax.sum()
    else:
        tax_share = pr_tax * 0.0
        if abs(to_pay) > 0.01:
            flags.append(f"placement_infeasible: tax {to_pay:,.0f} but no taxable account sold anything to pay it")

    net = {}
    for a in acct.index:
        net[a] = (float(proceeds.get(a, 0.0)) - float(tax_share.get(a, 0.0)) - float(sale_cost.get(a, 0.0))
                  - float(tickets.get(a, 0.0)) - (core.costs.closure_fee() if a in closed else 0.0))
    # D4: a surrendered annuity's net proceeds go to a taxable account of the same owner
    target = {}
    for a, r in acct.iterrows():
        if core.flow_pot(r.account_bucket) != r.account_bucket and net[a] > 0.01:
            same = [b for b, q in acct.iterrows() if q.account_bucket == "taxable" and q.owner == r.owner and can_hold(b)]
            if same:
                target[a] = max(same, key=value_of)
            else:
                target[a] = f"NEW_TAXABLE_{r.owner}"
                flags.append(f"new taxable account needed for owner {r.owner}: {net[a]:,.0f} from surrendering {a}")
    for a, dst in target.items():
        net[dst] = net.get(dst, 0.0) + net[a]
        net[a] = 0.0
    # owner OQ1 (16 Nov): an account that cannot hold funds (bank deposit, annuity) passes its net proceeds to the largest
    # fund-capable account of the same owner and pot: the one exception to "no dollar crosses accounts" (never owners / pots)
    moved = []
    for a, r in acct.iterrows():
        if a in target or can_hold(a) or net[a] <= 0.01:
            continue
        pot = core.flow_pot(r.account_bucket)
        ok = [b for b, q in acct.iterrows() if can_hold(b) and q.owner == r.owner and core.flow_pot(q.account_bucket) == pot]
        if not ok:
            flags.append(f"placement_infeasible: no_fund_capable_account: {a} ({r.account_type}) has {net[a]:,.0f} to "
                         f"invest and no account of owner {r.owner} in pot {pot} can hold funds")
            continue
        dst = max(ok, key=value_of)
        moved.append({"from": a, "to": dst, "dollars": round(net[a], 2)})
        flags.append(f"{a} ({r.account_type}) cannot hold funds: its net proceeds {net[a]:,.2f} go to {dst} "
                     f"(same owner {r.owner}, pot {pot}; OQ1)")
        net[dst] += net[a]
        net[a] = 0.0

    out, extra_tickets = {}, 0.0
    for pot in prob.held.columns:
        pb = {k[0]: v for k, v in buys.items() if k[1] == pot and v > 0.5}
        members = [a for a in net if (acct.account_bucket.get(a, "taxable") if not str(a).startswith("NEW_") else "taxable") == pot
                   and core.flow_pot(acct.account_bucket.get(a, "taxable")) == pot]
        budget = {a: net[a] for a in members}
        neg = {a: b for a, b in budget.items() if b < -0.01}
        if neg:
            flags += [f"placement_infeasible: account {a} would need {-b:,.0f} from another account" for a, b in neg.items()]
        pos_b = {a: b for a, b in budget.items() if b > 0.01}
        total_b, total_buys = sum(pos_b.values()), sum(pb.values())
        if total_buys > 0.5 and total_b <= 0:
            flags.append(f"placement_infeasible: pot {pot} buys {total_buys:,.0f} but no account has proceeds")
            continue
        for a, b in pos_b.items():
            share = b / total_b
            out[a] = {"pot": pot, "owner": acct.owner.get(a) if a in acct.index else str(a)[len("NEW_TAXABLE_"):],
                      "proceeds": float(proceeds.get(a, 0.0)), "tax": float(tax_share.get(a, 0.0)),
                      "sale_costs": float(sale_cost.get(a, 0.0)) + float(tickets.get(a, 0.0))
                      + (core.costs.closure_fee() if a in closed else 0.0),
                      "annuity_in": sum(float(proceeds.get(x, 0.0)) for x, d in target.items() if d == a),
                      "moved_in": sum(m["dollars"] for m in moved if m["to"] == a),          # OQ1, net of the source's tax / costs
                      "budget": b, "buy_costs": (b - total_buys * share) if total_buys > 0.5 else 0.0,
                      "buys": {t: v * share for t, v in pb.items()}}
        if len(pos_b) > 1:
            extra_tickets += (len(pos_b) - 1) * sum(core.costs.ticket(t) for t in pb if not is_cash(t))
        resid = total_b - total_buys
        if abs(resid) > 1.0 + 0.01 * total_buys:       # also when the LP bought nothing: proceeds left unplaced are flagged
            flags.append(f"pot {pot}: account budgets {total_b:,.0f} vs buys {total_buys:,.0f} (buy costs / settlement)")
    if extra_tickets > 0.5:
        flags.append(f"placement splits buys over several accounts: {extra_tickets:,.0f} of SAM tickets not priced in the book")
    return {"accounts": out, "annuity_to": target, "moved": moved, "flags": flags,
            "feasible": not any(f.startswith("placement_infeasible") for f in flags)}
