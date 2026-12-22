"""X layer: compare two results run on the same months (e.g. CI and PI). It REPORTS; it never recommends.

Transition cost = the first portfolio's start value minus the second's (a gateway post_transition_record is already net of
every transition cost), never recomputed. Break-even three ways, win shares rolling AND non-overlapping, the client's
risk answer, equal-risk difference, a waterfall from gross advantage to net advantage, dominance.
"""
from __future__ import annotations

import math

import numpy as np

from .metrics import _f

# "Same risk" without a hand-picked tolerance (B39): the two portfolios' monthly returns over the SAME months are
# resampled together in blocks (stationary bootstrap, mean block 6 months, so calm and stormy stretches stay together);
# the PI / CI volatility ratio is computed in every resample. If the middle 95% of those ratios contains 1, the data
# cannot tell the two risks apart: "same". Entirely below 1: "lower"; entirely above 1: "higher".
RISK_TEST = {"resamples": 4000, "mean_block_months": 6, "interval": 0.95, "seed": 20261117}


def _get(d, *path):
    for p in path:
        if d is None:
            return None
        d = d.get(p) if isinstance(d, dict) else None
    return d


def compare(a, b, labels=("CI", "PI")):
    if a.get("status") != "ok" or b.get("status") != "ok":
        return {"status": "refused", "error": {"code": "input_not_ok", "message": "both results must have status ok"}}
    if "full_period" not in a or "full_period" not in b:
        return {"status": "refused", "error": {"code": "needs_full_mode", "message": "compare needs two full-mode results"}}
    fa, fb = a["full_period"], b["full_period"]
    if fa["window"] != fb["window"]:
        return {"status": "refused", "error": {"code": "different_months", "message": f"the two results cover different months: {fa['window']['label']} vs {fb['window']['label']}"}}
    la, lb = labels
    va, vb = fa["money"]["start_value"], fb["money"]["start_value"]
    cost = max(0.0, va - vb)
    out = {"status": "ok", "labels": {"a": la, "b": lb}, "window": fa["window"],
           "transition_cost": {"amount": _f(cost, 2), "share_of_start": _f(cost / va, 5) if va else None,
                               "basis": f"{la} start value minus {lb} start value; a gateway record is already net of every transition cost"}}
    ata, atb = fa["money"]["end_value_after_tax"], fb["money"]["end_value_after_tax"]
    out["after_tax_end"] = {la: ata, lb: atb, "difference": _f(atb - ata, 2) if None not in (ata, atb) else None}
    out["pre_tax_end"] = {la: fa["money"]["end_value_net_fees"], lb: fb["money"]["end_value_net_fees"],
                          "difference": _f(fb["money"]["end_value_net_fees"] - fa["money"]["end_value_net_fees"], 2)}
    # rolling and non-overlapping win shares
    ra, rb = a["_paths"]["rolling_rows"], b["_paths"]["rolling_rows"]
    wins = {}
    for L in ra:
        if L not in rb:
            continue
        pairs = list(zip(ra[L], rb[L]))
        d_at = [y["end_after_tax"] - x["end_after_tax"] for x, y in pairs if None not in (x["end_after_tax"], y["end_after_tax"])]
        d_pre = [y["end_pre_tax"] - x["end_pre_tax"] for x, y in pairs]
        no_a = {(r["start"], r["end"]): r for r in a["nonoverlapping"].get(L, [])}
        no_b = {(r["start"], r["end"]): r for r in b["nonoverlapping"].get(L, [])}
        keys = [k for k in no_a if k in no_b]
        ind_at = [no_b[k]["end_after_tax"] > no_a[k]["end_after_tax"] for k in keys if None not in (no_a[k]["end_after_tax"], no_b[k]["end_after_tax"])]
        wins[L] = {"rolling_windows": len(pairs), "rolling_win_share_after_tax": _f(np.mean([d > 0 for d in d_at])) if d_at else None,
                   "rolling_win_share_pre_tax": _f(np.mean([d > 0 for d in d_pre])) if d_pre else None,
                   "after_tax_difference": {"worst": _f(min(d_at), 2), "median": _f(float(np.median(d_at)), 2), "best": _f(max(d_at), 2)} if d_at else None,
                   "independent_windows": len(ind_at), "independent_wins_after_tax": int(sum(ind_at)),
                   "text": f"{lb} ahead after tax in {sum(d > 0 for d in d_at)} of {len(d_at)} overlapping windows; {sum(ind_at)} of {len(ind_at)} independent"}
    out["win_share"] = wins
    out["break_even"] = _break_even(a, b, fa, fb, cost, va, ra, rb)
    # risk
    ka, kb = fa["levels"]["net_fees"], fb["levels"]["net_fees"]
    out["risk_delta"] = {k: _f((kb[k] or 0) - (ka[k] or 0)) if None not in (ka[k], kb[k]) else None
                         for k in ("volatility", "max_drawdown", "sharpe", "sortino", "cvar_95_monthly", "downside_deviation")}
    out["equal_risk_delta"] = {k: _f((fb["equal_risk"][k] or 0) - (fa["equal_risk"][k] or 0)) if None not in (fa["equal_risk"][k], fb["equal_risk"][k]) else None
                               for k in ("m2", "excess_cagr_at_equal_risk")}
    ret_a, ret_b = a["_paths"]["full"]["net_fees"].returns, b["_paths"]["full"]["net_fees"].returns
    out["risk_level"] = _risk_level(ret_a, ret_b, fa, fb, la, lb)
    out["risk_answer_check"] = _risk_check(b.get("risk_answer") or a.get("risk_answer"), ka, kb, out["risk_level"])
    out["side_by_side"] = _side_by_side(fa, fb, la, lb)
    out["rebalancing_vs_drift"] = {la: _reb_summary(fa), lb: _reb_summary(fb)}
    out["bands"] = _bands(fa, fb, la, lb)
    out["waterfall"] = _waterfall(a, b, va, vb)
    out["holding_swaps"] = _swaps(a, b, va, la, lb, out["waterfall"])
    out["dominance"] = _dominance(fa, fb)
    fees = {la: a.get("fee_unknown_accounts") or [], lb: b.get("fee_unknown_accounts") or []}
    out["fees"] = {"unknown_fee_accounts": fees, "pi_fee_flags": [f for f in b.get("flags", []) if "fee_for_unstated" in f],
                   "ci_fee_flags": [f for f in a.get("flags", []) if "fee_for_unstated" in f],
                   "rule": "a fee stated in a record is used; a managed account with none pays the proposed LPL fee (A01) on both sides, so a missing input does not tilt the comparison (B50)",
                   "warning": "an account with no stated advisory fee was charged 0: the comparison leans toward that side" if any(fees.values()) else None}
    out["note"] = "The comparison reports; it does not recommend. Weighing return against risk belongs to the decision stage."
    return out


