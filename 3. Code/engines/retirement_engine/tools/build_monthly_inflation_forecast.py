"""Build the MONTHLY US inflation forecast (config/inflation_monthly_forecast.csv + _meta.json) that the  path generator reads, and back-test the method. Run from the folder root:
    python -I tools/build_monthly_inflation_forecast.py [--data path/to/ASSET_DATA_V2] [--long-run-pct 2.40] [--since 1947] [--backtest]
Data: the colleague table in ASSET_DATA_V2 (monthly CPI-U, not seasonally adjusted from 1913 and seasonally adjusted from 1947, last observation September 2026). No external data.

Model (fitted on seasonally adjusted monthly inflation, log change x 1200 = annualised percent), see docs/INFLATION_MONTHLY_STUDY.md:
    inflation_t = mu + slow_t + fast_t,   slow_t = phi_s slow_t-1 + e_t,   fast_t = phi_f fast_t-1 + u_t        (Kalman-filter maximum likelihood; mu, phi_s, phi_f, two variances, a noise term)
Forecast from the last observation T for h = 1, 2,... months:
    SA_T+h = L + (slow_T + (mu - L)) phi_s^h + fast_T phi_f^h
  where slow_T and fast_T are the Kalman-filtered states at T (deviations from the fitted mean mu) and L is the LONG-RUN level the forecast settles at (default 2.40% a year, the Social Security
  Trustees' ultimate CPI-W rise that Path A uses; the data's own mean is the sensitivity). The whole gap between today's level of inflation and L sits in the slow part, so it fades at the slow
  persistence (about 0.65 a year), exactly as in Path A, but month by month and starting from the filtered state of ALL our monthly data, not from one 12-month rate.
Seasonal factors (the not-adjusted minus adjusted month-on-month difference by calendar month, 2010 to the last observation, forced to sum to zero over the year) are stored beside the forecast; the
generator adds them for a not-adjusted (NSA) path (settings.inflation_seasonality).
--backtest: pseudo-out-of-sample from 1990, parameters re-estimated every 5 years on data up to then, filtered states updated every month; compares the model with a random walk on trailing 12-month
inflation, a decay of trailing inflation toward the estimation-sample mean (persistence 0.65, the Path A rule) and the constant mean; writes docs/INFLATION_FORECAST_BACKTEST.md."""
import argparse
import csv
import hashlib
import json
import math
import pathlib
import sys

import numpy as np
from scipy import optimize, stats

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import study_monthly_inflation as S  # noqa: E402

REL = S.REL
LAST_YEAR = 2100


def months_between(a, b):
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:]) - int(a[5:])


