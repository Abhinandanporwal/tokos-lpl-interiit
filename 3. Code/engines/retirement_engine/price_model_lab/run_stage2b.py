"""Stage 2b: yield-based ideas for bonds, TIPS, cash and bank deposits. Run from the project folder:
    python -I price_model_lab/run_stage2b.py        (writes price_model_lab/RESULTS_STAGE2B.md)

Part 1 (returns, same location for every strategy, L-5): does letting next month's swing depend on the yield LEVEL
        (Chan-Karolyi-Longstaff-Sanders 1992 idea: sd = c * yield^g) beat a constant swing and GARCH on the class return?
Part 2 (the rate itself, L-23): next month's change of the rate under a random walk, a mean-reverting rate (Vasicek-type),
        a mean-reverting rate with swing proportional to the level (CIR-type), a level-dependent swing, and, for deposit
        rates, partial adjustment toward the Treasury bill rate (sticky deposit rates, Driscoll-Judson idea).
        Here the mean IS the dynamics, so each model keeps its own mean."""
import csv
import math
import pathlib
import sys

import numpy as np
from scipy import optimize, stats

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from retirement import price_data as pdm  # noqa: E402
import strategies as S  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
T0, REFIT = 60, 3
FLOOR = 0.05  # yields in percent; a level below 0.05 is treated as 0.05 in level-dependent swings (L-24)
SERIES = {  # name -> (folder, series id)
    "treasury_10y": ("03_Bonds_and_nominal_Treasuries", "treasury_par_yield_curve:par_10yr_pct"),
    "real_10y": ("04_TIPS", "treasury_real_yield_curve:real_10yr_pct"),
    "bill_13wk": ("05_Cash_and_T-bills", "treasury_bill_rates:bill_13wk_coupon_equiv_pct"),
    "deposit_savings": ("05_Cash_and_T-bills", "Savings | National Rate"),
    "deposit_cd_12m": ("05_Cash_and_T-bills", "12 month CD <100M | National Rate"),
}


