"""Every metric of every candidate, from the four engines, in one labelled table (docs/METRICS.md).

Back-test figures are read from the back-test result (full period; `net_tax` = after fees, trade costs and yearly tax; `net_fees`
= after fees and trade costs); retirement figures are computed here from the projection's path rows (2026 dollars), so every
summary is reproducible from the rows and paired against the CI path by path.
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np


def _g(d, *keys, default=None):
    for k in keys:
        if not isinstance(d, dict):
            return default
        d = d.get(k)
    return default if d is None else d


def _pct(a, q):
    return float(np.percentile(np.asarray(a, dtype=float), q)) if len(a) else None


# ---------------------------------------------------------------------------------------------- back-test
def backtest_metrics(res: dict | None, cmp: dict | None) -> dict:
    if not res or res.get("status") != "ok":
        return {"status": (res or {}).get("status", "missing"), "error": _g(res or {}, "error", "message")}
    fp = res["full_period"]
    nt, nf, gr = fp["levels"]["net_tax"], fp["levels"]["net_fees"], fp["levels"]["gross"]
    mon, drag, er, mk = fp["money"], fp["drag"], fp["equal_risk"], fp["makeup"]
    rolling = res.get("rolling") or {}
    longest = max(rolling, key=lambda k: int(k[:-1])) if rolling else None
    stress = {s["name"]: {"return": s.get("return_net_fees"), "max_drawdown": s.get("max_drawdown"), "months_to_recover": s.get("months_to_recover_after"),
                          "benchmark_60_40": _g(s, "benchmark_return", "60_40_VTI_BND"), "window": _g(s, "window", "label")} for s in (res.get("stress") or [])}
    vb = fp.get("versus_benchmark") or {}
    m = {"status": "ok", "window": fp["window"],
         "start_value": mon["start_value"], "end_value_after_tax": mon["end_value_after_tax"], "end_value_pre_tax": mon["end_value_net_fees"],
         "end_value_gross": mon["end_value_gross"], "end_value_cash_out_today": mon.get("end_value_cash_out_today"),
         "after_tax_cagr": mon["after_tax_cagr"], "after_tax_cagr_real": mon["after_tax_cagr_real"],
         "cagr_gross": gr["cagr"], "cagr_net_fees": nf["cagr"], "cagr_net_tax": nt["cagr"], "cagr_real_net_tax": nt.get("cagr_real"),
         "cumulative_net_tax": nt["cumulative"], "volatility": nf["volatility"], "downside_deviation": nf["downside_deviation"],
         "max_drawdown": nf["max_drawdown"], "drawdown_peak": nf.get("drawdown_peak"), "drawdown_trough": nf.get("drawdown_trough"),
         "drawdown_recovery": nf.get("drawdown_recovery"), "months_to_recover": nf.get("months_to_recover"), "ulcer_index": nf["ulcer_index"],
         "var_95_monthly": nf["var_95_monthly"], "cvar_95_monthly": nf["cvar_95_monthly"], "best_month": nf["best_month"], "worst_month": nf["worst_month"],
         "best_12m": nf["best_12m"], "worst_12m": nf["worst_12m"], "positive_month_share": nf["positive_month_share"],
         "sharpe": nf["sharpe"], "sortino": nf["sortino"], "calmar": nf["calmar"],
         "beta_60_40": _g(vb, "60_40_VTI_BND", "beta"), "alpha_60_40": _g(vb, "60_40_VTI_BND", "alpha"), "info_ratio_60_40": _g(vb, "60_40_VTI_BND", "information_ratio"),
         "up_capture_60_40": _g(vb, "60_40_VTI_BND", "up_capture"), "down_capture_60_40": _g(vb, "60_40_VTI_BND", "down_capture"),
         "beta_sp500": _g(vb, "IVV_SP500", "beta"), "alpha_sp500": _g(vb, "IVV_SP500", "alpha"), "correlation_sp500": _g(vb, "IVV_SP500", "correlation"),
         "benchmark_cagr": fp.get("benchmark_cagr"), "equal_risk_stock_share": er.get("stock_share"), "m2": er.get("m2"), "excess_cagr_at_equal_risk": er.get("excess_cagr_at_equal_risk"),
         "fee_and_cost_drag": drag.get("fee_and_cost_drag"), "tax_drag": (drag.get("yearly_tax_drag") or 0.0) + (drag.get("tax_at_end_drag") or 0.0),
         "yearly_tax_drag": drag.get("yearly_tax_drag"), "tax_at_end_drag": drag.get("tax_at_end_drag"),
         "fees_paid": mon.get("advisory_and_contract_fees"), "trade_costs": mon.get("trade_costs"), "tax_paid_yearly": mon.get("tax_paid_yearly"),
         "tax_federal": mon.get("tax_federal"), "tax_state": mon.get("tax_state"), "tax_niit": mon.get("tax_niit"), "deferred_tax_liability_at_end": mon.get("deferred_tax_liability_at_end"),
         "turnover_per_year": mk.get("turnover_per_year"), "holdings": mk.get("holdings"), "top10_share": mk.get("top10_share"), "hhi": mk.get("hhi"),
         "locked_share": _g(mk, "locked_by_exit_charges", "share", default=0.0), "locked_frees_on": _g(mk, "locked_by_exit_charges", "frees_on"),
         "rolling_longest": longest, "rolling": {k: {"windows": v.get("windows"), "cagr_after_tax": v.get("cagr_after_tax"), "max_drawdown": v.get("max_drawdown"),
                                                     "share_losing_money": v.get("share_losing_money")} for k, v in rolling.items()},
         "worst_rolling_cagr_after_tax": _g(rolling, longest, "cagr_after_tax", "worst") if longest else None,
         "stress": stress, "calendar_years": res.get("calendar_years"), "rebalancing_effect": fp.get("rebalancing_effect"),
         "charts": {k: (res.get("charts") or {}).get(k) for k in ("months", "growth_of_1", "underwater", "rolling_12m_return", "rolling_12m_volatility")},
         "flags": res.get("flags") or [], "data_warnings": res.get("data_warnings") or []}
    al = _g(res, "charts", "allocation_over_time", "by_asset_class") or {}
    m["allocation_start"] = {k: v[0] for k, v in al.items() if v and v[0] and v[0] > 0.0005}
    m["allocation_end"] = {k: v[-1] for k, v in al.items() if v and v[-1] and v[-1] > 0.0005}
    att = res.get("attribution") or {}
    m["contribution_by_asset_class"] = att.get("by_asset_class") or {}
    hold = sorted(att.get("by_holding") or [], key=lambda h: -(h.get("weight_start") or 0))
    m["top_holdings"] = [{"product": h.get("product"), "account": h.get("account_id"), "weight_start": h.get("weight_start"), "weight_end": h.get("weight_end"),
                          "own_cagr": h.get("own_cagr_full_period"), "contribution": h.get("contribution")} for h in hold[:12]]
    m["holdings_count"] = len(hold)
    ts = res.get("tax_source") or {}
    m["tax_source"] = {"provider": ts.get("provider"), "commit": ts.get("commit"), "by_v2": ts.get("calculations_by_v2"), "by_fallback": ts.get("calculations_by_fallback_model"),
                       "state_fallback": ts.get("state_tax_by_fallback_model") or {}, "whole_year_fallback": ts.get("whole_year_fallback_reasons") or {},
                       "from_elsewhere": ts.get("from_elsewhere") or []}
    m["household"] = res.get("household")
    m["engine_version"] = res.get("engine_version")
    nov = res.get("nonoverlapping") or {}
    m["independent_windows"] = {k: [{"start": w.get("start"), "end": w.get("end"), "cagr_after_tax": w.get("cagr_after_tax"), "max_drawdown": w.get("max_drawdown")} for w in v]
                                for k, v in nov.items()}
    rb = fp.get("rebalancing_effect") or {}
    m["rebalancing_vs_drift"] = {"rule": rb.get("rebalance_rule"), "rebalanced_cagr": _g(rb, "rebalanced", "cagr_net_fees"), "drift_cagr": _g(rb, "drift", "cagr_net_fees"),
                                 "rebalanced_mdd": _g(rb, "rebalanced", "max_drawdown"), "drift_mdd": _g(rb, "drift", "max_drawdown"),
                                 "rebalanced_vol": _g(rb, "rebalanced", "volatility"), "drift_vol": _g(rb, "drift", "volatility")}
    if cmp and cmp.get("status") == "ok":
        ws = cmp.get("win_share") or {}
        L = max(ws, key=lambda k: int(k[:-1])) if ws else None
        m["vs_ci"] = {"after_tax_end_difference": _g(cmp, "after_tax_end", "difference"), "pre_tax_end_difference": _g(cmp, "pre_tax_end", "difference"),
                      "win_share_length": L, "win_share_after_tax": _g(ws, L, "rolling_win_share_after_tax") if L else None, "win_share_text": _g(ws, L, "text") if L else None,
                      "win_share_all": {k: {"after_tax": v.get("rolling_win_share_after_tax"), "independent": f"{v.get('independent_wins_after_tax')} of {v.get('independent_windows')}"} for k, v in ws.items()},
                      "break_even_months": _g(cmp, "break_even", "historical_months_full_period"), "break_even_never_share": _g(cmp, "break_even", "historical_over_rolling_starts", "never_share"),
                      "break_even_forward_years": _g(cmp, "break_even", "forward_years"), "required_extra_return": _g(cmp, "break_even", "required_extra_return_per_year"),
                      "after_tax_gap_at_start": _g(cmp, "break_even", "after_tax_gap_at_start"),
                      "risk_level": _g(cmp, "risk_level", "verdict"), "risk_level_text": _g(cmp, "risk_level", "reading"), "volatility_ratio": _g(cmp, "risk_level", "volatility_ratio"),
                      "volatility_ratio_interval": _g(cmp, "risk_level", "interval"), "risk_answer_check": _g(cmp, "risk_answer_check", "status"),
                      "risk_answer_rule": _g(cmp, "risk_answer_check", "rule"), "risk_direction_ok": _direction_ok(cmp.get("risk_answer_check") or {}), "dominance": _g(cmp, "dominance", "verdict"), "waterfall": cmp.get("waterfall"),
                      "bands_sign_changes": _g(cmp, "bands", "sign_changes_within", default=[]), "m2_difference": _g(cmp, "equal_risk_delta", "m2"),
                      "holding_swaps": _g(cmp, "holding_swaps", "text"),
                      "holding_swap_rows": sorted([r for r in (_g(cmp, "holding_swaps", "rows") or []) if r.get("action") != "same"], key=lambda r: -abs(r.get("effect") or 0))[:10],
                      "bands": {k: v for k, v in (cmp.get("bands") or {}).items() if isinstance(v, dict)},
                      "risk_delta": cmp.get("risk_delta"), "fee_flags": _g(cmp, "fees", "pi_fee_flags") or []}
    return m


def _direction_ok(rc: dict):
    """the risk-DIRECTION part of the back-test's risk_answer_check only (its loss-limit part is gate G1, applied to every candidate)"""
    want, v = rc.get("answer"), rc.get("risk_level")
    vol = rc.get("volatility") or {}
    va, vb = vol.get("CI"), vol.get("PI")
    if not want or va is None or vb is None:
        return None
    if want == "less":
        return vb < va
    if want == "same":
        return v in ("same", "lower") or (v in ("not_enough_months", "unknown", None) and vb <= va)
    return True