def _catch_up(pa_path, pb_path, da, db):
    """-> (first month the second is at or above the first, month from which it STAYS at or above to the end); 0 = from day 0;
    None = never. A path that catches up and falls back again has a first touch but no sustained break-even."""
    below = np.concatenate([[db < da], pb_path < pa_path])
    if not below.any():
        return 0, 0
    first = np.where(~below)[0]
    first = int(first[0]) if len(first) else None
    last_below = int(np.where(below)[0][-1])
    sustained = last_below + 1 if last_below + 1 < len(below) else None
    return first, sustained


def _break_even(a, b, fa, fb, cost, va, ra, rb):
    pa, pb = a["_paths"]["full"]["net_tax"], b["_paths"]["full"]["net_tax"]
    hist = touch = None
    if pa.after_tax_path is not None and pb.after_tax_path is not None:
        da, db = pa.after_tax_start, pb.after_tax_start
        if None not in (da, db):
            touch, hist = _catch_up(pa.after_tax_path, pb.after_tax_path, da, db)
    # distribution over rolling starts of the longest length
    dist = None
    if ra:
        L = max(ra, key=lambda k: int(k[:-1]))
        months = []
        for x, y in zip(ra[L], rb.get(L, [])):
            if x["after_tax_path"] is None or y["after_tax_path"] is None or x["after_tax_start"] is None or y["after_tax_start"] is None:
                continue
            months.append(_catch_up(x["after_tax_path"], y["after_tax_path"], x["after_tax_start"], y["after_tax_start"])[1])
        hit = [m for m in months if m is not None]
        if months:
            dist = {"length": L, "starts": len(months), "never_share": _f(1 - len(hit) / len(months)),
                    "median_months": _f(float(np.median(hit)), 1) if hit else None, "p10_months": _f(float(np.quantile(hit, .1)), 1) if hit else None,
                    "p90_months": _f(float(np.quantile(hit, .9)), 1) if hit else None}
    # forward estimate and required spread on ONE basis: after-tax values ( = the CI's after-tax value at the start,
    # C = how far the PI's after-tax start is below it) and after-tax growth rates measured from those starts
    ra_c, rb_c = fa["money"]["after_tax_cagr"], fb["money"]["after_tax_cagr"]
    v0 = fa["money"].get("start_value_after_tax")
    p0 = fb["money"].get("start_value_after_tax")
    c_at = (v0 - p0) if None not in (v0, p0) else None
    fwd = None
    if c_at is not None and c_at <= 0:
        fwd = 0.0
    elif c_at is not None and None not in (ra_c, rb_c) and rb_c > ra_c and v0 > c_at:
        fwd = _f(math.log(v0 / (v0 - c_at)) / math.log((1 + rb_c) / (1 + ra_c)), 2)
    spread = {}
    if c_at is not None and c_at > 0 and ra_c is not None and v0 > c_at:
        for y in (2, 5, 10):
            spread[f"{y}y"] = _f((1 + ra_c) * ((v0 / (v0 - c_at)) ** (1 / y) - 1))
    return {"historical_months_full_period": hist, "first_touch_months_full_period": touch, "historical_over_rolling_starts": dist,
            "after_tax_gap_at_start": _f(c_at, 2),
            "forward_years": fwd, "forward_basis": "n = ln(V0 / (V0 - C)) / ln((1 + r_PI) / (1 + r_CI)); V0 = CI after-tax value at the start, C = the PI's after-tax shortfall at the start, r = after-tax growth of the full period",
            "required_extra_return_per_year": spread or None,
            "definition": "historical = the month from which the second portfolio's after-tax value (if liquidated) stays at or above the first's to the end; "
                          "first_touch = the first month it reaches it (it may fall back); 0 = not behind at day 0; null = never"}


