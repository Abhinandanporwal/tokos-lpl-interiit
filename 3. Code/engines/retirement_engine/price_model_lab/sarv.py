"""AR-SARV: the autoregressive stochastic-volatility model of Fleming and Kirby (2003) as used by Koch, Jeleskovic and Younas (2024, arXiv 2401.03393)
for Bitcoin, here for every asset class (numpy and scipy only).

Model (residual e_t of the mean equation, scaled to unit sample sd):
    e_t     = sigma_t z_t                       z_t unit-variance shock, E|z| = b
    sigma_t = m + beta (sigma_{t-1} - m) + q u_{t-1}   (an AR(1) for the VOLATILITY itself; u_t has no link to sigma: the state noise is homoscedastic)
Observation of the Kalman filter: y_t = |e_t| = b sigma_t + w_t,   Var(w_t) = (1 - b^2)(s^2 + P)   (heteroscedastic, from Var|z| = 1 - b^2)
Filter (paper eq. 15-19):  s_t|t-1 = m + beta (s_t-1|t-1 - m);  P_t|t-1 = beta^2 P_t-1|t-1 + Q;  K = b P / (b^2 P + R);  s_t|t = s_t|t-1 + K (y_t - b s_t|t-1)
Estimation: least squares (paper eq. 20), sum (y_t - b s_t|t-1)^2, Nelder-Mead from several starts, parameters kept inside their admissible region by a transform.
Initial values (paper): s_1|0 = m, P_1|0 = Q / (1 - beta^2).
Forecast of the next day's variance: s_t+1|t^2 (the paper's reading, 'sarv') or s^2 + P (the second moment of sigma, 'sarv_p').

Deviations from the paper, recorded in AR_SARV_COMPARISON.md: Student-t shocks with the class's own degrees of freedom (b = E|z| of the unit-variance t, not the normal's 0.798);
a fixed refit interval instead of a daily one; one mean (the sample mean seen so far) for every method instead of a fitted ARMA.
SARV has no shock distribution of its own in the paper: `simulate` adds one (z from the caller, u standard normal), a variance-targeting factor (optional) and a floor on sigma."""
import math

import numpy as np
from scipy import optimize

FLOOR = 0.05          # sigma is kept above FLOOR * m in simulation (a Gaussian AR(1) can go negative; reflected at a small positive floor)


def abs_z_mean(nu):
    """E|z| for a unit-variance Student-t (nu > 2)."""
    return 2 * math.sqrt(nu - 2) * math.exp(math.lgamma((nu + 1) / 2) - math.lgamma(nu / 2)) / ((nu - 1) * math.sqrt(math.pi))


def kalman(y, m, beta, q, b):
    """One pass. Returns (s_pred, p_pred, sse): the one-step-ahead predicted volatility and its variance for every y_t and for the day after the last,
    and the least-squares target (sum of squared one-step errors)."""
    k = 1.0 - b * b
    Q = q * q
    s, P = m, Q / (1.0 - beta * beta)
    sp, pp = [], []
    sse = 0.0
    for v in y:
        if s < 1e-6:
            s = 1e-6
        sp.append(s)
        pp.append(P)
        err = v - b * s
        sse += err * err
        S = b * b * P + k * (s * s + P)
        K = b * P / S
        sf = s + K * err
        Pf = P - K * b * P
        s = m + beta * (sf - m)
        P = beta * beta * Pf + Q
    if s < 1e-6:
        s = 1e-6
    sp.append(s)
    pp.append(P)
    return np.array(sp), np.array(pp), sse


def _unpack(t):
    return math.exp(t[0]), 1.0 / (1.0 + math.exp(-t[1])) * 0.999, math.exp(t[2])


def fit(e, nu):
    """Least-squares AR-SARV on residuals e (any scale). nu = degrees of freedom of the unit-variance t shock, or None for the paper's normal shocks.
    Returns a dict of parameters in the scaled units plus the scale c."""
    e = np.asarray(e, dtype=float)
    c = float(e.std(ddof=1))
    y = np.abs(e) / c
    b = math.sqrt(2 / math.pi) if nu is None else abs_z_mean(nu)          # nu = None: the paper's constants (normal shocks)
    ybar = float(y.mean())

    def obj(t):
        m, beta, q = _unpack(t)
        if not (0.02 < m < 20.0) or q > 5.0:
            return 1e12
        return kalman(y, m, beta, q, b)[2]

    best = None
    for beta0, q0 in ((0.97, 0.10), (0.85, 0.25), (0.60, 0.35)):
        t0 = [math.log(ybar / b), math.log(beta0 / 0.999 / (1 - beta0 / 0.999)), math.log(q0)]
        r = optimize.minimize(obj, t0, method="Nelder-Mead", options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 600})
        if best is None or r.fun < best.fun:
            best = r
    m, beta, q = _unpack(best.x)
    return {"m": m, "beta": beta, "q": q, "c": c, "b": b, "nu": nu, "sse": float(best.fun)}


