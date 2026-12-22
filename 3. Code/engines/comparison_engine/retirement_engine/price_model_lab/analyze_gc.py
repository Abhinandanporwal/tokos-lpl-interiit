"""Apply the pre-specified rule for 'significantly better' to the gold and crypto forecasts (run_gc_forecast.py output). Run from the folder root:
    python -I price_model_lab/analyze_gc.py
Writes gc_forecast_tests.csv and GOLD_CRYPTO_FORECAST_RESULTS.md.

The rule (fixed before any out-of-sample result was looked at; from an independent review of the plan):
  a candidate beats the current model only if ALL hold, in the ROLLING-window run (Giacomini-White setting, valid for nested models):
   1. log-score gain: one-sided HAC (21 lags) p-value below 0.05 AFTER Holm across that class's candidates, both on the raw forecasts and after a REAL-TIME level correction
      (each model's variance scaled by the mean of e^2 / h over the previous 250 days, at least 60 days, so a model is not credited for a lower level);
   2. the quasi-likelihood gain has the same sign (for gold it must also be Holm-significant; for crypto QL is a sign check only: e^2 / h has infinite variance when nu < 4);
   3. the log-score gain has the same sign in both halves of the out-of-sample period;
   4. the mean gain is at least 0.005 nats a day;
   5. at most 5% of the refits failed.
  Criteria on the model as a generator (6 and 7) are applied afterwards, only to models that pass these five."""
import csv
import math
import pathlib
import sys

import numpy as np
from scipy import stats

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gc_models as M  # noqa: E402
import strategies as S  # noqa: E402

FAMILY = {"gold_and_commodities": ("gjr", "garch", ["bt_egarch", "cgarch"]), "crypto": ("garch", "gjr", ["bt_egarch", "cgarch", "msgarch", "aparch", "garch_gap"])}
HAC, CORR_WIN, CORR_MIN, MIN_GAIN, MAX_FAIL = 21, 250, 60, 0.005, 0.05


def load(window):
    rows = list(csv.DictReader(open(HERE / f"gc_forecasts_{window}.csv", encoding="utf-8")))
    out = {}
    for cls in FAMILY:
        R = sorted([r for r in rows if r["class"] == cls], key=lambda r: int(r["t"]))
        col = lambda k: np.array([float(r[k]) for r in R])
        out[cls] = {k: col(k) for k in R[0] if k not in ("class",)}
    return out


def realtime_k(e2, h):
    """k_t = mean of e2/h over the previous CORR_WIN days (1 until CORR_MIN are available); uses only past days."""
    r = e2 / h
    k = np.ones(len(r))
    c = np.concatenate([[0.0], np.cumsum(np.nan_to_num(r))])
    for t in range(CORR_MIN, len(r)):
        lo = max(0, t - CORR_WIN)
        k[t] = (c[t] - c[lo]) / (t - lo)
    return k


def series(D, m):
    """(log score, QL, level-corrected log score, level-corrected QL, failure share) of model m."""
    e2, h, ld, nu = D["e2"], D[f"{m}_var"], D[f"{m}_ld"], D[f"{m}_nu"]
    ok = np.isfinite(h) & np.isfinite(ld)
    fail = 1.0 - ok.mean()
    e2f = np.maximum(e2, 1e-12 * np.nanmean(e2))
    ql = e2f / h - np.log(e2f / h) - 1.0
    k = realtime_k(np.where(ok, e2f, np.nan), np.where(ok, h, np.nan))
    hk = h * k
    ql_c = e2f / hk - np.log(e2f / hk) - 1.0
    if m == "msgarch":
        w, h1, h2 = D["ms_w"], D["ms_h1"], D["ms_h2"]
        f = lambda hh: np.exp(np.array([M.tlog(math.sqrt(v), x, n, C_) for v, x, n, C_ in zip(e2f, hh, nu, [M.tconst(n) for n in nu])]))
        ld_c = np.log(np.maximum(w * f(h1 * k) + (1 - w) * f(h2 * k), 1e-300))
    else:
        ld_c = np.array([M.tlog(math.sqrt(v), x, n, M.tconst(n)) for v, x, n in zip(e2f, hk, nu)])
    return ld, ql, ld_c, ql_c, ok, fail


def hac_t(d):
    d = d[np.isfinite(d)]
    return float(d.mean() / S.hac_se(d, HAC)), float(d.mean())


def holm(ps):
    order = np.argsort(ps)
    m = len(ps)
    adj = np.empty(m)
    run = 0.0
    for i, j in enumerate(order):
        run = max(run, min(1.0, (m - i) * ps[j]))
        adj[j] = run
    return adj


