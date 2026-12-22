"""Daily stage 2a: how the classes move together, on DAILY nominal returns. Run from the project folder:
    python -I price_model_lab/run_daily_stage2a.py        (writes RESULTS_DAILY_STAGE2A.md)
Settings: L-34 to L-37. EWMA is run at two decays (0.94, the usual daily choice, and 0.97) so the result does not hang on one value."""
import math
import os
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import covariance as C  # noqa: E402
import daily_data as dd  # noqa: E402
import strategies as S  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
T0, REFIT, HAC, EWMA_INIT = 1260, 126, 21, 60
NAMES = ["sample", "lw_constcorr", "ewma94", "ewma97", "ccc_sample", "ccc_lw", "dcc"]
CORE = ["us_large_cap", "international_equity", "bonds_nominal", "gold_and_commodities", "real_estate_listed"]


def run_set(args):
    label, X = args
    sc = C.walk_forward_cov(X, T0, REFIT, NAMES, ewma_init=EWMA_INIT)
    return label, C.summarize_cov(sc, hac_lags=HAC)


def table(rows):
    L = ["| Strategy | Mean log score | Gap to best | t vs best | Retained |", "|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: -r["mean_logscore"]):
        L.append(f"| {r['strategy']} | {r['mean_logscore']:.2f} | {r['gap_to_best']:.2f} | {r['t_vs_best']:.2f} | {'yes' if r['retained'] else 'no'} |")
    return L


def composition(logx):
    y, A = logx["balanced_target_date"], np.column_stack([logx["us_large_cap"], logx["bonds_nominal"]])
    n, out, W = len(y), {"direct_normal": [], "fixed_60_40": [], "estimated_weights": []}, []
    for t in range(T0, n):
        hy, hA = y[:t], A[:t]
        mu_y, sd = hy.mean(), hy.std(ddof=1)
        r = y[t] - mu_y
        out["direct_normal"].append(-0.5 * (math.log(2 * math.pi * sd * sd) + r * r / (sd * sd)))
        S2 = np.cov(hA, rowvar=False)
        X = np.column_stack([np.ones(t), hA])
        beta = np.linalg.lstsq(X, hy, rcond=None)[0]
        W.append(beta[1:])
        for key, w, extra in (("fixed_60_40", np.array([0.6, 0.4]), 0.0), ("estimated_weights", beta[1:], float(np.var(hy - X @ beta, ddof=3)))):
            v = float(w @ S2 @ w) + extra
            out[key].append(-0.5 * (math.log(2 * math.pi * v) + r * r / v))
    return out, np.array(W)


def main():
    dates, classes, R, rep = dd.class_daily_returns(DATA)
    X = np.log1p(R)
    logx = {c: X[:, j] for j, c in enumerate(classes)}
    jobs = [("All 11 classes", X), ("Core 5 (US large, international, bonds, gold, listed real estate)", X[:, [classes.index(c) for c in CORE]])]
    with ProcessPoolExecutor(max_workers=2) as ex:
        res = list(ex.map(run_set, jobs))
    L = ["# Daily stage 2a results: how the classes move together", "",
         f"{len(dates)} daily returns ({dates[0]} to {dates[-1]}), {len(dates) - T0} scored, refit every {REFIT} days. Gaussian multivariate score of the next day's "
         "log returns, same running-mean location for every strategy (L-5); Newey-West standard errors with 21 lags (L-35). Retained = t <= 2 against the best. "
         "Strategies are described in `covariance.py`; EWMA is run at decay 0.94 and 0.97.", ""]
    for label, (best, rows) in res:
        L += [f"## {label}", f"best = **{best}**", ""] + table(rows) + [""]
        print(label, best, [r["strategy"] for r in rows if r["retained"]], flush=True)
    p = len(classes)
    Z = (X - X.mean(0)) / X.std(0, ddof=1)
    Rs, k = C.shrunk_corr(Z)
    L += ["## Correlation shrinkage on the full sample",
          f"Average pairwise correlation {(np.corrcoef(Z, rowvar=False).sum() - p) / (p * (p - 1)):.2f}; shrinkage intensity toward the constant correlation {k:.3f} (L-22).", ""]
    big = classes.index("us_large_cap")
    worst = np.argsort(X[:, big])[: len(X) // 10]
    rest = np.setdiff1d(np.arange(len(X)), worst)
    off = lambda M: (np.corrcoef(M, rowvar=False).sum() - p) / (p * (p - 1))
    eq = [classes.index(c) for c in ("us_growth_nasdaq", "us_total_mid_small", "international_equity", "real_estate_listed", "balanced_target_date")]
    L += ["## Co-movement on bad US share days (description)",
          f"Worst {len(worst)} days of `us_large_cap` against the other {len(rest)}. Average pairwise correlation across the 11 classes: worst days {off(X[worst]):.2f}, "
          f"other days {off(X[rest]):.2f}. Average daily return on the worst days: share-like classes {np.mean(X[worst][:, eq]):+.2%}, bonds "
          f"{X[worst][:, classes.index('bonds_nominal')].mean():+.2%}, gold {X[worst][:, classes.index('gold_and_commodities')].mean():+.2%}, "
          f"cash {X[worst][:, classes.index('cash_and_t_bills')].mean():+.3%}.", ""]
    comp, W = composition(logx)
    ls = {k_: np.array(v) for k_, v in comp.items()}
    best = max(ls, key=lambda k_: ls[k_].mean())
    rows = []
    for k_, v in ls.items():
        d = ls[best] - v
        t_ = 0.0 if k_ == best else float(d.mean() / S.hac_se(d, HAC))
        rows.append({"strategy": k_, "mean_logscore": v.mean(), "gap_to_best": d.mean(), "t_vs_best": t_, "retained": t_ <= 2.0})
    L += ["## Balanced fund (VBIAX): own series, or built from US large shares (VOO) and bonds (BND)",
          f"Estimated weights, last window: shares {W[-1][0]:.2f}, bonds {W[-1][1]:.2f} (regression slopes, not forced to sum to 1). The engine assumes 60/40 (RE-36f).", ""] + table(rows) + [""]
    (HERE / "RESULTS_DAILY_STAGE2A.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
