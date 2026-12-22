"""Stage 2d: simulate 117-month histories of all 11 classes with four generators and run the team's checks
(PRICE_MODEL_SPEC.md section 8, checks 1, 2, 3, 5). Run from the project folder:
    python -I price_model_lab/run_stage2d.py        (writes price_model_lab/RESULTS_STAGE2D.md)

Generators (all fitted on the same 117 real months, so this is an in-sample fit check, lab L-28):
  g1_normal_cov      independent normal months, sample covariance (the baseline, RE-58 and RE-62)
  g2_student_t_copula  Student-t months per class (own degrees of freedom), Gaussian copula with the sample correlation
  g3_ccc_garch_t     GARCH(1,1)-t volatility per class, constant correlation of the standardised shocks (CCC-GARCH)
  g4_stationary_bootstrap  whole months resampled in blocks of random length, mean 6 (Politis-Romano style, L-29)
Checks: (1) reproduces inputs: mean simulated swing within 10% of the real swing for every class;
        (2) looks like the real decade: share of the 67 statistics where the real value falls outside the 2.5%-97.5% range of the
            simulations, passing at 15% or less (5% expected by chance, L-30);
        (3) sane extremes: worst simulated month and worst simulated 12 months are reported next to the real ones;
        (5) stable: when paths go from N to 2N the median swing and median worst 12 months of every class move by less than 0.1 of
            that statistic's own standard deviation across paths (Monte Carlo noise level, L-31)."""
import math
import pathlib
import sys

import numpy as np
from scipy import stats

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from retirement import price_data as pdm  # noqa: E402
import covariance as C  # noqa: E402
import strategies as S  # noqa: E402

N_PATHS, SEED, BLOCK = 2000, 20261117, 6.0
GEN = ["g1_normal_cov", "g2_student_t_copula", "g3_ccc_garch_t", "g4_stationary_bootstrap"]


def sim_normal(X, n, rng):
    return rng.multivariate_normal(X.mean(0), np.cov(X, rowvar=False), size=(n, X.shape[0]))


def _copula_u(R, n, T, rng):
    return stats.norm.cdf(rng.multivariate_normal(np.zeros(len(R)), R, size=(n, T)))


def sim_t_copula(X, n, rng):
    T, p = X.shape
    mu, sd = X.mean(0), X.std(0, ddof=1)
    nus = [min(max(stats.t.fit(X[:, j], floc=mu[j])[0], 2.5), 100.0) for j in range(p)]
    U = _copula_u(np.corrcoef(X, rowvar=False), n, T, rng)
    out = np.empty((n, T, p))
    for j in range(p):
        out[:, :, j] = mu[j] + sd[j] * stats.t.ppf(U[:, :, j], nus[j]) * math.sqrt((nus[j] - 2) / nus[j])
    return out


def sim_ccc_garch(X, n, rng):
    T, p = X.shape
    mu = X.mean(0)
    params = C.garch_state(X, mu)
    Z, _ = C.garch_std_and_next(X, mu, params)
    R = np.corrcoef(Z, rowvar=False)
    G = rng.multivariate_normal(np.zeros(p), R, size=(n, T))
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


SIMS = dict(zip(GEN, (sim_normal, sim_t_copula, sim_ccc_garch, sim_bootstrap)))


def stats_matrix(P):
    """P: paths x months x classes (log returns) -> paths x (6 per class + 1) statistics."""
    n, T, p = P.shape
    c = np.cumsum(P, axis=1)
    roll12 = c[:, 12:, :] - c[:, :-12, :]
    dd = (c - np.maximum.accumulate(c, axis=1)).min(axis=1)
    sq = P * P
    ac = np.empty((n, p))
    d = sq - sq.mean(axis=1, keepdims=True)
    ac = (d[:, 1:, :] * d[:, :-1, :]).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-300)
    kurt = stats.kurtosis(P, axis=1)
    vol = P.std(axis=1, ddof=1) * math.sqrt(12)
    worst1, worst12 = P.min(axis=1), roll12.min(axis=1)
    avgcorr = np.empty(n)
    for i in range(n):
        R = np.corrcoef(P[i], rowvar=False)
        avgcorr[i] = (np.nansum(R) - p) / (p * (p - 1))
    cols = [vol, worst1, worst12, dd, kurt, ac]
    return np.concatenate(cols + [avgcorr[:, None]], axis=1), ["vol", "worst_month", "worst_12m", "max_drawdown", "excess_kurtosis", "sq_autocorr"]