# ---------------------------------------------------------------------------------------------- retirement
def _pool_sums(rs):
    out = defaultdict(float)
    for r in rs:
        for k, v in (r.get("withdrawn_by_pool") or {}).items():
            out[k] += float(v or 0.0)
    return dict(out)


SHORTFALL_THRESHOLD = 0.50

def share_short(rows: list[dict]) -> float:
    return float(np.mean([float(r.get("shortfall") or 0.0) > SHORTFALL_THRESHOLD for r in rows]))

def state_tax_fields(rows: list[dict], flags: list[str]) -> dict:
    missing = [r for r in rows if r.get("tax_state") is None]
    return {"state_tax_complete": not missing,
            "state_tax_missing_years": sorted({r.get("year") for r in missing if r.get("year") is not None}),
            "state_tax_missing_share": (len(missing) / len(rows)) if rows else 0.0,
            "state_tax_missing_reason": next((x for x in flags if "is not computed" in x), None),
            "state_tax_approximated": any("federal AGI was used as the start" in x for x in flags),
            "state_tax_approximation": next((x for x in flags if "federal AGI was used as the start" in x), None),
            "wash_sales_modelled": False}

CASHFLOW_KEYS = ("target_amount_after_tax", "net_spendable_after_tax", "withdrawn_from_portfolio_gross", "tax_total", "tax_federal", "tax_state", "social_security",
                 "required_distribution", "wages", "contributions", "shortfall", "wealth_end",
                 #: the other income lines, so "where the yearly income comes from" can be drawn from this table alone
                 "annuity_income", "other_income", "withdrawn_from_portfolio_net", "tax_on_withdrawal", "one_off_needs")


