"""Stage 2a: correlation strategies, balanced-fund composition, crisis co-movement. Run from the project folder:
    python -I price_model_lab/run_stage2a.py        (writes price_model_lab/RESULTS_STAGE2A.md)"""
import math
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from retirement import price_data as pdm  # noqa: E402
import covariance as C  # noqa: E402

T0, REFIT = 60, 3                                     # same as stage 1 (L-6)
CORE = ["us_large_cap", "international_equity", "bonds_nominal", "gold_and_commodities", "real_estate_listed"]


def table(rows):
    L = ["| Strategy | Mean log score | Gap to best | t vs best | Retained |", "|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: -r["mean_logscore"]):
        L.append(f"| {r['strategy']} | {r['mean_logscore']:.2f} | {r['gap_to_best']:.2f} | {r['t_vs_best']:.2f} | "
                 f"{'yes' if r['retained'] else 'no'} |")
    return L


def composition(logx):
    """Balanced fund (VBIAX) against VOO and BND: direct normal, fixed 60/40, estimated weights."""
    y, A = logx["balanced_target_date"], np.column_stack([logx["us_large_cap"], logx["bonds_nominal"]])
    n, out = len(y), {"direct_normal": [], "fixed_60_40": [], "estimated_weights": []}
    w_hist = []
    for t in range(T0, n):
        hy, hA = y[:t], A[:t]
        mu_y, mu_A = hy.mean(), hA.mean(axis=0)
        r = y[t] - mu_y
        sd = hy.std(ddof=1)
        out["direct_normal"].append(-0.5 * (math.log(2 * math.pi * sd * sd) + r * r / (sd * sd)))
        S2 = np.cov(hA, rowvar=False)
        for key, w, extra in (("fixed_60_40", np.array([0.6, 0.4]), 0.0),
                              ("estimated_weights", None, None)):
            if w is None:
                X = np.column_stack([np.ones(t), hA])
                beta = np.linalg.lstsq(X, hy, rcond=None)[0]
                w = beta[1:]
                w_hist.append(w)
                extra = float(np.var(hy - X @ beta, ddof=3))
            else:
                extra = 0.0
            v = float(w @ S2 @ w) + extra
            rr = y[t] - mu_y
            out[key].append(-0.5 * (math.log(2 * math.pi * v) + rr * rr / v))
    return out, np.array(w_hist)


def main():
    res, _, _ = pdm.class_real_returns(ROOT / "inputs" / "ASSET_DATA_V2")
    classes = list(res)
    months = sorted(set.intersection(*(set(res[c]) for c in classes)))
    logx = {c: np.log1p(np.array([res[c][m] for m in months])) for c in classes}
    X = np.column_stack([logx[c] for c in classes])
    L = ["# Stage 2a results: how the classes move together", "",
         f"{len(months)} common months ({months[0]} to {months[-1]}), {len(months) - T0} scored, expanding window, refit every {REFIT}. "
         "Gaussian multivariate score on next month's real log returns, same running-mean location for every strategy (L-5). "
         "Strategies are described in `covariance.py`. Retained = t <= 2 against the best (L-8).", ""]
    for label, cols in (("All 11 classes", classes), ("Core 5 (US large, international, bonds, gold, listed real estate)", CORE)):
        idx = [classes.index(c) for c in cols]
        sc = C.walk_forward_cov(X[:, idx], T0, REFIT)
        best, rows = C.summarize_cov(sc)
        L += [f"## {label}", f"best = **{best}**", ""] + table(rows) + [""]
        print(label, "best", best, [r["strategy"] for r in rows if r["retained"]], flush=True)
        if len(idx) == len(classes):
            dcc_gap = {r["strategy"]: r["gap_to_best"] for r in rows}
    # average correlation inside the shrunk matrix, for information
    Z = (X - X.mean(0)) / X.std(0, ddof=1)
    R, k = C.shrunk_corr(Z)
    p = len(classes)
    L += ["## Correlation shrinkage on the full sample", f"Average pairwise correlation {(np.corrcoef(Z, rowvar=False).sum() - p) / (p * (p - 1)):.2f}; "
          f"shrinkage intensity toward the constant correlation {k:.2f} (L-22).", ""]
    # crisis co-movement: months when US large caps are in their worst tenth
    big = classes.index("us_large_cap")
    worst = np.argsort(X[:, big])[: max(len(months) // 10, 5)]
    rest = np.setdiff1d(np.arange(len(months)), worst)
    off = lambda M: (np.corrcoef(M, rowvar=False).sum() - p) / (p * (p - 1))
    eq = [classes.index(c) for c in ("us_growth_nasdaq", "us_total_mid_small", "international_equity", "real_estate_listed", "balanced_target_date")]
    L += ["## Co-movement in bad US share months (description only, too few months to build a rule on)",
          f"Worst {len(worst)} months of `us_large_cap` against the other {len(rest)}. Average pairwise correlation across all 11 classes: "
          f"worst months {off(X[worst]):.2f}, other months {off(X[rest]):.2f}. "
          f"Average return of the share-like classes in the worst months: {np.mean(X[worst][:, eq]):+.1%} a month; "
          f"bonds {X[worst][:, classes.index('bonds_nominal')].mean():+.1%}, gold {X[worst][:, classes.index('gold_and_commodities')].mean():+.1%}, "
          f"cash {X[worst][:, classes.index('cash_and_t_bills')].mean():+.1%}.", ""]
    # balanced fund composition
    comp, W = composition(logx)
    ls = {k: np.array(v) for k, v in comp.items()}
    best = max(ls, key=lambda k: ls[k].mean())
    rows = []
    for k, v in ls.items():
        d = ls[best] - v
        rows.append({"strategy": k, "mean_logscore": v.mean(), "gap_to_best": d.mean(),
                     "t_vs_best": 0.0 if k == best else d.mean() / (d.std(ddof=1) / math.sqrt(len(v)) + 1e-300), "retained": None})
        rows[-1]["retained"] = rows[-1]["t_vs_best"] <= 2.0
    L += ["## Balanced fund (VBIAX): own series, or built from US large shares (VOO) and bonds (BND)",
          f"Estimated weights, last window: shares {W[-1][0]:.2f}, bonds {W[-1][1]:.2f} (weights are regression slopes, not forced to sum to 1). "
          "The engine assumes 60/40 (RE-36f).", ""] + table(rows) + [""]
    print("balanced best", best, W[-1])
    (HERE / "RESULTS_STAGE2A.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
