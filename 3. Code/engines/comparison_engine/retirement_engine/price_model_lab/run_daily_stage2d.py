"""Daily stage 2d: simulate 10-year DAILY histories of the 11 classes with four generators and run the team's checks
(PRICE_MODEL_SPEC.md section 8, checks 1, 2, 3, 5). Run from the project folder:
    python -I price_model_lab/run_daily_stage2d.py        (writes RESULTS_DAILY_STAGE2D.md)

Generators (all fitted on the same real days, so this is an in-sample check of the shape, lab L-28):
  g1_normal_cov            independent normal days, sample covariance (baseline)
  g2_student_t_copula      Student-t days per class (own degrees of freedom), Gaussian copula with the sample correlation
  g3_ccc_garch_t           GARCH(1,1)-t volatility per class, constant correlation of the standardised shocks
  g4_stationary_bootstrap  whole days resampled in blocks of random length, mean 126 days (about 6 months, L-29)
Statistics per class (8): swing (daily, annualised), swing of non-overlapping 21-day returns (annualised: tests day-to-day mean reversion),
worst day, worst 21 days, worst 252 days, deepest fall, daily excess kurtosis, and the day-to-day link of squared returns (clustering);
plus the average pairwise correlation (89 in all).
Pass marks are the ones you confirmed (L-30, L-31): check 2 passes at 15% or fewer outside the simulated 2.5%-97.5% range; check 5 passes when the
median of every swing and worst-252-day statistic moves by less than 0.1 of its spread when paths double."""
import math
import pathlib
import sys

import numpy as np
from scipy import stats

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import covariance as C  # noqa: E402
import daily_data as dd  # noqa: E402

DATA = ROOT / "inputs" / "ASSET_DATA_V2"
N_PATHS, SEED, BLOCK = 500, 20261118, 126.0
SNAMES = ["vol", "vol_21d", "worst_day", "worst_21d", "worst_252d", "max_drawdown", "excess_kurtosis", "sq_autocorr"]


def sim_normal(X, n, rng):
    return rng.multivariate_normal(X.mean(0), np.cov(X, rowvar=False), size=(n, X.shape[0]))


def sim_t_copula(X, n, rng):
    T, p = X.shape
    mu, sd = X.mean(0), X.std(0, ddof=1)
    nus = [min(max(stats.t.fit(X[:, j], floc=mu[j])[0], 2.5), 100.0) for j in range(p)]
    U = stats.norm.cdf(rng.multivariate_normal(np.zeros(p), np.corrcoef(X, rowvar=False), size=(n, T)))
    out = np.empty((n, T, p))
    for j in range(p):
        out[:, :, j] = mu[j] + sd[j] * stats.t.ppf(U[:, :, j], nus[j]) * math.sqrt((nus[j] - 2) / nus[j])
    return out


def sim_ccc_garch(X, n, rng):
    T, p = X.shape
    mu = X.mean(0)
    params = C.garch_state(X, mu)
    Z, _ = C.garch_std_and_next(X, mu, params)
    G = rng.multivariate_normal(np.zeros(p), np.corrcoef(Z, rowvar=False), size=(n, T))
    out = np.empty((n, T, p))
    for j in range(p):
        a, b, nu, v = params[j]
        om, h = v * (1 - a - b), np.full(n, v)
        zj = stats.t.ppf(stats.norm.cdf(G[:, :, j]), nu) * math.sqrt((nu - 2) / nu)
        for t in range(T):
            e = np.sqrt(h) * zj[:, t]
            out[:, t, j] = mu[j] + e
            h = om + a * e * e + b * h
    return out


def sim_bootstrap(X, n, rng):
    T = X.shape[0]
    idx = np.empty((n, T), dtype=int)
    idx[:, 0] = rng.integers(0, T, n)
    for t in range(1, T):
        new = rng.random(n) < 1.0 / BLOCK
        idx[:, t] = np.where(new, rng.integers(0, T, n), (idx[:, t - 1] + 1) % T)
    return X[idx]


SIMS = {"g1_normal_cov": sim_normal, "g2_student_t_copula": sim_t_copula, "g3_ccc_garch_t": sim_ccc_garch, "g4_stationary_bootstrap": sim_bootstrap}