def variance_forecasts(e, params, with_p=False):
    """One-step-ahead variance forecasts for every day of e and for the day after (length len(e) + 1), in the units of e."""
    sp, pp, _ = kalman(np.abs(np.asarray(e, dtype=float)) / params["c"], params["m"], params["beta"], params["q"], params["b"])
    return params["c"] ** 2 * (sp * sp + (pp if with_p else 0.0))


def standardised_residuals(e, params):
    """e_t / (c s_t|t-1): the shocks the model implies (for the cross-class correlation of a generator)."""
    sp, _, _ = kalman(np.abs(np.asarray(e, dtype=float)) / params["c"], params["m"], params["beta"], params["q"], params["b"])
    return np.asarray(e, dtype=float) / (params["c"] * sp[:-1])


def stationary_second_moment(params):
    """E[sigma^2] of the fitted state, in the scaled units (the observed series has variance 1 by construction)."""
    return params["m"] ** 2 + params["q"] ** 2 / (1.0 - params["beta"] ** 2)


def simulate(params, z, u, variance_target=True, mu=0.0):
    """z, u: n x T arrays (unit-variance shocks, standard normal state innovations) -> n x T simulated log returns.
    variance_target: multiply sigma by kappa so that E[sigma^2] equals the sample variance (as GARCH's variance targeting does)."""
    n, T = z.shape
    m, beta, q, c = params["m"], params["beta"], params["q"], params["c"]
    kappa = 1.0 / math.sqrt(stationary_second_moment(params)) if variance_target else 1.0
    out = np.empty((n, T))
    s = np.full(n, m)
    for t in range(T):
        out[:, t] = mu + c * kappa * s * z[:, t]
        s = np.maximum(m + beta * (s - m) + q * u[:, t], FLOOR * m)
    return out


# ------------------------------------------------------------------------------------------------------------- SR-SARV (the paper's other model)
def kalman_sr(y, m, beta, q, kappa_m1=2.0):
    """SR-SARV: the VARIANCE follows an AR(1), h_t = m(1-beta) + beta h_t-1 + sqrt(h_t-1) u_t-1 (state noise variance q^2 h), observed through y_t = e_t^2 = h_t z_t^2,
    Var(y | h) = (kappa - 1) h^2 with kappa = 3 for normal shocks (kappa_m1 = 2). Returns (s_pred, p_pred, sse) as in `kalman`."""
    s, P = m, q * q * m / (1.0 - beta * beta)
    sp, pp = [], []
    sse = 0.0
    for v in y:
        if s < 1e-6:
            s = 1e-6
        sp.append(s)
        pp.append(P)
        err = v - s
        sse += err * err
        K = P / (P + kappa_m1 * (s * s + P))
        sf = s + K * err
        Pf = P - K * P
        if sf < 1e-6:
            sf = 1e-6
        s = m + beta * (sf - m)
        P = beta * beta * Pf + q * q * sf
    if s < 1e-6:
        s = 1e-6
    sp.append(s)
    pp.append(P)
    return np.array(sp), np.array(pp), sse


def fit_sr(e):
    """Least-squares SR-SARV on residuals e (normal-shock moments as in the paper). Parameters in units of the sample variance of e."""
    e = np.asarray(e, dtype=float)
    c2 = float(e.var(ddof=1))
    y = e * e / c2

    def obj(t):
        m, beta, q = math.exp(t[0]), 1.0 / (1.0 + math.exp(-t[1])) * 0.999, math.exp(t[2])
        if not (0.05 < m < 20.0) or q > 5.0:
            return 1e12
        return kalman_sr(y, m, beta, q)[2]

    best = None
    for beta0, q0 in ((0.95, 0.3), (0.8, 0.5), (0.5, 0.5)):
        t0 = [0.0, math.log(beta0 / 0.999 / (1 - beta0 / 0.999)), math.log(q0)]
        r = optimize.minimize(obj, t0, method="Nelder-Mead", options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 600})
        if best is None or r.fun < best.fun:
            best = r
    t = best.x
    return {"m": math.exp(t[0]), "beta": 1.0 / (1.0 + math.exp(-t[1])) * 0.999, "q": math.exp(t[2]), "c2": c2, "sse": float(best.fun)}


def variance_forecasts_sr(e, params):
    """One-step-ahead variance forecasts for every day of e and the day after, in the units of e (the filtered variance state)."""
    e = np.asarray(e, dtype=float)
    sp, _, _ = kalman_sr(e * e / params["c2"], params["m"], params["beta"], params["q"])
    return params["c2"] * sp


def simulate_sr(params, z, u, mu=0.0):
    """SR-SARV paths: h_t+1 = m (1 - beta) + beta h_t + q sqrt(h_t) u_t (floored at 0.05 m), returns c sqrt(h_t) z_t. z, u: n x T."""
    n, T = z.shape
    m, beta, q, c = params["m"], params["beta"], params["q"], math.sqrt(params["c2"])
    out = np.empty((n, T))
    h = np.full(n, m)
    for t in range(T):
        out[:, t] = mu + c * np.sqrt(h) * z[:, t]
        h = np.maximum(m * (1 - beta) + beta * h + q * np.sqrt(h) * u[:, t], FLOOR * m)
    return out