def _outputs():
    """: the retirement engine's own output rules (retirement/outputs.py, retirement_engine_V24), run here on the rows merged from the
    chunks, so a figure is the same whichever engine produced it (OUTPUT_PARAMETERS.md, 1 Dec 2026)."""
    from . import paths
    paths.retirement()
    from retirement import outputs, price_models
    return outputs, price_models.table_values("equilibrium")["tips"]


def _per_path(rows: list[dict], w_start: float, essential_share=None, need_basis="after_tax"):
    O, tips = _outputs()
    shared = O.per_path(rows, w_start, tips, essential_share, need_basis)
    by = defaultdict(list)
    for r in rows:
        by[r["path"]].append(r)
    out = {}
    for p, rs in by.items():
        rs.sort(key=lambda r: r["year"])
        o = shared[p]
        short = o["unfunded_dollars"]                     #: one rule with the retirement engine (a year counts only above $0.50)
        target = sum(float(r.get("target_amount_after_tax") or 0.0) for r in rs)
        wr = next((float(r["wealth_end"]) for r in rs if r.get("age_primary") is not None and r["age_primary"] >= w_start - 1e-9), None)
        spend = [float(r.get("net_spendable_after_tax") or 0.0) for r in rs if r.get("phase") == "withdrawing"]    #: the engine's phases are accumulating / withdrawing; "not working" took every year
        # LOOP D-026: end wealth AFTER the tax embedded in tax-deferred money. wealth_end adds GROSS balances, so a portfolio that defers tax
        # looks richer by a bill still to be paid. The embedded tax is valued at this path's OWN measured average tax rate (lifetime tax / lifetime
        # money income: wages, Social Security, other income, annuity income and gross withdrawals): a derived number, not a chosen one. Unrealised
        # gains in taxable accounts are NOT netted (disclosed limit).
        _tax = sum(float(r.get("tax_total") or 0.0) for r in rs)
        _inc = sum(float(r.get("wages") or 0.0) + float(r.get("social_security") or 0.0) + float(r.get("other_income") or 0.0)
                   + float(r.get("annuity_income") or 0.0) + float(r.get("withdrawn_from_portfolio_gross") or 0.0) for r in rs)
        _rate = min(max(_tax / _inc, 0.0), 1.0) if _inc > 1.0 else 0.0
        _def_end = float(rs[-1].get("balance_tax_deferred") or 0.0)
        out[p] = {"avg_tax_rate": _rate, "deferred_end": _def_end, "terminal_after_tax": float(rs[-1].get("wealth_end") or 0.0) - _def_end * _rate,
                  "funded": o["funded"], "shortfall": short, "target": target, "unfunded_share": o["unfunded_share"],
                  #  (OUTPUT_PARAMETERS.md section G): "ran out" is the first year with unpaid spending, no longer the first year the accounts
                  # are empty. An income rider, Social Security or an annuity can pay the spending from an empty account; an empty account was
                  # counted as running out. The `curve` criterion and the lifetime chance read this.
                  "short_years": o["short_years"], "depletion_age": o["first_shortfall_age"],
                  "terminal": float(rs[-1].get("wealth_end") or 0.0), "wealth_at_withdrawal_start": wr,
                  "lifetime_tax": sum(float(r.get("tax_total") or 0.0) for r in rs), "lifetime_costs": o["lifetime_costs"],      #: rebalancing costs are already inside `costs` (they were counted twice)
                  "first_year_tax": float(rs[0].get("tax_total") or 0.0), "first_year_state_tax": rs[0].get("tax_state"),
                  "avg_spendable": (sum(spend) / len(spend)) if spend else None, "years": len(rs),
                  "lifetime_tax_federal": sum(float(r.get("tax_federal") or 0.0) for r in rs), "lifetime_tax_state": sum(float(r.get("tax_state") or 0.0) for r in rs),
                  "lifetime_withdrawn_gross": sum(float(r.get("withdrawn_from_portfolio_gross") or 0.0) for r in rs),
                  "by_pool": _pool_sums(rs), "_shared": o}
    return out


