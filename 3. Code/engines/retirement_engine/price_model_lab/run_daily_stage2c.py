"""Daily stage 2c: single US stock (Method B and variants) on DAILY data. Run from the project folder:
    python -I price_model_lab/run_daily_stage2c.py       (writes RESULTS_DAILY_STAGE2C.md and daily_stock_calibration_lab.csv)

Same strategies as the monthly run (see the header of run_stage2c.py): class_only, method_b, b_shrink_beta, b_widen_1_2, b_pooled,
b_student_t5, own_total_normal, all with the stock's running-mean location (L-5). Market and risk-free: Kenneth French daily factors
(`ff_3factors_daily`, percent). Parameters are refit every 21 trading days from all earlier days; every day is scored. A stock is
scored once it has 756 past days (3 years). No sector table is used (L-26). Newey-West standard errors with 21 lags (L-35)."""
import csv
import math
import pathlib
import sys

import numpy as np
import pandas as pd
from scipy import stats

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import strategies as S  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
T0, MIN_TRAIN, REFIT, HAC, WIDEN, ANN = 1260, 756, 21, 21, 1.2, 252
FIRST, LAST = "2016-11-10", "2026-10-30"


def load():
    cat = pd.read_csv(DATA / "PRODUCT_CATALOGUE.csv")
    ok = cat[(cat.domain_folder == "01_Equities_and_indices") & (cat.excluded_product != "yes") & (cat.product_id != "NDX")].product_id
    fr = {}
    with open(DATA / "01_Equities_and_indices/series.csv", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["series_id"] in ("ff_3factors_daily:mkt_rf", "ff_3factors_daily:rf") and r["value"]:
                fr.setdefault(r["series_id"].split(":")[1], {})[r["date"][:10]] = float(r["value"]) / 100
    days = [d for d in sorted(set(fr["mkt_rf"]) & set(fr["rf"])) if FIRST <= d <= LAST]
    mkt, rf = np.array([fr["mkt_rf"][d] for d in days]), np.array([fr["rf"][d] for d in days])
    px = pd.read_csv(DATA / "01_Equities_and_indices/prices.csv", usecols=["product_id", "date", "price_field", "close"])
    px = px[(px.price_field == "close_as_published") & px.product_id.isin(ok) & px.close.notna()].drop_duplicates(["product_id", "date"], keep="last")
    close = px.pivot(index="date", columns="product_id", values="close").reindex(days)
    dv = pd.read_csv(DATA / "01_Equities_and_indices/distributions.csv", usecols=["product_id", "ex_date", "total_per_share"])
    dv = dv[dv.product_id.isin(ok) & dv.ex_date.notna() & dv.total_per_share.notna()].drop_duplicates(["product_id", "ex_date"])
    div = np.zeros(close.shape)
    col = {c: i for i, c in enumerate(close.columns)}
    dd_ = np.array(days)
    for pid, ex, a in zip(dv.product_id, dv.ex_date.str[:10], dv.total_per_share):
        i = int(np.searchsorted(dd_, ex))
        if pid in col and 0 < i < len(days):
            div[i, col[pid]] += a
    c = close.to_numpy()
    ret = (c[1:] + div[1:]) / c[:-1] - 1
    X = ret - rf[1:, None]
    return days[1:], close.columns.to_list(), X, mkt[1:]


def block_params(X, M, t):
    """Per stock from days [0, t): beta, company-shock sd (daily), own total sd, mean, count. NaN-aware closed forms."""
    V = ~np.isnan(X[:t])
    Xz = np.where(V, X[:t], 0.0)
    Mz = M[:t, None] * V
    n = V.sum(0).astype(float)
    sx, sm, sxx, smm, sxm = Xz.sum(0), Mz.sum(0), (Xz ** 2).sum(0), (Mz ** 2).sum(0), (Xz * Mz).sum(0)
    with np.errstate(invalid="ignore", divide="ignore"):
        cxx, cmm, cxm = sxx - sx * sx / n, smm - sm * sm / n, sxm - sx * sm / n
        beta = cxm / cmm
        se = np.sqrt((cxx - 2 * beta * cxm + beta ** 2 * cmm) / (n - 2))
        return beta, se, np.sqrt(cxx / (n - 1)), sx / n, n


def main():
    days, tick, X, M = load()
    nd, ns = X.shape
    names = ["class_only", "method_b", "b_shrink_beta", "b_widen_1_2", "b_pooled", "b_student_t5", "own_total_normal"]
    ls = {n: [] for n in names}
    tail = {n: [] for n in names}
    nst = []
    for t0 in range(T0, nd, REFIT):
        beta, se, sd_i, mu, n = block_params(X, M, t0)
        el = n >= MIN_TRAIN
        sm = float(np.std(M[:t0], ddof=1))
        b_med, s_med = float(np.nanmedian(beta[el])), float(np.nanmedian(se[el]))
        bs = 2 / 3 * beta + 1 / 3
        var = {"class_only": np.full(ns, sm * sm), "method_b": beta ** 2 * sm ** 2 + se ** 2, "b_shrink_beta": bs ** 2 * sm ** 2 + se ** 2,
               "b_widen_1_2": beta ** 2 * sm ** 2 + (WIDEN * se) ** 2, "b_pooled": np.full(ns, b_med ** 2 * sm ** 2 + s_med ** 2),
               "own_total_normal": sd_i ** 2}
        for s in range(t0, min(t0 + REFIT, nd)):
            x = X[s]
            use = el & ~np.isnan(x) & ~np.isnan(beta)
            if use.sum() < 50:
                continue
            xu, mu_u = x[use], mu[use]
            for nm, v in var.items():
                vu = v[use]
                ls[nm].append(float(np.mean(-0.5 * (np.log(2 * np.pi * vu) + (xu - mu_u) ** 2 / vu))))
                p = stats.norm.cdf(xu, mu_u, np.sqrt(vu))
                tail[nm].append(float(np.mean((p < 0.05) | (p > 0.95))))
            sc = np.sqrt(var["method_b"][use] * 3 / 5)
            ls["b_student_t5"].append(float(np.mean(stats.t.logpdf(xu, 5, mu_u, sc))))
            p = stats.t.cdf(xu, 5, mu_u, sc)
            tail["b_student_t5"].append(float(np.mean((p < 0.05) | (p > 0.95))))
            nst.append(int(use.sum()))
    arr = {k: np.array(v) for k, v in ls.items()}
    best = max(arr, key=lambda k: arr[k].mean())
    m = len(arr[best])
    L = ["# Daily stage 2c results: a single US stock", "",
         f"{ns} stocks with prices (excluded products and the index dropped); {len(days)} trading days ({days[0]} to {days[-1]}); {m} scored days after a "
         f"{T0}-day warm-up; about {int(np.mean(nst))} stocks scored per day (each needs {MIN_TRAIN}+ past days). Score = mean over stocks of the log density of the stock's "
         "next-day excess return; parameters refit every 21 days; same location for every strategy (L-5); Newey-West standard errors, 21 lags (L-35). "
         "**Survivor list**: today's stocks only; scores are optimistic (context file section 7).", "",
         "| Strategy | Mean log score | Gap to best | t vs best | Stock-days outside 5%-95% band (10% expected) |", "|---|---|---|---|---|"]
    for k in sorted(names, key=lambda k: -arr[k].mean()):
        d = arr[best] - arr[k]
        t_ = 0.0 if k == best else float(d.mean() / S.hac_se(d, HAC))
        L.append(f"| {k} | {arr[k].mean():.4f} | {d.mean():.4f} | {t_:.2f} | {np.mean(tail[k]):.1%} |")
    beta, se, sd_i, mu, n = block_params(X, M, nd)
    ok = n >= MIN_TRAIN
    B, SH = beta[ok], se[ok] * math.sqrt(ANN)
    L += ["", "## Full-sample calibration (daily data; the monthly run in `monthly/` and the context file used monthly returns)", "",
          f"- stocks calibrated: {int(ok.sum())}; fewer than {MIN_TRAIN} days of history: {int((~ok).sum())}",
          f"- beta: median {np.median(B):.2f}; middle 80% {np.percentile(B, 10):.2f} to {np.percentile(B, 90):.2f} (monthly: 1.00; 0.46 to 1.50)",
          f"- company-shock size a year: median {np.median(SH):.1%}; middle 80% {np.percentile(SH, 10):.1%} to {np.percentile(SH, 90):.1%} (monthly: 23.6%; 17.4% to 41.1%); market swing {np.std(M, ddof=1) * math.sqrt(ANN):.1%}", ""]
    with open(HERE / "daily_stock_calibration_lab.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ticker", "beta", "shock_vol_yearly", "days", "flag"])
        for j, tk in enumerate(tick):
            w.writerow([tk, "" if not ok[j] else f"{beta[j]:.4f}", "" if not ok[j] else f"{se[j] * math.sqrt(ANN):.4f}", int(n[j]), "ok" if ok[j] else "short_history"])
    (HERE / "RESULTS_DAILY_STAGE2C.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("best", best, "stocks", int(ok.sum()), "median beta", np.median(B), "median shock", np.median(SH), flush=True)


if __name__ == "__main__":
    main()