def analyse(window):
    data = load(window)
    rows = []
    for cls, (cur, sib, cands) in FAMILY.items():
        D = data[cls]
        sc = {m: series(D, m) for m in [cur, sib] + cands}
        lc, qc, lcc, qcc, okc, _ = sc[cur]
        tabs = {}
        for m in [sib] + cands:
            l, q, lcr, qcr, ok, fail = sc[m]
            use = ok & okc
            half = np.where(use)[0]
            h1, h2 = half[:len(half) // 2], half[len(half) // 2:]
            dls = (l - lc)
            dql = (qc - q)
            dls_c = (lcr - lcc)
            dql_c = (qcc - qcr)
            t_ls, g_ls = hac_t(dls[use])
            t_lsc, g_lsc = hac_t(dls_c[use])
            t_ql, g_ql = hac_t(dql[use])
            t_qlc, g_qlc = hac_t(dql_c[use])
            tabs[m] = {"class": cls, "window": window, "model": m, "in_family": m in cands, "fail": fail, "days": int(use.sum()),
                       "ls_gain": g_ls, "ls_t": t_ls, "ls_p": float(1 - stats.norm.cdf(t_ls)), "ls_gain_c": g_lsc, "ls_t_c": t_lsc, "ls_p_c": float(1 - stats.norm.cdf(t_lsc)),
                       "ql_gain_rel": float(g_ql / np.nanmean(qc[use])), "ql_t": t_ql, "ql_p": float(1 - stats.norm.cdf(t_ql)), "ql_t_c": t_qlc, "ql_p_c": float(1 - stats.norm.cdf(t_qlc)),
                       "ls_h1": float(np.nanmean(dls[h1])), "ls_h2": float(np.nanmean(dls[h2])), "ls_h1_c": float(np.nanmean(dls_c[h1])), "ls_h2_c": float(np.nanmean(dls_c[h2])),
                       "bias_cur": float(np.nanmean(D["e2"][use] / D[f"{cur}_var"][use])), "bias_model": float(np.nanmean(D["e2"][use] / D[f"{m}_var"][use]))}
        fam = [tabs[m] for m in cands]
        for key in ("ls_p", "ls_p_c", "ql_p"):
            adj = holm(np.array([r[key] for r in fam]))
            for r, a in zip(fam, adj):
                r[key + "_holm"] = float(a)
        for r in fam:
            r["crit1"] = r["ls_p_holm"] < 0.05 and r["ls_p_c_holm"] < 0.05
            r["crit2"] = (r["ql_gain_rel"] > 0) and (cls == "crypto" or r["ql_p_holm"] < 0.05)
            r["crit3"] = (r["ls_h1"] > 0 and r["ls_h2"] > 0) and (r["ls_h1_c"] > 0 and r["ls_h2_c"] > 0)
            r["crit4"] = r["ls_gain"] >= MIN_GAIN and r["ls_gain_c"] >= MIN_GAIN
            r["crit5"] = r["fail"] <= MAX_FAIL
            r["passes_forecast_rule"] = bool(r["crit1"] and r["crit2"] and r["crit3"] and r["crit4"] and r["crit5"])
        rows += list(tabs.values())
    return rows


def main():
    allrows = []
    for window in ("rolling", "expanding"):
        if (HERE / f"gc_forecasts_{window}.csv").exists():
            allrows += analyse(window)
    keys = sorted({k for r in allrows for k in r}, key=lambda k: (k not in ("class", "window", "model", "in_family"), k))
    with open(HERE / "gc_forecast_tests.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(allrows)
    L = ["# Gold and crypto: literature models against the current model, forecast tests", "",
         "Generated by `price_model_lab/analyze_gc.py`; rule in that file's header (fixed before the out-of-sample results were seen). Positive gain = better than the current model. "
         "ls = log score (the model's own predictive density), ql = quasi-likelihood of the variance forecast; `_c` = after the real-time level correction; p = one-sided HAC (21 lags), `holm` = after Holm across the class's candidates.", ""]
    for window in ("rolling", "expanding"):
        rs = [r for r in allrows if r["window"] == window]
        if not rs:
            continue
        L += [f"## {window} window" + (" (primary: Giacomini-White)" if window == "rolling" else " (supplementary)"), "",
              "| Class | Model | Family | Days | Failed refits | LS gain (nats/day) | t | Holm p | LS gain level-corrected | t | Holm p | QL gain | halves (LS, raw) | Passes the five criteria |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in rs:
            fam = r["in_family"]
            L.append(f"| {r['class']} | {r['model']} | {'yes' if fam else 'context'} | {r['days']} | {r['fail']:.0%} | {r['ls_gain']:+.4f} | {r['ls_t']:+.2f} | {r.get('ls_p_holm', float('nan')):.3f} | "
                     f"{r['ls_gain_c']:+.4f} | {r['ls_t_c']:+.2f} | {r.get('ls_p_c_holm', float('nan')):.3f} | {r['ql_gain_rel']:+.1%} | {r['ls_h1']:+.4f} / {r['ls_h2']:+.4f} | "
                     f"{('YES' if r['passes_forecast_rule'] else 'no') if fam else '-'} |")
        L.append("")
    (HERE / "GOLD_CRYPTO_FORECAST_RESULTS.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    for r in allrows:
        if r["in_family"] and r["window"] == "rolling":
            print("%-22s %-10s LSgain %+.4f t %+.2f holm %.3f | corrected %+.4f holm %.3f | QL %+.1f%% | halves %+.4f/%+.4f | fail %.0f%% | PASS %s" % (
                r["class"], r["model"], r["ls_gain"], r["ls_t"], r["ls_p_holm"], r["ls_gain_c"], r["ls_p_c_holm"], 100 * r["ql_gain_rel"], r["ls_h1"], r["ls_h2"], 100 * r["fail"], r["passes_forecast_rule"]))


if __name__ == "__main__":
    main()
