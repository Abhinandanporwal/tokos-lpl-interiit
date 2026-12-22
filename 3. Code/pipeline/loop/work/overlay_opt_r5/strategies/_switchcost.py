"""Switching-cost aware generators: fee replacements and account location."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ..config import get
from ..contracts import Recipe
from ..core.solver import OK
from ..core import risk_rule
from .. import sleeves as sleeve_rules
from ._common import candidate

KIND = "optimizer"
NEEDS = "exact lot prices, documented fee/exposure data and account-level available capacity"
A8 = "a8_fee_swap"
A9 = "a9_location"
SALE_SCOPE_FLAGS = ("unknown basis lots excluded", "loss lots excluded", "cross-account/spousal wash-sale window is not verified; no loss harvesting or replacement is proposed")

INCOME_SLEEVES = {"us_aggregate", "us_corporate_ig", "us_high_yield", "us_short_bond", "treasury_short",
                  "treasury_intermediate", "treasury_long", "intl_bonds", "muni_bonds", "tips",
                  "us_real_estate", "intl_real_estate"}



def _horizon_years() -> float:
    """The scoring horizon of the pipeline (pipeline/scoring.py HORIZON_YEARS = 10 years, a stated convention). On Param the pipeline folder is on the path as a top-level module (`scoring`), on a laptop as the package `pipeline`; the default 10 is the same convention."""
    for name in ("scoring", "pipeline.scoring"):
        try:
            return float(__import__(name, fromlist=["HORIZON_YEARS"]).HORIZON_YEARS)
        except Exception:  # noqa: BLE001
            continue
    return 10.0

def applies(ctx):
    return True, ""


def _product_er(core, ticker):
    """Return fraction/year only from the explicit COSTS_V2 information field; unknown stays unknown."""
    prod = getattr(core.costs, "prod", None)
    col = "expense_ratio_percent_INFO_ONLY_do_not_charge"
    if prod is None or ticker not in prod.index or col not in prod.columns:
        return None
    raw = prod.loc[ticker, col]
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None
    return v / 100.0 if math.isfinite(v) and v >= 0 else None


def _sale_cost(core, lots, sold, buy_ticker=None, buy_bucket=None, buy_amount=None):
    """Exact tax plus engine per-dollar, exit, ticket and account-closure charges for a proposed sell list."""
    if not sold:
        return None
    raw = core.tax.price(sold)
    if any(float(x.get("realised_gain", 0.0)) < -1e-8 for x in raw.get("lots", [])):
        return None  # no reliable basis/wash-sale handling for a loss sale in this round
    tax = float(raw["tax_increase"]["total_tax"])
    total = max(tax, 0.0)
    sale_groups = {}
    for _, lot in lots.iterrows():
        amount = float(sold.get(lot.lot_id, 0.0))
        if amount <= 0:
            continue
        t, b = str(lot.instrument), str(lot.account_bucket)
        plan = str(lot.account_type).startswith("plan_")
        sale_groups[(t, b)] = sale_groups.get((t, b), False) or not plan
        cash = t == "CASH_SWEEP" or t.startswith("DEP_")
        total += amount * (0.0 if cash or plan else core.costs.per_dollar(t))
        total += amount * core.costs.exit_fee(lot)
    for (t, _bucket), has_non_plan_lot in sale_groups.items():
        if t != "CASH_SWEEP" and has_non_plan_lot:
            total += core.costs.ticket(t)
    if buy_ticker:
        buy_amount = float(sum(sold.values()) if buy_amount is None else buy_amount)
        total += core.costs.ticket(buy_ticker) + core.costs.per_dollar(buy_ticker) * buy_amount
    closure, _ = core.closure_fees(sold)
    return total + float(closure)


def _exact_full_sale(core, ticker, bucket):
    lots = core.prob.lots
    part = lots[(lots.instrument == ticker) & (lots.account_bucket == bucket)]
    sold = {r.lot_id: float(r.value) for r in part.itertuples() if bool(getattr(r, "sellable", True))}
    if not sold or sum(sold.values()) + 1.0 < float(part.value.sum()):
        return None
    gains = core.tax.linearise(part)
    if not np.isfinite(gains.gain.to_numpy(dtype=float)).all():
        return None
    # Unknown basis and any visible wash-window exposure are excluded; household-wide replacement
    # scope cannot be proven from this lot table, so the generator does not claim loss harvesting.
    basis_col = next((c for c in ("basis_status", "basis_known") if c in part.columns), None)
    if basis_col is None:
        return None
    if basis_col == "basis_status":
        status = part[basis_col].astype(str).str.lower()
        if str(bucket) == "taxable":
            known = status.eq("known")
        else:
            known = status.isin({"known", "not_applicable"})
    else:
        known = part[basis_col].fillna(False).astype(bool)
    if not bool(known.all()):
        return None
    for col in ("bought_within_30d", "wash_sale_window", "replacement_exposure_unknown"):
        if col in part.columns and part[col].fillna(False).astype(bool).any():
            return None
    if "locked" in part and part.locked.fillna(False).astype(bool).any():
        return None
    return sold, _sale_cost(core, lots, sold)


def _solve_no_worse_than_held(core, ci_eval, *args, **kwargs):
    """Do not use LP's CVaR <= L as suitability: solve with a nonbinding 100% cap, then apply D1 mark."""
    old_l = core.L
    try:
        # A8/A9 sell no more than held and buy long-only funds. The 100% loss bound is nonbinding
        # for these books; the overlay's risk_rule.mark is their only risk eligibility check.
        core.L = 1.0
        return core.solve(*args, **kwargs)
    finally:
        core.L = old_l