def retirement_metrics(P: dict | None, facts: dict, last_age: float) -> dict:
    if not P or P.get("status") != "ok" or not P.get("rows"):
        st = (P or {}).get("status", "missing")
        return {"status": "no_rows" if st == "ok" else st, "problems": (P or {}).get("problems")}
    pp = _per_path(P["rows"], facts["withdrawal_start_age"], facts.get("essential_spending_share"))
    n = len(pp)
    v = list(pp.values())
    term = [x["terminal"] for x in v]
    goal = facts.get("legacy_goal") or 0.0
    ages = sorted({r["age_primary"] for r in P["rows"] if r.get("age_primary") is not None})
    by_age = defaultdict(list)
    for r in P["rows"]:
        by_age[r["age_primary"]].append(float(r.get("wealth_end") or 0.0))
    first = [x["depletion_age"] for x in v]
    fan = {"ages": ages, "p10": [_pct(by_age[a], 10) for a in ages], "p50": [_pct(by_age[a], 50) for a in ages], "p90": [_pct(by_age[a], 90) for a in ages],
           #: the share of paths with every year's spending paid up to that age (was `alive`: accounts not empty)
           "success": [float(np.mean([f is None or f > a for f in first])) for a in ages]}
    m = {"status": "ok", "paths": n, "last_age": last_age,
         "success_probability": float(np.mean([x["funded"] for x in v])),
         "unfunded_share_mean": float(np.mean([x["unfunded_share"] for x in v])), "shortfall_mean": float(np.mean([x["shortfall"] for x in v])),
         "shortfall_years_mean": float(np.mean([x["short_years"] for x in v])), "shortfall_years_p90": _pct([x["short_years"] for x in v], 90),
         "terminal_wealth_p10": _pct(term, 10), "terminal_wealth_p25": _pct(term, 25), "terminal_wealth_median": _pct(term, 50),
         "terminal_wealth_p75": _pct(term, 75), "terminal_wealth_p90": _pct(term, 90), "terminal_wealth_mean": float(np.mean(term)),
         "wealth_at_withdrawal_start_median": _pct([x["wealth_at_withdrawal_start"] for x in v if x["wealth_at_withdrawal_start"] is not None], 50),
         "legacy_goal": goal, "legacy_probability": float(np.mean([t >= goal for t in term])) if goal > 0 else None,
         "lifetime_tax_median": _pct([x["lifetime_tax"] for x in v], 50), "lifetime_costs_median": _pct([x["lifetime_costs"] for x in v], 50),
         "lifetime_tax_and_costs_median": _pct([x["lifetime_tax"] + x["lifetime_costs"] for x in v], 50),
         "first_year_tax_median": _pct([x["first_year_tax"] for x in v], 50),
         "avg_spendable_median": _pct([x["avg_spendable"] for x in v if x["avg_spendable"] is not None], 50),
         "fan": fan, "flags": P.get("flags") or [], "checks": P.get("checks"), "_per_path": pp}
    m.update(state_tax_fields(P["rows"], m["flags"]))
    from . import paths
    paths.retirement()
    from retirement import flag_summary
    m["flags"] = flag_summary.collapse_flags(m["flags"])      #: one message for a family of near-identical notes, after the state-tax fields have read the raw ones
    fan["spend_p50"] = [None] * len(ages)
    by_age_rows = defaultdict(list)
    for r in P["rows"]:
        by_age_rows[r["age_primary"]].append(r)
    cash = []
    for i, a in enumerate(ages):
        rs = by_age_rows[a]
        phases = [r.get("phase") for r in rs]
        row = {"age": a, "phase": max(set(phases), key=phases.count)}
        for k in CASHFLOW_KEYS:
            row[k] = _pct([float(r.get(k) or 0.0) for r in rs], 50)
        row["wealth_p10"] = _pct([float(r.get("wealth_end") or 0.0) for r in rs], 10)
        row["share_short"] = share_short(rs)
        cash.append(row)
        if row["phase"] == "withdrawing":       #: phases are accumulating / withdrawing
            fan["spend_p50"][i] = row["net_spendable_after_tax"]
    m["cashflow_by_age"] = cash
    m["lifetime_tax_federal_median"] = _pct([x["lifetime_tax_federal"] for x in v], 50)
    m["lifetime_tax_state_median"] = _pct([x["lifetime_tax_state"] for x in v], 50)
    m["lifetime_withdrawn_median"] = _pct([x["lifetime_withdrawn_gross"] for x in v], 50)
    pools = sorted({k for x in v for k in x["by_pool"]})
    m["withdrawals_by_pool_median"] = {k: _pct([x["by_pool"].get(k, 0.0) for x in v], 50) for k in pools}
    ck = P.get("checks") or {}
    m["need_covered_share"] = ck.get("need_covered_share")
    #  (OUTPUT_PARAMETERS.md): the agreed output list, from the retirement engine's own rules on the same rows. Added beside the old keys;
    # none of them is read by a criterion, so no verdict changes.
    O, _tips = _outputs()
    new = O.summary({p: x["_shared"] for p, x in pp.items()}, P["rows"], last_age, goal or None, False)
    for k in ("success_by_age", "if_it_runs_out_age", "unfunded_share", "yearly_amount", "essential_spending_met", "wealth_at_last_age_after_tax",
              "wealth_fan", "wealth_fan_after_tax", "lifetime_tax_federal", "lifetime_tax_state", "lifetime_tax_and_costs"):
        m[k] = new[k]
    m["success_probability_se"] = new["success_probability"]["standard_error"]
    m["wealth_at_last_age"] = O.tenths(term)
    m["wealth_net_of_unfunded"] = O.tenths(x["_shared"]["wealth_net_of_unfunded"] for x in v)
    m["lifetime_unfunded_spending"] = O.tenths(x["_shared"]["unfunded_dollars"] for x in v)
    m["years_of_shortfall"] = O.tenths(x["_shared"]["short_years"] for x in v)
    m["first_withdrawal_year_net_spendable"] = ck.get("first_withdrawal_year_net_spendable")
    return m


