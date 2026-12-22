"""Candidate volatility models for gold and crypto found in the literature (19 Nov 2026; numpy and scipy only). All have Student-t shocks, work on residuals e scaled to unit sample
variance, and share one interface:
    fit(e)                 -> dict p (parameters in scaled units, 'c' = the scale, 'kind') or None when no finite fit was found
    variances(e, p)        -> array of one-step-ahead variances for every day of e and for the day after (len(e) + 1), in the units of e
    logdens(e, p)          -> array of the log predictive density of each day of e given the past (the model's own density), in the units of e
    simulate(p, z,...)    -> see `simulate_*` (added for the models that survive the forecasting screen)
Models (sources):
  bt_egarch  Beta-t-EGARCH(1,1) with leverage, a score-driven (GAS) model of the log variance, bounded influence of large returns (Harvey and Chakravarty 2008, Harvey 2013 'Dynamic models for
             volatility and heavy tails'; Creal, Koopman and Lucas 2013; Bitcoin: Troster, Tiwari, Shahbaz and Macedo 2019, Finance Research Letters 30).
  cgarch     two-component GARCH(1,1), permanent and transitory variance (Engle and Lee 1999; crypto: component and Markov-switching GARCH studies 2025).
  aparch     asymmetric power ARCH(1,1) with fitted power delta (Ding, Granger and Engle 1993; gold).
  figarch    FIGARCH(1,d,1), long memory, truncated at 500 lags (Baillie, Bollerslev and Mikkelsen 1996; Segnon and Bekiros 2020 for Bitcoin; precious-metal studies).
  msgarch    two-regime Markov-switching GARCH(1,1) with Student-t shocks, Haas-Mittnik-Paolella (2004) formulation: one GARCH variance recursion per regime fed by the observed shock,
             regime probabilities by the Hamilton filter (Ardia, Bluteau, Boudt, Catania and Trottier 2019; crypto and gold studies)."""
import math

import numpy as np
from scipy import optimize

K_LAG = 500
BIG = 1e12


def tconst(nu):
    return math.lgamma((nu + 1) / 2) - math.lgamma(nu / 2) - 0.5 * math.log(nu * math.pi)


def tlog(x, h, nu, C):
    """log density at x of a unit-variance-parameterised Student-t with variance h."""
    s2 = h * (nu - 2) / nu
    return C - 0.5 * math.log(s2) - (nu + 1) / 2 * math.log1p(x * x / (nu * s2))


def _minimize(nll, starts, bounds):
    best = None
    for x0 in starts:
        try:
            r = optimize.minimize(nll, x0, method="L-BFGS-B", bounds=bounds, options={"maxiter": 200})
        except Exception:
            continue
        if np.isfinite(r.fun) and r.fun < BIG / 10 and (best is None or r.fun < best.fun):
            best = r
    return best


def _scale(e):
    e = np.asarray(e, dtype=float)
    c = float(e.std(ddof=1))
    return e / c, c


# ------------------------------------------------------------------------------------------------------------------ Beta-t-EGARCH
def _bt(x, mu, phi, k1, k2, nu):
    lam = mu
    out = []
    s2k = (nu - 2) / nu
    for v in x:
        out.append(lam)
        h = math.exp(lam)
        t2 = v * v / (h * s2k)
        u = (nu + 1) * t2 / (nu + t2) - 1.0
        sg = 1.0 if v < 0 else (-1.0 if v > 0 else 0.0)
        lam = mu * (1 - phi) + phi * lam + k1 * u + k2 * sg * (u + 1.0)
        lam = min(max(lam, -15.0), 8.0)
    out.append(lam)
    return out


def fit_bt_egarch(e):
    x, c = _scale(e)
    xl = x.tolist()

    def nll(p):
        mu, phi, k1, k2, nu = p
        C = tconst(nu)
        lam = _bt(xl, mu, phi, k1, k2, nu)
        return -sum(tlog(v, math.exp(l), nu, C) for v, l in zip(xl, lam[:-1]))
    r = _minimize(nll, [(0.0, 0.98, 0.05, 0.0, 6.0), (0.0, 0.9, 0.1, 0.0, 4.0), (0.0, 0.995, 0.03, 0.02, 8.0)],
                  [(-3, 3), (0.5, 0.9995), (0.001, 0.8), (-0.4, 0.4), (2.3, 50)])
    if r is None:
        return None
    mu, phi, k1, k2, nu = r.x
    return {"kind": "bt_egarch", "c": c, "mu": mu, "phi": phi, "k1": k1, "k2": k2, "nu": nu, "nll": float(r.fun)}


