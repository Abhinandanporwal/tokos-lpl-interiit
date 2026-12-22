"""The team's SHARED rebalancing rule, SR-2 (2 Dec 2026; SR-1 of 30 Nov 2026 is still available by settings). The SAME file sits in the back-test engine
(btengine/shared_rebalance.py) and in the retirement engine (retirement/shared_rebalance.py): change it in both or in neither.
It holds the rule only (when, what, how much, at what cost); each engine plugs in its own holdings and its own lot sale.

The rule (defaults; every value is a setting with the same name in both engines):
  * When (SR-2, adopted 2 Dec 2026, "3-point group band looked at every 6 months", test name gb3look@6): look every `calendar_months` = 6
    months (month 6, 12, 18... counted from the first simulated / projected month); trade only if some asset GROUP (equity, fixed
    income, cash, alternatives, balanced, other: `GROUP_MAP`, or the setting `group_map`) is more than `band_group_absolute` = 3 percentage
    points of the portfolio away from its target weight (the group's target is the sum of its classes' targets, so a move between two
    equity classes never triggers). `band_relative` and `band_absolute` (per asset class) are off by default; if set they trigger as well.
  * The loss stop (`loss_stop`, default on; ROUND2_AMENDMENT5_LOSS_STOP.md, passed on 2 Dec 2026): at a look, also trade when drift alone has pushed the client's
    1-year risk estimate (normal-approximation CVaR95 of the current class weights) above the client's own loss limit, for a client whose estimate at the target mix
    was at or below the limit. It needs a risk model (`model_from_annual_returns`: the market model's 12-month returns, the client's limit): the retirement engine builds
    it from its scenario set, a caller can hand one in as `loss_stop` (a dict); without one the stop is not applied and the engine says so.
    SR-1 (30 Nov 2026) = `calendar_months` 3, `band_relative` 0.10, `band_group_absolute` null, `loss_stop` false (`SR1_SETTINGS`): still available, same results as before.
    `loss_stop` false alone gives the band without the stop (the rule as first adopted on 2 Dec 2026, test name gb3look@6).
    With every band off, every calendar date trades; with the calendar off the bands are watched every month.
  * What: asset classes (the CI's `exposure_class`) over the household's TRADABLE accounts together. Targets = the day-0
    class mix of those accounts, unless `targets` are given. When triggered, EVERY class goes back to its target.
  * Where: money never leaves an account; in each account the sells equal the buys plus the trading costs. Tax-advantaged
    accounts (IRA, 401(k), Roth) trade first (no tax), taxable accounts only for what is left (`account_order`).
  * Tradable: in-scope accounts only (held-away and restricted money is kept as it is), of kind taxable / tax-deferred / Roth,
    with no annuity, not inherited; health and education accounts never.
  * Inside a class: sells and buys are shared over the class's holdings in the account in proportion to their value.
  * Lots (taxable accounts): highest basis per dollar first (losses first, then the smallest gains; unknown basis last).
  * Small trades: a leg under `min_trade.share_of_portfolio` = 0.5% of the tradable value, or costing more than
    `min_trade.max_cost_share_of_trade` = 1% of itself, is skipped (a small drift is left, flagged).
  * Cost of one leg = the product's LPL SAM trade charge + (half its full bid-ask spread + its exchange fee per leg) x amount,
    from COST_TABLE_BY_PRODUCT.csv in the chosen case (favours / base / against). A fund at net asset value has no spread;
    bank deposits and CDs cost nothing; a published 0.00% ETF spread is floored at 0.01% (full); a product with no row or no
    spread at 0.05% (full), no trade charge. Figures a record states for a holding (costs.cost_to_sell_*) come first.
  * Trades happen at the end of the month, after the market move and the fees; a lot bought is short term for a year.
"""
from __future__ import annotations

import copy

RULE_ID = "SR-2"
RULE_DATE = "2026-12-02"
EPS = 1e-9
TAX_ADVANTAGED = ("tax_deferred", "roth")
ACCOUNT_ORDERS = ("tax_advantaged_first", "taxable_first", "proportional")
LOT_ORDERS = ("highest_basis_first", "oldest_first")
NO_COST_TYPES = ("bank_deposit", "cd")
NEVER_TYPES = ("inherited_ira", "inherited_roth_ira")

