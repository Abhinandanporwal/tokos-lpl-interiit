"""Rebalancing (package D; REBALANCING_PLAN.md; RE-141 to RE-151),: the team's SHARED rule SR-1 (RE-165).

The rule itself (when, what, how much, at what cost) is in shared_rebalance.py, the SAME file as the back-test engine's
(btengine/shared_rebalance.py), so a projection and a back-test rebalance identically. This module keeps the retirement
engine's own calls (config(settings), targets(st, cfg), run_step(...), the cash-flow steering) and its lot sale.

Defaults (config/settings.json, key "rebalancing"; every value can be changed or switched off on its own):
  ON; look every 3 months; trade only if an asset class is more than 10% of its own target off; every class back to target;
  household classes over the in-scope taxable / tax-deferred / Roth accounts; IRAs and Roths trade first; lots with the
  highest basis per dollar first; legs under 0.5% of the portfolio or costing over 1% of themselves are skipped; costs from
  the cost table (trade charge + half spread + exchange fee; bank deposits and CDs free; floors for missing spreads).
  "none" (or {"enabled": false}) leaves the portfolio to drift.
Changed from: on by default (was off); lots highest basis first (was oldest first); held-away accounts never traded
(was only restricted: the D-025 scope guard of the comparison engine is now the engine's own rule); the cost of a leg
adds the cost table's exchange fee (crypto 0.1% a leg) and charges nothing on bank deposits and CDs."""
from . import shared_rebalance as SR

EPS = SR.EPS
TAX_ADVANTAGED = SR.TAX_ADVANTAGED
ACCOUNT_ORDERS = SR.ACCOUNT_ORDERS
LOT_ORDERS = SR.LOT_ORDERS
DEFAULTS = SR.DEFAULTS
RULE_ID = SR.RULE_ID
deep_merge = SR.deep_merge
active = SR.active
describe = SR.describe
tradable = SR.tradable
check_due = SR.check_due


def config(settings):
    """The rebalancing settings, with defaults filled in and checked. Missing = the shared rule SR-1 (on); "none" = off."""
    return SR.config(settings.get("rebalancing", "shared"))


def targets(st, cfg):
    """Target weights by asset class: the setting if given, otherwise the starting weights of the tradable portfolio (O-40)."""
    return SR.targets(st["accounts"], cfg)


def class_values(st, tgt):
    return SR.class_values(st["accounts"], tgt)


def max_drift(st, tgt):
    return SR.max_drift(st["accounts"], tgt)


_RISK = {"model": None, "cache": {}}


def set_risk_model(model):
    """The risk model of the loss stop for the projection that is running now (a dict, see shared_rebalance.model_from_annual_returns), or None."""
    _RISK["model"] = model
    _RISK["cache"] = {}


def risk_model(scen, limit):
    """The loss stop's risk model from a scenario set: the market model's 12-month compounded returns of every class, pooled over all paths (a monthly set: the first
    min(360, months) months cut into blocks of 12; a yearly set: the first 30 years), and the client's loss limit (a fraction or None)."""
    import numpy as np
    cr = scen.get("class_return")
    if cr is None:                                                       # a yearly set that carries only its monthly array: the twelve months of each year compounded
        cm = scen["class_return_monthly"]
        names = list(cm[0][0][0].keys())
        annual = np.array([[float(np.prod([1.0 + cm[p][t][m][c] for m in range(12)]) - 1.0) for c in names] for p in range(len(cm)) for t in range(min(30, len(cm[0])))])
        return SR.model_from_annual_returns(annual, names, limit)
    names = list(cr[0][0].keys())
    if scen.get("frequency") == "monthly":
        months = min(360, len(cr[0]))
        years = months // 12
        arr = np.array([[[cr[p][m][c] for c in names] for m in range(months)] for p in range(len(cr))])
        annual = (np.prod(1 + arr[:, :years * 12, :].reshape(len(cr), years, 12, len(names)), axis=2) - 1).reshape(-1, len(names))
    else:
        years = min(30, len(cr[0]))
        annual = np.array([[cr[p][t][c] for c in names] for p in range(len(cr)) for t in range(years)])
    return SR.model_from_annual_returns(annual, names, limit)


def _risk(cfg, tgt):
    if not cfg["loss_stop"] or _RISK["model"] is None:
        return None
    key = tuple(sorted(tgt.items()))
    if key not in _RISK["cache"]:
        _RISK["cache"][key] = SR.risk_from_model(_RISK["model"], tgt)
    return _RISK["cache"][key]


def outside_band(cfg, st, tgt):
    return SR.outside_band(cfg, st["accounts"], tgt, risk=_risk(cfg, tgt))


