"""AR-SARV and SR-SARV (Koch, Jeleskovic and Younas 2024) for the CRYPTO class only (Bitcoin, the class's fund), against the current crypto model (GARCH-t).
Run from the folder root:   python -I price_model_lab/run_sarv_crypto.py --part forecast|generator [--data path/to/ASSET_DATA_V2]

forecast   The paper's design as closely as the data allow: one-step-ahead variance forecasts for each day of the last 1,004 trading days, parameters RE-ESTIMATED EVERY DAY,
           expanding window and rolling window (800 observations), AR(1) mean equation (OLS, refit with the variance models), losses MAE / MSE / quasi-likelihood QL of the variance forecast
           against e^2, Diebold-Mariano tests with Newey-West standard errors, for the paper's own out-of-sample share (the last 501 days, 20%) and for the full 1,004 days.
           Models: GARCH-t (current), AR-SARV with the paper's normal constants, AR-SARV with Student-t constants (nu from the same GARCH-t fit), AR-SARV forecast with the state
           uncertainty added (s^2 + P), SR-SARV (normal moments as in the paper). Not implemented: the paper's Markov-switching GARCH benchmark.
generator  The crypto marginal as a path generator: lab statistics (8, real decade inside the simulated 2.5%-97.5% range or not) and yearly checks on 10-year daily histories, and
           what a 34-year retiree sees (yearly returns anchored at the RE-36 average of 0%). Compares GARCH-t (daily model alone and the shipped generator with its caps, ceiling and
           yearly adjustment), AR-SARV (variance targeted and raw) and SR-SARV. Writes sarv_crypto_*.csv and AR_SARV_CRYPTO_RESULTS.md."""
import argparse
import csv
import math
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
import daily_data as dd  # noqa: E402
import run_daily_stage2d as G  # noqa: E402
import sarv  # noqa: E402
import strategies as S  # noqa: E402
from retirement import path_generator as PG  # noqa: E402

OOS, ROLL, HAC = 1004, 800, 21
MODELS = ["garch_t", "ar_sarv_normal", "ar_sarv_t", "ar_sarv_t_p", "sr_sarv"]


def load_crypto(data):
    dates, classes, Rr, rep = dd.class_daily_returns(pathlib.Path(data))
    return np.log1p(Rr)[:, classes.index("crypto")], dates


# ----------------------------------------------------------------------------------------------------------------------- forecast
def one_day(args):
    x, t, window = args
    lo = 0 if window == "expanding" else max(0, t - ROLL)
    hist = x[lo:t]
    A = np.column_stack([np.ones(len(hist) - 1), hist[:-1]])
    mu, phi = np.linalg.lstsq(A, hist[1:], rcond=None)[0]
    e_hist = hist[1:] - mu - phi * hist[:-1]
    e_t = x[t] - mu - phi * x[t - 1]
    a, b, nu, v = S.GarchT().fit(e_hist, 0.0)
    h_g = S._garch_h(e_hist.tolist(), a, b, v * (1 - a - b), v)[-1]
    p_n = sarv.fit(e_hist, None)
    p_t = sarv.fit(e_hist, nu)
    p_s = sarv.fit_sr(e_hist)
    return (t, window, e_t * e_t, h_g, float(sarv.variance_forecasts(e_hist, p_n)[-1]), float(sarv.variance_forecasts(e_hist, p_t)[-1]),
            float(sarv.variance_forecasts(e_hist, p_t, True)[-1]), float(sarv.variance_forecasts_sr(e_hist, p_s)[-1]))


def dm(d):
    se = S.hac_se(d, HAC)
    t = float(d.mean() / se)
    return t, float(2 * (1 - stats.norm.cdf(abs(t))))


