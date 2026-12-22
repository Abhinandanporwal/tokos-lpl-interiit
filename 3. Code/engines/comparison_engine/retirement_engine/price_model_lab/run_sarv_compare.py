"""AR-SARV (Koch, Jeleskovic and Younas 2024) against the volatility models of the shipped path generator, on all 11 asset classes (daily data, ASSET_DATA_V2).
Run from the folder root:   python -I price_model_lab/run_sarv_compare.py --part A|B [--data path/to/ASSET_DATA_V2]
  A  one-step-ahead VARIANCE forecasts, expanding window, out of sample (the paper's own test): QL, MSE, MAE against e^2 and a Student-t log score, Diebold-Mariano
     tests with Newey-West standard errors, per class, with the two halves of the out-of-sample period reported separately. Writes sarv_forecast_scores.csv.
  B  AS A GENERATOR (what the path generator needs): the lab's generator checks (check 1 swings, check 2 share of the real decade's 89 statistics outside the simulated range,
     check 3 worst day, check 5 stability) for a joint 11-class generator, plus yearly checks (the real nine-year histories against simulated ones). Same copula, same t shocks,
     same fits on the same days; only the volatility model differs. Writes sarv_generator_scores.csv and sarv_generator_yearly.csv."""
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
import run_daily_stage3_generators as R  # noqa: E402
import sarv  # noqa: E402
import strategies as S  # noqa: E402
import strategies_ext as E  # noqa: E402
from retirement import path_generator as PG  # noqa: E402

T0, REFIT, HAC = 1500, 40, 21           # first out-of-sample day, refit every 40 days (the paper refits daily; cost), Newey-West lags (lab L-35)
N_PATHS, CHUNK, SEED = R.N_PATHS, R.CHUNK, R.SEED


# ----------------------------------------------------------------------------------------------------------------- A: forecasts
def fit_cur(kind, hist, mu):
    return {"gjr": E.GjrGarchT, "garch": S.GarchT, "egarch_c": E.EgarchT}[kind]().fit(hist, mu)


def cur_variance(kind, p, e):
    """One-step-ahead variance for every day of e and for the day after (the generator's own model; EGARCH without its generation-only constant shift)."""
    el = e.tolist()
    if kind == "gjr":
        a, g, b, _, v = p
        return np.array(E.GjrGarchT._h(el, a, g, b, v * (1 - a - g / 2 - b), v))
    if kind == "garch":
        a, b, _, v = p
        return np.array(S._garch_h(el, a, b, v * (1 - a - b), v))
    a, g, b, nu, lv = p
    return np.exp(np.array(E.EgarchT._lh(el, a, g, b, (1 - b) * lv, lv, nu)))


def forecast_class(args):
    j, cls, x, kind, nu = args
    T = len(x)
    e2, hc, hs, hp, hk = [], [], [], [], []
    t = T0
    while t < T:
        blk = min(REFIT, T - t)
        hist = x[:t]
        mu = float(hist.mean())
        pc = fit_cur(kind, hist, mu)
        ps = sarv.fit(hist - mu, nu)
        e_all = x[:t + blk] - mu
        hc += cur_variance(kind, pc, e_all)[t:t + blk].tolist()
        hs += sarv.variance_forecasts(e_all, ps)[t:t + blk].tolist()
        hp += sarv.variance_forecasts(e_all, ps, True)[t:t + blk].tolist()
        hfull = sarv.variance_forecasts(e_all, ps)
        ratio = float((e_all[:t] ** 2).mean() / hfull[:t].mean())             # in-sample calibration of the level, past data only
        hk += (hfull[t:t + blk] * ratio).tolist()
        e2 += (e_all[t:t + blk] ** 2).tolist()
        t += blk
    return j, cls, np.array(e2), np.array(hc), np.array(hs), np.array(hp), np.array(hk), nu


def losses(e2, h, nu):
    e2 = np.maximum(e2, 1e-12 * e2.mean())
    r = e2 / h
    sd = np.sqrt(h * (nu - 2) / nu)
    return {"QL": r - np.log(r) - 1.0, "MSE": (e2 - h) ** 2, "MAE": np.abs(e2 - h), "LS": -(stats.t.logpdf(np.sqrt(e2) / sd, nu) - np.log(sd))}   # LS as a loss: minus the log score of |e|


def dm(d):
    """d = loss(current) - loss(alternative): positive means the alternative is better. Returns (mean, t, two-sided p)."""
    se = S.hac_se(d, HAC)
    t = float(d.mean() / se)
    return float(d.mean()), t, float(2 * (1 - stats.norm.cdf(abs(t))))


