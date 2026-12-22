"""A10: conservative in-plan proposal generator (D134; closed-pot; assumed plan menu).

The optimizer's position vector excludes employer plans, so this module exposes a pure proposal
generator plus a CI-record adapter instead of fabricating a Core Candidate that Step 7 would price
as unchanged. The transition adapter must call price_plans/apply_to_record before comparison.
"""
from __future__ import annotations

import copy
from typing import Callable

import numpy as np
import pandas as pd

NAME = "a10_inplan"
KIND = "optimizer"
NEEDS = "plan holdings, an explicitly assumed plan menu, expected returns, expenses and weekly series"
PLAN_ASSUMPTION_FLAGS = ("assumed: plan fund menu is not in the data (M36)",
                         "range: employer-plan bond/stable-value allocation limits are not in the data")


def applies(ctx):
    return True, "plan proposals require the D134 transition adapter"


def _blend(weights, menu):
    series = []
    for ticker, weight in weights.items():
        r = menu[ticker].get("weekly_returns")
        if r is None:
            return None
        s = pd.Series(r, dtype=float)
        series.append((float(weight), s.rename(ticker)))
    if not series:
        return None
    frame = pd.concat([s for _, s in series], axis=1).dropna()
    if frame.empty:
        return None
    return sum(w * frame[s.name] for w, s in series)


def _d1_no_worse(held, candidate, direction="same", loss_limit=None, n_boot=1000, seed=20261113):
    """Use the optimizer's D1 paired-week test; when held breaches L use held fall + D-012 tolerance."""
    from ..lib.risk_rule import stats, test
    held = pd.Series(held, dtype=float).dropna()
    candidate = pd.Series(candidate, dtype=float).dropna()
    held, candidate = held.align(candidate, join="inner")
    if loss_limit is not None and len(held):
        held_fall = stats(held)["worst_fall"]
        if held_fall > float(loss_limit):
            loss_limit = held_fall + 0.005
    result = test(held, candidate, direction, loss_limit, n_boot=n_boot, interval=0.95,
                  min_weeks=104, seed=seed)
    return result.get("pass") is not False, result


