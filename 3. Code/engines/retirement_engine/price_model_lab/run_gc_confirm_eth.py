"""Confirmatory test of ONE hypothesis on an independent series (Ether): GARCH-t with a calendar-gap variance multiplier (`garch_gap`) beats plain GARCH-t out of sample.
Run from the folder root:  python -I price_model_lab/run_gc_confirm_eth.py [--data path/to/ASSET_DATA_V2]
Why: on Bitcoin the gap model was the only candidate of the family that came close (log-score gain +0.0093 nats/day, one-sided HAC p about 0.04 unadjusted) but it failed the Holm
correction across five candidates (Holm p 0.19). A near miss is settled by a single pre-specified test on an independent series, not by re-reading the same data.
Pre-specified BEFORE running (nothing else is tested here, so no multiple-testing correction applies):
   Ether on the common trading-day calendar (same loader and bad-print rule as every class), rolling window of 1,000 days, first forecast on day 1,000, refit every 20 days, models
   garch (the current crypto model) and garch_gap. CONFIRMED iff all of: (a) one-sided HAC (21 lags) p < 0.05 on the log score, raw AND after the real-time level correction;
   (b) the gain has the same sign in both halves; (c) the mean gain is at least 0.005 nats a day; (d) no failed refits above 5%; (e) the quasi-likelihood gain has the same sign."""
import argparse
import datetime
import os
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy import stats

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import analyze_gc as A  # noqa: E402
import daily_data as dd  # noqa: E402
import gc_models as M  # noqa: E402
import run_gc_forecast as F  # noqa: E402
from retirement import price_data as pdm  # noqa: E402

WIN = 1000


def task(args):
    x, g, t, blk = args
    lo = max(0, t - WIN)
    hist = x[lo:t]
    mu = float(hist.mean())
    e_all = x[lo:t + blk] - mu
    nh = t - lo
    e_hist = e_all[:nh]
    sl = slice(nh, nh + blk)
    g_all = list(g[lo:t + blk]) + [g[t + blk] if t + blk < len(g) else 1]
    out = {"e2": (e_all[sl] ** 2)}
    try:
        p = F.cur_fit("garch", e_hist)
        h = F.cur_var(e_all, p)
        out["garch"] = (h[sl], F.tdens(e_all[sl], h[sl], p["nu"]), p["nu"])
    except Exception:
        out["garch"] = (np.full(blk, np.nan), np.full(blk, np.nan), np.nan)
    try:
        p = M.fit_garch_gap(e_hist, g_all[:nh])
        h = M.var_garch_gap(e_all, g_all, p)
        out["garch_gap"] = (h[sl], F.tdens(e_all[sl], h[sl], p["nu"]), p["nu"], p["th"])
    except Exception:
        out["garch_gap"] = (np.full(blk, np.nan), np.full(blk, np.nan), np.nan, np.nan)
    return t, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "inputs" / "ASSET_DATA_V2"))
    a = ap.parse_args()
    dates, classes, R, rep = dd.class_daily_returns(pathlib.Path(a.data), dict(pdm.REPRESENTATIVES, crypto="ETH"))
    x = np.log1p(R[:, classes.index("crypto")])
    d = [datetime.date.fromisoformat(str(v)[:10]) for v in dates]
    g = np.array([1.0] + [(d[i] - d[i - 1]).days for i in range(1, len(d))])
    tasks, t = [], WIN
    while t < len(x):
        blk = min(20, len(x) - t)
        tasks.append((x, g, t, blk))
        t += blk
    with ProcessPoolExecutor(max_workers=max((os.cpu_count() or 2) - 1, 1)) as ex:
        res = sorted(ex.map(task, tasks, chunksize=1), key=lambda r: r[0])
    D = {"e2": np.concatenate([o["e2"] for _, o in res])}
    for m in ("garch", "garch_gap"):
        D[f"{m}_var"] = np.concatenate([o[m][0] for _, o in res])
        D[f"{m}_ld"] = np.concatenate([o[m][1] for _, o in res])
        D[f"{m}_nu"] = np.concatenate([np.full(len(o["e2"]), o[m][2]) for _, o in res])
    th = np.array([o["garch_gap"][3] for _, o in res])
    l0, q0, lc0, qc0, ok0, f0 = A.series(D, "garch")
    l1, q1, lc1, qc1, ok1, f1 = A.series(D, "garch_gap")
    use = ok0 & ok1
    half = np.where(use)[0]
    h1, h2 = half[:len(half) // 2], half[len(half) // 2:]
    dls, dls_c, dql = (l1 - l0), (lc1 - lc0), (q0 - q1)
    t_raw, g_raw = A.hac_t(dls[use])
    t_cor, g_cor = A.hac_t(dls_c[use])
    t_ql, g_ql = A.hac_t(dql[use])
    p_raw, p_cor = float(1 - stats.norm.cdf(t_raw)), float(1 - stats.norm.cdf(t_cor))
    crit = {"a_p_raw_and_corrected_below_0.05": p_raw < 0.05 and p_cor < 0.05, "b_same_sign_both_halves": bool(dls[h1].mean() > 0 and dls[h2].mean() > 0 and dls_c[h1].mean() > 0 and dls_c[h2].mean() > 0),
            "c_gain_at_least_0.005": g_raw >= 0.005 and g_cor >= 0.005, "d_failed_refits_at_most_5pct": max(f0, f1) <= 0.05, "e_ql_same_sign": g_ql > 0}
    print("Ether, rolling window %d, %d forecast days (%s to %s)" % (WIN, int(use.sum()), dates[WIN], dates[-1]))
    print("log-score gain %+.4f nats/day (t %+.2f, one-sided p %.3f) | level-corrected %+.4f (t %+.2f, p %.3f) | QL gain %+.1f%% (t %+.2f)" % (
        g_raw, t_raw, p_raw, g_cor, t_cor, p_cor, 100 * g_ql / float(np.nanmean(q0[use])), t_ql))
    print("halves (raw): %+.4f / %+.4f | fitted gap multiplier theta: median %.2f (min %.2f, max %.2f); theta = 1 means variance grows with calendar days" % (dls[h1].mean(), dls[h2].mean(), np.nanmedian(th), np.nanmin(th), np.nanmax(th)))
    print("criteria:", crit)
    print("CONFIRMED" if all(crit.values()) else "NOT CONFIRMED")


if __name__ == "__main__":
    main()
