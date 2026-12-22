"""v4 D1 (owner, 14 Nov 2026): the team's CI-relative risk rule (CI and Personas/personas_V2/PARAMETERS.md, 12 Nov).

The CI and every candidate are measured on the same weekly total returns (ASSET_DATA_V2 prices + distributions):
  * hard cap: a candidate whose worst back-test fall exceeds risk.max_tolerable_loss is dropped;
  * direction (risk.change_vs_current), paired bootstrap of the same weeks, interval of vol(candidate) - vol(CI):
      less: passes only if the interval lies wholly below 0;
      same: rejected only if the interval lies wholly above 0;
      more: no direction test.
Statistics and bootstrap settings are the generator's (generator.py risk_stats / direction_test: 52-week annualisation,
1,000 resamples, 95% interval, at least 104 common weeks), so generated PIs and Step 4 apply one rule.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def weekly_total_returns(px: pd.DataFrame, dists: pd.DataFrame, tickers) -> pd.DataFrame:
    """week (W-FRI) x ticker total return: (last close of the week + the week's distributions) / previous close - 1."""
    tickers = sorted(set(tickers))
    p = px[px.product_id.isin(tickers)].copy()
    if p.empty:
        return pd.DataFrame()
    p["week"] = p.date.dt.to_period("W-FRI")
    close = p.sort_values("date").groupby(["week", "product_id"]).close.last().unstack()
    d = dists[dists.product_id.isin(tickers)].copy()
    if len(d):
        d["week"] = pd.to_datetime(d.ex_date).dt.to_period("W-FRI")
        dist = d.groupby(["week", "product_id"]).amount.sum().unstack().reindex(close.index).fillna(0.0)
    else:
        dist = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    dist = dist.reindex(columns=close.columns).fillna(0.0)
    return ((close + dist) / close.shift(1) - 1).iloc[1:]


def portfolio_weekly(positions: pd.Series, wk: pd.DataFrame, proxies: dict, constant: dict, drag: dict | None = None) -> tuple[pd.Series | None, float]:
    """Fixed-weight weekly return of a book {(instrument, bucket): $}. proxies: instrument -> {ticker: weight};
    constant: instrument -> annual rate (annuity crediting). drag: instrument -> annual contract charge taken off its weekly series ( O4: a held variable annuity
    has its funds' history, less its M&E, administration and rider charges / 52). Returns (series over the common weeks, share of value
    measured); instruments with no series are left out and reported through the measured share."""
    val = positions[positions > 0].groupby(level=0).sum()
    tot = float(val.sum())
    if tot <= 0:
        return None, 0.0
    w, const, measured = {}, 0.0, 0.0
    for inst, v in val.items():
        share = v / tot
        if inst in constant:
            const += share * float(constant[inst]) / 52
            measured += share
            continue
        legs = proxies.get(inst, {inst: 1.0})
        if all(t in wk.columns for t in legs):
            for t, f in legs.items():
                w[t] = w.get(t, 0.0) + share * f
            measured += share
            if drag and inst in drag:
                const -= share * float(drag[inst]) / 52
    if not w:
        return None, measured
    df = wk[list(w)].dropna()
    return df.mul(pd.Series(w)).sum(axis=1) / max(measured, 1e-12) + const / max(measured, 1e-12), measured


def annuity_weekly_maps(annuities: dict, proxies: dict, crediting: float) -> tuple[dict, dict]:
    """-> (constant, drag) for the weekly history of the held annuities ( O4 / O5). A variable annuity that has a market row (its funds are in `proxies`) has the funds' weekly history, less its contract
    charges / 52 (`drag`); every other annuity keeps the flat expected return / 52 (`constant`): a fixed contract's crediting rate, an indexed contract's expected credit (a stated limit: its history is flat)."""
    const, drag = {}, {}
    for k, v in (annuities or {}).items():
        v = v or {}
        if k in proxies and v.get("va_contract_charge") is not None:
            drag[k] = float(v["va_contract_charge"])
        else:
            const[k] = v.get("r_expected", crediting)
    return const, drag


def stats(r: pd.Series) -> dict:
    v = (1 + r).cumprod()
    return {"vol": float(r.std() * math.sqrt(52)), "worst_fall": float(-(v / v.cummax() - 1).min()), "weeks": int(len(r))}


def test(ci_r, c_r, direction: str, max_loss: float | None, n_boot=1000, interval=0.95, min_weeks=104, seed=0, min_cap_weeks=52) -> dict:
    """The rule for one candidate. pass=None means not measurable (too few common weeks / no series): flagged, not dropped.
     (OPT-04): with min_cap_weeks <= weeks < min_weeks the direction is still not measured (`direction_measured` False), but a worst fall
    above the loss limit on the weeks that exist fails the book (pass False): a short history no longer skips the client's loss limit."""
    if ci_r is None or c_r is None:
        return {"pass": None, "reason": "no weekly series for the book"}
    df = pd.concat([ci_r.rename("ci"), c_r.rename("c")], axis=1).dropna()
    n = len(df)
    if n < min_weeks:
        short = {"pass": None, "reason": f"only {n} common weeks (< {min_weeks})", "weeks": n, "direction_measured": False}
        if max_loss is not None and n >= min_cap_weeks:
            wf = stats(df.c)["worst_fall"]
            short.update(worst_fall=wf, cap_ok=wf <= float(max_loss))
            if not short["cap_ok"]:
                return {**short, "pass": False, "reason": f"only {n} common weeks (< {min_weeks}): direction not measured, but the worst fall {wf:.1%} > tolerable loss {float(max_loss):.0%}"}
        return short
    sc, sci = stats(df.c), stats(df.ci)
    out = {"weeks": n, "vol": sc["vol"], "vol_ci": sci["vol"], "worst_fall": sc["worst_fall"], "direction": direction,
           "cap_ok": max_loss is None or sc["worst_fall"] <= float(max_loss)}     # v4 S4: the hard cap, reported on its own
    if not out["cap_ok"]:
        return {**out, "pass": False, "reason": f"worst back-test fall {sc['worst_fall']:.1%} > tolerable loss {float(max_loss):.0%}"}
    if direction == "more":
        return {**out, "pass": True, "reason": "more: cap only"}
    a = df[["ci", "c"]].values
    idx = np.random.default_rng(seed).integers(0, n, size=(n_boot, n))
    s = a[idx]
    vd = (s[:, :, 1].std(axis=1, ddof=1) - s[:, :, 0].std(axis=1, ddof=1)) * math.sqrt(52)
    q = (1 - interval) / 2
    lo, hi = float(np.quantile(vd, q)), float(np.quantile(vd, 1 - q))
    out.update(lo=lo, hi=hi)
    if direction == "less":
        ok = hi < 0
        return {**out, "pass": ok, "reason": f"less: vol difference interval [{lo:+.2%}, {hi:+.2%}] " + ("below 0" if ok else "not wholly below 0")}
    ok = not (lo > 0)
    return {**out, "pass": ok, "reason": f"same: vol difference interval [{lo:+.2%}, {hi:+.2%}] " + ("not above 0" if ok else "wholly above 0")}


if __name__ == "__main__":     # self-check on synthetic weekly returns
    rng = np.random.default_rng(1)
    ci = pd.Series(rng.normal(0.001, 0.02, 300))
    calm = ci * 0.5
    wild = ci * 1.8
    assert test(ci, calm, "less", 0.5)["pass"] is True
    assert test(ci, ci, "less", 0.5)["pass"] is False            # the CI itself never "lowers" risk
    assert test(ci, ci, "same", 0.5)["pass"] is True
    assert test(ci, wild, "same", 0.9)["pass"] is False
    assert test(ci, wild, "more", 0.9)["pass"] is True
    assert test(ci, wild, "more", 0.05)["pass"] is False         # cap applies to every direction
    assert test(ci, calm.iloc[:50], "same", 0.5)["pass"] is None  # too few weeks
    crash = pd.Series(np.r_[np.full(10, -0.08), np.zeros(50)])     #  (OPT-04): 60 weeks with a fall of about 57%
    r = test(ci, crash, "same", 0.20)
    assert r["pass"] is False and r["cap_ok"] is False and r["direction_measured"] is False   # short history no longer skips the loss limit
    assert test(ci, crash, "same", 0.90)["pass"] is None             # within the limit: still not measured
    assert test(ci, crash.iloc[:40], "same", 0.20)["pass"] is None  # under min_cap_weeks: not checked (as before)
    r = test(ci, ci, "less", 0.5)
    assert r["pass"] is False and r["cap_ok"] is True            # S4: the CI fails only the direction part
    assert test(ci, ci, "less", 0.01)["cap_ok"] is False
    print("risk_rule self-check: PASS")
