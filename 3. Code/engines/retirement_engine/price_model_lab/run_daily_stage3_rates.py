"""Stage 3, rates on DAILY data: yield-curve factors and other candidates for the yield (the driver of bond, TIPS and cash returns) and for
deposit rates. Run from the project folder:   python -I price_model_lab/run_daily_stage3_rates.py   (writes RESULTS_DAILY_STAGE3_RATES.md)

Targets: the change of the 13-week bill rate, the 10-year Treasury yield and the 10-year real yield over 1 day and over 21 days (about a month),
and the change of two FDIC deposit rates at their own dates. Each model keeps its own mean (L-23). Models:
  random_walk, rw_t (Student-t shape)        no change expected
  vasicek, cir, rw_level_vol                 mean reversion; swing proportional to sqrt(level); swing = c*level^g   (stage 2b)
  zlb_regime                                 two swing sizes: level below 0.25% (zero-bound state) and above (L-44)
  dns_direct                                 regression of the future change on the three Nelson-Siegel factors (level, slope, curvature) of the
                                             current curve (Diebold-Li idea, decay 0.0609 per month, direct forecast rather than factor AR)
  term_spread                                regression on the single slope (10-year minus 3-month; real: 10-year minus 5-year)
  rw_garch_t (1-day only)                    GARCH(1,1) swing with Student-t shocks on the daily change
  deposits only: partial_adjust (symmetric) and asym_adjust (separate speeds when the bill rate is above or below the deposit rate)
Newey-West lags: 21 for 1-day targets, 42 for 21-day targets (overlapping), 4 for deposits (L-35)."""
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
import run_stage2b as M  # noqa: E402  (fit_levelvol, FLOOR, SERIES)
import strategies as S  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
T0, REFIT, ZLB, LAMBDA_DL = 1260, 126, 0.25, 0.0609
NOM = [("par_1mo", 1), ("par_3mo", 3), ("par_6mo", 6), ("par_1yr", 12), ("par_2yr", 24), ("par_3yr", 36), ("par_5yr", 60),
       ("par_7yr", 84), ("par_10yr", 120), ("par_20yr", 240), ("par_30yr", 360)]
REAL = [("real_5yr", 60), ("real_7yr", 84), ("real_10yr", 120), ("real_20yr", 240), ("real_30yr", 360)]
NU = (3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 15.0, 30.0)