# class -> group, as the market-path generator groups the classes (individual_stock has no path of its own and uses us_large_cap);
# a class not listed is in the group "other"
GROUP_MAP = {
    "us_large_cap": "equity", "us_growth_nasdaq": "equity", "us_total_mid_small": "equity", "international_equity": "equity",
    "individual_stock": "equity", "real_estate_listed": "equity",
    "bonds_nominal": "fixed_income", "tips": "fixed_income",
    "cash_and_t_bills": "cash", "bank_deposit_cd": "cash",
    "gold_and_commodities": "alternatives", "crypto": "alternatives",
    "balanced_target_date": "balanced",
}
SR1_SETTINGS = {"calendar_months": 3, "band_relative": 0.10, "band_absolute": None, "band_group_absolute": None, "loss_stop": False}   # the rule of 30 Nov 2026 (rollback)
Z95 = 2.0627                      # the 95% CVaR multiplier of a normal distribution (an approximation: the empirical tails are fatter)
ALIAS = {"individual_stock": "us_large_cap", "bank_deposit_cd": "cash_and_t_bills"}      # the market path used for a class that has none of its own

DEFAULTS = {
    "enabled": True, "calendar_months": 6, "band_relative": None, "band_absolute": None, "band_group_absolute": 0.03, "group_map": None, "loss_stop": True,
    "bands_return_to": "target", "targets": None,
    "min_trade": {"share_of_portfolio": 0.005, "max_cost_share_of_trade": 0.01},
    "via_cash_flows": False, "account_order": "tax_advantaged_first", "lot_order": "highest_basis_first",
    "trade_costs": {"source": "table", "case": "base", "floor_full_spread_percent": {"etf_rounded_zero": 0.01, "no_data": 0.05}},
}


def deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def config(raw):
    """The settings with the defaults filled in and checked. None / "none" / False = off; True / "shared" = the defaults."""
    if raw in (None, "none", False):
        raw = {"enabled": False}
    elif raw in (True, "shared"):
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("rebalancing must be an object of settings, 'shared' or 'none'")
    unknown = set(raw) - set(DEFAULTS)
    if unknown:
        raise ValueError("rebalancing: unknown setting(s) %s" % sorted(unknown))
    cfg = deep_merge(DEFAULTS, raw)
    if cfg["bands_return_to"] != "target":
        raise ValueError("rebalancing: bands_return_to 'target' is the only one built")
    if cfg["account_order"] not in ACCOUNT_ORDERS:
        raise ValueError("rebalancing: account_order must be one of %s" % (ACCOUNT_ORDERS,))
    if cfg["lot_order"] not in LOT_ORDERS:
        raise ValueError("rebalancing: lot_order must be one of %s" % (LOT_ORDERS,))
    cm = cfg["calendar_months"]
    if cm is not None and not (isinstance(cm, int) and not isinstance(cm, bool) and cm >= 1):
        raise ValueError("rebalancing: calendar_months must be a whole number of months, or null")
    for k in ("band_relative", "band_absolute", "band_group_absolute"):
        if cfg[k] is not None and not (isinstance(cfg[k], (int, float)) and not isinstance(cfg[k], bool) and cfg[k] > 0):
            raise ValueError("rebalancing: %s must be above zero, or null" % k)
    ls = cfg["loss_stop"]
    if isinstance(ls, dict):
        if set(ls) != {"classes", "mu", "cov", "limit"} or not ls["classes"] or len(ls["mu"]) != len(ls["classes"]) or len(ls["cov"]) != len(ls["classes"]) \
                or any(len(r) != len(ls["classes"]) for r in ls["cov"]) or (ls["limit"] is not None and not (isinstance(ls["limit"], (int, float)) and ls["limit"] > 0)):
            raise ValueError("rebalancing: loss_stop must be true, false or a risk model {classes, mu, cov, limit} (limit above zero or null)")
    elif not isinstance(ls, bool):
        raise ValueError("rebalancing: loss_stop must be true, false or a risk model {classes, mu, cov, limit}")
    gm = cfg["group_map"]
    if gm is not None and (not isinstance(gm, dict) or not gm or any(not isinstance(k, str) or not isinstance(v, str) or not v for k, v in gm.items())):
        raise ValueError("rebalancing: group_map must be {asset class: group name}, or null for the default map (a class not in it is in the group 'other')")
    mt = cfg["min_trade"]
    if mt is not None and (not isinstance(mt, dict) or any(v is not None and not (isinstance(v, (int, float)) and v >= 0) for v in mt.values())):
        raise ValueError("rebalancing: min_trade must be {share_of_portfolio, max_cost_share_of_trade} (shares, 0 or more), or null")
    tc = cfg["trade_costs"]
    if tc.get("source") != "table" or tc.get("case") not in ("favours", "base", "against"):
        raise ValueError("rebalancing: trade_costs source 'table' with case favours / base / against is the only one built")
    if cfg["targets"] is not None:
        t = cfg["targets"]
        if not isinstance(t, dict) or any(not isinstance(v, (int, float)) or v < 0 for v in t.values()) or abs(sum(t.values()) - 1.0) > 1e-6:
            raise ValueError("rebalancing: targets must be {asset class: share} with shares of 0 or more summing to 1")
    return cfg