def part_forecast(x, out_raw, out_sum):
    T = len(x)
    tasks = [(x, t, w) for w in ("expanding", "rolling") for t in range(T - OOS, T)]
    with ProcessPoolExecutor(max_workers=max((os.cpu_count() or 2) - 1, 1)) as ex:
        res = list(ex.map(one_day, tasks, chunksize=4))
    with open(out_raw, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["t", "window", "e2"] + MODELS)
        w.writerows(res)
    rows = []
    for window in ("expanding", "rolling"):
        R = sorted([r for r in res if r[1] == window])
        e2 = np.array([r[2] for r in R])
        H = {m: np.array([r[3 + i] for r in R]) for i, m in enumerate(MODELS)}
        for span, sl in (("last 501 days (20%, the paper's share)", slice(len(e2) - 501, None)), ("last 1,004 days", slice(0, None))):
            ee = np.maximum(e2[sl], 1e-12 * e2[sl].mean())
            L = {}
            for m in MODELS:
                h = H[m][sl]
                r = ee / h
                L[m] = {"MAE": np.abs(ee - h), "MSE": (ee - h) ** 2, "QL": r - np.log(r) - 1.0}
            half = len(ee) // 2
            for m in MODELS:
                row = {"window": window, "span": span, "model": m, "bias": float(H[m][sl].mean() / ee.mean() - 1)}
                for k in ("MAE", "MSE", "QL"):
                    row[k] = float(L[m][k].mean())
                    if m != "garch_t":
                        d = L["garch_t"][k] - L[m][k]
                        row[k + "_gain"] = float(d.mean() / L["garch_t"][k].mean())
                        row[k + "_t"], row[k + "_p"] = dm(d)
                        row[k + "_t_h1"], row[k + "_t_h2"] = dm(d[:half])[0], dm(d[half:])[0]
                rows.append(row)
    keys = sorted({k for r in rows for k in r}, key=lambda k: (k not in ("window", "span", "model"), k))
    with open(out_sum, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    return rows


# ----------------------------------------------------------------------------------------------------------------------- generator
def simulate_models(x, n, years, seed):
    """Daily log-return paths (n x days) for the crypto marginal under each model; same t shocks and the same seed for every model."""
    mu = x.mean()
    e = x - mu
    cal = PG.load_calibration()["classes"]["crypto"]
    nu = cal["nu"]
    days = years * 252
    rng = np.random.default_rng(seed)
    z = rng.standard_t(nu, size=(n, days)) * math.sqrt((nu - 2) / nu)
    u = rng.standard_normal((n, days))
    out = {}
    a, b, nu_f, v = S.GarchT().fit(x, mu)
    h = np.full(n, v)
    g = np.empty((n, days))
    for t in range(days):
        ee = np.sqrt(h) * z[:, t]
        g[:, t] = mu + ee
        h = v * (1 - a - b) + a * ee * ee + b * h
    out["garch_t (daily model alone)"] = g
    pr = sarv.fit(e, nu)
    out["ar_sarv_t (variance targeted)"] = sarv.simulate(pr, z, u, True, mu)
    out["ar_sarv_t (raw)"] = sarv.simulate(pr, z, u, False, mu)
    out["sr_sarv"] = sarv.simulate_sr(sarv.fit_sr(e), z, u, mu)
    return out, {"garch": (a, b, nu_f, v), "ar_sarv": pr, "sr_sarv": sarv.fit_sr(e)}


def yearly_view(P, years):
    n = P.shape[0]
    return P[:, :years * 252].reshape(n, years, 252).sum(axis=2)


def part_generator(x, out_gen, out_ret):
    T = len(x)
    real_stats = G.stats_matrix(x[None, :, None])[0][:8]
    real9 = x[:9 * 252].reshape(9, 252).sum(axis=1)
    real_sd, real_worst = float(real9.std(ddof=1)), float((real9 - real9.mean()).min())
    N = 1500
    sims10, info = simulate_models(x, N, math.ceil(T / 252), 20261119)
    names = list(sims10)
    rows = []
    for nm in names:
        P = sims10[nm][:, :T]
        sm = G.stats_matrix(P[:, :, None])[:, :8]
        pct = (sm < real_stats[None, :]).mean(axis=0) + 0.5 * (sm == real_stats[None, :]).mean(axis=0)
        outside = int(((pct < 0.025) | (pct > 0.975)).sum())
        Y = yearly_view(P, 9)
        sd = Y.std(axis=1, ddof=1)
        worst = (Y - Y.mean(axis=1, keepdims=True)).min(axis=1)
        R = np.expm1(Y)
        row = {"model": nm, "stats_outside_of_8": outside, "yearly_swing_pct": float((sd < real_sd).mean()), "worst_year_pct": float((worst < real_worst).mean()),
               "sim_swing_median": float(np.median(sd)), "largest_year_p99": float(np.percentile(R, 99)), "largest_year_max": float(R.max()), "worst_year_min": float(R.min()),
               "kurtosis_sim_median": float(np.median(sm[:, 6])), "sqacf_sim_median": float(np.median(sm[:, 7]))}
        rows.append(row)
    # the shipped generator's crypto column (daily model plus caps, variance ceiling, yearly adjustment and yearly cap), yearly level only
    scen = PG.generate(9, N, 20261119)
    Ys = np.array([[math.log1p(scen["class_return"][p][t]["crypto"]) for t in range(9)] for p in range(N)])
    sd, worst = Ys.std(axis=1, ddof=1), (Ys - Ys.mean(axis=1, keepdims=True)).min(axis=1)
    Rs = np.expm1(Ys)
    rows.append({"model": "garch_t as shipped (caps, ceiling, yearly adjustment)", "stats_outside_of_8": "n/a (yearly level only)", "yearly_swing_pct": float((sd < real_sd).mean()),
                 "worst_year_pct": float((worst < real_worst).mean()), "sim_swing_median": float(np.median(sd)), "largest_year_p99": float(np.percentile(Rs, 99)),
                 "largest_year_max": float(Rs.max()), "worst_year_min": float(Rs.min()), "kurtosis_sim_median": "", "sqacf_sim_median": ""})
    with open(out_gen, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    # what a 34-year retiree sees: yearly returns exp(S + ln(1 + 0)) - 1 (RE-36 average of crypto is 0%), 34 years, same shocks
    sims34, _ = simulate_models(x, N, 34, 20261120)
    ret_rows = []
    for nm in list(sims34):
        Y34 = yearly_view(sims34[nm], 34)
        Y34 = Y34 - Y34.mean()                          # centre: the compound average is the anchor (0%), as in the generator
        R34 = np.expm1(Y34)
        W = np.exp(Y34.sum(axis=1))
        ret_rows.append({"model": nm, "yearly_arithmetic_mean": float(R34.mean()), "yearly_sd_log": float(Y34.std()), "p1_year": float(np.percentile(R34, 1)), "p99_year": float(np.percentile(R34, 99)),
                         "max_year": float(R34.max()), "min_year": float(R34.min()), "wealth_p5": float(np.percentile(W, 5)), "wealth_median": float(np.median(W)), "wealth_p95": float(np.percentile(W, 95)),
                         "share_below_0_1": float((W < 0.1).mean()), "wealth_mean": float(W.mean())})
    Ys34 = PG.generate(34, N, 20261120)
    L34 = np.array([[math.log1p(Ys34["class_return"][p][t]["crypto"]) for t in range(34)] for p in range(N)])
    R34 = np.expm1(L34)
    W = np.exp(L34.sum(axis=1))
    ret_rows.append({"model": "garch_t as shipped (caps, ceiling, yearly adjustment)", "yearly_arithmetic_mean": float(R34.mean()), "yearly_sd_log": float(L34.std()), "p1_year": float(np.percentile(R34, 1)),
                     "p99_year": float(np.percentile(R34, 99)), "max_year": float(R34.max()), "min_year": float(R34.min()), "wealth_p5": float(np.percentile(W, 5)), "wealth_median": float(np.median(W)),
                     "wealth_p95": float(np.percentile(W, 95)), "share_below_0_1": float((W < 0.1).mean()), "wealth_mean": float(W.mean())})
    with open(out_ret, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(ret_rows[0]))
        w.writeheader()
        w.writerows(ret_rows)
    print({k: (round(v[0], 3), round(v[1], 3)) if isinstance(v, tuple) else {a: round(b, 3) for a, b in v.items() if isinstance(b, float)} for k, v in info.items()})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=["forecast", "generator"], required=True)
    ap.add_argument("--data", default=str(ROOT / "inputs" / "ASSET_DATA_V2"))
    a = ap.parse_args()
    x, dates = load_crypto(a.data)
    if a.part == "forecast":
        part_forecast(x, HERE / "sarv_crypto_forecasts_raw.csv", HERE / "sarv_crypto_forecast_summary.csv")
    else:
        part_generator(x, HERE / "sarv_crypto_generator.csv", HERE / "sarv_crypto_retiree.csv")
    print("done", a.part)


if __name__ == "__main__":
    main()