def stats_matrix(P):
    """P: paths x days x classes (log returns) -> paths x (8 per class + 1), in statistic-major order (SNAMES x classes, then correlation)."""
    n, T, p = P.shape
    cols = {s: [] for s in SNAMES}
    for j in range(p):
        x = P[:, :, j]
        nT = T // 21 * 21
        c = np.cumsum(x, axis=1)
        d = x * x - (x * x).mean(axis=1, keepdims=True)
        cols["vol"].append(x.std(axis=1, ddof=1) * math.sqrt(252))
        cols["vol_21d"].append(x[:, :nT].reshape(n, -1, 21).sum(axis=2).std(axis=1, ddof=1) * math.sqrt(12))
        cols["worst_day"].append(x.min(axis=1))
        cols["worst_21d"].append((c[:, 21:] - c[:, :-21]).min(axis=1))
        cols["worst_252d"].append((c[:, 252:] - c[:, :-252]).min(axis=1))
        cols["max_drawdown"].append((c - np.maximum.accumulate(c, axis=1)).min(axis=1))
        cols["excess_kurtosis"].append(stats.kurtosis(x, axis=1))
        cols["sq_autocorr"].append((d[:, 1:] * d[:, :-1]).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-300))
    corr = np.array([(np.nansum(np.corrcoef(P[i], rowvar=False)) - p) / (p * (p - 1)) for i in range(n)])
    return np.column_stack([np.column_stack(cols[s]) for s in SNAMES] + [corr])


def main():
    dates, classes, R, rep = dd.class_daily_returns(DATA)
    X = np.log1p(R)
    p = len(classes)
    real = stats_matrix(X[None])[0]
    labels = [f"{s} {c}" for s in SNAMES for c in classes] + ["avg_pairwise_corr"]
    blk = lambda name: slice(SNAMES.index(name) * p, (SNAMES.index(name) + 1) * p)
    L = ["# Daily stage 2d results: generators against the real decade, and the team's checks", "",
         f"Real data: {len(dates)} days ({dates[0]} to {dates[-1]}), 11 classes, nominal log returns. {N_PATHS} simulated 10-year daily histories per generator, seed {SEED}. "
         "Generators are fitted on these same days, so this checks the fit of the shape (L-28), not forecasting. 89 statistics: 8 per class "
         "(daily swing, swing of 21-day returns, worst day, worst 21 days, worst 252 days, deepest fall, daily excess kurtosis, clustering of squares) plus the average correlation.", ""]
    summary = ["| Generator | Check 1: swings reproduced (largest miss) | Check 2: real stats outside 2.5%-97.5% | Check 3: can it make the real worst day? | Check 5: stable at 2N |", "|---|---|---|---|---|"]
    detail = []
    for g, f in SIMS.items():
        rng = np.random.default_rng(SEED)
        sm = stats_matrix(f(X, N_PATHS, rng))
        miss = np.abs(sm[:, blk("vol")].mean(axis=0) / real[blk("vol")] - 1)
        miss21 = np.abs(sm[:, blk("vol_21d")].mean(axis=0) / real[blk("vol_21d")] - 1)
        pct = (sm < real[None, :]).mean(axis=0) + 0.5 * (sm == real[None, :]).mean(axis=0)
        out = np.where((pct < 0.025) | (pct > 0.975))[0]
        share = len(out) / len(real)
        below = int((np.percentile(sm[:, blk("worst_day")], 1, axis=0) <= real[blk("worst_day")]).sum())
        sm2 = stats_matrix(f(X, 2 * N_PATHS, np.random.default_rng(SEED + 1)))
        shift = lambda nm: (np.abs(np.median(sm2[:, blk(nm)], axis=0) - np.median(sm[:, blk(nm)], axis=0)) / sm[:, blk(nm)].std(axis=0)).max()
        dv, dw = shift("vol"), shift("worst_252d")
        c1, c2, c5 = miss.max() <= 0.10, share <= 0.15, (dv < 0.10 and dw < 0.10)
        summary.append(f"| {g} | {'pass' if c1 else 'FAIL'} ({miss.max():.0%}; 21-day swing {miss21.max():.0%}) | {'pass' if c2 else 'FAIL'} ({len(out)} of {len(real)} = {share:.0%}) | "
                       f"{below} of {p} classes | {'pass' if c5 else 'FAIL'} (largest median shift: swing {dv:.2f}, worst-252d {dw:.2f}) |")
        detail += [f"### {g}: statistics where the real decade falls outside the simulated 95% range", ""] + (
            [f"- {labels[i]}: real {real[i]:+.3f}, simulated median {np.median(sm[:, i]):+.3f}, real sits at the {pct[i]:.1%} point" for i in out] or ["- none"]) + [""]
        print(g, "c1", c1, f"{miss.max():.0%}", "c2", c2, len(out), "c5", c5, f"{dv:.2f}/{dw:.2f}", flush=True)
    L += summary + [""] + detail
    (HERE / "RESULTS_DAILY_STAGE2D.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