def _break_even(ci_pp: dict, pi_pp: dict, keys: list, start_age: float | None) -> dict:
    """: when the switch pays for itself. Both portfolios run on the same paths, and the proposal's record is the portfolio AFTER the
    switch (net of its Day-0 cost), so (proposal - current) after-tax wealth at each age carries the cost from the start. The break-even
    age is the first age from which the MEDIAN of that paired difference is at or above zero at every later age; none if it never gets
    there by the last age. After tax: the tax still owed on IRA money is netted (the decider's wealth measure), so moving money into a
    Roth is not counted as a loss in the year the tax is paid."""
    ages = sorted(set.intersection(*[set(ci_pp[k]["_shared"]["wealth_by_age_after_tax"]) & set(pi_pp[k]["_shared"]["wealth_by_age_after_tax"]) for k in keys]))
    if not ages:
        return {}
    lo, mid, hi = [], [], []
    for a in ages:
        d = np.array([pi_pp[k]["_shared"]["wealth_by_age_after_tax"][a] - ci_pp[k]["_shared"]["wealth_by_age_after_tax"][a] for k in keys])
        lo.append(float(np.percentile(d, 10))); mid.append(float(np.median(d))); hi.append(float(np.percentile(d, 90)))
    be = None
    for i in range(len(ages) - 1, -1, -1):
        if mid[i] < 0:
            break
        be = ages[i]
    return {"wealth_difference_by_age": {"ages": ages, "lowest_tenth": lo, "middle": mid, "highest_tenth": hi,
                                         "basis": "proposal minus current, after the tax owed on IRA money, real 2026 dollars, paired by path"},
            "break_even_age": be,
            "break_even_years": (round(be - start_age, 1) if be is not None and start_age is not None else None),
            "break_even_rule": "first age from which the median paired after-tax wealth difference stays at or above zero; null = not by the last age"}