def part_a(X, classes, cal, out):
    jobs = [(j, c, X[:, j], cal["classes"][c]["kind"], cal["classes"][c]["nu"]) for j, c in enumerate(classes)]
    with ProcessPoolExecutor(max_workers=min(len(jobs), (os.cpu_count() or 2) - 1)) as ex:
        res = list(ex.map(forecast_class, jobs))
    rows = []
    for j, cls, e2, hc, hs, hp, hk, nu in res:
        half = len(e2) // 2
        for label, h in (("sarv", hs), ("sarv_p", hp), ("sarv_cal", hk)):
            Lc, La = losses(e2, hc, nu), losses(e2, h, nu)
            row = {"class": cls, "model": label, "current": cal["classes"][cls]["kind"], "oos_days": len(e2),
                   "bias_current": float(hc.mean() / e2.mean() - 1), "bias_alt": float(h.mean() / e2.mean() - 1)}
            for k in ("QL", "MSE", "MAE", "LS"):
                d = Lc[k] - La[k]
                m_, t_, p_ = dm(d)
                row.update({k + "_current": float(Lc[k].mean()), k + "_alt": float(La[k].mean()), k + "_gain": float(d.mean() / abs(Lc[k].mean())), k + "_t": t_, k + "_p": p_})
            for nm, sl in (("h1", slice(0, half)), ("h2", slice(half, None))):
                d = (Lc["QL"] - La["QL"])[sl]
                row["QL_t_" + nm] = dm(d)[1]
            rows.append(row)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return rows


# ----------------------------------------------------------------------------------------------------------------- B: generators
def build_sarv(nus, variance_target):
    cache = {}

    def sim(X, n, rng):
        T, p = X.shape
        mu = X.mean(0)
        if "m" not in cache:
            ps, zs = [], []
            for j in range(p):
                e = X[:, j] - mu[j]
                pr = sarv.fit(e, nus[j])
                ps.append(pr)
                zs.append(np.clip(sarv.standardised_residuals(e, pr), -20, 20))
            cache["m"], cache["R"] = ps, np.corrcoef(np.column_stack(zs), rowvar=False)
        Gz = rng.multivariate_normal(np.zeros(p), cache["R"], size=(n, T))
        U = rng.standard_normal((n, T, p))
        out = np.empty((n, T, p))
        for j in range(p):
            nu = nus[j]
            z = stats.t.ppf(stats.norm.cdf(Gz[:, :, j]), nu) * math.sqrt((nu - 2) / nu)
            out[:, :, j] = sarv.simulate(cache["m"][j], z, U[:, :, j], variance_target, mu[j])
        return out
    return sim


def yearly_of(P):
    """paths x 9 x classes: the sums of the first nine non-overlapping 252-day windows."""
    n, _, p = P.shape
    return P[:, :9 * 252, :].reshape(n, 9, 252, p).sum(axis=2)


def collect(f, X, n, seed):
    rng = np.random.default_rng(seed)
    st, sd, worst, pooled_max, pooled_min = [], [], [], [], []
    for i in range(0, n, CHUNK):
        P = f(X, min(CHUNK, n - i), rng)
        st.append(G.stats_matrix(P))
        Y = yearly_of(P)
        sd.append(Y.std(axis=1, ddof=1))
        worst.append((Y - Y.mean(axis=1, keepdims=True)).min(axis=1))
        pooled_max.append(np.expm1(Y).max(axis=1)[:, :])
        pooled_min.append(np.expm1(Y).min(axis=1)[:, :])
    return np.vstack(st), np.vstack(sd), np.vstack(worst), np.vstack(pooled_max), np.vstack(pooled_min)


def evaluate(args):
    name, X, classes, kinds, nus = args
    p = X.shape[1]
    f = {"current": lambda: R.build_ccc(kinds), "sarv_vt": lambda: build_sarv(nus, True), "sarv_raw": lambda: build_sarv(nus, False)}[name]()
    sm, sd, worst, ymax, ymin = collect(f, X, N_PATHS, SEED)
    sm2 = collect(f, X, 2 * N_PATHS, SEED + 1)[0]
    return name, sm, sm2, sd, worst, ymax, ymin


