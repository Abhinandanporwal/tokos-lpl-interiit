"""Stage 3, dependence between classes on DAILY data: more candidates. Run from the project folder:
    python -I price_model_lab/run_daily_stage3_cov.py        (writes RESULTS_DAILY_STAGE3_COV.md)
Strategies: sample, ewma97 (the stage 2a winner), ewma98, ewma99, ewma_vol_constcorr (EWMA 0.97 variances with the full-history correlation),
pca2_diag and pca3_diag (principal-component factor covariance plus a diagonal), stress_switch (calm or turbulent covariance chosen by the
market's last 21-day swing), dcc (retained in stage 2a). Same settings as the daily stage 2a (L-34 to L-37)."""
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import covariance as C  # noqa: E402
import daily_data as dd  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
T0, REFIT, HAC, EWMA_INIT = 1260, 126, 21, 60
NAMES = ["sample", "ewma97", "ewma98", "ewma99", "ewma_vol_constcorr", "pca2_diag", "pca3_diag", "stress_switch", "dcc"]
CORE = ["us_large_cap", "international_equity", "bonds_nominal", "gold_and_commodities", "real_estate_listed"]


def run_set(args):
    label, X = args
    return label, C.summarize_cov(C.walk_forward_cov(X, T0, REFIT, NAMES, ewma_init=EWMA_INIT, market_col=0), hac_lags=HAC)


def main():
    dates, classes, R, rep = dd.class_daily_returns(DATA)
    X = np.log1p(R)
    jobs = [("All 11 classes", X), ("Core 5 (US large, international, bonds, gold, listed real estate)", X[:, [classes.index(c) for c in CORE]])]
    with ProcessPoolExecutor(max_workers=2) as ex:
        res = list(ex.map(run_set, jobs))
    L = ["# Stage 3 results (daily): dependence between classes", "",
         f"{len(dates)} daily returns, {len(dates) - T0} scored. Gaussian multivariate score of the next day's log returns, same running-mean location (L-5), Newey-West errors with 21 lags (L-35). "
         "Retained = t <= 2 against the best. `ewma_vol_constcorr`: EWMA 0.97 variances with the full-history correlation; `pca2_diag` and `pca3_diag`: two or three principal "
         "factors plus a diagonal; `stress_switch`: calm or turbulent covariance by the market's last 21-day swing.", ""]
    for label, (best, rows) in res:
        L += [f"## {label}", f"best = **{best}**", "", "| Strategy | Mean log score | Gap to best | t vs best | Retained |", "|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: -r["mean_logscore"]):
            L.append(f"| {r['strategy']} | {r['mean_logscore']:.2f} | {r['gap_to_best']:.2f} | {r['t_vs_best']:.2f} | {'yes' if r['retained'] else 'no'} |")
        L.append("")
        print(label, best, [r["strategy"] for r in rows if r["retained"]], flush=True)
    (HERE / "RESULTS_DAILY_STAGE3_COV.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