def var_bt_egarch(e, p):
    x = (np.asarray(e, dtype=float) / p["c"]).tolist()
    return p["c"] ** 2 * np.exp(np.array(_bt(x, p["mu"], p["phi"], p["k1"], p["k2"], p["nu"])))


# ------------------------------------------------------------------------------------------------------------------ component GARCH
def _cg(x, rho, phi, a, b):
    q = h = 1.0
    out = []
    for v in x:
        out.append(h)
        v2 = v * v
        qn = 1.0 + rho * (q - 1.0) + phi * (v2 - h)
        hn = qn + a * (v2 - q) + b * (h - q)
        q, h = max(qn, 1e-8), max(hn, 1e-8)
    out.append(h)
    return out


def fit_cgarch(e):
    x, c = _scale(e)
    xl = x.tolist()

    def nll(p):
        rho, phi, a, b, nu = p
        if a + b >= rho:
            return BIG
        C = tconst(nu)
        h = _cg(xl, rho, phi, a, b)
        return -sum(tlog(v, hh, nu, C) for v, hh in zip(xl, h[:-1]))
    r = _minimize(nll, [(0.995, 0.02, 0.05, 0.8, 6.0), (0.99, 0.05, 0.08, 0.6, 4.0), (0.999, 0.01, 0.03, 0.9, 8.0)],
                  [(0.9, 0.9999), (0.0, 0.3), (0.0, 0.4), (0.0, 0.99), (2.3, 50)])
    if r is None:
        return None
    rho, phi, a, b, nu = r.x
    return {"kind": "cgarch", "c": c, "rho": rho, "phi": phi, "a": a, "b": b, "nu": nu, "nll": float(r.fun)}


def var_cgarch(e, p):
    return p["c"] ** 2 * np.array(_cg((np.asarray(e, dtype=float) / p["c"]).tolist(), p["rho"], p["phi"], p["a"], p["b"]))


# ------------------------------------------------------------------------------------------------------------------ APARCH
def _ap(x, om, a, g, b, dl):
    sd = 1.0
    out = []
    for v in x:
        out.append(max(sd, 1e-10) ** (2.0 / dl))
        sd = om + a * (abs(v) - g * v) ** dl + b * sd
    out.append(max(sd, 1e-10) ** (2.0 / dl))
    return out


def fit_aparch(e):
    x, c = _scale(e)
    xl = x.tolist()

    def nll(p):
        om, a, g, b, dl, nu = p
        C = tconst(nu)
        h = _ap(xl, om, a, g, b, dl)
        return -sum(tlog(v, hh, nu, C) for v, hh in zip(xl, h[:-1]))
    r = _minimize(nll, [(0.02, 0.08, 0.3, 0.9, 1.5, 6.0), (0.05, 0.1, 0.0, 0.85, 2.0, 5.0), (0.03, 0.05, -0.1, 0.92, 1.0, 7.0)],
                  [(1e-4, 2.0), (0.001, 0.6), (-0.95, 0.95), (0.3, 0.9995), (0.6, 3.0), (2.3, 50)])
    if r is None:
        return None
    om, a, g, b, dl, nu = r.x
    return {"kind": "aparch", "c": c, "om": om, "a": a, "g": g, "b": b, "dl": dl, "nu": nu, "nll": float(r.fun)}


def var_aparch(e, p):
    return p["c"] ** 2 * np.array(_ap((np.asarray(e, dtype=float) / p["c"]).tolist(), p["om"], p["a"], p["g"], p["b"], p["dl"]))


# ------------------------------------------------------------------------------------------------------------------ FIGARCH
def fig_weights(d, phi, beta, K=K_LAG):
    """lambda_1... lambda_K of the ARCH(infinity) form h_t = omega / (1 - beta) + sum lambda_k e^2_t-k, lambda(L) = 1 - (1 - phi L)(1 - L)^d / (1 - beta L)."""
    pi = np.empty(K + 1)
    pi[0] = 1.0
    for k in range(1, K + 1):
        pi[k] = pi[k - 1] * (k - 1 - d) / k
    psi = pi.copy()
    psi[1:] -= phi * pi[:-1]
    c = np.empty(K + 1)
    c[0] = 1.0
    for k in range(1, K + 1):
        c[k] = psi[k] + beta * c[k - 1]
    return -c[1:]


