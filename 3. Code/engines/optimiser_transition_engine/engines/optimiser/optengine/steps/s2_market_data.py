"""Step 2: market data, household-independent (spec section 5), loaded once per Engine.

Prices, distributions, the product master (sleeve, ER, yields; built WITHOUT any household's stated expense ratios, which
step 4 lays over a copy), monthly total returns with jump repair and the agreed splices, the rate series (Treasury, TIPS,
CPI, FDIC national rates) and the reference tables. Ported from v4.3 pipeline.run_pipeline / build_monthly / repair_jumps.
"""
from __future__ import annotations

import pandas as pd

from ..config import get, to_v43_view
from ..contracts import MarketData
from ..data_bundle import PATHS, PKG_PREFIX
from ..lib._paths import ASSET_DOMAINS, REFERENCE_DIR
from ..lib.costs import Costs
from ..lib.io_utils import load_series
from ..lib.synthetic import load_synthetic_data, val
from ..lib.universe import build_master, load_all_distributions, load_all_prices, load_reference, monthly_returns

TREASURY = ["treasury_par_yield_curve:par_3mo_pct", "treasury_par_yield_curve:par_5yr_pct"]
TIPS = ["treasury_real_yield_curve:real_5yr_pct", "breakeven_inflation:T5YIE_pct"]
FDIC_DOMAIN = "05_Cash_and_T-bills"


def repair_jumps(R: pd.DataFrame, master: pd.DataFrame, thr: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    """User decision: a fund month whose return differs from its sleeve's median that month by more than
    `thr` is treated as a price error and replaced by that median (the reversal month is caught the same way)."""
    R = R.copy()
    funds = master[(master.kind == "fund") & (master.sleeve != "")].set_index("instrument").sleeve
    funds = funds[funds.index.isin(R.columns)]
    fixes = []
    for sl, g in funds.groupby(funds):
        cols = list(g.index)
        if len(cols) < 3:
            continue
        med = R[cols].median(axis=1)
        for t in cols:
            dev = (R[t] - med).abs()
            bad = dev[dev > thr].index
            for d in bad:
                fixes.append({"instrument": t, "month": d.strftime("%Y-%m"), "sleeve": sl, "original": R.at[d, t],
                              "sleeve_median": med[d], "repaired_to": med[d]})
                R.at[d, t] = med[d]
    return R, pd.DataFrame(fixes)


def build_monthly(px, dists, master, syn, cfg) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Monthly total returns for every ticker, with the agreed splices and the CI proxies."""
    stock_y = master.loc[master.kind == "stock"].set_index("instrument").dist_yield.to_dict()
    R = monthly_returns(px, dists, cfg["asset_window_start"], cfg["asset_window_end"], stock_y)
    R, fixes = repair_jumps(R, master, cfg["jump_repair_threshold"])
    sp = val(syn, "sgov_history_splice")
    if "SGOV" in R and sp["use"] in R:
        m = R.SGOV.isna() & (R.index <= pd.Timestamp(sp["before"]))
        R.loc[m, "SGOV"] = R.loc[m, sp["use"]]
    ib = val(syn, "ibit_history_splice")
    if ib["fund"] in R and ib["use"] in R:
        first = R[ib["fund"]].first_valid_index()
        m = R.index < first
        R.loc[m, ib["fund"]] = R.loc[m, ib["use"]]
    vf = val(syn, "vfifx_proxy_weights")
    extra = pd.DataFrame({"VFIFX": sum(w * R[k] for k, w in vf.items()),
                          "CASH_SWEEP": R[val(syn, "cash_sweep_proxy")["return_series"]]})
    return pd.concat([R, extra], axis=1).copy(), fixes


def fdic_rates(rd, asset_root) -> dict:
    """Latest FDIC national rates (<100M), as decimals: {"savings": r, "cd": {term_months: r}, "dates": {...}} (D9)."""
    s = rd.csv(asset_root / FDIC_DOMAIN / "series.csv", usecols=["series_id", "date", "value"])
    s = s[s.series_id.str.contains("National Rate", na=False) & ~s.series_id.str.contains("Cap|>=", na=False)]
    last = s.sort_values("date").groupby("series_id").agg(value=("value", "last"), date=("date", "last"))
    cds = {int(k.split()[0]): float(r.value) / 100.0 for k, r in last.iterrows() if " month CD" in k}
    sav = last.loc["Savings | National Rate"] if "Savings | National Rate" in last.index else None
    return {"savings": float(sav.value) / 100.0 if sav is not None else None, "cd": dict(sorted(cds.items())),
            "dates": {k: r.date for k, r in last.iterrows()}}


def load(rd, cfg: dict) -> MarketData:
    view = to_v43_view(cfg)
    asset_root = rd.path(PATHS["asset_root"])
    syn = load_synthetic_data(rd.path(PKG_PREFIX + "synthetic_data.json"), rd)
    syn_extra = load_synthetic_data(rd.path(PKG_PREFIX + "synthetic_extra.json"), rd)
    ref = load_reference(REFERENCE_DIR, asset_root, rd)
    px = load_all_prices(asset_root, rd)
    dists = load_all_distributions(asset_root, rd)
    product_costs = Costs(rd.path(PATHS["cost_data"]), view.get("cost_case", "base"), rd=rd)   # ER display column only
    master = build_master(asset_root, ref, px, dists, {}, {"product": product_costs.prod, "costs": product_costs}, view, rd,
                          target_date_rule=bool(get(cfg, "screening.target_date_rule")))
    monthly, repairs = build_monthly(px, dists, master, syn, view)
    series = {"treasury": load_series(asset_root, ASSET_DOMAINS["series"]["treasury"], TREASURY, rd),
              "tips": load_series(asset_root, ASSET_DOMAINS["series"]["tips"], TIPS, rd),
              "fdic": fdic_rates(rd, asset_root)}
    return MarketData(master=master, prices=px, distributions=dists, monthly=monthly, weekly=None, series=series,
                      repairs=repairs, reference=ref, synthetic={"main": syn, "extra": syn_extra})