def add_months(k, n):
    t = int(k[:4]) * 12 + int(k[5:]) - 1 + n
    return "%04d-%02d" % (t // 12, t % 12 + 1)


def regular(d):
    """Fill single missing months by log-linear interpolation (the October 2025 CPI was not collected). Returns (list of keys, levels, filled keys)."""
    ks = sorted(d)
    keys, vals, filled = [], [], []
    for i, k in enumerate(ks):
        if i:
            gap = months_between(ks[i - 1], k)
            for j in range(1, gap):
                kk = add_months(ks[i - 1], j)
                keys.append(kk)
                vals.append(math.exp(math.log(d[ks[i - 1]]) + (math.log(d[k]) - math.log(d[ks[i - 1]])) * j / gap))
                filled.append(kk)
        keys.append(k)
        vals.append(d[k])
    return keys, np.array(vals), filled


def annualised(levels):
    return 1200.0 * np.diff(np.log(levels))


def kalman_states(y, p):
    """Filtered states (slow, fast) after every observation, for parameters p = (mu, phi_s, phi_f, sd_s, sd_f, sd_n)."""
    mu, pt, pf, st, sf, sn = p[0], p[1], p[2], abs(p[3]), abs(p[4]), abs(p[5])
    F, Q, H = np.diag([pt, pf]), np.diag([st ** 2, sf ** 2]), np.array([1.0, 1.0])
    s, P = np.zeros(2), np.diag([st ** 2 / (1 - pt ** 2), sf ** 2 / (1 - pf ** 2)])
    out = np.empty((len(y), 2))
    for i, v in enumerate(y):
        e = v - mu - H @ s
        Sv = H @ P @ H + sn ** 2
        K = P @ H / Sv
        s, P = s + K * e, P - np.outer(K, H @ P)
        out[i] = s
        s, P = F @ s, F @ P @ F.T + Q
    return out


def seasonal_factors(nsa, sa, first_year=2010):
    m_nsa, m_sa = S.mom(nsa), S.mom(sa)
    d = {m: [] for m in range(1, 13)}
    for k in sorted(m_nsa):
        if int(k[:4]) >= first_year and k in m_sa:
            d[int(k[5:])].append(m_nsa[k] - m_sa[k])
    f = np.array([1200.0 * np.mean(d[m]) for m in range(1, 13)])
    return f - f.mean()


def backtest(y_all, keys, out_path):
    """Pseudo-out-of-sample from 1990. y_all: annualised SA monthly inflation, keys[i] = month of y_all[i]."""
    n = len(y_all)
    first = next(i for i, k in enumerate(keys) if k >= "1990-01")
    H = 24
    res = {m: {"m1": [], "m3": [], "m6": [], "m12": [], "y1": [], "y2": []} for m in ("ss", "rw12", "decay", "mean")}
    truth = {"m1": [], "m3": [], "m6": [], "m12": [], "y1": [], "y2": []}
    origin_year = []
    blocks = list(range(first, n - 1, 60))
    for b in blocks:
        p = S.fit_ss(y_all[:b + 1])
        mu, pt, pf = p[0], p[1], p[2]
        st = kalman_states(y_all, p)
        for t in range(b, min(b + 60, n - H - 1)):
            if t + H >= n:
                break
            fut = y_all[t + 1:t + 1 + H]
            tr12 = y_all[t - 11:t + 1].mean()
            hs = np.arange(1, H + 1)
            fc = {"ss": mu + st[t, 0] * pt ** hs + st[t, 1] * pf ** hs, "rw12": np.full(H, tr12), "decay": mu + (tr12 - mu) * 0.65 ** (hs / 12.0), "mean": np.full(H, mu)}
            for m, f in fc.items():
                res[m]["m1"].append(f[0] - fut[0])
                res[m]["m3"].append(f[2] - fut[2])
                res[m]["m6"].append(f[5] - fut[5])
                res[m]["m12"].append(f[11] - fut[11])
                res[m]["y1"].append(f[:12].mean() - fut[:12].mean())
                res[m]["y2"].append(f[12:24].mean() - fut[12:24].mean())
            origin_year.append(int(keys[t][:4]))
    labels = {"m1": "1 month ahead", "m3": "3 months ahead", "m6": "6 months ahead", "m12": "12 months ahead", "y1": "average of the next 12 months", "y2": "average of months 13 to 24"}
    names = {"ss": "state-space model (slow + fast)", "rw12": "random walk on trailing 12-month inflation", "decay": "trailing 12-month inflation decaying to the sample mean (Path A rule, persistence 0.65)", "mean": "constant sample mean"}
    L = ["# Monthly inflation forecast: pseudo-out-of-sample back-test (1990 to 2026)", "",
         f"Generated by `tools/build_monthly_inflation_forecast.py --backtest`. {len(origin_year)} monthly forecast origins; the parameters are re-estimated every 5 years on data up to the block start "
         "(expanding window from 1947) and the filtered states are updated every month with data up to the origin only. Target: seasonally adjusted CPI-U inflation, annualised percent. "
         "RMSE in percentage points of annualised inflation (lower is better); DM = Diebold-Mariano t of the squared-error gap against the random walk (Newey-West, lags = horizon in months, "
         "positive = the model is better; |t| above 1.96 is significant at 5%).", "",
         "| Target | " + " | ".join(names.values()) + " |", "|---|" + "---|" * len(names)]
    for tk, lab in labels.items():
        rm = {m: math.sqrt(np.mean(np.square(res[m][tk]))) for m in names}
        best = min(rm, key=rm.get)
        L.append(f"| {lab} | " + " | ".join((f"**{rm[m]:.2f}**" if m == best else f"{rm[m]:.2f}") for m in names) + " |")
    L += ["", "| Target | Model against the random walk: DM t | Model against the decay rule: DM t | Model against the constant mean: DM t |", "|---|---|---|---|"]
    for tk, lab in labels.items():
        hz = {"m1": 1, "m3": 3, "m6": 6, "m12": 12, "y1": 12, "y2": 24}[tk]
        row = []
        for other in ("rw12", "decay", "mean"):
            d = np.square(res[other][tk]) - np.square(res["ss"][tk])
            row.append(f"{d.mean() / S_hac(d, hz):+.2f}")
        L.append(f"| {lab} | " + " | ".join(row) + " |")
    L += ["", "Reading: a positive t means the state-space model has the smaller squared error. Forecast origins overlap (12 or 24 months), so the effective sample is much smaller than the count above."]
    pathlib.Path(out_path).write_text("\n".join(L) + "\n", encoding="utf-8")
    return res


def S_hac(d, lags):
    d = np.asarray(d, dtype=float)
    dm = d - d.mean()
    v = float(dm @ dm) / len(d)
    for k in range(1, lags + 1):
        v += 2 * (1 - k / (lags + 1)) * float(dm[k:] @ dm[:-k]) / len(d)
    return math.sqrt(max(v, 1e-300) / len(d))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "inputs" / "ASSET_DATA_V2"))
    ap.add_argument("--long-run-pct", type=float, default=2.40, help="yearly CPI-W rise the forecast settles at (Trustees 2026, as in Path A)")
    ap.add_argument("--since", type=int, default=1947)
    ap.add_argument("--backtest", action="store_true")
    ap.add_argument("--out", default="config/inflation_monthly_forecast.csv")
    a = ap.parse_args()
    D = S.load(pathlib.Path(a.data) / REL)
    keys_sa, lv_sa, filled_sa = regular(D["CUSR0000SA0"])
    keys_nsa, lv_nsa, filled_nsa = regular(D["CUUR0000SA0"])
    y_all = annualised(lv_sa)
    ykeys = keys_sa[1:]
    if a.backtest:
        res = backtest(y_all, ykeys, ROOT / "docs" / "INFLATION_FORECAST_BACKTEST.md")
        print("wrote docs/INFLATION_FORECAST_BACKTEST.md")
    i0 = next(i for i, k in enumerate(ykeys) if int(k[:4]) >= a.since)
    y = y_all[i0:]
    p = S.fit_ss(y)
    mu, pt, pf, st, sf, sn = p[0], p[1], p[2], abs(p[3]), abs(p[4]), abs(p[5])
    states = kalman_states(y, p)
    slow_T, fast_T = states[-1]
    last = ykeys[-1]
    seas = seasonal_factors(D["CUUR0000SA0"], D["CUSR0000SA0"])
    L_log = 100.0 * math.log(1.0 + a.long_run_pct / 100.0)           # the yearly simple rate in log percent, so that twelve months at L compound to the stated yearly rate
    months = months_between(last, "%04d-12" % LAST_YEAR)
    rows = []
    for h in range(1, months + 1):
        k = add_months(last, h)
        sa = L_log + (slow_T + (mu - L_log)) * pt ** h + fast_T * pf ** h
        rows.append((k, sa, float(seas[int(k[5:]) - 1])))
    out = ROOT / a.out
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["month", "sa_annualised_log_pct", "seasonal_annualised_log_pct"])
        for k, sa, se in rows:
            w.writerow([k, "%.6f" % sa, "%.6f" % se])
    digest = hashlib.sha256(out.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    last12 = y_all[-12:].mean()
    meta = {"built_by": "tools/build_monthly_inflation_forecast.py", "data": "ASSET_DATA_V2 colleague table monthly CPI-U (CUUR0000SA0 not seasonally adjusted, CUSR0000SA0 seasonally adjusted); no external data",
            "last_observation": last, "estimation_start": ykeys[i0], "interpolated_missing_months": sorted(set(filled_sa + filled_nsa)), "csv": a.out, "csv_sha256_after_crlf_to_lf": digest,
            "long_run_pct_yearly_cpi_w": a.long_run_pct, "long_run_log_pct": L_log, "model": {"mu_log_pct": mu, "phi_slow_monthly": pt, "phi_slow_annual": pt ** 12, "phi_fast_monthly": pf, "sd_slow": st, "sd_fast": sf, "sd_noise": sn},
            "filtered_state_at_last_observation": {"slow": float(slow_T), "fast": float(fast_T), "fitted_inflation_now_log_pct": float(mu + slow_T + fast_T), "trailing_12_month_log_pct": float(last12)},
            "seasonal_factors_annualised_log_pct_jan_to_dec": [float(v) for v in seas], "seasonal_from_year": 2010}
    (ROOT / "config" / "inflation_monthly_forecast_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    sa_ann = [100 * (math.exp(sum(r[1] for r in rows[12 * j:12 * j + 12]) / 1200) - 1) for j in range(6)]
    print("last observation", last, "| fitted mu %.2f%% slow phi %.4f (annual %.2f) fast phi %.2f | filtered inflation now %.2f%% (trailing 12 months %.2f%%)" % (mu, pt, pt ** 12, pf, mu + slow_T + fast_T, last12))
    print("forecast, 12-month compound SA inflation from the month after the last observation, first 6 years:", ["%.2f%%" % v for v in sa_ann])
    print("wrote", a.out, len(rows), "months to", rows[-1][0], "| sha256", digest[:12])


if __name__ == "__main__":
    main()