def active(cfg):
    """True when something can trigger a trade."""
    return bool(cfg["enabled"]) and (cfg["calendar_months"] is not None or bands_on(cfg))


def model_from_annual_returns(annual, classes, limit):
    """The risk model of the loss stop from the market model's 12-month compounded returns (one row per path and year, one column per class in `classes`)
    and the client's loss limit (a fraction, or None). A plain dict: it can be saved and handed to another engine (the comparison engine hands one model to both)."""
    import numpy as np
    A = np.asarray(annual, dtype=float)
    cov = np.cov(A.T) if A.shape[1] > 1 else np.array([[float(np.var(A[:, 0], ddof=1))]])
    return {"classes": list(classes), "mu": A.mean(0).tolist(), "cov": np.atleast_2d(cov).tolist(), "limit": None if limit is None else float(limit)}


def risk_from_model(model, baseline_weights):
    """{"fn": weights -> 1-year CVaR95 loss (a positive fraction), "limit", "baseline": the estimate at `baseline_weights` (the target mix)} for the loss stop, or None."""
    if not isinstance(model, dict) or model.get("limit") is None:
        return None
    import numpy as np
    mu, sig = np.asarray(model["mu"], dtype=float), np.asarray(model["cov"], dtype=float)
    idx = {c: i for i, c in enumerate(model["classes"])}

    def fn(weights):
        w = np.zeros(len(idx))
        total = 0.0
        for c, v in weights.items():
            k = ALIAS.get(c, c)
            if k in idx:
                w[idx[k]] += v
                total += v
        if total <= 0:
            return 0.0
        w = w / total
        return float(-(w @ mu - Z95 * float(np.sqrt(max(float(w @ sig @ w), 0.0)))))
    return {"fn": fn, "limit": float(model["limit"]), "baseline": fn(dict(baseline_weights))}


STOP_NOT_APPLIED_FLAG = "the loss stop is on but no risk model or loss limit was available: only the band triggered a trade"


def bands_on(cfg):
    """True when at least one band is set (a calendar date then trades only if a band is broken)."""
    return cfg["band_relative"] is not None or cfg["band_absolute"] is not None or cfg["band_group_absolute"] is not None


def group_of(cfg, cls):
    return (cfg.get("group_map") or GROUP_MAP).get(cls, "other")


def group_weights(cfg, vals, total, tgt):
    """(current weight, target weight) of each asset group: the sums of the weights of its classes. Needs total > 0."""
    now, want = {}, {}
    for c, t in tgt.items():
        g = group_of(cfg, c)
        now[g] = now.get(g, 0.0) + vals[c] / total
        want[g] = want.get(g, 0.0) + t
    return now, want


