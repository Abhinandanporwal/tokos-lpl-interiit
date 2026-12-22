"""Equilibrium averages (RE-168): the yearly real average of every asset class, from the risk the path generator's OWN paths
carry, instead of one borrowed figure per class (RE-36).

The rule (the capital asset pricing model, the textbook neutral starting point for long-run return assumptions):
  expected yearly return of a class (arithmetic) = cash + beta x (expected return of the US market - cash)
  beta = how the class moves with the US market (us_total_mid_small, the market the single-stock layer already uses)
Two anchors only, both from RE-36 and both a market-wide figure, not a per-class guess:
  US market: 6.92% a year above inflation, compounded (US shares 1871 to 2023, RE-36a)
  cash:      1.96% a year above inflation, compounded (today's 3-month Treasury yield less base inflation, RE-36e)
Everything else comes from the paths: each class's beta, and the gap between its arithmetic and compound averages (volatility
drag), measured on paths with zero averages (the same models, correlations, adjustments and caps as every run), so a class is
paid for the market risk it carries and nothing more. The generator then uses the COMPOUND figure (twelve months compound to it,
the RE-59 reading), exactly as it used RE-36.

Exact on the paths (no normal shortcut): with zero averages a class's yearly growth factor is X = exp(sum of its monthly shocks);
with an average g it is (1 + g) X. So arithmetic = (1 + g) E[X] - 1, and beta' = (1 + g) / (1 + g_m) x beta0, beta0 = cov(X, X_m) / var(X_m).
Solving cash + beta' x premium = arithmetic gives 1 + g = (1 + a_cash) / (E[X] - beta0 x premium / (1 + g_m)).

What it means: classes that move less with the market earn less (international, real estate and gold below US shares); bonds and
TIPS land near today's real yields; crypto, with a large beta but a very large swing, has a high ARITHMETIC average (it adds return
inside a rebalanced mix) but a NEGATIVE compound average (a crypto holding left alone shrinks in most paths). Not a forecast.
"""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np

MARKET, CASH = "us_total_mid_small", "cash_and_t_bills"
FOLLOWERS = {"individual_stock": "us_large_cap", "bank_deposit_cd": "cash_and_t_bills"}     # classes the generator derives from another
BUILD = {"months": 240, "paths": 1000, "seed": 20261130}


def build(market_real=0.0692, cash_real=0.0196, months=BUILD["months"], paths=BUILD["paths"], seed=BUILD["seed"], calibration=None):
    """-> {"real_return": {class: compound yearly real average}, "detail": {class: {...}}, "meta": {...}}"""
    from . import path_generator as G
    cal = calibration or G.load_calibration()
    zero = {c: 0.0 for c in list(cal["classes_order"]) + list(FOLLOWERS)}
    scen = G.generate_monthly(months, paths, seed, real_return=zero, as_arrays=True, calibration=calibration)
    names = list(scen["classes"])
    L = np.log1p(np.asarray(scen["class_return"], dtype=float))                      # (paths, months, classes), zero averages
    years = L.shape[1] // 12
    X = np.exp(L[:, :years * 12, :].reshape(L.shape[0], years, 12, L.shape[2]).sum(axis=2)).reshape(-1, L.shape[2])   # yearly growth factors
    EX = X.mean(axis=0)
    m, f = names.index(MARKET), names.index(CASH)
    var_m = X[:, m].var()
    a_m = (1 + market_real) * EX[m] - 1
    a_f = (1 + cash_real) * EX[f] - 1
    prem = a_m - a_f
    out, detail = {}, {}
    for i, c in enumerate(names):
        if c in FOLLOWERS:
            continue
        b0 = float(np.cov(X[:, i], X[:, m])[0, 1] / var_m)
        if c == MARKET:
            g = market_real
        elif c == CASH:
            g = cash_real
        else:
            g = (1 + a_f) / (EX[i] - b0 * prem / (1 + market_real)) - 1
        a = (1 + g) * EX[i] - 1
        beta = (1 + g) / (1 + market_real) * b0
        out[c] = round(float(g), 6)
        detail[c] = {"beta": round(beta, 4), "arithmetic": round(float(a), 6), "compound": round(float(g), 6),
                     "yearly_log_sd": round(float(np.log(X[:, i]).std()), 4)}
    for c, src in FOLLOWERS.items():
        out[c] = out[src]
        detail[c] = dict(detail[src], follows=src)
    meta = {"method": "CAPM equilibrium on the generator's own paths (RE-168)", "market_class": MARKET, "cash_class": CASH,
            "anchors": {"market_compound_real": market_real, "cash_compound_real": cash_real, "source": "RE-36a (US shares 1871-2023) and RE-36e (3-month Treasury less base inflation)"},
            "market_premium_arithmetic": round(float(prem), 6), "paths": paths, "months": months, "seed": seed,
            "calibration_sha256": cal["meta"]["sha256"], "generator_settings": "defaults"}
    return {"real_return": out, "detail": detail, "meta": meta}


def fingerprint(table):
    return hashlib.sha256(json.dumps(table, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def check(rr, detail, meta, tol=1e-9):
    """the table obeys its own rule: arithmetic = cash + beta x premium for every class (the anchors hold by construction)"""
    a_f = detail[CASH]["arithmetic"]
    prem = meta["market_premium_arithmetic"]
    bad = []
    for c, d in detail.items():
        if "follows" in d:
            continue
        want = a_f + d["beta"] * prem
        if not math.isclose(d["arithmetic"], want, abs_tol=2e-4):
            bad.append((c, d["arithmetic"], want))
    return bad