def _fig_h(x2, om, lam, beta):
    K = len(lam)
    pad = np.concatenate([np.ones(K), x2])                                  # pre-sample squared shocks = the sample variance (1 in scaled units)
    # h_t for t = 0..n (the last is the forecast): sum_k lam_k * pad[K + t - k]
    full = np.concatenate([pad, [0.0]])
    conv = np.convolve(full, np.concatenate([[0.0], lam]), mode="full")
    n = len(x2)
    return om / (1 - beta) + conv[K:K + n + 1]


def fit_figarch(e):
    x, c = _scale(e)
    x2 = x * x

    def nll(p):
        om, d, phi, beta, nu = p
        lam = fig_weights(d, phi, beta)
        if (lam < -1e-12).any() or lam.sum() >= 0.999:
            return BIG
        h = _fig_h(x2, om, lam, beta)
        if (h <= 0).any():
            return BIG
        C = tconst(nu)
        return -sum(tlog(v, hh, nu, C) for v, hh in zip(x.tolist(), h[:-1].tolist()))
    r = _minimize(nll, [(0.05, 0.4, 0.2, 0.5, 6.0), (0.05, 0.25, 0.1, 0.3, 5.0), (0.03, 0.5, 0.3, 0.6, 4.0)],
                  [(1e-4, 2.0), (0.02, 0.98), (0.0, 0.9), (0.0, 0.98), (2.3, 50)])
    if r is None:
        return None
    om, d, phi, beta, nu = r.x
    return {"kind": "figarch", "c": c, "om": om, "d": d, "phi": phi, "beta": beta, "nu": nu, "nll": float(r.fun)}


def var_figarch(e, p):
    x = np.asarray(e, dtype=float) / p["c"]
    return p["c"] ** 2 * _fig_h(x * x, p["om"], fig_weights(p["d"], p["phi"], p["beta"]), p["beta"])


# ------------------------------------------------------------------------------------------------------------------ Markov-switching GARCH (Haas, Mittnik, Paolella)
def _ms_filter(x, w1, a1, b1, w2, a2, b2, p11, p22, nu):
    """Returns (variance forecasts incl. next day, log predictive densities, prediction weights of regime 1 for each day incl. next)."""
    C = tconst(nu)
    h1 = h2 = 1.0
    xi = (1 - p22) / ((1 - p11) + (1 - p22))                                  # stationary probability of regime 1
    var, ld, w, H1, H2 = [], [], [], [], []
    for v in x:
        var.append(xi * h1 + (1 - xi) * h2)
        w.append(xi)
        H1.append(h1)
        H2.append(h2)
        f1 = math.exp(tlog(v, h1, nu, C))
        f2 = math.exp(tlog(v, h2, nu, C))
        mix = xi * f1 + (1 - xi) * f2
        ld.append(math.log(max(mix, 1e-300)))
        post = xi * f1 / max(mix, 1e-300)
        xi = post * p11 + (1 - post) * (1 - p22)
        v2 = v * v
        h1 = max(w1 + a1 * v2 + b1 * h1, 1e-8)
        h2 = max(w2 + a2 * v2 + b2 * h2, 1e-8)
    var.append(xi * h1 + (1 - xi) * h2)
    w.append(xi)
    H1.append(h1)
    H2.append(h2)
    return var, ld, w, H1, H2