def _boot_index(T, n, block, rng):
    """stationary bootstrap (Politis & Romano 1994): n index paths of length T; a new block starts with prob 1/block"""
    idx = np.empty((n, T), dtype=int)
    idx[:, 0] = rng.integers(0, T, n)
    jump = rng.random((n, T)) < 1.0 / block
    fresh = rng.integers(0, T, (n, T))
    for t in range(1, T):
        idx[:, t] = np.where(jump[:, t], fresh[:, t], (idx[:, t - 1] + 1) % T)
    return idx


def _risk_level(ra, rb, fa, fb, la, lb):
    """is the second portfolio's risk lower, the same, or higher than the first's? (B39; no tolerance to pick)"""
    ra, rb = np.asarray(ra, float), np.asarray(rb, float)
    T = min(len(ra), len(rb))
    sa, sb = fa["equal_risk"].get("stock_share"), fb["equal_risk"].get("stock_share")
    out = {"method": "paired stationary block bootstrap of the volatility ratio over the same months",
           "settings": dict(RISK_TEST), "equivalent_stock_share": {la: sa, lb: sb},
           "equivalent_stock_share_meaning": "the share of stocks in a VTI/BND mix that had the same volatility over the same months"}
    if T < 24:
        return dict(out, verdict="not_enough_months", ratio=None, interval=None)
    rng = np.random.default_rng(RISK_TEST["seed"])
    idx = _boot_index(T, RISK_TEST["resamples"], RISK_TEST["mean_block_months"], rng)
    va, vb = ra[:T][idx].std(axis=1, ddof=1), rb[:T][idx].std(axis=1, ddof=1)
    ok = va > 0
    ratio = vb[ok] / va[ok]
    q = (1 - RISK_TEST["interval"]) / 2
    lo, hi = (float(np.quantile(ratio, q)), float(np.quantile(ratio, 1 - q))) if len(ratio) else (None, None)
    point = float(np.std(rb[:T], ddof=1) / np.std(ra[:T], ddof=1)) if np.std(ra[:T]) > 0 else None
    # the same for the bad months: average of the worst 5% of months (CVaR), a downside view
    def cvar(x):
        k = max(1, int(round(0.05 * x.shape[-1])))
        return -np.sort(x, axis=-1)[..., :k].mean(axis=-1)
    ca, cb = cvar(ra[:T][idx]), cvar(rb[:T][idx])
    cr = cb[ca > 0] / ca[ca > 0]
    clo, chi = (float(np.quantile(cr, q)), float(np.quantile(cr, 1 - q))) if len(cr) else (None, None)
    if lo is None:
        verdict = "unknown"
    elif hi < 1:
        verdict = "lower"
    elif lo > 1:
        verdict = "higher"
    else:
        verdict = "same"
    words = {"lower": f"{lb} is clearly less volatile than {la}", "higher": f"{lb} is clearly more volatile than {la}",
             "same": f"the data cannot tell {lb}'s volatility from {la}'s: same risk", "unknown": "not computable"}[verdict]
    return dict(out, verdict=verdict, text=words, volatility_ratio=_f(point, 4), interval=[_f(lo, 4), _f(hi, 4)],
                downside_ratio_interval=[_f(clo, 4), _f(chi, 4)],
                reading=f"{lb}'s volatility is {point:.2f}x {la}'s; in 95% of resampled histories it is between {lo:.2f}x and {hi:.2f}x" if point else None)


