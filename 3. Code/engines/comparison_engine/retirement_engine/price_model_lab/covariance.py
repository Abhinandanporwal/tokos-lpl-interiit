"""Price model lab, stage 2a: how the classes move together (covariance and correlation strategies).

Each strategy gives the covariance matrix of NEXT month's real log returns of all classes, from the months before.
Location is the running mean vector for every strategy (lab L-5). Score = Gaussian log density of the realised month
(multivariate normal; fat-tailed multivariate shapes are not tested, lab L-20).
Strategies:  sample          plain sample covariance (the team's fixed table, RE-62)
             lw_constcorr    sample volatilities, correlations shrunk toward their average (Ledoit-Wolf style intensity)
             ewma97          exponentially weighted covariance, lambda 0.97 (lab L-21)
             ccc_sample      GARCH(1,1)-t volatilities times the sample correlation (constant correlation)
             ccc_lw          GARCH volatilities times the shrunk correlation
             dcc             GARCH volatilities times Engle's dynamic conditional correlation (a, b by maximum likelihood)
"""
import math

import numpy as np
from scipy import optimize

import strategies as S

COV_NAMES = ["sample", "lw_constcorr", "ewma97", "ccc_sample", "ccc_lw", "dcc"]


def _corr(C):
    d = np.sqrt(np.diag(C))
    return C / np.outer(d, d)


def shrunk_corr(Z):
    """Correlation of standardised columns Z (n x p), shrunk toward the constant average correlation.
    Intensity = b2 / d2 (Ledoit-Wolf 2004 form, applied to a constant-correlation target; the estimation covariance
    between sample and target is ignored: lab L-22)."""
    n, p = Z.shape
    R = np.corrcoef(Z, rowvar=False)
    rbar = (R.sum() - p) / (p * (p - 1))
    T = np.full((p, p), rbar)
    np.fill_diagonal(T, 1.0)
    d2 = ((R - T) ** 2).sum() / p
    b2 = float(((np.einsum('ti,tj->tij', Z, Z) - R) ** 2).sum()) / (n * n * p)
    k = 0.0 if d2 <= 0 else min(max(min(b2, d2) / d2, 0.0), 1.0)
    return k * T + (1 - k) * R, k


def garch_state(train, mu):
    """Per class: fitted GARCH(1,1)-t parameters from `train`."""
    g = S.GarchT()
    return [g.fit(train[:, j], mu[j]) for j in range(train.shape[1])]


def garch_std_and_next(hist, mu, params):
    """Standardised residual history (n x p) and next-month standard deviations (p,) under fitted GARCH parameters."""
    n, p = hist.shape
    Z, nxt = np.zeros((n, p)), np.zeros(p)
    for j in range(p):
        a, b, nu, v = params[j]
        e = (hist[:, j] - mu[j]).tolist()
        h = S._garch_h(e, a, b, v * (1 - a - b), v)
        Z[:, j] = np.array(e) / np.sqrt(h[:-1])
        nxt[j] = math.sqrt(h[-1])
    return Z, nxt


def _dcc_path(Z, Qbar, a, b):
    """Returns the list of R_t for t = 1..n and the next-step R_(n+1)."""
    Q, Rs = Qbar.copy(), []
    for z in Z:
        Rs.append(_corr(Q))
        Q = (1 - a - b) * Qbar + a * np.outer(z, z) + b * Q
    return Rs, _corr(Q)


def dcc_fit(Z, Qbar):
    def nll(x):
        a, b = x
        if a < 0 or b < 0 or a + b >= 0.995:
            return 1e12
        Rs, _ = _dcc_path(Z, Qbar, a, b)
        t = 0.0
        for R, z in zip(Rs, Z):
            sign, ld = np.linalg.slogdet(R)
            t += ld + z @ np.linalg.solve(R, z) - z @ z
        return 0.5 * t
    r = optimize.minimize(nll, [0.03, 0.90], method="Nelder-Mead", options={"xatol": 1e-3, "fatol": 1e-3, "maxiter": 80})
    a, b = r.x
    return (max(a, 0.0), max(b, 0.0)) if a + b < 0.995 and a >= 0 and b >= 0 else (0.0, 0.0)