def fit_msgarch(e):
    x, c = _scale(e)
    xl = x.tolist()

    def nll(p):
        w1, a1, b1, w2, a2, b2, p11, p22, nu = p
        if a1 + b1 >= 0.9995 or a2 + b2 >= 0.9995:
            return BIG
        return -sum(_ms_filter(xl, w1, a1, b1, w2, a2, b2, p11, p22, nu)[1])
    r = _minimize(nll, [(0.02, 0.05, 0.9, 0.2, 0.15, 0.8, 0.98, 0.95, 6.0), (0.05, 0.1, 0.8, 0.3, 0.2, 0.6, 0.95, 0.9, 5.0)],
                  [(1e-4, 3.0), (0.0, 0.6), (0.0, 0.995), (1e-4, 3.0), (0.0, 0.6), (0.0, 0.995), (0.6, 0.9995), (0.6, 0.9995), (2.3, 50)])
    if r is None:
        return None
    w1, a1, b1, w2, a2, b2, p11, p22, nu = r.x
    if w1 / max(1 - a1 - b1, 1e-6) > w2 / max(1 - a2 - b2, 1e-6):            # label regime 1 = the calmer one
        w1, a1, b1, w2, a2, b2, p11, p22 = w2, a2, b2, w1, a1, b1, p22, p11
    return {"kind": "msgarch", "c": c, "w1": w1, "a1": a1, "b1": b1, "w2": w2, "a2": a2, "b2": b2, "p11": p11, "p22": p22, "nu": nu, "nll": float(r.fun)}


def _ms(e, p):
    x = (np.asarray(e, dtype=float) / p["c"]).tolist()
    return _ms_filter(x, p["w1"], p["a1"], p["b1"], p["w2"], p["a2"], p["b2"], p["p11"], p["p22"], p["nu"])


def var_msgarch(e, p):
    return p["c"] ** 2 * np.array(_ms(e, p)[0])


# ------------------------------------------------------------------------------------------------------------------ GARCH-t with a calendar-gap variance multiplier (crypto)
def _gg(x, g, a, b, th):
    """Variance of each observation = h_t m_t with m_t = 1 + th (gap_t - 1): a return after a weekend or holiday covers several calendar days of a market that never closes.
    The GARCH state h is updated with the shock expressed per calendar day, e^2 / m. Returns the base variances h_t for every day and the day after."""
    h = 1.0
    out = []
    for v, gi in zip(x, g):
        out.append(h)
        m = 1.0 + th * (gi - 1.0)
        h = (1 - a - b) + a * v * v / m + b * h
    out.append(h)
    return out


def fit_garch_gap(e, g):
    x, c = _scale(e)
    xl, gl = x.tolist(), list(map(float, g))

    def nll(p):
        a, b, th, nu = p
        if a + b >= 0.9995:
            return BIG
        C = tconst(nu)
        h = _gg(xl, gl, a, b, th)
        return -sum(tlog(v, hh * (1.0 + th * (gi - 1.0)), nu, C) for v, hh, gi in zip(xl, h[:-1], gl))
    r = _minimize(nll, [(0.08, 0.9, 0.5, 4.0), (0.1, 0.85, 1.0, 3.5), (0.05, 0.93, 0.1, 6.0)], [(0.001, 0.5), (0.3, 0.995), (0.0, 2.0), (2.3, 50)])
    if r is None:
        return None
    a, b, th, nu = r.x
    return {"kind": "garch_gap", "c": c, "a": a, "b": b, "th": th, "nu": nu, "nll": float(r.fun)}


def var_garch_gap(e, g_all, p):
    """g_all: calendar gaps of every day of e AND of the day after (len(e) + 1). Returns the variance of each of those observations in the units of e."""
    x = (np.asarray(e, dtype=float) / p["c"]).tolist()
    h = np.array(_gg(x, list(map(float, g_all[:-1])), p["a"], p["b"], p["th"]))
    return p["c"] ** 2 * h * (1.0 + p["th"] * (np.asarray(g_all, dtype=float) - 1.0))


# ------------------------------------------------------------------------------------------------------------------ common entry points
FITS = {"bt_egarch": fit_bt_egarch, "cgarch": fit_cgarch, "aparch": fit_aparch, "figarch": fit_figarch, "msgarch": fit_msgarch}
VARS = {"bt_egarch": var_bt_egarch, "cgarch": var_cgarch, "aparch": var_aparch, "figarch": var_figarch, "msgarch": var_msgarch}


def variances(e, p):
    return VARS[p["kind"]](e, p)


def logdens(e, p):
    """Log predictive density of every day of e given the past (the model's own predictive density, mixture for the regime model), in the units of e."""
    e = np.asarray(e, dtype=float)
    if p["kind"] == "msgarch":
        return np.array(_ms(e, p)[1]) - math.log(p["c"])
    h = variances(e, p)[:-1]
    C = tconst(p["nu"])
    return np.array([tlog(v, hh, p["nu"], C) for v, hh in zip(e.tolist(), h.tolist())])