def _risk_check(ans, ka, kb, level):
    if not ans or not ans.get("change_vs_current"):
        return {"status": "no_answer", "detail": "the household carries no risk answer (a tax profile has none)", "risk_level": level.get("verdict")}
    want = ans["change_vs_current"]
    va, vb, ma, mb = ka.get("volatility"), kb.get("volatility"), ka.get("max_drawdown"), kb.get("max_drawdown")
    if None in (va, vb):
        return {"status": "unknown", "answer": want}
    v = level.get("verdict")
    if want == "less":
        ok = vb < va
        rule = "PI volatility below the CI's" + (" (clearly, by the resampling test)" if v == "lower" else " (but within what chance alone can produce)" if ok else "")
    elif want == "same":
        ok = v in ("same", "lower", "not_enough_months") if v != "unknown" else vb <= va
        rule = "PI risk not clearly higher than the CI's: the resampling test cannot tell them apart, or the PI is clearly lower" if v != "not_enough_months" else "too few months for the test: PI volatility at or below the CI's"
        if v == "not_enough_months":
            ok = vb <= va
    else:
        ok = True
        rule = "more risk accepted"
    lim = ans.get("max_tolerable_loss")
    loss_ok = None if (lim is None or mb is None) else (abs(mb) <= lim)
    return {"status": "ok" if (ok and loss_ok is not False) else "breaks_answer", "answer": want, "rule": rule, "risk_level": v,
            "volatility": {"CI": va, "PI": vb}, "max_drawdown": {"CI": ma, "PI": mb},
            "max_tolerable_loss": lim, "worst_fall_within_limit": loss_ok}