def generate_plan_weights(plans, menu, *, risk_direction="same", loss_limit=None,
                          max_single_stock=0.05, max_options=10):
    """Return scored `{plan account id: {ticker: normalized weight}}` ideas.

    `plans`: rows with account_id and weights; `menu`: ticker -> exposure, index_or_proxy,
    expected_return_annual, expense_ratio_percent_INFO_ONLY_do_not_charge, kind, weekly_returns.
    Menu candidates beyond current holdings are assumptions (M36). Every emitted plan is D1-tested.
    The screen never adds ER to returns: price series are already net of fund expenses.
    """
    proposals = []
    for plan in plans:
        aid = str(plan["account_id"])
        held_w = {str(t): float(w) for t, w in plan["weights"].items() if float(w) > 0}
        if not held_w or any(t not in menu for t in held_w):
            continue
        held_returns = _blend(held_w, menu)
        if held_returns is None:
            continue
        candidates = []
        for old, old_w in held_w.items():
            old_info = menu[old]
            try:
                old_er = float(old_info["expense_ratio_percent_INFO_ONLY_do_not_charge"])
                old_mu = float(old_info["expected_return_annual"])
            except (KeyError, TypeError, ValueError):
                continue
            for new, new_info in menu.items():
                if new == old:
                    continue
                same_exposure = (old_info.get("index_or_proxy") is not None and
                                 old_info.get("index_or_proxy") == new_info.get("index_or_proxy"))
                if not same_exposure:
                    continue
                try:
                    new_er = float(new_info["expense_ratio_percent_INFO_ONLY_do_not_charge"])
                    new_mu = float(new_info["expected_return_annual"])
                except (KeyError, TypeError, ValueError):
                    continue
                if not np.isfinite([old_er, new_er, old_mu, new_mu]).all() or new_er < 0 or old_er < 0:
                    continue
                target = dict(held_w)
                target.pop(old)
                target[new] = target.get(new, 0.0) + old_w
                r = _blend(target, menu)
                if r is None:
                    continue
                ok, mark = _d1_no_worse(held_returns, r, risk_direction, loss_limit)
                fee_delta = (old_er - new_er) * old_w
                return_delta = (new_mu - old_mu) * old_w
                if not ok or (fee_delta <= 0 and return_delta <= 0):
                    continue
                candidates.append({"account_id": aid, "weights": target,
                                   "reason": "same exposure, lower expense" if fee_delta > 0 else "higher expected return",
                                   "annual_fee_saving_rate": max(0.0, fee_delta),
                                   "expected_return_change": return_delta, "D1": mark,
                                   "assumed_menu": True, "flags": list(PLAN_ASSUMPTION_FLAGS)})

        # Repair an outsize single-stock holding only when a same-exposure diversified menu proxy
        # exists and the resulting closed-pot portfolio passes the same D1 test.
        total_stock = sum(w for t, w in held_w.items() if str(menu[t].get("kind", "")).lower() == "stock")
        if total_stock > max_single_stock + 1e-12:
            for stock, stock_w in held_w.items():
                if str(menu[stock].get("kind", "")).lower() != "stock":
                    continue
                proxies = [t for t, info in menu.items() if info.get("index_or_proxy") == menu[stock].get("index_or_proxy")
                           and str(info.get("kind", "")).lower() not in {"stock", "cash", "stable_value"}]
                if not proxies:
                    continue
                proxy = sorted(proxies)[0]
                move = stock_w - max_single_stock
                target = dict(held_w)
                target[stock] -= move
                target[proxy] = target.get(proxy, 0.0) + move
                r = _blend(target, menu)
                if r is not None:
                    ok, mark = _d1_no_worse(held_returns, r, risk_direction, loss_limit)
                    if ok:
                        candidates.append({"account_id": aid, "weights": target,
                                           "reason": "single-stock concentration repair",
                                           "annual_fee_saving_rate": 0.0,
                                           "expected_return_change": 0.0, "D1": mark,
                                           "assumed_menu": True, "flags": list(PLAN_ASSUMPTION_FLAGS)})
        # Keep the best distinct proposal per account and do not alter unmentioned plans.
        candidates.sort(key=lambda x: (-(x["annual_fee_saving_rate"] + x["expected_return_change"]),
                                       x["reason"], tuple(sorted(x["weights"].items()))))
        seen = set()
        for item in candidates:
            signature = tuple(sorted((k, round(v, 8)) for k, v in item["weights"].items()))
            if signature in seen:
                continue
            seen.add(signature)
            proposals.append(item)
            if len(seen) >= max_options:
                break
    return proposals


def as_transition_request(proposals):
    """Serialize one selected set of plan proposals in D134 gateway input shape."""
    targets = {}
    for item in proposals:
        aid = str(item["account_id"])
        if aid in targets:
            raise ValueError(f"more than one A10 proposal selected for plan {aid}")
        targets[aid] = {str(t): float(w) for t, w in item["weights"].items() if float(w) > 0}
    return {"plan_weights": targets}


def make_pi_record(ci_record, plan_weights, transition_cost, valuation_date, scenario="base"):
    """Price D134 targets and return a full CI-schema record ready for the comparison engine.

    `transition_cost` is the transition engine's CostBook. Only the CI-schema record is returned;
    the transition gateway owns its pricing flags and the in-plan assumption provenance.
    """
    from transition.inplan import price_plans, apply_to_record
    rec = copy.deepcopy(ci_record)
    model = transition_cost
    priced = price_plans(rec, plan_weights, model, scenario, valuation_date)
    apply_to_record(rec, priced, model, valuation_date)
    return rec


def build(ctx, deps):
    deps.notes.append("a10_inplan: pure D134 plan generator is available; optimizer Step 7 needs a plan_weights adapter before it can emit a Candidate")
    return []