def main():
    res, _, _ = pdm.class_real_returns(ROOT / "inputs" / "ASSET_DATA_V2")
    classes = list(res)
    months = sorted(set.intersection(*(set(res[c]) for c in classes)))
    X = np.log1p(np.column_stack([[res[c][m] for m in months] for c in classes]))
    p = len(classes)
    real, snames = stats_matrix(X[None])
    real = real[0]
    labels = [f"{s} {c}" for s in snames for c in classes] + ["avg_pairwise_corr"]
    L = ["# Stage 2d results: generators against the real decade, and the team's checks", "",
         f"Real data: {len(months)} months ({months[0]} to {months[-1]}), 11 classes, real log returns. {N_PATHS} simulated 117-month histories per generator, "
         f"seed {SEED}. Generators are fitted on these same months, so this checks the fit of the shape (L-28); it does not test forecasting. "
         "Statistics per class: yearly swing, worst month, worst 12 months, deepest fall, excess kurtosis, month-to-month link of squared returns (clustering); "
         "plus the average pairwise correlation (67 in all).", ""]
    summary = ["| Generator | Check 1: swings reproduced (largest miss) | Check 2: real stats outside 2.5%-97.5% | Check 3: can it make the real worst month? | Check 5: stable at 2N |", "|---|---|---|---|---|"]
    detail = []
    for g, f in SIMS.items():
        rng = np.random.default_rng(SEED)
        P = f(X, N_PATHS, rng)
        sm, _ = stats_matrix(P)
        vol_sim, vol_real = sm[:, :p].mean(axis=0), real[:p]
        miss = np.abs(vol_sim / vol_real - 1)
        pct = (sm < real[None, :]).mean(axis=0) + 0.5 * (sm == real[None, :]).mean(axis=0)
        out = np.where((pct < 0.025) | (pct > 0.975))[0]
        share = len(out) / len(real)
        wm_sim1 = np.percentile(sm[:, p:2 * p], 1, axis=0)
        below = int((wm_sim1 <= real[p:2 * p]).sum())
        rng2 = np.random.default_rng(SEED + 1)
        P2 = f(X, 2 * N_PATHS, rng2)
        sm2, _ = stats_matrix(P2)
        dv = (np.abs(np.median(sm2[:, :p], axis=0) - np.median(sm[:, :p], axis=0)) / sm[:, :p].std(axis=0)).max()
        dw = (np.abs(np.median(sm2[:, 2 * p:3 * p], axis=0) - np.median(sm[:, 2 * p:3 * p], axis=0)) / sm[:, 2 * p:3 * p].std(axis=0)).max()
        c1, c2, c5 = miss.max() <= 0.10, share <= 0.15, (dv < 0.10 and dw < 0.10)
        summary.append(f"| {g} | {'pass' if c1 else 'FAIL'} ({miss.max():.0%}) | {'pass' if c2 else 'FAIL'} ({len(out)} of {len(real)} = {share:.0%}) | "
                       f"{below} of {p} classes: the generator makes a month as bad as the real worst in at least 1% of paths | {'pass' if c5 else 'FAIL'} (largest median shift: swing {dv:.2f}, worst-12m {dw:.2f} of a standard deviation) |")
        detail += [f"### {g}: statistics where the real decade falls outside the simulated 95% range", ""] + (
            [f"- {labels[i]}: real {real[i]:+.3f}, simulated median {np.median(sm[:, i]):+.3f}, real sits at the {pct[i]:.1%} point" for i in out] or ["- none"]) + [""]
        print(g, "c1", c1, f"{miss.max():.0%}", "c2", c2, len(out), "c5", c5, flush=True)
    L += summary + [""] + detail
    (HERE / "RESULTS_STAGE2D.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
