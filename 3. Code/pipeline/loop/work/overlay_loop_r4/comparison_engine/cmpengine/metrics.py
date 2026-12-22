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


CASHFLOW_KEYS = ("target_amount_after_tax", "net_spendable_after_tax", "withdrawn_from_portfolio_gross", "tax_total", "tax_federal", "tax_state", "social_security",
                 "required_distribution", "wages", "contributions", "shortfall", "wealth_end")


def _per_path(rows: list[dict], w_start: float):
    by = defaultdict(list)
    for r in rows:
        by[r["path"]].append(r)
    out = {}
    for p, rs in by.items():
        rs.sort(key=lambda r: r["year"])
        short = sum(float(r.get("shortfall") or 0.0) for r in rs)
        target = sum(float(r.get("target_amount_after_tax") or 0.0) for r in rs)
        dep = next((r["age_primary"] for r in rs if r.get("phase") != "working" and float(r.get("wealth_end") or 0.0) <= 1.0), None)
        wr = next((float(r["wealth_end"]) for r in rs if r.get("age_primary") is not None and r["age_primary"] >= w_start - 1e-9), None)
        spend = [float(r.get("net_spendable_after_tax") or 0.0) for r in rs if r.get("phase") not in ("working",)]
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
                  "funded": short <= 1.0, "shortfall": short, "target": target, "unfunded_share": (short / target) if target > 0 else 0.0,
                  "short_years": sum(1 for r in rs if float(r.get("shortfall") or 0.0) > 1.0), "depletion_age": dep,
                  "terminal": float(rs[-1].get("wealth_end") or 0.0), "wealth_at_withdrawal_start": wr,
                  "lifetime_tax": sum(float(r.get("tax_total") or 0.0) for r in rs), "lifetime_costs": sum(float(r.get("costs") or 0.0) + float(r.get("rebalance_costs") or 0.0) for r in rs),
                  "first_year_tax": float(rs[0].get("tax_total") or 0.0), "first_year_state_tax": rs[0].get("tax_state"),
                  "avg_spendable": (sum(spend) / len(spend)) if spend else None, "years": len(rs),
                  "lifetime_tax_federal": sum(float(r.get("tax_federal") or 0.0) for r in rs), "lifetime_tax_state": sum(float(r.get("tax_state") or 0.0) for r in rs),
                  "lifetime_withdrawn_gross": sum(float(r.get("withdrawn_from_portfolio_gross") or 0.0) for r in rs),
                  "by_pool": _pool_sums(rs)}
    return out


def retirement_metrics(P: dict | None, facts: dict, last_age: float) -> dict:
    if not P or P.get("status") != "ok" or not P.get("rows"):
        st = (P or {}).get("status", "missing")
        return {"status": "no_rows" if st == "ok" else st, "problems": (P or {}).get("problems")}
    pp = _per_path(P["rows"], facts["withdrawal_start_age"])
    n = len(pp)
    v = list(pp.values())
    term = [x["terminal"] for x in v]
    dep = [x["depletion_age"] if x["depletion_age"] is not None else last_age + 1 for x in v]
    goal = facts.get("legacy_goal") or 0.0
    ages = sorted({r["age_primary"] for r in P["rows"] if r.get("age_primary") is not None})
    by_age = defaultdict(list)
    for r in P["rows"]:
        by_age[r["age_primary"]].append(float(r.get("wealth_end") or 0.0))
    fan = {"ages": ages, "p10": [_pct(by_age[a], 10) for a in ages], "p50": [_pct(by_age[a], 50) for a in ages], "p90": [_pct(by_age[a], 90) for a in ages],
           "alive": [float(np.mean([w > 1.0 for w in by_age[a]])) for a in ages]}
    m = {"status": "ok", "paths": n, "last_age": last_age,
         "success_probability": float(np.mean([x["funded"] for x in v])), "money_lasts_probability": float(np.mean([d > last_age for d in dep])),
         "unfunded_share_mean": float(np.mean([x["unfunded_share"] for x in v])), "shortfall_mean": float(np.mean([x["shortfall"] for x in v])),
         "shortfall_years_mean": float(np.mean([x["short_years"] for x in v])), "shortfall_years_p90": _pct([x["short_years"] for x in v], 90),
         "depletion_age_p10": _pct(dep, 10), "depletion_age_p25": _pct(dep, 25), "depletion_age_median": _pct(dep, 50),
         "terminal_wealth_p10": _pct(term, 10), "terminal_wealth_p25": _pct(term, 25), "terminal_wealth_median": _pct(term, 50),
         "terminal_wealth_p75": _pct(term, 75), "terminal_wealth_p90": _pct(term, 90), "terminal_wealth_mean": float(np.mean(term)),
         "wealth_at_withdrawal_start_median": _pct([x["wealth_at_withdrawal_start"] for x in v if x["wealth_at_withdrawal_start"] is not None], 50),
         "legacy_goal": goal, "legacy_probability": float(np.mean([t >= goal for t in term])) if goal > 0 else None,
         "lifetime_tax_median": _pct([x["lifetime_tax"] for x in v], 50), "lifetime_costs_median": _pct([x["lifetime_costs"] for x in v], 50),
         "lifetime_tax_and_costs_median": _pct([x["lifetime_tax"] + x["lifetime_costs"] for x in v], 50),
         "first_year_tax_median": _pct([x["first_year_tax"] for x in v], 50),
         "avg_spendable_median": _pct([x["avg_spendable"] for x in v if x["avg_spendable"] is not None], 50),
         "fan": fan, "flags": P.get("flags") or [], "checks": P.get("checks"), "_per_path": pp}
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
        row["share_short"] = float(np.mean([float(r.get("shortfall") or 0.0) > 1.0 for r in rs]))
        cash.append(row)
        if row["phase"] != "working":
            fan["spend_p50"][i] = row["net_spendable_after_tax"]
    m["cashflow_by_age"] = cash
    m["lifetime_tax_federal_median"] = _pct([x["lifetime_tax_federal"] for x in v], 50)
    m["lifetime_tax_state_median"] = _pct([x["lifetime_tax_state"] for x in v], 50)
    m["lifetime_withdrawn_median"] = _pct([x["lifetime_withdrawn_gross"] for x in v], 50)
    pools = sorted({k for x in v for k in x["by_pool"]})
    m["withdrawals_by_pool_median"] = {k: _pct([x["by_pool"].get(k, 0.0) for x in v], 50) for k in pools}
    m["money_left_at"] = {str(a): fan["alive"][ages.index(a)] for a in (70, 75, 80, 85, 90, 95, 100) if a in ages}
    ck = P.get("checks") or {}
    m["need_covered_share"] = ck.get("need_covered_share")
    m["first_withdrawal_year_net_spendable"] = ck.get("first_withdrawal_year_net_spendable")
    return m


def paired_vs_ci(ci_m: dict, pi_m: dict) -> dict | None:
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
            "lifetime_tax_difference_median": float(np.median([b[k]["lifetime_tax"] - a[k]["lifetime_tax"] for k in keys]))}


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