def _classes(core):
    tab = core.screen.instruments.set_index("instrument")
    out = {}
    for ticker, row in tab.iterrows():
        out[ticker] = (str(row.sleeve), sleeve_rules.exposure(row.sleeve, row.get("domain"), row.get("kind"))[0])
    return tab, out


def _same_index_or_proxy(core, old, new):
    """Only accept a documented same-index/proxy benchmark; sleeve labels alone are too coarse."""
    try:
        sec = core.ctx.data.reference["sec"]
        col = "benchmark" if "benchmark" in sec.columns else None
        if col is None or old not in sec.index or new not in sec.index:
            return False
        a, b = str(sec.loc[old, col]).strip().casefold(), str(sec.loc[new, col]).strip().casefold()
        return bool(a and b and a == b and a not in {"nan", "none"})
    except (AttributeError, KeyError, TypeError):
        # Some proxy instruments are synthetic; absent direct benchmark identifiers means no claim of sameness.
        return False


def _target_weights(core, overrides=None):
    pos = core.ci_positions()
    held = pos.groupby(level=0).sum().astype(float)
    ann = set(getattr(core.intake, "annuities", {}) or {})
    held = held.drop(labels=[x for x in held.index if x in ann], errors="ignore")
    total = float(held.sum())
    if total <= 0:
        return {}
    vals = held.to_dict()
    for old, new, amount in overrides or []:
        vals[old] = max(0.0, vals.get(old, 0.0) - amount)
        vals[new] = vals.get(new, 0.0) + amount
    return {str(t): max(0.0, float(v)) / total for t, v in vals.items() if v > 1e-7}


def _finish(core, ctx, sol, label, strategy, recipe, extras):
    if sol.get("status") not in OK or not sol.get("tax_loop_converged", False):
        return None, f"{label}: rejected (status={sol.get('status')}, tax_loop_converged={sol.get('tax_loop_converged')})"
    mark = risk_rule.mark(ctx, sol["positions"], core.ci_positions())
    if not mark["feasible"]:
        return None, f"{label}: rejected by D1 ({mark['note']})"
    c = candidate(core, core.evaluate("CI (retain)", core.ci_positions(), 0.0, 0.0), label, strategy, KIND, sol, recipe,
                  extras={**extras, "D1": mark})
    return c, None


