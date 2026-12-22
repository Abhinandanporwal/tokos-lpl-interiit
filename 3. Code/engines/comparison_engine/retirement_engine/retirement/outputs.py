""" (1 Dec 2026): the output parameters of retirement_output_parameters/OUTPUT_PARAMETERS.md, worked out from the yearly rows alone.

One implementation for two engines. The retirement engine calls it in project; the comparison engine runs the projection in chunks of
paths and calls the SAME functions on the merged rows, so a number shown for a portfolio is the same whichever engine produced it.

Rules (OUTPUT_PARAMETERS.md, building blocks):
- wealth W(t) = investable wealth at the end of year t (`wealth_end`: all accounts plus excluded investable money; never net worth), real 2026 dollars;
- shortfall(t) counts only above $0.50 (one rule everywhere: funded, first shortfall age, short years, unfunded dollars);
- tau = the path's average tax rate = lifetime tax / lifetime money income (wages + Social Security + other income + annuity income + gross
  withdrawals), kept between 0 and 1; after-tax wealth = W - tau x the tax-deferred balance (unrealised gains in taxable accounts are not netted);
- percentiles by linear interpolation between neighbouring paths; headline = the median and the 10th / 90th percentiles; means are diagnostics.

Nothing here decides anything: the comparison engine's criteria are unchanged.
"""
from __future__ import annotations

import math
from collections import defaultdict

SHORT = 0.5          # dollars: a year is short only above 50 cents (the engine's first_short rule)

# the yearly fields reported by age (medians), and the money-in / money-out lines a reader needs for "where the income comes from"
CASHFLOW_FIELDS = ("target_amount_after_tax", "one_off_needs", "social_security", "annuity_income", "other_income", "wages", "contributions",
                   "required_distribution", "withdrawn_from_portfolio_gross", "withdrawn_from_portfolio_net", "tax_on_withdrawal", "tax_total",
                   "tax_federal", "tax_state", "net_spendable_after_tax", "shortfall", "costs", "wealth_end")


def _f(x) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return v if math.isfinite(v) else 0.0