def paired_vs_ci(ci_m: dict, pi_m: dict, start_age: float | None = None) -> dict | None:
    """path-by-path differences against the CI on the same simulated paths"""
    a, b = ci_m.get("_per_path"), pi_m.get("_per_path")
    if not a or not b:
        return None
    keys = sorted(set(a) & set(b))
    if not keys:
        return None
    df = np.array([float(b[k]["funded"]) - float(a[k]["funded"]) for k in keys])
    dt = np.array([b[k]["terminal"] - a[k]["terminal"] for k in keys])
    n = len(keys)
    se = float(df.std(ddof=1) / math.sqrt(n)) if n > 1 else None
    return {"paths": n, "success_difference": float(df.mean()), "success_difference_se": se,
            "paths_pi_funded_ci_not": int((df > 0).sum()), "paths_ci_funded_pi_not": int((df < 0).sum()),
            "terminal_wealth_win_share": float(np.mean(dt > 0)), "terminal_wealth_difference_median": float(np.median(dt)),
            "terminal_wealth_difference_p10": float(np.percentile(dt, 10)), "terminal_wealth_difference_p90": float(np.percentile(dt, 90)),
            "terminal_wealth_difference_se": float(dt.std(ddof=1) / math.sqrt(n)) if n > 1 else None,
            "lifetime_tax_lower_share": float(np.mean([b[k]["lifetime_tax"] < a[k]["lifetime_tax"] for k in keys])),
            "lifetime_tax_difference_median": float(np.median([b[k]["lifetime_tax"] - a[k]["lifetime_tax"] for k in keys])),
            #: the same at the last age AFTER the tax owed on IRA money (the decider's wealth measure, the dashboard's headline)
            **_after_tax_diff(a, b, keys),
            **_break_even(a, b, keys, start_age)}