def describe(cfg):
    """The rule in words, for summaries and reports."""
    if not cfg["enabled"]:
        return "off (left to drift)"
    stop = (cfg["band_group_absolute"] is not None and bool(cfg["loss_stop"]))
    band = " or ".join(x for x in ("%.4g percentage points on an asset group (equity, fixed income, cash, alternatives, balanced)" % (100 * cfg["band_group_absolute"])
                                   if cfg["band_group_absolute"] is not None else "",
                                   "%.4g%% of a class's own target weight" % (100 * cfg["band_relative"]) if cfg["band_relative"] is not None else "",
                                   "%.4g percentage points on a class" % (100 * cfg["band_absolute"]) if cfg["band_absolute"] is not None else "") if x)
    where = {"tax_advantaged_first": "IRAs and Roths first", "taxable_first": "taxable accounts first", "proportional": "every account in proportion"}[cfg["account_order"]]
    if cfg["calendar_months"] is not None and band:
        when = "every %d months, trade every asset class back to target only if the weight is off by more than %s%s" % (
            cfg["calendar_months"], band, ", or if drift alone has pushed the client's 1-year risk estimate past the client's own loss limit" if stop else "")
    elif cfg["calendar_months"] is not None:
        when = "every %d months, trade every asset class back to target" % cfg["calendar_months"]
    elif band:
        when = "watch every month, trade every asset class back to target when the weight is off by more than %s" % band
    else:
        return "on, but nothing triggers (calendar and bands both off)"
    rid = RULE_ID if cfg["band_group_absolute"] is not None else "the SR-1 settings of the %s file" % RULE_ID
    return "%s (%s: household asset classes, inside each account, %s, %s lots)" % (when, rid, where, cfg["lot_order"].replace("_", " "))


def tradable(acc):
    """The accounts the rule may trade in: in scope, taxable / tax-deferred / Roth, no annuity, not inherited."""
    return (acc.get("scope", "in_scope") == "in_scope" and acc["kind"] in ("taxable",) + TAX_ADVANTAGED and acc.get("annuity") is None
            and not acc.get("annuity_scheduled") and acc.get("type") not in NEVER_TYPES and acc["id"] != "AUTO_TAXABLE")


def targets(accounts, cfg):
    """Target weight of each asset class: the setting if given, else the starting mix of the tradable accounts."""
    if cfg["targets"]:
        return {k: float(v) for k, v in cfg["targets"].items()}
    by_class = {}
    for acc in accounts:
        if tradable(acc):
            for h in acc["holdings"]:
                by_class[h["cls"]] = by_class.get(h["cls"], 0.0) + h["value"]
    total = sum(by_class.values())
    return {c: v / total for c, v in by_class.items() if v > 0} if total > 0 else {}


def class_values(accounts, tgt):
    vals = {c: 0.0 for c in tgt}
    for acc in accounts:
        if tradable(acc):
            for h in acc["holdings"]:
                if h["cls"] in vals:
                    vals[h["cls"]] += h["value"]
    return vals, sum(vals.values())


def max_drift(accounts, tgt):
    vals, total = class_values(accounts, tgt)
    return max((abs(vals[c] / total - tgt[c]) for c in tgt), default=0.0) if total > 0 else 0.0


def check_due(cfg, month_index):
    """Does the rule look at the weights this month? month_index counts from 1 in the first month, without a break between years."""
    if cfg["calendar_months"] is not None:
        return month_index % cfg["calendar_months"] == 0
    return bands_on(cfg)


def outside_band(cfg, accounts, tgt, risk=None):
    """risk = risk_from_model(...) of the loss stop, or None (the stop is then not applied)."""
    vals, total = class_values(accounts, tgt)
    if total <= 0:
        return False
    if not bands_on(cfg):
        return True                                              # calendar only: trade at every calendar date
    if cfg["band_group_absolute"] is not None:                   # SR-2: a group's total weight against the sum of its classes' targets
        now, want = group_weights(cfg, vals, total, tgt)
        if any(abs(now[g] - want[g]) > cfg["band_group_absolute"] + 1e-12 for g in want):
            return True
    for c, t in tgt.items():
        dev = abs(vals[c] / total - t)
        if cfg["band_relative"] is not None and dev > cfg["band_relative"] * t + 1e-12:
            return True
        if cfg["band_absolute"] is not None and dev > cfg["band_absolute"] + 1e-12:
            return True
    if cfg["loss_stop"] and risk is not None and risk["baseline"] <= risk["limit"]:         # the stop: drift alone took a client who started inside the limit past it
        if risk["fn"]({c: vals[c] / total for c in tgt}) > risk["limit"]:
            return True
    return False


