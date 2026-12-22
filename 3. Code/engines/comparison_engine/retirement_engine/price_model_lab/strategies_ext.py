"""Price model lab, stage 3: extra one-class daily strategies (numpy and scipy only). Importing this module adds them to
strategies.STRATEGIES, so `strategies.walk_forward` and `summarize` work on them unchanged. Same interface and same rule as
strategies.py: all share the location `mu` (lab L-5), so they differ only in the swing and shape of the next day's return.

  gjr_garch_t   GJR-GARCH(1,1), Student-t:  h' = w + (a + g*[e<0]) e^2 + b h        (leverage; Glosten-Jagannathan-Runkle)
  egarch_t      EGARCH(1,1), Student-t:     log h' = w + b log h + a(|z|-E|z|) + g z (Nelson; no positivity limits)
  garch_skewt   GARCH(1,1) with Hansen (1994) skewed-t shocks (shape nu, skew lam)
  fhs_garch     filtered historical simulation: GARCH-t volatility times resampled standardised residuals (kernel density)
  har_t         variance from past daily, weekly and monthly mean squared returns (HAR idea on squared daily returns), t shocks
  ewma94_t, ewma97_t   RiskMetrics variance recursion (no fitted volatility parameters), t shocks
Variance targeting is used for the GARCH-type constants (long-run variance = the training variance).
"""
import math

import numpy as np
from scipy import optimize, stats

import strategies as S

_NU_GRID = (3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 15.0, 30.0)


def _tlog_consts(nu):
    return math.lgamma((nu + 1) / 2) - math.lgamma(nu / 2) - 0.5 * math.log(nu * math.pi), math.sqrt((nu - 2) / nu)


def _unit_t_nll(z, nu):
    """Negative log likelihood of unit-variance Student-t draws z."""
    c, s = _tlog_consts(nu)
    return -sum(c - (nu + 1) / 2 * math.log1p((x / s) ** 2 / nu) - math.log(s) for x in z)


def _fit_nu(z):
    return min(_NU_GRID, key=lambda nu: _unit_t_nll(z, nu))


def _t_pred(mu, sd_var, nu):
    sc = math.sqrt(sd_var) * math.sqrt((nu - 2) / nu)
    return S.Pred(lambda x: stats.t.logpdf(x, nu, mu, sc), lambda x: stats.t.cdf(x, nu, mu, sc), std=math.sqrt(sd_var))


class GjrGarchT:
    name = "gjr_garch_t"

    @staticmethod
    def _h(e, a, g, b, w, h0):
        h, out = h0, []
        for v in e:
            out.append(h)
            h = w + (a + (g if v < 0 else 0.0)) * v * v + b * h
        out.append(h)
        return out

    def fit(self, train, mu):
        e = (np.asarray(train) - mu).tolist()
        v = float(np.var(e, ddof=1))

        def nll(p):
            a, g, b, nu = p
            if a + g < 0 or a + g / 2 + b >= 0.999:
                return 1e12
            w = v * (1 - a - g / 2 - b)
            h = self._h(e, a, g, b, w, v)[:-1]
            c, s = _tlog_consts(nu)
            tot = 0.0
            for x, hh in zip(e, h):
                sd = math.sqrt(hh) * s
                y = x / sd
                tot -= c - (nu + 1) / 2 * math.log1p(y * y / nu) - math.log(sd)
            return tot

        best = min((optimize.minimize(nll, s0, method="L-BFGS-B", bounds=[(1e-4, 0.5), (-0.3, 0.8), (0.01, 0.995), (2.5, 60)])
                    for s0 in ((0.03, 0.08, 0.88, 8.0), (0.05, 0.15, 0.75, 5.0))), key=lambda r: r.fun)
        a, g, b, nu = best.x
        return a, g, b, nu, v

    def predict(self, p, history, mu):
        a, g, b, nu, v = p
        e = (np.asarray(history) - mu).tolist()
        return _t_pred(mu, self._h(e, a, g, b, v * (1 - a - g / 2 - b), v)[-1], nu)


def _abs_z_mean(nu):
    """E|z| for a unit-variance Student-t."""
    return 2 * math.sqrt(nu - 2) * math.exp(math.lgamma((nu + 1) / 2) - math.lgamma(nu / 2)) / ((nu - 1) * math.sqrt(math.pi))


class EgarchT:
    name = "egarch_t"

    @staticmethod
    def _lh(e, a, g, b, w, lh0, nu):
        ez = _abs_z_mean(nu)
        lh, out = lh0, []
        for v in e:
            out.append(lh)
            z = v / math.exp(0.5 * lh)
            lh = w + b * lh + a * (abs(z) - ez) + g * z
            lh = min(max(lh, -40.0), 5.0)
        out.append(lh)
        return out

    def fit(self, train, mu):
        e = (np.asarray(train) - mu).tolist()
        lv = math.log(float(np.var(e, ddof=1)))

        def nll(p):
            a, g, b, nu = p
            w = (1 - b) * lv
            lh = self._lh(e, a, g, b, w, lv, nu)[:-1]
            c, s = _tlog_consts(nu)
            tot = 0.0
            for x, l in zip(e, lh):
                sd = math.exp(0.5 * l) * s
                y = x / sd
                tot -= c - (nu + 1) / 2 * math.log1p(y * y / nu) - math.log(sd)
            return tot

        best = min((optimize.minimize(nll, s0, method="L-BFGS-B", bounds=[(0.0, 0.6), (-0.4, 0.4), (0.5, 0.999), (2.5, 60)])
                    for s0 in ((0.12, -0.05, 0.97, 8.0), (0.2, -0.1, 0.9, 5.0))), key=lambda r: r.fun)
        a, g, b, nu = best.x
        return a, g, b, nu, lv

    def predict(self, p, history, mu):
        a, g, b, nu, lv = p
        e = (np.asarray(history) - mu).tolist()
        return _t_pred(mu, math.exp(self._lh(e, a, g, b, (1 - b) * lv, lv, nu)[-1]), nu)


