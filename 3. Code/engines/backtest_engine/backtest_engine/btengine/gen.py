"""Synthetic clients for tests and soaks: households as plain tax profiles and portfolios in the simple format, drawn at
random from the data panel. Nothing is typed by hand: every holding, value, basis, account and household fact is drawn
from a seed, and the seed is printed with any failure so it can be replayed (BT_SEED=<seed>)."""
from __future__ import annotations

import random

import numpy as np

FS = ["single", "married_joint", "married_separate", "head_of_household"]
BUCKETS = ["taxable", "tax_deferred", "tax_free"]
VALUATION_DATE = "2026-11-06"


def household(rng, states):
    """a random tax profile (the transition gateway's format: a list of parameters, no persona record)"""
    fs = rng.choice(FS)
    age = rng.uniform(25, 85)
    prof = {"state": rng.choice(states), "filing_status": fs, "age": round(age, 1),
            "earned_income": 0.0 if age > 67 and rng.random() < 0.7 else round(rng.lognormvariate(11.3, 0.8), -2),
            "dependents": rng.choice([0, 0, 1, 2, 3]) if fs != "single" else 0}
    if fs == "married_joint":
        prof["spouse"] = {"age": round(max(20, age + rng.uniform(-8, 8)), 1),
                          "earned_income": 0.0 if rng.random() < 0.4 else round(rng.lognormvariate(11, 0.8), -2)}
    if age >= 62 and rng.random() < 0.8:
        prof["social_security"] = {"annual_benefit": round(rng.uniform(12000, 45000), -2), "claim_age": round(min(age, rng.choice([62, 67, 70])), 1)}
    if rng.random() < 0.4:
        prof["other_income"] = [{"type": rng.choice(["pension", "interest", "qualified_dividends", "rental"]),
                                 "annual_amount": round(rng.uniform(2000, 90000), -2)}]
    return prof


def full_history(panel):
    """products with a return in every panel month"""
    return [p for p in panel.ids if not np.isnan(panel.ret[panel.idx[p]]).any()]


def late_starters(panel, min_first=24, min_months=12, max_months=None):
    """products that start at least min_first months into the panel and then have min_months..max_months months, no holes"""
    out = []
    for p in panel.ids:
        c = panel.coverage(p)
        if (c and c[0] >= min_first and c[1] == len(panel.months) - 1 and not np.isnan(panel.ret[panel.idx[p], c[0]:]).any()
                and c[1] - c[0] + 1 >= min_months and (max_months is None or c[1] - c[0] + 1 <= max_months)):
            out.append(p)
    return out


def portfolio(rng, panel, universe=None, n_accounts=None, late=None, pid="GEN"):
    """a random simple-format portfolio. late: a ticker to include (e.g. a late-starting product)"""
    universe = universe or full_history(panel)
    n_accounts = n_accounts or rng.randint(1, 3)
    accts = []
    for i in range(n_accounts):
        bucket = rng.choice(BUCKETS)
        tick = rng.sample(universe, rng.randint(1, 6))
        hold = []
        for t in tick:
            v = round(rng.lognormvariate(11.5, 1.0), 2)
            h = {"ticker": t, "value": v}
            if bucket == "taxable":
                h["basis"] = round(v * rng.uniform(0.3, 1.5), 2)
                h["months_held"] = rng.choice([0, 3, 11, 12, 30, 90])
            hold.append(h)
        if rng.random() < 0.15:
            hold.append({"ticker": "CASH", "value": round(rng.uniform(1000, 50000), 2)})
            if bucket == "taxable":
                hold[-1]["basis"] = hold[-1]["value"]
        accts.append({"account_id": f"A{i + 1}", "tax_bucket": bucket, "fee_rate": rng.choice([0.0, 0.005, 0.01, 0.0125]), "holdings": hold})
    if late:
        accts[0]["holdings"].append({"ticker": late, "value": 25000.0, **({"basis": 25000.0} if accts[0]["tax_bucket"] == "taxable" else {})})
    return {"format": "simple", "portfolio_id": pid, "valuation_date": VALUATION_DATE, "persona_id": f"{pid}-HH", "accounts": accts}


def client(seed, panel, states, **kw):
    """-> (portfolio, tax_profile, rng)"""
    rng = random.Random(seed)
    prof = household(rng, states)
    return portfolio(rng, panel, pid=f"GEN{seed}", **kw), prof, rng