def quantile(values, share):
    """values: any order. Linear interpolation between neighbours (the engine's spread)."""
    v = sorted(values)
    n = len(v)
    if not n:
        return None
    pos = share * (n - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def tenths(values) -> dict | None:
    """10th percentile, median and 90th percentile, the headline form of every spread."""
    values = list(values)
    if not values:
        return None
    return {"lowest_tenth": quantile(values, 0.1), "middle": quantile(values, 0.5), "highest_tenth": quantile(values, 0.9)}


def _short(r) -> float:
    s = _f(r.get("shortfall"))
    return s if s > SHORT else 0.0


def per_path(rows, withdrawal_start_age, tips_rate, essential_share=None, need_basis=None):
    """{path: figures} from the yearly rows of one or more paths (any order). OUTPUT_PARAMETERS.md section B."""
    by = defaultdict(list)
    for r in rows:
        by[r["path"]].append(r)
    out = {}
    for p, rs in by.items():
        rs = sorted(rs, key=lambda r: r["year"])
        last = rs[-1]
        shorts = [_short(r) for r in rs]
        unfunded = sum(shorts)
        amount_total = sum(_f(r.get("target_amount_after_tax")) for r in rs)
        first_short = next((r["age_primary"] for r, s in zip(rs, shorts) if s > 0), None)
        tax = sum(_f(r.get("tax_total")) for r in rs)
        income = sum(_f(r.get("wages")) + _f(r.get("social_security")) + _f(r.get("other_income")) + _f(r.get("annuity_income"))
                     + _f(r.get("withdrawn_from_portfolio_gross")) for r in rs)
        tau = min(max(tax / income, 0.0), 1.0) if income > 1.0 else 0.0
        wd = [r for r in rs if r.get("phase") == "withdrawing"]
        first_w = wd[0] if wd else None
        spend = [_f(r.get("net_spendable_after_tax")) for r in wd]
        pools = defaultdict(float)
        for r in rs:
            for k, v in (r.get("withdrawn_by_pool") or {}).items():
                pools[k] += _f(v)
        start = next((r for r in rs if r.get("age_primary") is not None and r["age_primary"] >= withdrawal_start_age - 1e-9), None)
        essential_met = None
        if essential_share is not None and wd:
            def delivered(r):
                if need_basis == "pre_tax":
                    return (_f(r.get("withdrawn_from_portfolio_gross")) + _f(r.get("social_security")) + _f(r.get("other_income"))
                            + _f(r.get("annuity_income")) - _f(r.get("one_off_needs")))
                return _f(r.get("net_spendable_after_tax")) - _f(r.get("one_off_needs"))
            essential_met = all(delivered(r) >= float(essential_share) * (_f(r.get("target_amount_after_tax")) - _f(r.get("one_off_needs"))) - SHORT
                                for r in wd)
        out[p] = {
            "funded": first_short is None,
            "first_shortfall_age": first_short,
            "unfunded_dollars": unfunded,
            "unfunded_share": (unfunded / amount_total) if amount_total > 0 else 0.0,
            "short_years": sum(1 for s in shorts if s > 0),
            "yearly_amount": (_f(first_w.get("target_amount_after_tax")) - _f(first_w.get("one_off_needs"))) if first_w else None,
            "avg_tax_rate": tau,
            "terminal_wealth": _f(last.get("wealth_end")),
            "terminal_after_tax": _f(last.get("wealth_end")) - tau * _f(last.get("balance_tax_deferred")),
            "wealth_net_of_unfunded": _f(last.get("wealth_end")) - sum(s * (1 + tips_rate) ** (last["year"] - r["year"]) for r, s in zip(rs, shorts)),
            "wealth_by_age": {r["age_primary"]: _f(r.get("wealth_end")) for r in rs},
            "wealth_by_age_after_tax": {r["age_primary"]: _f(r.get("wealth_end")) - tau * _f(r.get("balance_tax_deferred")) for r in rs},
            "wealth_at_withdrawal_start": _f(start.get("wealth_end")) if start else None,
            "lifetime_tax": tax,
            "lifetime_tax_federal": sum(_f(r.get("tax_federal")) for r in rs),
            "lifetime_tax_state": sum(_f(r.get("tax_state")) for r in rs),
            # rebalancing costs are already inside `costs` (rebalance.run_step adds them to ctx["costs"]): not added a second time
            "lifetime_costs": sum(_f(r.get("costs")) for r in rs),
            "first_year_tax": _f(rs[0].get("tax_total")),
            "lifetime_withdrawn_gross": sum(_f(r.get("withdrawn_from_portfolio_gross")) for r in rs),
            "withdrawals_by_pool": dict(pools),
            "avg_spendable": (sum(spend) / len(spend)) if spend else None,
            "essential_met": essential_met,
        }
    return out


def summary(pp, rows, last_age, legacy_goal=None, income_need_mode=False):
    """OUTPUT_PARAMETERS.md section C, from per_path and the same rows. Keys are added to the engine's summary; none replaces an old one."""
    v = list(pp.values())
    n = len(v)
    if not n:
        return {}
    p = sum(1 for x in v if x["funded"]) / n
    ages = sorted({r["age_primary"] for r in rows if r.get("age_primary") is not None})
    first = [x["first_shortfall_age"] for x in v]
    short_ages = [a for a in first if a is not None]
    fan_ages = [a for a in ages if all(a in x["wealth_by_age"] for x in v)]

    def fan(key):
        cols = {a: [x[key][a] for x in v] for a in fan_ages}
        return {"ages": fan_ages,
                "lowest_tenth": [quantile(cols[a], 0.1) for a in fan_ages],
                "middle": [quantile(cols[a], 0.5) for a in fan_ages],
                "highest_tenth": [quantile(cols[a], 0.9) for a in fan_ages]}

    by_age = defaultdict(list)
    for r in rows:
        by_age[r["age_primary"]].append(r)
    cash = []
    for a in ages:
        rs = by_age[a]
        phases = [r.get("phase") for r in rs]
        row = {"age": a, "phase": max(set(phases), key=phases.count)}
        for k in CASHFLOW_FIELDS:
            row[k] = quantile([_f(r.get(k)) for r in rs], 0.5)
        row["share_of_paths_short"] = sum(1 for r in rs if _short(r) > 0) / len(rs)
        cash.append(row)

    amounts = [x["yearly_amount"] for x in v if x["yearly_amount"] is not None]
    pools = sorted({k for x in v for k in x["withdrawals_by_pool"]})
    ess = [x["essential_met"] for x in v if x["essential_met"] is not None]
    term = [x["terminal_wealth"] for x in v]
    return {
        "success_probability": {"value": p, "standard_error": math.sqrt(p * (1 - p) / n) if 0 < p < 1 else None,
                                "upper_bound_if_none_seen": (3.0 / n) if p == 1.0 else None,
                                "rule": "share of paths with no year short by more than $0.50 up to the last age"},
        "success_by_age": {a: sum(1 for f in first if f is None or f > a) / n for a in ages},
        "if_it_runs_out_age": ({"middle": quantile(short_ages, 0.5), "lowest_tenth": quantile(short_ages, 0.1), "paths": len(short_ages),
                                "rule": "age of the first year with unpaid spending, among the paths that ran short"} if short_ages else None),
        "unfunded_share": sum(x["unfunded_share"] for x in v) / n,
        "yearly_amount": ((amounts[0] if amounts else None) if income_need_mode else tenths(amounts)),
        "essential_spending_met": (sum(1 for e in ess if e) / len(ess)) if ess else None,
        "wealth_at_last_age_after_tax": tenths(x["terminal_after_tax"] for x in v),
        "wealth_fan": fan("wealth_by_age"),
        "wealth_fan_after_tax": fan("wealth_by_age_after_tax"),
        "wealth_at_withdrawal_start_median": quantile([x["wealth_at_withdrawal_start"] for x in v if x["wealth_at_withdrawal_start"] is not None], 0.5),
        "legacy_probability": (sum(1 for t in term if t >= legacy_goal) / n) if legacy_goal else None,
        "lifetime_tax_federal": tenths(x["lifetime_tax_federal"] for x in v),
        "lifetime_tax_state": tenths(x["lifetime_tax_state"] for x in v),
        "lifetime_tax_and_costs": tenths(x["lifetime_tax"] + x["lifetime_costs"] for x in v),
        "first_year_tax_median": quantile([x["first_year_tax"] for x in v], 0.5),
        "lifetime_withdrawn_median": quantile([x["lifetime_withdrawn_gross"] for x in v], 0.5),
        "withdrawals_by_pool_median": {k: quantile([x["withdrawals_by_pool"].get(k, 0.0) for x in v], 0.5) for k in pools},
        "avg_spendable_median": quantile([x["avg_spendable"] for x in v if x["avg_spendable"] is not None], 0.5),
        "cashflow_by_age": cash,
        "terminal_wealth_mean": sum(term) / n,          # DIAG: not a headline (RE-169)
    }