def _a8(ctx, core, ci_eval):
    horizon = _horizon_years()
    tab, classes = _classes(core)
    choices = []
    ci = core.ci_positions()
    for (old, bucket), value in ci.items():
        value = float(value)
        if value <= 1.0 or old not in classes or old not in tab.index:
            continue
        sleeve, exp = classes[old]
        old_er = _product_er(core, old)
        if not sleeve or not exp or old_er is None:
            continue
        sale = _exact_full_sale(core, old, bucket)
        if sale is None or sale[1] is None:
            continue
        sold, switch_cost = sale
        for new, (new_sleeve, new_exp) in classes.items():
            if new == old or new not in tab.index or (new, bucket) not in core.prob.pairs:
                continue
            if new_sleeve != sleeve or new_exp != exp or str(tab.loc[new].kind) in {"stock", "annuity", "deposit"}:
                continue
            if not _same_index_or_proxy(core, old, new):
                continue
            new_er = _product_er(core, new)
            # Require the engine's own scenario/proxy data and an observed performance history/proxy.
            if new_er is None or new not in core.mi.sigma.index or new not in core.mi.mu_after.index:
                continue
            annual_saving = old_er - new_er
            if annual_saving <= 0:
                continue
            planned_cost = _sale_cost(core, core.prob.lots, sold, new, bucket, value)
            if planned_cost is None or annual_saving * value * horizon <= planned_cost:
                continue
            choices.append({"old": old, "new": new, "bucket": bucket, "value": value,
                            "saving": annual_saving * value * horizon - planned_cost,
                            "gross_saving": annual_saving * value * horizon, "annual_gap": annual_saving, "cost": planned_cost})
    choices.sort(key=lambda x: (-x["saving"], x["old"], x["new"], str(x["bucket"])))
    # Two alternatives: best single holding swap; then the best non-overlapping combination.
    plans = [[choices[0]]] if choices else []
    if choices:
        rest = [x for x in choices[1:] if x["old"] != choices[0]["old"]]
        if rest:
            plans.append([choices[0], rest[0]])
    out, notes = [], []
    lam = float(get(ctx.config, "strategies.a8_fee_swap.lam"))
    for i, plan in enumerate(plans, 1):
        overrides = [(x["old"], x["new"], x["value"]) for x in plan]
        target = {"by": "instrument", "w": _target_weights(core, overrides)}
        recipe = Recipe(mode="track", gamma=0.0, m=1.0, target=target, lam=lam,
                        extra={"horizon_years": horizon, "swaps": plan})
        sol = _solve_no_worse_than_held(core, ci_eval, 0.0, 1.0, mode="track", target=target, lam=lam)
        if sol.get("status") in OK and sol.get("tax_loop_converged", False):
            actual_benefit = 0.0
            lot_ix = core.prob.lots.set_index("lot_id")
            for x in plan:
                sold_value = sum(float(v) for lid, v in sol.get("sells", {}).items()
                                  if lid in lot_ix.index and lot_ix.loc[lid, "instrument"] == x["old"] and
                                  lot_ix.loc[lid, "account_bucket"] == x["bucket"])
                bought_value = float(sol.get("buys", {}).get((x["new"], x["bucket"]), 0.0))
                actual_benefit += x["annual_gap"] * min(sold_value, bought_value) * horizon
            if actual_benefit <= float(sol.get("tax_exact", 0.0)) + float(sol.get("trade_cost", 0.0)):
                notes.append(f"Fee swap {i}: rejected after exact full-book repricing; savings do not exceed tax and costs")
                continue
        c, note = _finish(core, ctx, sol, f"Fee swap {i}", A8, recipe,
                          {"horizon_years": horizon, "switches": plan,
                           "estimated_net_saving": sum(x["saving"] for x in plan),
                           "sale_scope_flags": list(SALE_SCOPE_FLAGS),
                           "fee_estimate": "COSTS_V2 expense_ratio_percent_INFO_ONLY_do_not_charge is a screen only; price returns are net of fund fees",
                           "same_index_or_proxy_checked": True})
        if c:
            out.append(c)
        if note:
            notes.append(note)
    if not choices:
        notes.append("a8_fee_swap: no eligible same-sleeve/exposure replacement has documented fee savings above exact switch cost; " + "; ".join(SALE_SCOPE_FLAGS))
    return out, notes