def series(folder, sid):
    out = {}
    with open(DATA / folder / "series.csv", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["series_id"] == sid and r["value"] not in ("", None):
                out[r["date"][:10]] = float(r["value"])
    return out


def loadings(mats):
    t = np.array(mats, dtype=float)
    a = LAMBDA_DL * t
    f2 = (1 - np.exp(-a)) / a
    return np.column_stack([np.ones_like(t), f2, f2 - np.exp(-a)])


def curve_matrix(folder, prefix, spec):
    ser = {m: series(folder, f"{prefix}:{m}_pct") for m, _ in spec}
    days = sorted(set.intersection(*(set(v) for v in ser.values())))
    days = [d for d in days if d >= "2016-11-10"]
    Y = np.array([[ser[m][d] for m, _ in spec] for d in days])
    L = loadings([k for _, k in spec])
    F = Y @ L @ np.linalg.inv(L.T @ L)          # least-squares factors, one row per day
    return days, Y, F


def t_nll(z, nu):
    s = math.sqrt((nu - 2) / nu)
    c = math.lgamma((nu + 1) / 2) - math.lgamma(nu / 2) - 0.5 * math.log(nu * math.pi)
    return -float(np.sum(c - (nu + 1) / 2 * np.log1p((z / s) ** 2 / nu) - math.log(s)))


def fit_models(dy, X, names, lag_level):
    """Fit on training arrays: dy (targets), X (predictor columns: level, dns1..3, slope, bill_gap), return {name: predict(x_row)->(mean, sd, nu)}."""
    n = len(dy)
    sd0 = float(np.std(dy, ddof=1))
    nu = min(NU, key=lambda v: t_nll((dy - dy.mean() * 0) / sd0, v))
    out = {}
    out["random_walk"] = lambda x: (0.0, sd0, None)
    out["rw_t"] = lambda x: (0.0, sd0, nu)
    ones = np.ones(n)
    lvl = X[:, 0]
    A = np.column_stack([ones, lvl])
    b = np.linalg.lstsq(A, dy, rcond=None)[0]
    sv = float(np.std(dy - A @ b, ddof=2))
    out["vasicek"] = lambda x, b=b, sv=sv: (b[0] + b[1] * x[0], sv, None)
    w = 1 / np.sqrt(np.maximum(lvl, M.FLOOR))
    b2 = np.linalg.lstsq(A * w[:, None], dy * w, rcond=None)[0]
    sc = float(np.std((dy - A @ b2) * w, ddof=2))
    out["cir"] = lambda x, b2=b2, sc=sc: (b2[0] + b2[1] * x[0], sc * math.sqrt(max(x[0], M.FLOOR)), None)
    c, g = M.fit_levelvol(dy, lvl)
    out["rw_level_vol"] = lambda x, c=c, g=g: (0.0, c * max(x[0], M.FLOOR) ** g, None)
    lo = lvl < ZLB
    s_lo = float(np.std(dy[lo], ddof=1)) if lo.sum() > 30 else sd0
    s_hi = float(np.std(dy[~lo], ddof=1)) if (~lo).sum() > 30 else sd0
    out["zlb_regime"] = lambda x, s_lo=s_lo, s_hi=s_hi: (0.0, s_lo if x[0] < ZLB else s_hi, None)
    if "dns_direct" in names:
        B = np.column_stack([ones, X[:, 1:4]])
        bd = np.linalg.lstsq(B, dy, rcond=None)[0]
        sdn = float(np.std(dy - B @ bd, ddof=4))
        out["dns_direct"] = lambda x, bd=bd, sdn=sdn: (bd[0] + bd[1:] @ x[1:4], sdn, None)
        C = np.column_stack([ones, X[:, 4]])
        bs = np.linalg.lstsq(C, dy, rcond=None)[0]
        ss = float(np.std(dy - C @ bs, ddof=2))
        out["term_spread"] = lambda x, bs=bs, ss=ss: (bs[0] + bs[1] * x[4], ss, None)
    if "partial_adjust" in names:
        gap = X[:, 5]
        k = float(np.dot(gap, dy) / max(np.dot(gap, gap), 1e-12))
        sp = float(np.std(dy - k * gap, ddof=1))
        out["partial_adjust"] = lambda x, k=k, sp=sp: (k * x[5], sp, None)
        U = np.column_stack([np.maximum(gap, 0), np.minimum(gap, 0)])
        kk = np.linalg.lstsq(U, dy, rcond=None)[0]
        sa = float(np.std(dy - U @ kk, ddof=2))
        out["asym_adjust"] = lambda x, kk=kk, sa=sa: (kk[0] * max(x[5], 0) + kk[1] * min(x[5], 0), sa, None)
    return out


def score_target(args):
    """args: label, y (levels), dns factors F or None, slope or None, bill (levels) or None, h, t0, refit, hac, with_garch, deposit"""
    label, y, F, slope, bill, h, t0, refit, hac, with_garch, deposit = args
    n = len(y)
    dy = y[h:] - y[:-h]                       # dy[t] = y[t+h] - y[t]
    m = len(dy)
    gap = (bill - y) if bill is not None else np.zeros(n)
    X = np.column_stack([y, F if F is not None else np.zeros((n, 3)), slope if slope is not None else np.zeros(n), gap])
    names = ["random_walk", "rw_t", "vasicek", "cir", "rw_level_vol", "zlb_regime"]
    if deposit:
        names += ["partial_adjust", "asym_adjust"]
    else:
        names += ["dns_direct", "term_spread"]
    sc = {k: [] for k in names + (["rw_garch_t"] if with_garch else [])}
    mods = None
    for t in range(t0, m):
        if mods is None or (t - t0) % refit == 0:
            tr = t - h + 1                    # targets known at time t: dy[0.. t-h]
            mods = fit_models(dy[:tr], X[:tr], names, None)
            if with_garch:
                g = S.GarchT()
                gp = g.fit(dy[:tr], 0.0)
        for k in names:
            mean, sd, nu = mods[k](X[t])
            sc[k].append(float(stats.t.logpdf(dy[t], nu, mean, sd * math.sqrt((nu - 2) / nu)) if nu else stats.norm.logpdf(dy[t], mean, sd)))
        if with_garch:
            sc["rw_garch_t"].append(float(g.predict(gp, dy[:t], 0.0).logpdf(dy[t])))
    ls = {k: np.array(v) for k, v in sc.items()}
    best = max(ls, key=lambda k: ls[k].mean())
    rows = []
    for k, v in ls.items():
        d = ls[best] - v
        t_ = 0.0 if k == best else float(d.mean() / S.hac_se(d, hac))
        rows.append({"strategy": k, "mean_logscore": float(v.mean()), "gap_to_best": float(d.mean()), "t_vs_best": t_, "retained": t_ <= 2.0})
    return label, best, rows, len(ls[best]), hac


def md(rows):
    L = ["| Strategy | Mean log score | Gap to best | t vs best | Retained |", "|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: -r["mean_logscore"]):
        L.append(f"| {r['strategy']} | {r['mean_logscore']:.3f} | {r['gap_to_best']:.3f} | {r['t_vs_best']:.2f} | {'yes' if r['retained'] else 'no'} |")
    return L


def main():
    nd, ny, Fn = curve_matrix("03_Bonds_and_nominal_Treasuries", "treasury_par_yield_curve", NOM)
    rd, ry, Fr = curve_matrix("04_TIPS", "treasury_real_yield_curve", REAL)
    bill = series("05_Cash_and_T-bills", "treasury_bill_rates:bill_13wk_coupon_equiv_pct")
    days = sorted(set(nd) & set(rd) & set(bill))
    ni, ri = [nd.index(d) for d in days], [rd.index(d) for d in days]
    y_bill = np.array([bill[d] for d in days])
    y10, yr10 = ny[ni][:, NOM.index(("par_10yr", 120))], ry[ri][:, REAL.index(("real_10yr", 120))]
    Fn, Fr = Fn[ni], Fr[ri]
    slope_n = y10 - ny[ni][:, NOM.index(("par_3mo", 3))]
    slope_r = yr10 - ry[ri][:, REAL.index(("real_5yr", 60))]
    jobs = []
    for h in (1, 21):
        hac = 21 if h == 1 else 42
        jobs += [(f"bill_13wk, {h}-day change", y_bill, Fn, slope_n, None, h, T0, REFIT, hac, h == 1, False),
                 (f"treasury_10y, {h}-day change", y10, Fn, slope_n, None, h, T0, REFIT, hac, h == 1, False),
                 (f"real_10y, {h}-day change", yr10, Fr, slope_r, None, h, T0, REFIT, hac, h == 1, False)]
    for name in ("deposit_savings", "deposit_cd_12m"):
        ser = series(*M.SERIES[name])
        dd_ = sorted(ser)
        yy = np.array([ser[d] for d in dd_])
        bb = np.array([bill[days[max(bisect.bisect_right(days, d) - 1, 0)]] for d in dd_])   # latest bill rate on or before the deposit date
        jobs.append((f"{name} (own dates)", yy, None, None, bb, 1, len(yy) // 2, 10, 4, False, True))
    with ProcessPoolExecutor(max_workers=4) as ex:
        res = list(ex.map(score_target, jobs))
    L = ["# Stage 3 results (daily): rates and yield-curve factors", "",
         f"{len(days)} common days ({days[0]} to {days[-1]}) for the curves. Each model keeps its own mean (L-23). `dns_direct` regresses the future change on the three "
         "Nelson-Siegel factors of the current curve; `term_spread` on the slope. Newey-West lags 21 (1-day), 42 (21-day, overlapping), 4 (deposits). "
         "Retained = t <= 2 against the best.", ""]
    for label, best, rows, n, hac in res:
        L += [f"## {label}", f"{n} scored, Newey-West lags {hac}, best = **{best}**", ""] + md(rows) + [""]
        print(label, best, [r["strategy"] for r in rows if r["retained"]], flush=True)
    (HERE / "RESULTS_DAILY_STAGE3_RATES.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
