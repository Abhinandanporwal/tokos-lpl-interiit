"""M layer: numbers from one simulated path (docs/OUTPUT_PARAMETERS.md section B). Every field always present; null when it
cannot be computed (with the reason in the caller's notes)."""
from __future__ import annotations

import math

import numpy as np

STOCK, BOND, SP500 = "VTI", "BND", "IVV"


def _f(x, nd=6):
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(x) or math.isinf(x)) else round(x, nd)


def cagr(mult, months):
    if mult is None or months <= 0 or mult <= 0:
        return None
    return mult ** (12.0 / months) - 1


def drawdown(r):
    w = np.concatenate([[1.0], np.cumprod(1 + r)])
    peak = np.maximum.accumulate(w)
    dd = w / peak - 1
    t = int(np.argmin(dd))
    p = int(np.argmax(w[:t + 1])) if t > 0 else 0
    rec = None
    if dd[t] < 0:
        after = np.where(w[t:] >= peak[t])[0]
        rec = int(t + after[0]) if len(after) else None
    return float(dd[t]), p, t, rec, float(np.sqrt(np.mean(dd[1:] ** 2))) if len(dd) > 1 else 0.0


def path_returns(r, rf=None, months=None):
    """return / risk / risk-adjusted block of one monthly return series."""
    n = len(r)
    out = {}
    if n == 0:
        return out
    mult = float(np.prod(1 + r))
    out["cumulative"] = _f(mult - 1)
    out["cagr"] = _f(cagr(mult, n))
    out["best_month"], out["worst_month"] = _f(r.max()), _f(r.min())
    if n >= 12:
        r12 = np.array([np.prod(1 + r[i:i + 12]) - 1 for i in range(n - 11)])
        out["best_12m"], out["worst_12m"] = _f(r12.max()), _f(r12.min())
    else:
        out["best_12m"] = out["worst_12m"] = None
    out["positive_month_share"] = _f((r > 0).mean())
    vol = float(np.std(r, ddof=1) * math.sqrt(12)) if n > 1 else None
    out["volatility"] = _f(vol)
    dd_dev = float(np.sqrt(np.mean(np.minimum(r, 0.0) ** 2)) * math.sqrt(12))
    out["downside_deviation"] = _f(dd_dev)
    mdd, p, t, rec, ulcer = drawdown(r)
    lab = months or list(range(n + 1))
    out["max_drawdown"] = _f(mdd)
    out["drawdown_peak"] = lab[p] if mdd < 0 else None
    out["drawdown_trough"] = lab[t] if mdd < 0 else None
    out["drawdown_recovery"] = (lab[rec] if rec is not None else None) if mdd < 0 else None
    out["months_to_recover"] = (rec - t if rec is not None else None) if mdd < 0 else 0
    out["ulcer_index"] = _f(ulcer)
    q = np.quantile(r, 0.05)
    out["var_95_monthly"] = _f(-q)
    out["cvar_95_monthly"] = _f(-r[r <= q].mean())
    if rf is not None and n > 1:
        ex = r - rf
        sd = np.std(ex, ddof=1)
        out["sharpe"] = _f(ex.mean() / sd * math.sqrt(12)) if sd > 0 else None
        out["sortino"] = _f(ex.mean() * 12 / dd_dev) if dd_dev > 0 else None
    else:
        out["sharpe"] = out["sortino"] = None
    c = cagr(mult, n)
    out["calmar"] = _f(c / abs(mdd)) if (c is not None and mdd < 0) else None
    return out


def versus(r, b, rf):
    """relative block against one benchmark return series (same months)."""
    n = len(r)
    if n < 3:
        return {k: None for k in ("beta", "alpha", "correlation", "tracking_error", "information_ratio", "up_capture", "down_capture")}
    er, eb = r - rf, b - rf
    var = np.var(eb, ddof=1)
    beta = np.cov(er, eb, ddof=1)[0, 1] / var if var > 0 else None
    alpha = (er.mean() - beta * eb.mean()) * 12 if beta is not None else None
    corr = np.corrcoef(r, b)[0, 1] if np.std(r) > 0 and np.std(b) > 0 else None
    te = np.std(r - b, ddof=1) * math.sqrt(12)
    ir = (r - b).mean() * 12 / te if te > 0 else None
    up, dn = b > 0, b < 0

    def cap(mask):
        if mask.sum() == 0:
            return None
        gb = np.prod(1 + b[mask]) ** (1 / mask.sum()) - 1
        gr = np.prod(1 + r[mask]) ** (1 / mask.sum()) - 1
        return gr / gb if gb != 0 else None
    return {"beta": _f(beta), "alpha": _f(alpha), "correlation": _f(corr), "tracking_error": _f(te), "information_ratio": _f(ir),
            "up_capture": _f(cap(up)), "down_capture": _f(cap(dn))}


def benchmark_returns(panel, start, end):
    i = panel.idx
    s, b, sp = (panel.ret[i[x], start:end + 1] for x in (STOCK, BOND, SP500))
    return {"60_40_VTI_BND": 0.6 * s + 0.4 * b, "IVV_SP500": sp}, s, b


def equal_risk(r, stock, bond, rf):
    """risk-matched VTI/BND mix (same volatility, monthly rebalanced, gross) and M2 (return rescaled to VTI's volatility)."""
    n = len(r)
    if n < 3:
        return {"stock_share": None, "mix_cagr": None, "excess_cagr_at_equal_risk": None, "m2": None, "m2_minus_market": None, "capped": None}
    vp = np.std(r, ddof=1)
    shares = np.linspace(0, 1, 101)
    vols = np.array([np.std(w * stock + (1 - w) * bond, ddof=1) for w in shares])
    j = int(np.argmin(np.abs(vols - vp)))
    capped = bool(vp > vols.max() + 1e-12)
    mix = shares[j] * stock + (1 - shares[j]) * bond
    c_p, c_m = cagr(np.prod(1 + r), n), cagr(np.prod(1 + mix), n)
    ex = r - rf
    sd = np.std(ex, ddof=1)
    sharpe_m = ex.mean() / sd if sd > 0 else None
    vm = np.std(stock, ddof=1)
    m2 = (rf.mean() + sharpe_m * vm) * 12 if sharpe_m is not None else None
    mk = stock.mean() * 12
    return {"stock_share": _f(shares[j], 2), "mix_cagr": _f(c_m), "excess_cagr_at_equal_risk": _f(c_p - c_m) if (c_p is not None and c_m is not None) else None,
            "m2": _f(m2), "m2_minus_market": _f(m2 - mk) if m2 is not None else None, "capped": capped}


def concentration(weights: dict):
    w = np.array(sorted([v for v in weights.values() if v > 0], reverse=True))
    if len(w) == 0:
        return {"top10_share": None, "hhi": None, "holdings": 0}
    return {"top10_share": _f(w[:10].sum(), 4), "hhi": _f((w ** 2).sum(), 4), "holdings": int(len(w))}


def cagr_array(mult, months):
    """CAGR of many windows (mult > 0)"""
    m = np.asarray(mult, dtype=float)
    return np.where(m > 0, np.abs(m) ** (12.0 / months) - 1, np.nan)


def max_drawdown_array(r):
    """max drawdown of each row of monthly returns (windows x months)"""
    w = np.concatenate([np.ones((r.shape[0], 1)), np.cumprod(1 + r, axis=1)], axis=1)
    return (w / np.maximum.accumulate(w, axis=1) - 1).min(axis=1)