SIDE_ROWS = [  # (key, label, path, kind, better)  better: +1 higher is better, -1 lower is better, 0 neutral
    ("start_value", "Start value", ("money", "start_value"), "usd", 0),
    ("start_value_after_tax", "Start value after tax", ("money", "start_value_after_tax"), "usd", 0),
    ("end_value_gross", "End value before fees and tax", ("money", "end_value_gross"), "usd", 1),
    ("end_value_net_fees", "End value after fees", ("money", "end_value_net_fees"), "usd", 1),
    ("end_value_after_tax", "End value after tax", ("money", "end_value_after_tax"), "usd", 1),
    ("end_value_cash_out_today", "End value if cashed out at once", ("money", "end_value_cash_out_today"), "usd", 1),
    ("cagr_gross", "Yearly growth before fees", ("levels", "gross", "cagr"), "pct", 1),
    ("cagr_net_fees", "Yearly growth after fees", ("levels", "net_fees", "cagr"), "pct", 1),
    ("after_tax_cagr", "Yearly growth after tax", ("money", "after_tax_cagr"), "pct", 1),
    ("after_tax_cagr_real", "Yearly growth after tax and inflation", ("money", "after_tax_cagr_real"), "pct", 1),
    ("volatility", "Volatility", ("levels", "net_fees", "volatility"), "pct", -1),
    ("max_drawdown", "Worst fall from a peak", ("levels", "net_fees", "max_drawdown"), "pct", 1),
    ("months_to_recover", "Months to recover from it", ("levels", "net_fees", "months_to_recover"), "n", -1),
    ("worst_12m", "Worst 12 months", ("levels", "net_fees", "worst_12m"), "pct", 1),
    ("cvar_95_monthly", "Average of the worst 5% of months", ("levels", "net_fees", "cvar_95_monthly"), "pct", -1),
    ("sharpe", "Sharpe ratio", ("levels", "net_fees", "sharpe"), "x", 1),
    ("sortino", "Sortino ratio", ("levels", "net_fees", "sortino"), "x", 1),
    ("m2", "Return at the market's risk (M²)", ("equal_risk", "m2"), "pct", 1),
    ("excess_cagr_at_equal_risk", "Growth above a same-risk VTI/BND mix", ("equal_risk", "excess_cagr_at_equal_risk"), "pct", 1),
    ("stock_share", "Behaves like a stock share of", ("equal_risk", "stock_share"), "pct", 0),
    ("fees", "Advisory and contract fees paid", ("money", "advisory_and_contract_fees"), "usd", -1),
    ("trade_costs", "Trade costs paid", ("money", "trade_costs"), "usd", -1),
    ("tax_paid_yearly", "Tax paid along the way", ("money", "tax_paid_yearly"), "usd", -1),
    ("tax_at_end_if_sold", "Tax due at the end if sold", ("money", "tax_at_end_if_sold"), "usd", -1),
    ("deferred_tax_liability_at_end", "Tax still owed on IRA money", ("money", "deferred_tax_liability_at_end"), "usd", -1),
    ("fee_and_cost_drag", "Growth lost to fees and costs a year", ("drag", "fee_and_cost_drag"), "pct", -1),
    ("yearly_tax_drag", "Growth lost to yearly tax a year", ("drag", "yearly_tax_drag"), "pct", -1),
    ("turnover_per_year", "Share of the portfolio traded a year", ("makeup", "turnover_per_year"), "pct", 0),
]


def _side_by_side(fa, fb, la, lb):
    rows = []
    for key, label, path, kind, better in SIDE_ROWS:
        x, y = _get(fa, *path), _get(fb, *path)
        d = (y - x) if None not in (x, y) else None
        rows.append({"key": key, "label": label, "kind": kind, la: x, lb: y, "difference": _f(d, 2 if kind == "usd" else 6) if d is not None else None,
                     "better": None if (d is None or better == 0 or abs(d) < 1e-12) else (lb if d * better > 0 else la)})
    return rows


