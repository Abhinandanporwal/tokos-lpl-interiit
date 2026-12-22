"""Stage 2c: single US stock (Method B and variants), walk-forward on the stocks in ASSET_DATA_V2. Run from the project folder:
    python -I price_model_lab/run_stage2c.py        (writes RESULTS_STAGE2C.md and stock_calibration_lab.csv)

Method B: r_stock = r_class + (beta - 1)(r_class - r_cash) + shock; alpha is never simulated. Here the stock's excess return
is modelled given the market (French mkt_rf and rf, monthly). Strategies share the same location (the stock's running mean
excess return, L-5), so they differ only in the swing they give the stock:
  class_only        the stock moves exactly like the market (today's engine, RE-64)
  method_b          beta^2 * market variance + company-shock variance, both measured on the stock's own past months
  b_shrink_beta     same with beta shrunk one third toward 1
  b_widen_1_2       company shock widened by 1.2 (survivorship hint of the context file)
  b_pooled          every stock gets the cross-sectional median beta and shock size
  b_student_t5      method_b variance with Student-t (5 degrees of freedom) shape
  own_total_normal  the stock's own total swing, no market split (reference)
Sector is NOT used (the sector table is outside ASSET_DATA_V2, lab L-26); a stock with fewer than 36 past months is skipped."""
import csv
import math
import pathlib
import sys

import numpy as np
import pandas as pd
from scipy import stats

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "inputs" / "ASSET_DATA_V2"
T0, MIN_TRAIN, WIDEN = 60, 36, 1.2
FIRST, LAST = "2016-12", "2026-09"  # French factors end 2026-09