def _hansen(nu, lam):
    c = math.exp(math.lgamma((nu + 1) / 2) - math.lgamma(nu / 2)) / math.sqrt(math.pi * (nu - 2))
    a = 4 * lam * c * (nu - 2) / (nu - 1)
    b = math.sqrt(1 + 3 * lam * lam - a * a)
    return a, b, c


def _skewt_logpdf(z, nu, lam, a, b, c):
    d = (1 - lam) if z < -a / b else (1 + lam)
    return math.log(b) + math.log(c) - (nu + 1) / 2 * math.log1p(((b * z + a) / d) ** 2 / (nu - 2))


def _skewt_cdf(z, nu, lam, a, b):
    s = math.sqrt(nu / (nu - 2))
    if z < -a / b:
        return (1 - lam) * float(stats.t.cdf(s * (b * z + a) / (1 - lam), nu))
    return (1 - lam) / 2 + (1 + lam) * (float(stats.t.cdf(s * (b * z + a) / (1 + lam), nu)) - 0.5)


class GarchSkewT:
    name = "garch_skewt"

    def fit(self, train, mu):
        e = (np.asarray(train) - mu).tolist()
        v = float(np.var(e, ddof=1))

        def nll(p):
            al, be, nu, lam = p
            if al + be >= 0.999:
                return 1e12
            a, b, c = _hansen(nu, lam)
            h = S._garch_h(e, al, be, v * (1 - al - be), v)[:-1]
            tot = 0.0
            for x, hh in zip(e, h):
                sd = math.sqrt(hh)
                tot -= _skewt_logpdf(x / sd, nu, lam, a, b, c) - math.log(sd)
            return tot

        best = min((optimize.minimize(nll, s0, method="L-BFGS-B", bounds=[(1e-4, 0.6), (0.01, 0.995), (2.5, 60), (-0.9, 0.9)])
                    for s0 in ((0.08, 0.85, 8.0, -0.1), (0.15, 0.6, 5.0, 0.0))), key=lambda r: r.fun)
        al, be, nu, lam = best.x
        return al, be, nu, lam, v

    def predict(self, p, history, mu):
        al, be, nu, lam, v = p
        e = (np.asarray(history) - mu).tolist()
        sd = math.sqrt(S._garch_h(e, al, be, v * (1 - al - be), v)[-1])
        a, b, c = _hansen(nu, lam)
        return S.Pred(lambda x: _skewt_logpdf((x - mu) / sd, nu, lam, a, b, c) - math.log(sd),
                      lambda x: _skewt_cdf((x - mu) / sd, nu, lam, a, b), std=sd)


class FhsGarch:
    name = "fhs_garch"

    def __init__(self):
        self._g = S.GarchT()

    def fit(self, train, mu):
        return self._g.fit(train, mu)

    def predict(self, p, history, mu):
        a, b, nu, v = p
        e = np.asarray(history) - mu
        h = S._garch_h(e.tolist(), a, b, v * (1 - a - b), v)
        z = e / np.sqrt(np.array(h[:-1]))
        kde, sdn = stats.gaussian_kde(z), math.sqrt(h[-1])
        return S.Pred(lambda x: math.log(max(float(kde((x - mu) / sdn)[0]), 1e-300)) - math.log(sdn),
                      lambda x: float(kde.integrate_box_1d(-np.inf, (x - mu) / sdn)), std=sdn)


class HarT:
    name = "har_t"

    @staticmethod
    def _features(r2, t):
        return [1.0, r2[t - 1], float(np.mean(r2[t - 5:t])), float(np.mean(r2[t - 22:t]))]

    def fit(self, train, mu):
        e = np.asarray(train) - mu
        r2 = e * e
        v = float(np.var(e, ddof=1))
        X = np.array([self._features(r2, t) for t in range(22, len(e))])
        coef = np.linalg.lstsq(X, r2[22:], rcond=None)[0]
        h = np.maximum(X @ coef, 0.2 * v)
        nu = _fit_nu((e[22:] / np.sqrt(h)).tolist())
        return coef, nu, v

    def predict(self, p, history, mu):
        coef, nu, v = p
        r2 = (np.asarray(history) - mu) ** 2
        h = max(float(np.dot(coef, self._features(np.append(r2, 0.0), len(r2)))), 0.2 * v)
        return _t_pred(mu, h, nu)


class EwmaT:
    def __init__(self, lam):
        self.lam, self.name = lam, f"ewma{int(round(lam * 100))}_t"

    def _h(self, e, v0):
        h = v0
        for x in e:
            h = self.lam * h + (1 - self.lam) * x * x
        return h

    def fit(self, train, mu):
        e = (np.asarray(train) - mu).tolist()
        v = float(np.var(e, ddof=1))
        h, z = v, []
        for x in e:
            z.append(x / math.sqrt(h))
            h = self.lam * h + (1 - self.lam) * x * x
        return _fit_nu(z), v

    def predict(self, p, history, mu):
        nu, v = p
        return _t_pred(mu, self._h((np.asarray(history) - mu).tolist(), v), nu)


for _s in (GjrGarchT(), EgarchT(), GarchSkewT(), FhsGarch(), HarT(), EwmaT(0.94), EwmaT(0.97)):
    S.STRATEGIES[_s.name] = _s
EXT_NAMES = ["gjr_garch_t", "egarch_t", "garch_skewt", "fhs_garch", "har_t", "ewma94_t", "ewma97_t"]