# ----------------------------------------------------------------------------------------------- planning
def _held(acc, tgt):
    d = {}
    for h in acc["holdings"]:
        if h["cls"] in tgt:
            d.setdefault(h["cls"], []).append(h)
    return d


def _split(holdings, amount):
    """Shares of `amount` over the holdings of one class, in proportion to their value (equal if all are empty)."""
    total = sum(h["value"] for h in holdings)
    return [(h, amount * (h["value"] / total if total > EPS else 1.0 / len(holdings))) for h in holdings]


def _add(lines, acc, h, delta):
    key = (acc["id"], h["id"])
    prev = lines[key][2] if key in lines else 0.0
    lines[key] = (acc, h, prev + delta)


def _net_account(acc, R, pending, lines, tgt):
    """Sells overweight and buys underweight classes inside one account, sells equal to buys. R: dollars each class still has to move (+ buy, - sell)."""
    held = _held(acc, tgt)
    val = {c: sum(h["value"] for h in hs) + pending.get((acc["id"], c), 0.0) for c, hs in held.items()}
    cap = {c: min(-R[c], val[c]) for c in held if R.get(c, 0.0) < -EPS and val[c] > EPS}
    dem = {c: R[c] for c in held if R.get(c, 0.0) > EPS}
    cs, cb = sum(cap.values()), sum(dem.values())
    x = min(cs, cb)
    if x <= EPS:
        return
    for c, k in cap.items():
        amt = x * k / cs
        for h, part in _split(held[c], amt):
            _add(lines, acc, h, -part)
        pending[(acc["id"], c)] = pending.get((acc["id"], c), 0.0) - amt
        R[c] += amt
    for c, k in dem.items():
        amt = x * k / cb
        for h, part in _split(held[c], amt):
            _add(lines, acc, h, part)
        pending[(acc["id"], c)] = pending.get((acc["id"], c), 0.0) + amt
        R[c] -= amt


def plan_lines(accounts, tgt, cfg):
    """The trades that bring every class back to target: {(account id, holding id): (account, holding, signed dollars)}."""
    vals, total = class_values(accounts, tgt)
    D = {c: tgt[c] * total - vals[c] for c in tgt}
    accs = sorted((a for a in accounts if tradable(a)), key=lambda a: a["id"])
    lines, pending = {}, {}
    order = cfg["account_order"]
    if order == "proportional":
        for acc in accs:
            share = sum(h["value"] for h in acc["holdings"] if h["cls"] in tgt) / total
            _net_account(acc, {c: D[c] * share for c in D}, pending, lines, tgt)
    else:
        groups = [[a for a in accs if a["kind"] in TAX_ADVANTAGED], [a for a in accs if a["kind"] == "taxable"]]
        if order == "taxable_first":
            groups.reverse()
        R = dict(D)
        for group in groups:
            for _ in range(3):
                before = sum(abs(v) for v in R.values())
                for acc in group:
                    _net_account(acc, R, pending, lines, tgt)
                if sum(abs(v) for v in R.values()) >= before - EPS:
                    break
    return lines


SKIPPED_FLAG = "small rebalancing trades were skipped (below the minimum size or costing too much for their size): a small drift is left"