def _a9(ctx, core, ci_eval):
    horizon = _horizon_years()
    tab, classes = _classes(core)
    ci = core.ci_positions()
    lots = core.prob.lots
    rates = core.tax.marginal_rates()
    ordinary_rate = rates.get("ordinary")
    if ordinary_rate is None:
        return [], ["a9_location: no ordinary marginal rate from the engine tax interface"]
    # Pair taxable income exposure with deferred equity capacity; same dollars exchange account location while
    # preserving the household sleeve totals. Ineligible or expensive taxable lots stay where they are.
    income = []
    for (ticker, bucket), value in ci.items():
        if bucket != "taxable" or ticker not in classes or value <= 1.0:
            continue
        sleeve, exposure = classes[ticker]
        if sleeve not in INCOME_SLEEVES or not exposure:
            continue
        row = tab.loc[ticker]
        try:
            y = float(row.dist_yield)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(y) or y <= 0:
            continue
        sale = _exact_full_sale(core, ticker, bucket)
        if sale is None or sale[1] is None:
            continue
        sold, move_cost = sale
        try:
            withdrawal_rate = float(core.tax.retirement_rate())
        except (AttributeError, TypeError, ValueError):
            continue
        try:
            taxable_drag = float(core.mi.drag[ticker])
        except (KeyError, TypeError, ValueError):
            continue
        saving = max(taxable_drag - y * withdrawal_rate, 0.0) * float(value) * horizon
        if saving > move_cost:
            income.append({"ticker": ticker, "value": float(value), "tax_saving": saving,
                           "saving_rate": max(taxable_drag - y * withdrawal_rate, 0.0),
                           "cost": move_cost, "sold": sold, "exposure": exposure, "sleeve": sleeve})
    equity = []
    for (ticker, bucket), value in ci.items():
        if bucket != "tax_deferred" or ticker not in classes or value <= 1.0:
            continue
        sleeve, exposure = classes[ticker]
        if sleeve_rules.equity_share(sleeve) != 1.0 or not exposure:
            continue
        try:
            taxable_drag = float(core.mi.drag[ticker])
        except (KeyError, TypeError, ValueError):
            continue
        if not math.isfinite(taxable_drag) or taxable_drag < 0:
            continue
        equity.append({"ticker": ticker, "value": float(value), "exposure": exposure,
                       "taxable_drag_rate": taxable_drag})
    if not income or not equity:
        return [], ["a9_location: no taxable income/deferred equity pair clears exact tax cost and available-account capacity"]
    income.sort(key=lambda x: (-(x["tax_saving"] - x["cost"]), x["ticker"]))
    equity.sort(key=lambda x: (-x["value"], x["ticker"]))
    # The exchange amount is bounded by both existing balances; no outside contribution or account transfer is assumed.
    plan, remaining_income, remaining_equity = [], list(income), list(equity)
    while remaining_income and remaining_equity:
        inc, eq = remaining_income[0], remaining_equity[0]
        amount = min(inc["value"], eq["value"])
        if amount <= 1.0:
            break
        # Scale the exactly priced sale cost and savings linearly only to select the amount; final exact solve is authoritative.
        # Keep the entire holding only where the full exact break-even test passed; partials inherit a conservative pro-rata gate.
        frac = amount / inc["value"]
        if inc["tax_saving"] * frac <= inc["cost"] * frac:
            break
        plan.append((inc, eq, amount))
        inc["value"] -= amount
        eq["value"] -= amount
        if inc["value"] <= 1.0:
            remaining_income.pop(0)
        if eq["value"] <= 1.0:
            remaining_equity.pop(0)
    if not plan:
        return [], ["a9_location: no same-value income/equity exchange fits both existing account balances"]
    # For each exchange preserve household instrument totals, changing only account bucket constraints.
    target = {"by": "instrument", "w": _target_weights(core)}
    moved_income = {inc["ticker"]: amount for inc, _eq, amount in plan}
    moved_equity = {eq["ticker"]: amount for _inc, eq, amount in plan}
    # Keep the tracking solver inside the declared desired locations for the moved portion. The constraints only limit
    # the old-bucket balance by the planned amount; the actual self-financing account budgets can make this infeasible.
    def account_caps(vs):
        cons = []
        cols = vs["cols"]
        v = vs["v"]
        for ticker, amount in moved_income.items():
            idx = [j for j, (t, b) in enumerate(cols) if t == ticker and b == "taxable"]
            if idx:
                cons.append(sum(v[j] for j in idx) <= max(0.0, float(ci.get((ticker, "taxable"), 0.0)) - amount))
        for ticker, amount in moved_equity.items():
            idx = [j for j, (t, b) in enumerate(cols) if t == ticker and b == "tax_deferred"]
            if idx:
                cons.append(sum(v[j] for j in idx) <= max(0.0, float(ci.get((ticker, "tax_deferred"), 0.0)) - amount))
        return cons
    lam = float(get(ctx.config, "strategies.a9_location.lam"))
    recipe = Recipe(mode="track", gamma=0.0, m=1.0, target=target, lam=lam,
                    extra={"horizon_years": horizon, "income_sleeves": sorted(INCOME_SLEEVES),
                           "exchange_amounts": [(a["ticker"], b["ticker"], x) for a, b, x in plan]})
    sol = _solve_no_worse_than_held(core, ci_eval, 0.0, 1.0, mode="track", target=target, lam=lam, extra=account_caps)
    net_saving = sum((inc["saving_rate"] - eq["taxable_drag_rate"]) * amount * horizon - inc["cost"] * amount / max(inc["value"], amount)
                     for inc, eq, amount in plan)
    if sol.get("status") in OK and sol.get("tax_loop_converged", False):
        realized_saving = 0.0
        lot_ix = lots.set_index("lot_id")
        for inc, eq, amount in plan:
            sold_value = sum(float(v) for lid, v in sol.get("sells", {}).items()
                              if lid in lot_ix.index and lot_ix.loc[lid, "instrument"] == inc["ticker"] and
                              lot_ix.loc[lid, "account_bucket"] == "taxable")
            bought_value = float(sol.get("buys", {}).get((inc["ticker"], "tax_deferred"), 0.0))
            sold_equity = sum(float(v) for lid, v in sol.get("sells", {}).items()
                              if lid in lot_ix.index and lot_ix.loc[lid, "instrument"] == eq["ticker"] and
                              lot_ix.loc[lid, "account_bucket"] == "tax_deferred")
            bought_equity = float(sol.get("buys", {}).get((eq["ticker"], "taxable"), 0.0))
            income_pair = min(float(amount), sold_value, bought_value)
            equity_pair = min(float(amount), sold_equity, bought_equity)
            if income_pair + 1.0 < float(amount) or equity_pair + 1.0 < float(amount):
                return [], ["a9_location: rejected; returned trades do not complete both planned paired exchanges"]
            realized_saving += (inc["saving_rate"] * income_pair - eq["taxable_drag_rate"] * equity_pair) * horizon
        if realized_saving <= float(sol.get("tax_exact", 0.0)) + float(sol.get("trade_cost", 0.0)):
            return [], ["a9_location: rejected after exact full-book repricing; tax saving does not exceed tax and costs"]
    c, note = _finish(core, ctx, sol, "Tax location", A9, recipe,
                      {"horizon_years": horizon, "exchanges": [(a["ticker"], b["ticker"], x) for a, b, x in plan],
                       "estimated_net_tax_saving": net_saving,
                       "fee_treatment": "exact engine tickets/spreads/exit/closure costs included; no account transfer or new contribution",
                       "sale_scope_flags": list(SALE_SCOPE_FLAGS)})
    return ([c] if c else []), ([note] if note else [])





