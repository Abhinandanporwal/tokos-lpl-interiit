"""Validate the  monthly generator against the real decade (monthly scale first; the yearly scale is the aggregate of the months). Run from the folder root:
    python -I tools/validate_generator.py [--data path/to/ASSET_DATA_V2] [--out docs/GENERATOR_VALIDATION.md]    (needs the real data; the generator itself does not)
A. monthly swing: the real 21-day swing (119 non-overlapping blocks) against the simulated monthly swing,  and the daily model alone (before the adjustment).
B. yearly swing from the aggregated months against the yearly targets and the real nine yearly windows; where the real decade sits among simulated nine-year histories.
C. correlation of monthly returns, real 21-day against simulated ( and the daily model alone).
D. persistence: lag-1 autocorrelation of monthly returns, real against simulated.
E. tails: the extremes of monthly and yearly returns in the simulated paths, next to the real decade's."""
import argparse
import math
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "price_model_lab"))
from retirement import path_generator as G  # noqa: E402
from retirement import price_models  # noqa: E402

PATHS, YEARS, SEED = 1000, 30, 20261120


def main():
    import daily_data as dd
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "inputs" / "ASSET_DATA_V2"))
    ap.add_argument("--out", default="docs/GENERATOR_VALIDATION.md")
    a = ap.parse_args()
    cal = G.load_calibration()
    order, K = cal["classes_order"], len(cal["classes_order"])
    dates, classes, Rr, rep = dd.class_daily_returns(pathlib.Path(a.data))
    X = np.log1p(Rr)[:, [classes.index(c) for c in order]]
    nb = len(X) // 21
    B = X[:nb * 21].reshape(nb, 21, K).sum(axis=1)                         # real 21-day returns
    Y9 = X[:9 * 252].reshape(9, 252, K).sum(axis=1)
    rr = price_models._load("fixed_rates.json")["real_return"]
    scen = G.generate_monthly(YEARS * 12, PATHS, SEED)
    A, cl = G.to_arrays(scen)
    Lr = np.log1p(A["class_return"])
    sim = np.stack([Lr[:, :, cl.index(c)] - math.log(1 + rr[c]) / 12 for c in order], axis=2)      # paths x months x classes, zero-mean shocks
    fast, _ = G.fast_shocks(YEARS * 12, PATHS, SEED)                                                 # months x paths x classes, daily model alone
    fast = fast.transpose(1, 0, 2)
    yadj = G._adjustment(cal)[0]
    madj = G._monthly_adjustment(cal)[0]
    ysim = sim.reshape(PATHS, YEARS, 12, K).sum(axis=2)
    yfast = fast.reshape(PATHS, YEARS, 12, K).sum(axis=2)
    L = ["# Path generator V2 (monthly): validation against the real decade", "",
         f"{PATHS} simulated paths x {YEARS} years of months (seed {SEED}) from `retirement/path_generator.py`, calibration sha256 {cal['meta']['sha256'][:12]}..., monthly adjustment sha256 "
         f"{madj['meta']['sha256'][:12]}.... Real data: `ASSET_DATA_V2`, daily, one fund per class, 2016-11 to 2026-10, aggregated to non-overlapping 21-day blocks (119) and nine 252-day windows. "
         "'Daily model alone' = the same daily models before the monthly adjustment and slow components. Not a forecast.", "",
         "## A. Monthly swing (standard deviation of monthly log returns)", "", "| Class | Real 21-day | Daily model alone | V2 | V2 / real |", "|---|---|---|---|---|"]
    for j, c in enumerate(order):
        L.append(f"| {c} | {B[:, j].std(ddof=1):.2%} | {fast[:, :, j].std():.2%} | {sim[:, :, j].std():.2%} | {sim[:, :, j].std() / B[:, j].std(ddof=1):.2f} |")
    L += ["", "## B. Yearly swing from the aggregated months (log), and where the real decade sits", "",
          "Targets are V1's yearly targets (RE-132). Percentile = share of simulated nine-year histories whose sample swing is below the real decade's (5% to 95% is fine); worst year = lowest yearly log return below its own average.", "",
          "| Class | Real 9 windows | Yearly target | Daily model alone | V2 | Percentile of the real swing | Percentile of the real worst year |", "|---|---|---|---|---|---|---|"]
    n_in = 0
    for j, c in enumerate(order):
        rs = Y9[:, j].std(ddof=1)
        rw = (Y9[:, j] - Y9[:, j].mean()).min()
        nine = ysim[:, :9, j]
        sd9 = nine.std(axis=1, ddof=1)
        w9 = (nine - nine.mean(axis=1, keepdims=True)).min(axis=1)
        p1, p2 = float((sd9 < rs).mean()), float((w9 < rw).mean())
        n_in += int(0.05 <= p1 <= 0.95) + int(0.05 <= p2 <= 0.95)
        L.append(f"| {c} | {rs:.1%} | {yadj['target_sd'][j]:.1%} | {yfast[:, :, j].std():.1%} | {ysim[:, :, j].std():.1%} | {p1:.0%} | {p2:.0%} |")
    L += ["", f"{n_in} of {2 * K} percentile comparisons inside 5% to 95%.", "",
          "## C. Correlation of monthly returns", "", "Real = 21-day blocks. Average over all pairs: real %.2f, daily model alone %.2f, V2 %.2f." % (
              (np.corrcoef(B, rowvar=False).sum() - K) / (K * (K - 1)), (np.corrcoef(fast.reshape(-1, K), rowvar=False).sum() - K) / (K * (K - 1)),
              (np.corrcoef(sim.reshape(-1, K), rowvar=False).sum() - K) / (K * (K - 1))), "",
          "| Pair | Real 21-day | Daily model alone | V2 |", "|---|---|---|---|"]
    ix = {c: order.index(c) for c in order}
    for p, q in (("us_large_cap", "bonds_nominal"), ("us_large_cap", "tips"), ("us_large_cap", "international_equity"), ("us_large_cap", "real_estate_listed"), ("bonds_nominal", "tips"),
                 ("us_large_cap", "gold_and_commodities"), ("us_large_cap", "crypto"), ("bonds_nominal", "cash_and_t_bills")):
        f = lambda M: float(np.corrcoef(M[:, ix[p]], M[:, ix[q]])[0, 1])
        L.append(f"| {p} / {q} | {f(B):.2f} | {f(fast.reshape(-1, K)):.2f} | {f(sim.reshape(-1, K)):.2f} |")
    lag = lambda M: float(np.corrcoef(M[:, 1:].ravel(), M[:, :-1].ravel())[0, 1])
    L += ["", "## D. Month-to-month persistence (lag-1 autocorrelation of monthly returns)", "", "| Class | Real 21-day | Daily model alone | V2 |", "|---|---|---|---|"]
    for j, c in enumerate(order):
        L.append(f"| {c} | {float(np.corrcoef(B[1:, j], B[:-1, j])[0, 1]):+.2f} | {lag(fast[:, :, j]):+.2f} | {lag(sim[:, :, j]):+.2f} |")
    L += ["", "The real equity classes show negative month-to-month autocorrelation (-0.15 to -0.30 on this decade); the generator has none (about zero). Only cash is modelled as persistent.", "",
          "## E. Tails (simulated paths, all months and years)", "", "Return = the class's simple monthly or yearly real return.", "",
          "| Class | Real worst / best 21-day | Simulated worst / best month | Simulated worst / best year | Simulated 99.9th percentile year |", "|---|---|---|---|---|"]
    for j, c in enumerate(order):
        m = np.expm1(Lr[:, :, cl.index(c)])
        yr = np.expm1(sim[:, :, j].reshape(PATHS, YEARS, 12).sum(axis=2) + math.log(1 + rr[c]))
        L.append(f"| {c} | {np.expm1(B[:, j].min()):+.1%} / {np.expm1(B[:, j].max()):+.1%} | {m.min():+.1%} / {m.max():+.1%} | {yr.min():+.1%} / {yr.max():+.1%} | {np.percentile(yr, 99.9):+.1%} |")
    L += ["", "## What this does not show", "- One fund per class, one decade; the generator was fitted on the same days it is compared with (lab L-28).",
          "- Month-to-month mean reversion of equities and any crisis tightening of correlation are not modelled; paths start at long-run volatility."]
    (ROOT / a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