def _reb_summary(f):
    re_ = f.get("rebalancing_effect") or {}
    if "rebalanced" not in re_:
        return None
    return {"rule": re_["rebalance_rule"], "rebalanced": {k: re_["rebalanced"][k] for k in ("cagr_net_fees", "end_value_after_tax", "volatility", "max_drawdown", "trade_costs")},
            "drift": {k: re_["drift"][k] for k in ("cagr_net_fees", "end_value_after_tax", "volatility", "max_drawdown", "trade_costs")},
            "difference": {k: re_["difference_rebalanced_minus_drift"][k] for k in ("cagr_net_fees", "end_value_after_tax", "volatility", "max_drawdown")},
            "share_moved_if_left": re_["weight_drift"]["share_of_portfolio_moved"]}


def _bands(fa, fb, la, lb):
    """the after-tax gap at both ends of every band the engine reports (unknown dividend type, trade costs, unknown basis)"""
    out = {}
    da, db = fa["money"].get("end_value_after_tax_band") or {}, fb["money"].get("end_value_after_tax_band") or {}
    if da and db:
        out["dividend_type"] = {k: _f(db[k] - da[k], 2) if None not in (da.get(k), db.get(k)) else None for k in ("all_unknown_qualified", "base", "all_unknown_ordinary")}
    ta, tb = fa["money"].get("trade_cost_band") or {}, fb["money"].get("trade_cost_band") or {}
    if ta and tb:
        out["trade_costs"] = {k: _f(tb[k]["end_value_after_tax"] - ta[k]["end_value_after_tax"], 2) if None not in (ta[k]["end_value_after_tax"], tb[k]["end_value_after_tax"]) else None
                              for k in ("low_cost", "base", "high_cost")}
    ba, bb = fa["money"].get("end_value_after_tax_basis_band"), fb["money"].get("end_value_after_tax_basis_band")
    if ba or bb:
        a_end = (ba or {}).get("other_end", fa["money"]["end_value_after_tax"])
        b_end = (bb or {}).get("other_end", fb["money"]["end_value_after_tax"])
        out["cost_basis"] = {"base": _f(fb["money"]["end_value_after_tax"] - fa["money"]["end_value_after_tax"], 2) if None not in (fa["money"]["end_value_after_tax"], fb["money"]["end_value_after_tax"]) else None,
                             "other_end": _f(b_end - a_end, 2) if None not in (a_end, b_end) else None}
    flips = [k for k, v in out.items() if len({(x > 0) for x in v.values() if x is not None}) > 1]
    out["sign_changes_within"] = flips
    out["meaning"] = f"{lb} minus {la} after tax at each end of each band; a band listed in sign_changes_within can turn the answer around"
    return out


def _waterfall(a, b, va, vb):
    ga, gb = a["_paths"]["full"]["gross"], b["_paths"]["full"]["gross"]
    fa_, fb_ = a["_paths"]["full"]["net_fees"], b["_paths"]["full"]["net_fees"]
    ta, tb = a["_paths"]["full"]["net_tax"], b["_paths"]["full"]["net_tax"]
    if None in (ta.end_after_tax, tb.end_after_tax) or vb <= 0:
        return None
    gross_b_from_va = gb.values[-1] * va / vb
    steps = [("gross_advantage_same_start", gross_b_from_va - ga.values[-1]),
             ("transition_cost_compounded", gb.values[-1] - gross_b_from_va),
             ("fee_and_trade_cost_difference", (fb_.values[-1] - gb.values[-1]) - (fa_.values[-1] - ga.values[-1])),
             ("tax_difference", (tb.end_after_tax - fb_.values[-1]) - (ta.end_after_tax - fa_.values[-1]))]
    net = sum(x for _, x in steps)
    steps.append(("net_after_tax_advantage", net))
    return [{"step": s, "amount": _f(x, 2)} for s, x in steps]