def part_b(X, classes, cal, out, out_year):
    p = X.shape[1]
    kinds = [cal["classes"][c]["kind"] for c in classes]
    nus = [cal["classes"][c]["nu"] for c in classes]
    real = G.stats_matrix(X[None])[0]
    realY = X[:9 * 252].reshape(9, 252, p).sum(axis=1)
    real_sd, real_worst = realY.std(axis=0, ddof=1), (realY - realY.mean(axis=0)).min(axis=0)
    blk = lambda nm: slice(G.SNAMES.index(nm) * p, (G.SNAMES.index(nm) + 1) * p)
    names = ["current", "sarv_vt", "sarv_raw"]
    with ProcessPoolExecutor(max_workers=len(names)) as ex:
        res = list(ex.map(evaluate, [(n, X, classes, kinds, nus) for n in names]))
    rows, yrows = [], []
    for name, sm, sm2, sd, worst, ymax, ymin in res:
        pct = (sm < real[None, :]).mean(axis=0) + 0.5 * (sm == real[None, :]).mean(axis=0)
        outside = (pct < 0.025) | (pct > 0.975)
        miss = sm[:, blk("vol")].mean(axis=0) / real[blk("vol")] - 1
        miss21 = sm[:, blk("vol_21d")].mean(axis=0) / real[blk("vol_21d")] - 1
        below = (np.percentile(sm[:, blk("worst_day")], 1, axis=0) <= real[blk("worst_day")])
        shift = lambda nm: (np.abs(np.median(sm2[:, blk(nm)], axis=0) - np.median(sm[:, blk(nm)], axis=0)) / sm[:, blk(nm)].std(axis=0)).max()
        for j, c in enumerate(classes):
            idx = [j + p * s for s in range(len(G.SNAMES))]
            ps_sd = float((sd[:, j] < real_sd[j]).mean())
            ps_w = float((worst[:, j] < real_worst[j]).mean())
            rows.append({"generator": name, "class": c, "swing_miss": float(miss[j]), "swing21_miss": float(miss21[j]), "stats_outside": int(outside[idx].sum()), "worst_day_makeable": bool(below[j]),
                         "kurtosis_real": float(real[j + p * G.SNAMES.index("excess_kurtosis")]), "kurtosis_sim_median": float(np.median(sm[:, j + p * G.SNAMES.index("excess_kurtosis")])),
                         "sqacf_real": float(real[j + p * G.SNAMES.index("sq_autocorr")]), "sqacf_sim_median": float(np.median(sm[:, j + p * G.SNAMES.index("sq_autocorr")]))})
            yrows.append({"generator": name, "class": c, "real_sd9": float(real_sd[j]), "sim_sd9_median": float(np.median(sd[:, j])), "pct_sd9": ps_sd, "real_worst_year": float(real_worst[j]),
                          "sim_worst_year_median": float(np.median(worst[:, j])), "pct_worst_year": ps_w, "largest_year_return_p99": float(np.percentile(ymax[:, j], 99)),
                          "largest_year_return_max": float(ymax[:, j].max()), "worst_year_return_min": float(ymin[:, j].min())})
        rows.append({"generator": name, "class": "ALL", "swing_miss": float(np.abs(miss).max()), "swing21_miss": float(np.abs(miss21).max()), "stats_outside": int(outside.sum()),
                     "worst_day_makeable": int(below.sum()), "kurtosis_real": float(shift("vol")), "kurtosis_sim_median": float(shift("worst_252d")), "sqacf_real": float(outside.sum() / len(real)),
                     "sqacf_sim_median": float(outside.mean())})
        print(name, "outside", int(outside.sum()), "of", len(real), flush=True)
    for path, rr in ((out, rows), (out_year, yrows)):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rr[0]))
            w.writeheader()
            w.writerows(rr)
    return rows, yrows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=["A", "B"], required=True)
    ap.add_argument("--data", default=str(ROOT / "inputs" / "ASSET_DATA_V2"))
    a = ap.parse_args()
    cal = PG.load_calibration()
    dates, classes0, Rr, rep = dd.class_daily_returns(pathlib.Path(a.data))
    classes = list(cal["classes_order"])
    order = [classes0.index(c) for c in classes]
    X = np.log1p(Rr)[:, order]
    if a.part == "A":
        part_a(X, classes, cal, HERE / "sarv_forecast_scores.csv")
        print("wrote sarv_forecast_scores.csv")
    else:
        part_b(X, classes, cal, HERE / "sarv_generator_scores.csv", HERE / "sarv_generator_yearly.csv")
        print("wrote sarv_generator_scores.csv, sarv_generator_yearly.csv")


if __name__ == "__main__":
    main()