def month_end(folder, sid):
    last = {}
    with open(DATA / folder / "series.csv", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["series_id"] == sid and r["value"] not in ("", None):
                last[r["date"][:7]] = float(r["value"])  # rows are date-ordered; last one of the month wins
    return last


def lv_nll(p, e, y):
    c, g = p
    sd = c * np.maximum(y, FLOOR) ** g
    return float(np.sum(0.5 * np.log(2 * np.pi * sd * sd) + 0.5 * (e / sd) ** 2))


def fit_levelvol(e, y):
    s0 = float(np.std(e, ddof=1))
    r = optimize.minimize(lv_nll, [s0, 0.0], args=(e, y), method="L-BFGS-B", bounds=[(1e-6, None), (-1.5, 2.0)])
    return r.x


def part1(res, yld):
    """Returns-side comparison on bonds_nominal, tips, cash_and_t_bills."""
    out = {}
    for cls, key in (("bonds_nominal", "treasury_10y"), ("tips", "real_10y"), ("cash_and_t_bills", "bill_13wk")):
        months = sorted(res[cls])
        x = np.log1p(np.array([res[cls][m] for m in months]))
        y = np.array([yld[key][pdm.prev_month(m)] for m in months])  # yield known at the start of the month
        wf = S.walk_forward(x, ["normal", "garch11_t", "ar1_normal"], T0, REFIT)
        ls, pit, gam = [], [], None
        for t in range(T0, len(x)):
            hist, mu = x[:t], x[:t].mean()
            if (t - T0) % REFIT == 0 or gam is None:
                gam = fit_levelvol(hist - mu, y[:t])
            sd = gam[0] * max(y[t], FLOOR) ** gam[1]
            ls.append(float(stats.norm.logpdf(x[t], mu, sd)))
            pit.append(float(stats.norm.cdf(x[t], mu, sd)))
        wf["level_vol"] = {"ls": ls, "pit": pit, "failed": 0}
        best, rows = S.summarize(wf)
        out[cls] = (key, best, rows, gam)
    return out


def rate_models(dy, y, bill, hist_n):
    """Fit on the first hist_n points; return {name: (mean_fn(y, bill), sd_fn(y))} for the next step."""
    d, l, b = dy[:hist_n], y[:hist_n], bill[:hist_n]
    m = {}
    s = float(np.std(d, ddof=1))
    m["random_walk"] = (lambda yy, bb: 0.0, lambda yy: s)
    X = np.column_stack([np.ones(hist_n), l])
    beta = np.linalg.lstsq(X, d, rcond=None)[0]
    sv = float(np.std(d - X @ beta, ddof=2))
    m["vasicek"] = (lambda yy, bb, beta=beta: beta[0] + beta[1] * yy, lambda yy, sv=sv: sv)
    w = 1 / np.sqrt(np.maximum(l, FLOOR))
    beta2 = np.linalg.lstsq(X * w[:, None], d * w, rcond=None)[0]
    sc = float(np.std((d - X @ beta2) * w, ddof=2))
    m["cir"] = (lambda yy, bb, beta2=beta2: beta2[0] + beta2[1] * yy, lambda yy, sc=sc: sc * math.sqrt(max(yy, FLOOR)))
    c, g = fit_levelvol(d, l)
    m["rw_level_vol"] = (lambda yy, bb: 0.0, lambda yy, c=c, g=g: c * max(yy, FLOOR) ** g)
    gap = b - l
    k = float(np.dot(gap, d) / max(np.dot(gap, gap), 1e-12))
    sp = float(np.std(d - k * gap, ddof=1))
    m["partial_adjust_to_bill"] = (lambda yy, bb, k=k: k * (bb - yy), lambda yy, sp=sp: sp)
    return m


def part2(yld):
    months = sorted(set(yld["bill_13wk"]) & set(yld["treasury_10y"]) & set(yld["real_10y"]) & set(yld["deposit_savings"]) & set(yld["deposit_cd_12m"]))
    months = [m for m in months if "2016-11" <= m <= "2026-10"]
    out = {}
    for name in ("bill_13wk", "treasury_10y", "real_10y", "deposit_savings", "deposit_cd_12m"):
        y = np.array([yld[name][m] for m in months])
        bill = np.array([yld["bill_13wk"][m] for m in months])
        dy = np.diff(y)
        lag, bl = y[:-1], bill[:-1]
        names = ["random_walk", "vasicek", "cir", "rw_level_vol"] + (["partial_adjust_to_bill"] if name.startswith("deposit") else [])
        sc = {n: [] for n in names}
        for t in range(T0, len(dy)):
            if (t - T0) % REFIT == 0 or t == T0:
                mods = rate_models(dy, lag, bl, t)
            for n in names:
                mean, sd = mods[n]
                sc[n].append(float(stats.norm.logpdf(dy[t], mean(lag[t], bl[t]), sd(lag[t]))))
        ls = {n: np.array(v) for n, v in sc.items()}
        best = max(ls, key=lambda n: ls[n].mean())
        rows = []
        for n in names:
            d = ls[best] - ls[n]
            t_ = 0.0 if n == best else float(d.mean() / (d.std(ddof=1) / math.sqrt(len(d)) + 1e-300))
            rows.append({"strategy": n, "mean_logscore": float(ls[n].mean()), "gap_to_best": float(d.mean()), "t_vs_best": t_, "retained": t_ <= 2.0})
        out[name] = (best, rows, len(ls[best]))
    return out


def md(rows, cols=None):
    L = ["| Strategy | Mean log score | Gap to best | t vs best | Retained |", "|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: -r["mean_logscore"]):
        L.append(f"| {r['strategy']} | {r['mean_logscore']:.3f} | {r['gap_to_best']:.3f} | {r['t_vs_best']:.2f} | {'yes' if r['retained'] else 'no'} |")
    return L


def main():
    res, _, _ = pdm.class_real_returns(DATA)
    yld = {k: month_end(*v) for k, v in SERIES.items()}
    L = ["# Stage 2b results: yield-based ideas for bonds, TIPS, cash and deposits", "",
         "Yields are the last observation of each month (percent). `level_vol`: next month's swing = c x yield^g, fitted on past months (L-24).", ""]
    L += ["## Part 1. Returns: does the swing depend on the yield level? (same location for all strategies, L-5)", ""]
    for cls, (key, best, rows, gam) in part1(res, yld).items():
        L += [f"### {cls} (yield used: `{key}`)", f"best = **{best}**; last fit of the swing exponent g = {gam[1]:.2f} "
              "(0 = constant swing; 1 = swing proportional to the yield)", ""] + md(rows) + [""]
        print(cls, best, flush=True)
    L += ["## Part 2. The rate itself: next month's change (each model keeps its own mean, L-23)", ""]
    for name, (best, rows, n) in part2(yld).items():
        L += [f"### {name}", f"{n} scored months, best = **{best}**", ""] + md(rows) + [""]
        print(name, best, flush=True)
    (HERE / "RESULTS_STAGE2B.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