def _swaps(a, b, va, la, lb, wf):
    """name the holdings behind the 'better markets' step (B45). For each product: effect = start value x (weight in b -
    weight in a) x (the product's own growth - a's growth), all before fees and tax over the same months. Money moved into
    a product that grew less than the first portfolio as a whole costs; into one that grew more, gains. The effects add up
    to the buy-and-hold difference; `other` is the rest of the step (rebalancing, and weights moving inside the window)."""
    ha, hb = (_get(a, "attribution", "by_holding") or []), (_get(b, "attribution", "by_holding") or [])
    if not ha or not hb or any(h.get("own_growth_full_period") is None for h in ha + hb):
        return None
    ga = a["_paths"]["full"]["gross"]
    G_a = ga.values[-1] / ga.start_value if ga.start_value else None
    if not G_a:
        return None
    prod = {}
    for side, hs in (("a", ha), ("b", hb)):
        tot = sum(h.get("value_start") or 0.0 for h in hs)
        for h in hs:
            k = h.get("product") or h["series"]
            d = prod.setdefault(k, {"product": k, "a": 0.0, "b": 0.0, "growth": h["own_growth_full_period"], "cagr": h.get("own_cagr_full_period")})
            d[side] += (h["value_start"] / tot) if (tot and h.get("value_start") is not None) else (h["weight_start"] or 0.0)
    rows = []
    for k, d in prod.items():
        dw = d["b"] - d["a"]
        eff = va * dw * (d["growth"] - G_a)
        rows.append({"product": k, f"weight_{la}": _f(d["a"], 4), f"weight_{lb}": _f(d["b"], 4), "weight_change": _f(dw, 4),
                     "product_cagr": d["cagr"], "effect": _f(eff, 2),
                     "action": "added" if d["a"] < 1e-6 < d["b"] else "removed" if d["b"] < 1e-6 < d["a"] else "more" if dw > 1e-4 else "less" if dw < -1e-4 else "same"})
    rows.sort(key=lambda r: -abs(r["effect"] or 0))
    gross_step = next((w["amount"] for w in wf or [] if w["step"] == "gross_advantage_same_start"), None)
    total = sum(r["effect"] or 0 for r in rows)
    first_cagr = (G_a ** (12 / max(1, len(ga.values))) - 1) if G_a > 0 else None

    def phrase(r):
        verb = {"added": "added at", "removed": "removed from", "more": "raised to", "less": "cut to", "same": "kept at"}[r["action"]]
        w = r[f"weight_{lb}"] if r["action"] != "removed" else r[f"weight_{la}"]
        grew = f"grew {r['product_cagr'] * 100:.1f}% a year" if r["product_cagr"] is not None else "grew"
        return f"{r['product']} {verb} {w * 100:.0f}% ({grew}): {'+' if r['effect'] >= 0 else '−'}${abs(r['effect']):,.0f}"
    top = [r for r in rows if abs(r["effect"] or 0) >= max(1.0, 0.05 * abs(total))][:4]
    return {"rows": rows, "sum_of_effects": _f(total, 2), "better_markets_step": gross_step,
            "other": _f(gross_step - total, 2) if gross_step is not None else None,
            f"{la}_cagr_before_fees": _f(first_cagr), "text": "; ".join(phrase(r) for r in top),
            "rule": f"effect = start value x (weight in {lb} - weight in {la}) x (product's growth - {la}'s growth), before fees and tax; "
                    "other = rebalancing and weights moving during the window"}


def _dominance(fa, fb):
    ka, kb = fa["levels"]["net_fees"], fb["levels"]["net_fees"]
    tests = {"after_tax_end_value": (fb["money"]["end_value_after_tax"], fa["money"]["end_value_after_tax"], 1),   # dollars: the day-0 cost counts
             "volatility": (kb["volatility"], ka["volatility"], -1), "max_drawdown": (kb["max_drawdown"], ka["max_drawdown"], 1),
             "sharpe": (kb["sharpe"], ka["sharpe"], 1), "cvar_95_monthly": (kb["cvar_95_monthly"], ka["cvar_95_monthly"], -1)}
    res = {k: (None if None in (x, y) else (x - y) * s > 0) for k, (x, y, s) in tests.items()}
    known = [v for v in res.values() if v is not None]
    verdict = "dominates" if known and all(known) else "dominated" if known and not any(known) else "mixed"
    return {"verdict": verdict, "second_better_on": res}
