"""Per-holding returns from the class paths (RE-36 resolved, retirement_engine_V16, 30 Nov 2026).

Before  every fund of a class earned the class return (minus its fee), so a sector or single-country fund looked like an
index fund (pipeline defect HC025). Now every holding follows its class through its OWN measured beta and carries its OWN
measured risk that the class does not explain:

    r_holding = r_class + (beta - 1) * (r_class - r_cash) + resid_vol * z          (z: N(0, 1) per month, scaled by 1/sqrt(12))

- funds and ETFs: beta and resid_vol from config/fund_layer.json (tools/build_fund_layer.py: Blume-adjusted OLS on the asset
  data against the class's representative fund; alpha 0);
- single stocks: the existing Method B table of config/calibration.json (beta, company shock x widen), market = the stock class path;
- a ticker without a row: beta 1 and the class's median residual risk (fallback measured over the products of that class);
- not touched: cash and deposits (they ARE the cash class) and annuity contracts (their own crediting rules).

The shocks are drawn from a stream keyed by (scenario seed, GLOBAL path index, ticker), so the same fund held by the client's
portfolio and by a proposal sees the same shocks on the same path: comparisons stay paired (RE-16).
A scenario set without a seed (the fixed-rate model of the hand-checked tests) gets the beta part only, no shocks.
A yearly step uses the sum of that year's twelve monthly shocks, so monthly and yearly runs agree in distribution.
"""
from __future__ import annotations

import json
import math
import pathlib
import zlib

import numpy as np

_CFG = pathlib.Path(__file__).resolve().parent.parent / "config"
_TABLE = None
SKIP_CLASSES = {"cash_and_t_bills", "annuity"}
STOCK_CLASS = "individual_stock"


def table():
    """the layer's tables; {"missing": reason} when config/fund_layer.json cannot be read (the layer then switches itself off, flagged)"""
    global _TABLE
    if _TABLE is None:
        try:
            fl = json.loads((_CFG / "fund_layer.json").read_text(encoding="utf-8"))
            cal = json.loads((_CFG / "calibration.json").read_text(encoding="utf-8"))
            _TABLE = {"funds": fl["table"], "fallback": fl["fallback"], "cash_class": fl["cash_class"], "stocks": cal["single_stock"]["table"],
                      "stock_fallback": cal["single_stock"]["fallback"], "representatives": fl.get("representatives", {}), "sha256": fl["meta"]["sha256"]}
        except (OSError, ValueError, KeyError) as e:
            _TABLE = {"missing": "%s: %s" % (type(e).__name__, str(e)[:160])}
    return _TABLE


def params(h):
    """(beta, yearly residual vol, source) for one holding; (None, None, reason) when the layer does not apply."""
    cls, tk = h["cls"], h.get("ticker")
    if cls in SKIP_CLASSES:
        return None, None, "class not layered"
    T = table()
    if "missing" in T:
        return None, None, "fund layer off: " + T["missing"]
    if cls == STOCK_CLASS:
        b, s = T["stocks"].get(tk) or [T["stock_fallback"]["beta"], T["stock_fallback"]["shock_vol_yearly"]]
        return float(b), float(s) * 1.2, ("stock table" if tk in T["stocks"] else "stock fallback")      # widen 1.2 = assumption L-33 of the path generator
    row = (T["funds"].get(tk) or {}).get(cls)
    if row:
        return float(row[0]), float(row[1]), "measured"
    fb = T["fallback"].get(cls)
    if fb is None:
        return None, None, "no class fallback"
    return 1.0, float(fb["resid_vol"]), "class fallback"


class PathShocks:
    """The shock streams of one path. step = months since the first projected month."""

    def __init__(self, scen, path, years):
        self.random = scen.get("seed") is not None                     # a fixed-rate (hand-checkable) set has no seed: no own-risk shocks there, beta only
        self.seed = int(scen.get("seed") or 0)
        self.gpath = int(scen.get("first_path", 0)) + int(path)
        self.n = 12 * int(years)
        self.cache = {}

    def z(self, key, step, months=1):
        if not self.random:
            return 0.0
        arr = self.cache.get(key)
        if arr is None:
            k = zlib.crc32(str(key).encode())
            rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=self.seed, spawn_key=(7, self.gpath, k))))
            arr = self.cache[key] = rng.standard_normal(self.n)
        if step + months > len(arr):                                   # a longer run than announced: extend the SAME stream (the first months never change)
            k = zlib.crc32(str(key).encode())
            rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=self.seed, spawn_key=(7, self.gpath, k))))
            arr = self.cache[key] = rng.standard_normal(max(2 * len(arr), step + months))
        if months == 1:
            return float(arr[step])
        return float(arr[step:step + months].sum() / math.sqrt(months))


def holding_return(h, r_class, returns, cash_class, shocks, step, frac):
    """The holding's real return for one period (frac 1/12 = a month at month index step; 1.0 = a year starting at step)."""
    beta, vol, _src = params(h)
    if beta is None or shocks is None or cash_class not in returns:
        return r_class
    key = h.get("product_key") or h.get("ticker") or ("holding:%s" % h["id"])       #: product identity, so an unchanged fund is paired across portfolios
    months = 12 if frac == 1.0 else 1
    r = r_class + (beta - 1.0) * (r_class - returns[cash_class]) + vol * math.sqrt(months / 12.0) * shocks.z(key, step, months)
    return max(r, -0.99)