def load():
    cat = pd.read_csv(DATA / "PRODUCT_CATALOGUE.csv")
    ok = cat[(cat.domain_folder == "01_Equities_and_indices") & (cat.excluded_product != "yes") & (cat.product_id != "NDX")].product_id
    px = pd.read_csv(DATA / "01_Equities_and_indices/prices.csv", usecols=["product_id", "date", "price_field", "close"])
    px = px[(px.price_field == "close_as_published") & px.product_id.isin(ok) & px.close.notna()]
    px["ym"] = pd.to_datetime(px.date).dt.to_period("M")
    close = px.sort_values("date").groupby(["product_id", "ym"]).close.last().unstack(0)
    dv = pd.read_csv(DATA / "01_Equities_and_indices/distributions.csv", usecols=["product_id", "ex_date", "total_per_share"])
    dv = dv[dv.product_id.isin(ok) & dv.ex_date.notna() & dv.total_per_share.notna()].drop_duplicates(["product_id", "ex_date"])
    dv["ym"] = pd.to_datetime(dv.ex_date).dt.to_period("M")
    div = dv.groupby(["ym", "product_id"]).total_per_share.sum().unstack(1).reindex(close.index).fillna(0.0)
    div = div.reindex(columns=close.columns).fillna(0.0)
    ret = (close + div) / close.shift(1) - 1
    fr = {}
    with open(DATA / "01_Equities_and_indices/series.csv", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["series_id"] in ("ff_3factors_monthly:mkt_rf", "ff_3factors_monthly:rf") and r["value"]:
                fr.setdefault(r["series_id"].split(":")[1], {})[pd.Period(r["date"][:7], "M")] = float(r["value"]) / 100
    idx = pd.period_range(FIRST, LAST, freq="M")
    mkt = np.array([fr["mkt_rf"][m] for m in idx])
    rf = np.array([fr["rf"][m] for m in idx])
    ex = ret.reindex(idx).sub(rf, axis=0)
    # stocks with a single-month jump beyond +-90% are flagged, not dropped
    big = int((ex.abs() > 0.9).sum().sum())
    return ex, mkt, big, len(ok), int(close.shape[1])


def params(xi, xm):
    n = len(xi)
    vm = np.var(xm, ddof=1)
    b = float(np.cov(xi, xm)[0, 1] / vm)
    e = xi - xi.mean() - b * (xm - xm.mean())
    return b, float(np.std(e, ddof=2)), float(np.std(xm, ddof=1)), float(np.std(xi, ddof=1)), float(xi.mean())


def lp_normal(x, mu, v):
    return -0.5 * (math.log(2 * math.pi * v) + (x - mu) ** 2 / v)


def main():
    ex, mkt, big, n_ok, n_px = load()
    X = ex.to_numpy()
    n_months, n_st = X.shape
    names = ["class_only", "method_b", "b_shrink_beta", "b_widen_1_2", "b_pooled", "b_student_t5", "own_total_normal"]
    by_month = {n: [] for n in names}
    pits = {n: [] for n in names}
    cnt = []
    for t in range(T0, n_months):
        rows = {}
        for j in range(n_st):
            xt = X[t, j]
            tr = X[:t, j]
            ok = ~np.isnan(tr)
            if np.isnan(xt) or ok.sum() < MIN_TRAIN:
                continue
            rows[j] = params(tr[ok], mkt[:t][ok]) + (xt,)
        if not rows:
            continue
        b_med = float(np.median([r[0] for r in rows.values()]))
        s_med = float(np.median([r[1] for r in rows.values()]))
        sm = float(np.std(mkt[:t], ddof=1))
        sc = {n: [] for n in names}
        for j, (b, se, sm_i, sd_i, mu, xt) in rows.items():
            sm_i = sm
            v_b = b * b * sm * sm + se * se
            bs = 2 / 3 * b + 1 / 3
            vs = {"class_only": sm * sm, "method_b": v_b, "b_shrink_beta": bs * bs * sm * sm + se * se,
                  "b_widen_1_2": b * b * sm * sm + (WIDEN * se) ** 2, "b_pooled": b_med ** 2 * sm * sm + s_med ** 2,
                  "own_total_normal": sd_i * sd_i}
            for n, v in vs.items():
                sc[n].append(lp_normal(xt, mu, v))
                pits[n].append(float(stats.norm.cdf(xt, mu, math.sqrt(v))))
            scale = math.sqrt(v_b * 3 / 5)
            sc["b_student_t5"].append(float(stats.t.logpdf(xt, 5, mu, scale)))
            pits["b_student_t5"].append(float(stats.t.cdf(xt, 5, mu, scale)))
        for n in names:
            by_month[n].append(float(np.mean(sc[n])))
        cnt.append(len(rows))
    ls = {n: np.array(v) for n, v in by_month.items()}
    best = max(ls, key=lambda n: ls[n].mean())
    m = len(ls[best])
    L = ["# Stage 2c results: a single US stock", "",
         f"{n_px} stocks with prices in the catalogue's equity folder after dropping excluded products and the index; months {FIRST} to {LAST} "
         f"(French factor window); {m} scored months; {int(np.mean(cnt))} stocks scored per month on average (each needs {MIN_TRAIN}+ past months). "
         "Score = mean over stocks of the log density of the stock's next-month excess return, then paired over months (stocks in one month "
         "share the same market shock, so months, not stock-months, are the independent units, L-27). Same location for all strategies (L-5). "
         "**Survivor list**: the 502 stocks are a present-day list; scores and averages are optimistic (context file section 7).", "",
         "| Strategy | Mean log score | Gap to best | t vs best | Months outside 5%-95% band (10% expected) |", "|---|---|---|---|---|"]
    for n in sorted(names, key=lambda n: -ls[n].mean()):
        d = ls[best] - ls[n]
        t_ = 0.0 if n == best else d.mean() / (d.std(ddof=1) / math.sqrt(m))
        p = np.array(pits[n])
        L.append(f"| {n} | {ls[n].mean():.3f} | {d.mean():.3f} | {t_:.2f} | {((p < 0.05) | (p > 0.95)).mean():.1%} |")
    # full-sample calibration (all months, stocks with 36+ months)
    cal = []
    for j, tk in enumerate(ex.columns):
        xi, ok = X[:, j], ~np.isnan(X[:, j])
        if ok.sum() < MIN_TRAIN:
            cal.append((tk, "", "", "", int(ok.sum()), "short_history"))
            continue
        b, se, _, _, _ = params(xi[ok], mkt[ok])
        r = xi[ok] - xi[ok].mean() - b * (mkt[ok] - mkt[ok].mean())
        cal.append((tk, f"{b:.4f}", f"{se * math.sqrt(12):.4f}", f"{float(stats.skew(r)):.3f}", int(ok.sum()), "ok"))
    B = np.array([float(c[1]) for c in cal if c[5] == "ok"])
    SH = np.array([float(c[2]) for c in cal if c[5] == "ok"])
    L += ["", "## Full-sample calibration (compare with the context file's section 6, which used a sector table and a Nov 2016 to Sep 2026 window)", "",
          f"- stocks calibrated: {len(B)}; short history (under {MIN_TRAIN} months): {len(cal) - len(B)}",
          f"- beta: median {np.median(B):.2f}; middle 80% {np.percentile(B, 10):.2f} to {np.percentile(B, 90):.2f} (context file: 1.00; 0.46 to 1.50)",
          f"- company-shock size a year: median {np.median(SH):.1%}; middle 80% {np.percentile(SH, 10):.1%} to {np.percentile(SH, 90):.1%} (context file: 23.6%; 17.4% to 41.1%); market swing {np.std(mkt, ddof=1) * math.sqrt(12):.1%}",
          f"- single-month moves beyond +-90% in the data: {big} (flagged, kept)", ""]
    with open(HERE / "stock_calibration_lab.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ticker", "beta", "shock_vol_yearly", "shock_skew", "months", "flag"])
        w.writerows(cal)
    (HERE / "RESULTS_STAGE2C.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("best", best, "stocks", len(B), "median beta", np.median(B), "median shock", np.median(SH))


if __name__ == "__main__":
    main()
