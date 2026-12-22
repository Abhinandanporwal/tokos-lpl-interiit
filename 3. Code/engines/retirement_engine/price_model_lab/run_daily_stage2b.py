"""Daily stage 2b: yield-based ideas for bonds, TIPS, cash and deposits on DAILY data. Run from the project folder:
    python -I price_model_lab/run_daily_stage2b.py        (writes RESULTS_DAILY_STAGE2B.md)
Part 1 (returns, same location for all strategies, L-5): does the swing depend on the YIELD LEVEL (sd = c * yield^g)?
Part 2 (the rate itself, each model keeps its own mean, L-23): random walk, mean-reverting (Vasicek-type), swing proportional to
        the square root of the level (CIR-type), level-dependent swing; deposits also partial adjustment to the bill rate.
Treasury and bill yields are daily; FDIC deposit rates are published at their own (less frequent) dates and are scored there."""
import bisect
import csv
import math
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy import stats

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import daily_data as dd  # noqa: E402
import run_stage2b as M  # noqa: E402  (rate_models, fit_levelvol, SERIES)
import strategies as S  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
T0, REFIT, HAC = 1260, 126, 21
PART1 = (("bonds_nominal", "treasury_10y"), ("tips", "real_10y"), ("cash_and_t_bills", "bill_13wk"))


def all_obs(folder, sid):
    out = {}
    with open(DATA / folder / "series.csv", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["series_id"] == sid and r["value"] not in ("", None):
                out[r["date"][:10]] = float(r["value"])
    return dict(sorted(out.items()))


def asof(series_dates, series_vals, d):
    i = bisect.bisect_right(series_dates, d) - 1
    return series_vals[max(i, 0)]


def part1_class(args):
    cls, x, y = args
    lx = np.log1p(x)
    wf = S.walk_forward(lx, ["normal", "garch11_t", "ar1_normal"], T0, REFIT)
    ls, pit, gam = [], [], None
    for t in range(T0, len(lx)):
        hist, mu = lx[:t], lx[:t].mean()
        if (t - T0) % REFIT == 0 or gam is None:
            gam = M.fit_levelvol(hist - mu, y[:t])
        sd = gam[0] * max(y[t], M.FLOOR) ** gam[1]
        ls.append(float(stats.norm.logpdf(lx[t], mu, sd)))
        pit.append(float(stats.norm.cdf(lx[t], mu, sd)))
    wf["level_vol"] = {"ls": ls, "pit": pit, "failed": 0}
    best, rows = S.summarize(wf, hac_lags=HAC, tail_gate=False)
    return cls, best, rows, gam


def score_rate(args):
    name, dy, lag, bl, t0, refit, hac = args
    names = ["random_walk", "vasicek", "cir", "rw_level_vol"] + (["partial_adjust_to_bill"] if name.startswith("deposit") else [])
    sc = {n: [] for n in names}
    for t in range(t0, len(dy)):
        if (t - t0) % refit == 0 or t == t0:
            mods = M.rate_models(dy, lag, bl, t)
        for n in names:
            mean, sd = mods[n]
            sc[n].append(float(stats.norm.logpdf(dy[t], mean(lag[t], bl[t]), sd(lag[t]))))
    ls = {n: np.array(v) for n, v in sc.items()}
    best = max(ls, key=lambda n: ls[n].mean())
    rows = []
    for n in names:
        d = ls[best] - ls[n]
        t_ = 0.0 if n == best else float(d.mean() / S.hac_se(d, hac))
        rows.append({"strategy": n, "mean_logscore": float(ls[n].mean()), "gap_to_best": float(d.mean()), "t_vs_best": t_, "retained": t_ <= 2.0})
    return name, best, rows, len(ls[best]), hac


def md(rows):
    L = ["| Strategy | Mean log score | Gap to best | t vs best | Retained |", "|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: -r["mean_logscore"]):
        L.append(f"| {r['strategy']} | {r['mean_logscore']:.3f} | {r['gap_to_best']:.3f} | {r['t_vs_best']:.2f} | {'yes' if r['retained'] else 'no'} |")
    return L


def main():
    dates, classes, R, rep = dd.class_daily_returns(DATA)
    yl = {k: all_obs(*v) for k, v in M.SERIES.items()}
    yk = {k: (list(v), list(v.values())) for k, v in yl.items()}
    prev = ["2016-11-10"] + dates[:-1]          # yield known at the end of the previous common date
    jobs1 = [(c, R[:, classes.index(c)], np.array([asof(*yk[k], d) for d in prev])) for c, k in PART1]
    jobs2 = []
    for name in ("bill_13wk", "treasury_10y", "real_10y"):
        ds, v = yk[name]
        y = np.array(v)
        bill = np.array([asof(*yk["bill_13wk"], d) for d in ds])
        jobs2.append((name, np.diff(y), y[:-1], bill[:-1], T0, REFIT, HAC))
    for name in ("deposit_savings", "deposit_cd_12m"):
        ds, v = yk[name]
        y = np.array(v)
        bill = np.array([asof(*yk["bill_13wk"], d) for d in ds])
        n = len(y) - 1
        jobs2.append((name, np.diff(y), y[:-1], bill[:-1], n // 2, 10, 4))
    with ProcessPoolExecutor(max_workers=4) as ex:
        f1 = [ex.submit(part1_class, j) for j in jobs1]
        f2 = [ex.submit(score_rate, j) for j in jobs2]
        r1, r2 = [f.result() for f in f1], [f.result() for f in f2]
    L = ["# Daily stage 2b results: yield-based ideas for bonds, TIPS, cash and deposits", "",
         "Yields are percent. `level_vol`: next day's swing = c x yield^g, fitted on past days (L-24). Newey-West standard errors, 21 lags for daily series (L-35).", "",
         "## Part 1. Returns: does the swing depend on the yield level? (same location, L-5)", ""]
    for cls, best, rows, gam in r1:
        L += [f"### {cls}", f"best = **{best}**; last fitted swing exponent g = {gam[1]:.2f} (0 = constant swing, 1 = proportional to the yield)", ""] + md(rows) + [""]
        print(cls, best, flush=True)
    L += ["## Part 2. The rate itself: next change (each model keeps its own mean, L-23)", ""]
    for name, best, rows, n, hac in r2:
        L += [f"### {name}", f"{n} scored changes (Newey-West lags {hac}), best = **{best}**", ""] + md(rows) + [""]
        print(name, best, flush=True)
    (HERE / "RESULTS_DAILY_STAGE2B.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