def walk_forward_cov(X, t0, refit=3, names=COV_NAMES, ewma_init=24, market_col=0):
    """X: n x p matrix of real log returns. Returns {name: [log score per month]}."""
    n, p = X.shape
    out = {nm: [] for nm in names}
    cache = {}
    for t in range(t0, n):
        hist, mu = X[:t], X[:t].mean(axis=0)
        x = X[t]
        d = hist - mu
        sd = d.std(axis=0, ddof=1)
        covs = {}
        covs["sample"] = np.cov(hist, rowvar=False)
        Rlw, _ = shrunk_corr(d / sd)
        covs["lw_constcorr"] = np.outer(sd, sd) * Rlw
        for nm in names:  # names such as ewma94 or ewma97: decay = number / 100
            if nm.startswith("ewma") and nm[4:].isdigit():
                lam, E = int(nm[4:]) / 100, np.cov(hist[:ewma_init], rowvar=False)
                for row in d[ewma_init:]:
                    E = lam * E + (1 - lam) * np.outer(row, row)
                covs[nm] = E
        if "ewma_vol_constcorr" in names:  # EWMA 0.97 variances with the full-history sample correlation
            E = np.cov(hist[:ewma_init], rowvar=False)
            for row in d[ewma_init:]:
                E = 0.97 * E + 0.03 * np.outer(row, row)
            s_e = np.sqrt(np.diag(E))
            covs["ewma_vol_constcorr"] = np.outer(s_e, s_e) * np.corrcoef(hist, rowvar=False)
        for nm in names:  # principal-component factor covariance: k factors plus a diagonal, k = number in the name
            if nm.startswith("pca"):
                k = int(nm[3])
                S0 = np.cov(hist, rowvar=False)
                w, V = np.linalg.eigh(S0)
                w, V = w[::-1][:k], V[:, ::-1][:, :k]
                F = (V * w) @ V.T
                covs[nm] = F + np.diag(np.maximum(np.diag(S0) - np.diag(F), 1e-3 * np.diag(S0)))
        if "stress_switch" in names:  # calm or turbulent covariance, chosen by the market's last 21-day swing against the median so far
            m_ = X[:t, market_col]
            rv = np.array([m_[i - 21:i].std() for i in range(21, t + 1)])      # rv[j] = swing of the 21 days before day j + 21
            med = float(np.median(rv[:-1])) if len(rv) > 1 else float(rv[-1])
            lab = rv[:-1] > med                                                # label of day i = 21.. t - 1
            days_ = hist[21:]
            hi, lo = days_[lab], days_[~lab]
            Sh = np.cov(hi, rowvar=False) if len(hi) > p + 5 else covs["sample"]
            Sl = np.cov(lo, rowvar=False) if len(lo) > p + 5 else covs["sample"]
            covs["stress_switch"] = Sh if rv[-1] > med else Sl
        if any(nm in names for nm in ("ccc_sample", "ccc_lw", "dcc")):
            if "g" not in cache or (t - t0) % refit == 0:
                cache["g"] = garch_state(hist, mu)
                cache["dcc"] = None
            Z, nxt = garch_std_and_next(hist, mu, cache["g"])
            Rs = np.corrcoef(Z, rowvar=False)
            Rl, _ = shrunk_corr(Z)
            covs["ccc_sample"] = np.outer(nxt, nxt) * Rs
            covs["ccc_lw"] = np.outer(nxt, nxt) * Rl
            if "dcc" in names:
                if cache["dcc"] is None or (t - t0) % refit == 0:
                    cache["dcc"] = dcc_fit(Z, Rl)
                a, b = cache["dcc"]
                _, Rn = _dcc_path(Z, Rl, a, b)
                covs["dcc"] = np.outer(nxt, nxt) * Rn
        for nm in names:
            C = covs[nm] + 1e-12 * np.eye(p)
            r = x - mu
            sign, ld = np.linalg.slogdet(C)
            out[nm].append(float(-0.5 * (p * math.log(2 * math.pi) + ld + r @ np.linalg.solve(C, r))))
    return out


def summarize_cov(res, hac_lags=0):
    names = list(res)
    ls = {n: np.array(res[n]) for n in names}
    best = max(names, key=lambda n: ls[n].mean())
    m = len(ls[best])
    rows = []
    for n in names:
        d = ls[best] - ls[n]
        se = S.hac_se(d, hac_lags) if hac_lags else d.std(ddof=1) / math.sqrt(m) + 1e-300
        t = 0.0 if n == best else float(d.mean() / se)
        rows.append({"strategy": n, "mean_logscore": float(ls[n].mean()), "gap_to_best": float(d.mean()), "t_vs_best": t,
                     "retained": bool(t <= 2.0), "months": m})
    return best, rows