def plan_lines(st, tgt, cfg):
    return SR.plan_lines(st["accounts"], tgt, cfg)


def _leg_cost(tc):
    from . import trade_costs

    def leg(h, amount, flags=None):
        return trade_costs.leg_cost(h, amount, tc, flags)
    return leg


def _filter_and_cost(lines, cfg, total, flags):
    """Drops trades below the minimum (RE-148), repairs each account so sells equal buys, then charges the trading costs (RE-147)."""
    return SR.filter_and_cost(lines, cfg, total, _leg_cost(cfg["trade_costs"]), flags)


def run_step(st, ctx, cfg, tgt, sale_date, sell_lots):
    """Looks at the weights and, if the rule says so, trades. Returns a report dict, or None when nothing was traded."""
    vals, total = class_values(st, tgt)
    if total <= 0 or not outside_band(cfg, st, tgt):
        return None
    drift_before = max_drift(st, tgt)
    flags = ctx["flags"]
    plan = _filter_and_cost(plan_lines(st, tgt, cfg), cfg, total, flags)
    f = ctx["facts"]
    gain0 = (f["short_term_gain"], f["long_term_gain"] + f.get("collectibles_gain", 0.0))
    sold = bought = costs = 0.0
    for aid, d in plan.items():
        acc = d["acc"]
        for h, a in d["sells"]:
            if acc["kind"] == "taxable":
                sell_lots(h, a, ctx, True, sale_date, cfg["lot_order"])
            h["value"] -= a
            if acc["kind"] == "taxable":
                h["lots"] = [l for l in h["lots"] if l["value"] > 1e-9]
            sold += a
        for h, a in d["buys"]:
            h["value"] += a
            if acc["kind"] == "taxable":
                h["lots"].append({"value": a, "basis": a, "basis_known": True, "acquired": sale_date})
            bought += a
        costs += d["costs"]
    if sold <= EPS:
        return None
    if any(d["acc"]["kind"] == "taxable" for d in plan.values()):
        flags.add("rebalancing sold in a taxable account: its gains are in the year's tax; wash-sale rules and trading costs as a reduction of gain are not modelled")
    ctx["costs"] += costs
    return {"traded": sold, "bought": bought, "costs": costs, "gain_short": f["short_term_gain"] - gain0[0], "gain_long": f["long_term_gain"] + f.get("collectibles_gain", 0.0) - gain0[1],
            "drift_before": drift_before, "drift_after": max_drift(st, tgt)}


# ----------------------------------------------------------------------------------------------- steering by cash flows (via_cash_flows)
def _over_under(st, tgt):
    vals, total = class_values(st, tgt)
    return {c: vals[c] - tgt[c] * total for c in tgt}


def sell_split(st, acc, amount, tgt):
    """How a withdrawal of `amount` from `acc` is shared over its holdings: overweight classes first, the rest in proportion to value."""
    gap = _over_under(st, tgt)
    held = SR._held(acc, tgt)
    alloc = {h["id"]: 0.0 for h in acc["holdings"]}
    cap = {c: min(max(gap[c], 0.0), sum(h["value"] for h in hs)) for c, hs in held.items()}
    tot = sum(cap.values())
    left = amount
    if tot > EPS:
        k = min(left, tot)
        for c, v in cap.items():
            for h, part in SR._split(held[c], k * v / tot):
                alloc[h["id"]] += part
        left -= k
    if left > EPS:
        rest = {h["id"]: h["value"] - alloc[h["id"]] for h in acc["holdings"]}
        tr = sum(rest.values())
        for h in acc["holdings"]:
            alloc[h["id"]] += left * rest[h["id"]] / tr if tr > EPS else 0.0
    return alloc


def buy_split(st, acc, amount, tgt):
    """How money put into `acc` is shared over its holdings: underweight classes first, the rest in proportion to value."""
    gap = _over_under(st, tgt)
    held = SR._held(acc, tgt)
    alloc = {h["id"]: 0.0 for h in acc["holdings"]}
    need = {c: max(-gap[c], 0.0) for c in held}
    tot = sum(need.values())
    left = amount
    if tot > EPS:
        k = min(left, tot)
        for c, v in need.items():
            for h, part in SR._split(held[c], k * v / tot):
                alloc[h["id"]] += part
        left -= k
    if left > EPS:
        total = sum(h["value"] for h in acc["holdings"])
        for h in acc["holdings"]:
            alloc[h["id"]] += left * (h["value"] / total if total > EPS else 1.0 / len(acc["holdings"]))
    return alloc