def _after_tax_diff(a: dict, b: dict, keys: list) -> dict:
    dt = np.array([b[k]["terminal_after_tax"] - a[k]["terminal_after_tax"] for k in keys])
    n = len(keys)
    return {"terminal_after_tax_difference_median": float(np.median(dt)), "terminal_after_tax_difference_p10": float(np.percentile(dt, 10)),
            "terminal_after_tax_difference_p90": float(np.percentile(dt, 90)), "terminal_after_tax_win_share": float(np.mean(dt > 0)),
            "terminal_after_tax_difference_se": float(dt.std(ddof=1) / math.sqrt(n)) if n > 1 else None}


# ---------------------------------------------------------------------------------------------- tax view (Day-0 and yearly)
def tax_view(cand: dict, bt: dict, rt: dict) -> dict:
    d0 = cand.get("day0_cost") or {}
    cats = d0.get("by_category") or {}
    day0_tax = sum(v for k, v in cats.items() if "tax" in k.lower())
    return {"day0_tax": round(day0_tax, 2) if cats else None, "day0_cost_total": d0.get("amount"), "day0_by_category": cats,
            "backtest_yearly_tax_paid": bt.get("tax_paid_yearly") if bt.get("status") == "ok" else None,
            "backtest_tax_drag": bt.get("tax_drag") if bt.get("status") == "ok" else None,
            "projection_first_year_tax_median": rt.get("first_year_tax_median") if rt.get("status") == "ok" else None,
            "projection_lifetime_tax_median": rt.get("lifetime_tax_median") if rt.get("status") == "ok" else None}
