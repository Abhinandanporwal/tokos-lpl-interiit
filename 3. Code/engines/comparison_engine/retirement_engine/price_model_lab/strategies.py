"""Price model lab, stage 1: one-class monthly return strategies (numpy and scipy only, no installs).

Every strategy models the next month's REAL LOG return of one asset class. All strategies share the SAME location
(the mean of the data seen so far, passed in as `mu`), so a strategy can only win on risk structure: size of swings,
fat tails, clustering of bad months, month-to-month carry-over. The borrowed long-run average (RE-36) is applied later,
when paths are generated; it is not part of the comparison (lab ASSUMPTIONS.md, L-5).

Interface: s.fit(train, mu) -> params;  s.predict(params, history, mu) -> Pred(logpdf, cdf) for the next month.
`history` is everything seen so far; refitting can be less frequent than predicting.
"""
import math

import numpy as np
from scipy import optimize, stats


class Pred:
    def __init__(self, logpdf, cdf, std=None):
        self.logpdf, self.cdf, self.std = logpdf, cdf, std  # std: predictive standard deviation where a strategy gives one


def _sig(z):
    return 1.0 / (1.0 + math.exp(-z))


class Normal:
    """Baseline (RE-58): independent normal months on the log scale."""
    name = "normal"

    def fit(self, train, mu):
        return float(np.std(train, ddof=1))

    def predict(self, sd, history, mu):
        return Pred(lambda x: stats.norm.logpdf(x, mu, sd), lambda x: stats.norm.cdf(x, mu, sd))


class StudentT:
    """Independent months with fat tails (Student-t, degrees of freedom fitted, bounded 2.5 to 100)."""
    name = "student_t"

    def fit(self, train, mu):
        df, _, sc = stats.t.fit(train, floc=mu)
        df = min(max(df, 2.5), 100.0)
        sc = stats.t.fit(train, fdf=df, floc=mu)[2]
        return df, sc

    def predict(self, p, history, mu):
        df, sc = p
        return Pred(lambda x: stats.t.logpdf(x, df, mu, sc), lambda x: stats.t.cdf(x, df, mu, sc))


class Bootstrap:
    """Resampling of past months. One step ahead a (recentred) resample is a kernel density of the past months;
    block length matters only for multi-month dependence, which this one-step score cannot see (L-9)."""
    name = "bootstrap_kde"

    def fit(self, train, mu):
        return None

    def predict(self, p, history, mu):
        k = stats.gaussian_kde(history)
        return Pred(lambda x: math.log(max(float(k(x)[0]), 1e-300)), lambda x: float(k.integrate_box_1d(-np.inf, x)))


class AR1:
    """Normal months with month-to-month carry-over (the team found 0.68 for cash, RE-61)."""
    name = "ar1_normal"

    def fit(self, train, mu):
        d = np.asarray(train) - mu
        phi = float(np.clip(np.dot(d[1:], d[:-1]) / max(np.dot(d[:-1], d[:-1]), 1e-18), -0.95, 0.95))
        return phi, float(np.std(d[1:] - phi * d[:-1], ddof=1))

    def predict(self, p, history, mu):
        phi, sd = p
        m = mu + phi * (history[-1] - mu)
        return Pred(lambda x: stats.norm.logpdf(x, m, sd), lambda x: stats.norm.cdf(x, m, sd))


def _garch_h(e, a, b, omega, h0):
    """Conditional variances h_1..h_(n+1) for shocks e_1..e_n (h_(n+1) is the next month's)."""
    h, out = h0, []
    for v in e:
        out.append(h)
        h = omega + a * v * v + b * h
    out.append(h)
    return out


class GarchT:
    """GARCH(1,1) with Student-t shocks: bad months cluster (variance targeting keeps the parameter count at 3)."""
    name = "garch11_t"

    def fit(self, train, mu):
        e = (np.asarray(train) - mu).tolist()
        v = float(np.var(e, ddof=1))

        def nll(p):
            a, b, nu = p
            if a + b >= 0.999:
                return 1e12
            omega = v * (1 - a - b)
            h = _garch_h(e, a, b, omega, v)[:-1]
            s = math.sqrt((nu - 2) / nu)
            c = math.lgamma((nu + 1) / 2) - math.lgamma(nu / 2) - 0.5 * math.log(nu * math.pi)
            tot = 0.0
            for x, hh in zip(e, h):
                sd = math.sqrt(hh) * s
                y = x / sd
                tot -= c - (nu + 1) / 2 * math.log1p(y * y / nu) - math.log(sd)
            return tot

        best = min((optimize.minimize(nll, s0, method="L-BFGS-B", bounds=[(1e-4, 0.6), (0.01, 0.995), (2.5, 60)])
                    for s0 in ((0.08, 0.85, 8.0), (0.15, 0.6, 5.0))), key=lambda r: r.fun)
        a, b, nu = best.x
        return a, b, nu, v

    def predict(self, p, history, mu):
        a, b, nu, v = p
        e = np.asarray(history) - mu
        sd = math.sqrt(_garch_h(e.tolist(), a, b, v * (1 - a - b), v)[-1]) * math.sqrt((nu - 2) / nu)
        return Pred(lambda x: stats.t.logpdf(x, nu, mu, sd), lambda x: stats.t.cdf(x, nu, mu, sd))


def _npdf(x, sd):
    return math.exp(-0.5 * (x / sd) ** 2) / (sd * 2.5066282746310002)