def filter_and_cost(lines, cfg, total, leg_cost, flags, decision_cost=None):
    """Drops trades below the minimum, repairs each account so sells equal buys, then charges the trading costs.
    leg_cost(holding, signed amount, flags or None) -> dollars. Returns {account id: {"acc", "sells": [(h, amount)], "buys": [(h, amount)], "costs"}}.
    decision_cost (optional, 30 Nov 2026): the cost used only to DECIDE whether a leg is too dear to trade; the legs kept are charged with
    leg_cost. A cost band passes the base case here, so every band prices the SAME trades (without it, the 'high cost' band skipped every
    trade and reported a portfolio left to drift: zero cost and a far higher end value). Default: leg_cost, the rule as before."""
    mt = cfg["min_trade"] or {}
    floor_dollars = (mt.get("share_of_portfolio") or 0.0) * total
    max_share = mt.get("max_cost_share_of_trade")
    per_account = {}
    for (aid, hid), (acc, h, amt) in lines.items():
        if abs(amt) <= EPS:
            continue
        cost = (decision_cost or leg_cost)(h, amt, flags)
        if abs(amt) < floor_dollars or (max_share is not None and cost > max_share * abs(amt)):
            flags.add(SKIPPED_FLAG)
            continue
        per_account.setdefault(aid, {"acc": acc, "sells": [], "buys": [], "costs": 0.0})
        (per_account[aid]["buys"] if amt > 0 else per_account[aid]["sells"]).append((h, abs(amt)))
    out = {}
    for aid, d in per_account.items():
        s, b = sum(a for _, a in d["sells"]), sum(a for _, a in d["buys"])
        if s <= EPS or b <= EPS:
            continue
        if s > b:                                                # a dropped leg: scale the larger side down so the account still nets to zero
            d["sells"] = [(h, a * b / s) for h, a in d["sells"]]
        elif b > s:
            d["buys"] = [(h, a * s / b) for h, a in d["buys"]]
        moved = min(s, b)
        costs = sum(leg_cost(h, a, None) for h, a in d["sells"] + d["buys"])
        if costs >= moved:
            continue
        d["costs"] = costs
        d["buys"] = [(h, a * (moved - costs) / moved) for h, a in d["buys"]]      # the costs come out between the sell and the buy
        out[aid] = d
    return out


# ----------------------------------------------------------------------------------------------- the cost of one leg
def _num(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def leg_terms(holding, row, tc):
    """(trade charge in dollars, share of the amount charged on this leg, notes) for one leg of `holding`.
    row = its row of COST_TABLE_BY_PRODUCT.csv (a dict) or None; tc = cfg["trade_costs"]."""
    notes = []
    own_fixed, own_pct = holding.get("cost_to_sell_per_trade"), holding.get("cost_to_sell_pct")
    if own_fixed is not None or own_pct is not None:
        return float(own_fixed or 0.0), float(own_pct or 0.0), notes
    if holding.get("product_type") in NO_COST_TYPES or (holding.get("ticker") or "").upper() == "CASH":
        return 0.0, 0.0, notes
    floors, case = tc["floor_full_spread_percent"], tc["case"]
    if row is None or row.get("instrument_kind") == "price_series_not_tradable":
        notes.append("a holding has no row in the cost table: a spread of %.2f%% (full, assumed) and no trade charge were used for its rebalancing trades" % floors["no_data"])
        return 0.0, floors["no_data"] / 100.0 / 2.0, notes
    fixed = _num(row.get("sam_trade_charge_usd_" + case)) or 0.0
    status = row.get("spread_status")
    spread = _num(row.get("spread_full_percent_" + case))
    if status == "not_applicable":
        spread = 0.0                                              # trades at net asset value
    elif status == "own_published_figure_displayed_0.00":
        spread = floors["etf_rounded_zero"]
        notes.append("an ETF's published spread shows 0.00%%: a floor of %.2f%% (full, assumed) was used" % floors["etf_rounded_zero"])
    elif spread is None:
        spread = floors["no_data"]
        notes.append("a holding has no spread in the cost table: %.2f%% (full, assumed) was used" % floors["no_data"])
    elif status == "ASSUMPTION_no_own_figure":
        notes.append("an ETF has no published spread of its own: the cost table's assumed figure was used")
    exch = (_num(row.get("exchange_fee_percent_per_leg_" + case)) or 0.0) / 100.0
    return fixed, spread / 100.0 / 2.0 + exch, notes


def leg_cost_from_row(holding, row, amount, tc, flags=None):
    fixed, share, notes = leg_terms(holding, row, tc)
    if flags is not None:
        flags.update(notes)
    return fixed + share * abs(amount)