def _hamilton(e, s1, s2, p11, p22):
    """Filtered probability of the calm state after each month; returns (log-likelihood, P(calm at end))."""
    pi1 = (1 - p22) / ((1 - p11) + (1 - p22))
    f1, ll = pi1, 0.0
    for x in e:
        prior1 = f1 * p11 + (1 - f1) * (1 - p22)
        d1 = prior1 * _npdf(x, s1)
        d2 = (1 - prior1) * _npdf(x, s2)
        tot = max(d1 + d2, 1e-300)
        ll += math.log(tot)
        f1 = d1 / tot
    return ll, f1


class Regime2:
    """Two-state Markov-switching volatility (calm and turbulent months, same mean in both states)."""
    name = "regime2_vol"

    def fit(self, train, mu):
        e = (np.asarray(train) - mu).tolist()
        sd = float(np.std(e, ddof=1))

        def unpack(z):
            s1 = math.exp(z[0])
            return s1, s1 + math.exp(z[1]), _sig(z[2]), _sig(z[3])

        def nll(z):
            return -_hamilton(e, *unpack(z))[0]

        best = min((optimize.minimize(nll, z0, method="Nelder-Mead", options={"xatol": 1e-3, "fatol": 1e-3, "maxiter": 400})
                    for z0 in ([math.log(0.6 * sd), math.log(1.2 * sd), 2.5, 1.5],
                               [math.log(0.8 * sd), math.log(0.8 * sd), 3.0, 2.0])), key=lambda r: r.fun)
        return unpack(best.x)

    def predict(self, p, history, mu):
        s1, s2, p11, p22 = p
        _, f1 = _hamilton((np.asarray(history) - mu).tolist(), s1, s2, p11, p22)
        w1 = f1 * p11 + (1 - f1) * (1 - p22)
        return Pred(lambda x: math.log(max(w1 * stats.norm.pdf(x, mu, s1) + (1 - w1) * stats.norm.pdf(x, mu, s2), 1e-300)),
                    lambda x: w1 * stats.norm.cdf(x, mu, s1) + (1 - w1) * stats.norm.cdf(x, mu, s2))


STRATEGIES = {s.name: s for s in (Normal(), StudentT(), Bootstrap(), AR1(), GarchT(), Regime2())}


def walk_forward(x, names, t0, refit=1):
    """Expanding window: predict month t from months before t. Returns {name: {"ls": [...], "pit": [...], "failed": n}}."""
    x = np.asarray(x, dtype=float)
    out = {n: {"ls": [], "pit": [], "failed": 0} for n in names}
    params = {}
    for t in range(t0, len(x)):
        hist = x[:t]
        mu = float(hist.mean())
        for n in names:
            s = STRATEGIES[n]
            if n not in params or (t - t0) % refit == 0:
                try:
                    params[n] = s.fit(hist, mu)
                except Exception:  # keep the last good fit; counted and reported, never hidden
                    out[n]["failed"] += 1
                    if n not in params:
                        raise
            p = s.predict(params[n], hist, mu)
            out[n]["ls"].append(float(p.logpdf(x[t])))
            out[n]["pit"].append(float(p.cdf(x[t])))
    return out


def hac_se(d, lags):
    """Newey-West (Bartlett) standard error of the mean of a series whose neighbours are related (daily score gaps and
    tail indicators cluster); lags = 0 gives the ordinary standard error."""
    d = np.asarray(d, dtype=float)
    n = len(d)
    dm = d - d.mean()
    v = float(dm @ dm) / n
    for k in range(1, lags + 1):
        v += 2 * (1 - k / (lags + 1)) * float(dm[k:] @ dm[:-k]) / n
    return math.sqrt(max(v, 1e-300) / n)


def summarize(res, tail_alpha=0.01, hac_lags=0, tail_gate=True):
    """Per strategy: mean log score, paired t-stat against the best, tail coverage and its p-value.
    hac_lags > 0 (daily data, lab L-35) uses Newey-West standard errors for both the score gap and the tail rate.
    tail_gate=False (daily data, lab L-38) keeps tail calibration as a separate flag instead of part of `retained`."""
    names = list(res)
    ls = {n: np.array(res[n]["ls"]) for n in names}
    best = max(names, key=lambda n: ls[n].mean())
    m = len(ls[best])
    rows = []
    for n in names:
        d = ls[best] - ls[n]
        se = hac_se(d, hac_lags) if hac_lags else d.std(ddof=1) / math.sqrt(m) + 1e-300
        t = 0.0 if n == best else float(d.mean() / se)
        pit = np.array(res[n]["pit"])
        ind = ((pit < 0.05) | (pit > 0.95)).astype(float)
        k = int(ind.sum())
        if hac_lags:
            z = (ind.mean() - 0.10) / hac_se(ind, hac_lags)
            p = float(2 * (1 - stats.norm.cdf(abs(z))))
        else:
            p = float(stats.binomtest(k, m, 0.10).pvalue)
        rows.append({"strategy": n, "mean_logscore": float(ls[n].mean()), "gap_to_best": float(d.mean()),
                     "t_vs_best": t, "tail_events": k, "tail_expected": 0.10 * m, "tail_p": p,
                     "tail_ok": bool(p >= tail_alpha), "retained": bool(t <= 2.0 and (p >= tail_alpha or not tail_gate)), "months": m, "refit_failures": res[n]["failed"]})
    return best, rows
