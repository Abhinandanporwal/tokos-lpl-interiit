"""Pure maths of annuity_synth (no I/O, no assumptions: every parameter is an argument).

Contents
  mortality : Gompertz-Makeham fit, period q(x), improvement, cohort survival, unisex blend, health multiplier
  curves    : Treasury par curve -> annual spot -> discount factors at any time (with a spread)
  annuities : monthly annuity factors (life, period certain, joint and survivor, deferred, COLA)
  options   : Black-Scholes on a price index, and the cap / participation / spread / buffer / floor solvers
"""
from __future__ import annotations

import math
import numpy as np
from scipy.optimize import brentq, fsolve
from scipy.stats import norm

OMEGA = 120   # table length only; the modelled omega comes from assumptions.json (mortality.omega)
AGES = np.arange(0, OMEGA + 1)


# ---------------------------------------------------------------------------------------------------- mortality
def gm_qx(A: float, B: float, theta: float, qcap: float = 0.5) -> np.ndarray:
    """Annual death probability q(x), x = 0..120, from the integrated Gompertz-Makeham hazard over [x, x+1].
    q is capped at qcap below omega (old-age deceleration) and set to 1 at omega."""
    x = AGES.astype(float)
    H = A + B * np.exp(theta * x) * (math.exp(theta) - 1.0) / theta
    q = 1.0 - np.exp(-H)
    q = np.minimum(q, qcap)
    q[-1] = 1.0
    return q


def life_expectancy(q: np.ndarray, age: int) -> float:
    """Complete life expectancy at an integer age (curtate + 0.5, deaths mid-year)."""
    p = np.cumprod(1.0 - q[age:])
    return float(p.sum() + 0.5)


def fit_gm(A: float, e65: float, e85: float, qcap: float = 0.5):
    """Solve B and theta so that the table hits e65 and e85 exactly (A held fixed)."""
    def f(v):
        B, th = math.exp(v[0]), v[1]
        q = gm_qx(A, B, th, qcap)
        return [life_expectancy(q, 65) - e65, life_expectancy(q, 85) - e85]
    sol, info, ier, msg = fsolve(f, [math.log(3e-5), 0.10], full_output=True)
    if ier != 1:
        raise RuntimeError("Gompertz fit failed: " + msg)
    B, th = math.exp(sol[0]), float(sol[1])
    resid = f(sol)
    if max(abs(r) for r in resid) > 1e-6:
        raise RuntimeError(f"Gompertz fit residual too large: {resid}")
    return B, th


def improvement_rates(rate_to_85: float, zero_at: int) -> np.ndarray:
    """Annual mortality improvement by age: rate_to_85 up to 85, linear to 0 at zero_at, 0 above."""
    ai = np.zeros(OMEGA + 1)
    for x in AGES:
        if x <= 85:
            ai[x] = rate_to_85
        elif x < zero_at:
            ai[x] = rate_to_85 * (zero_at - x) / (zero_at - 85)
    return ai


def q_in_year(q_base: np.ndarray, ai: np.ndarray, base_year: int, year: int) -> np.ndarray:
    """Period q(x) for a calendar year: q_base * (1 - ai)^(year - base_year). Works backwards too (year < base)."""
    q = q_base * (1.0 - ai) ** (year - base_year)
    q = np.minimum(q, 1.0)
    q[-1] = 1.0
    return q


def unisex_q(qm: np.ndarray, qf: np.ndarray, equal_below: int = 50) -> np.ndarray:
    """Survivor-weighted blend: equal male and female numbers at equal_below; below that age, a plain average."""
    qu = 0.5 * (qm + qf)
    lm = lf = 1.0
    for x in range(equal_below, OMEGA + 1):
        qu[x] = (lm * qm[x] + lf * qf[x]) / (lm + lf)
        lm *= (1.0 - qm[x])
        lf *= (1.0 - qf[x])
    qu[-1] = 1.0
    return qu


def apply_health(q: np.ndarray, mult: float) -> np.ndarray:
    """Multiply the hazard: q' = 1 - (1 - q)^mult (a 'table rating' on the force of mortality)."""
    if mult == 1.0:
        return q.copy()
    out = 1.0 - (1.0 - q) ** mult
    out[-1] = 1.0
    return out


def cohort_q_path(q_base, ai, base_year, age: int, year: int, mult: float = 1.0) -> np.ndarray:
    """q for a person aged `age` in calendar `year`, for ages age..120 (cohort: improvement keeps running)."""
    out = np.empty(OMEGA + 1 - age)
    for k, x in enumerate(range(age, OMEGA + 1)):
        y = year + k
        qx = q_base[x] * (1.0 - ai[x]) ** (y - base_year)
        out[k] = min(qx, 1.0)
    out[-1] = 1.0
    if mult != 1.0:
        out = 1.0 - (1.0 - out) ** mult
        out[-1] = 1.0
    return out


def survival_curve(qpath: np.ndarray) -> np.ndarray:
    """S[k] = probability of being alive k whole years from now (S[0] = 1)."""
    return np.concatenate([[1.0], np.cumprod(1.0 - qpath)])


def monthly_survival(qpath: np.ndarray, months: int) -> np.ndarray:
    """S at m = 0..months months, uniform distribution of deaths within each year of age."""
    S_year = survival_curve(qpath)
    m = np.arange(months + 1)
    k = m // 12
    f = (m % 12) / 12.0
    k = np.minimum(k, len(qpath) - 1)
    qk = qpath[k]
    return np.clip(S_year[k] * (1.0 - f * qk), 0.0, 1.0)


# ---------------------------------------------------------------------------------------------------- curves
def bootstrap_spot(par: dict) -> np.ndarray:
    """Par yields {maturity_years: decimal} -> annual-pay spot rates for years 1..60.
    Par is interpolated linearly in maturity on whole years (flat below the shortest point), spot bootstrapped
    with annual coupons, and the forward rate of year 29-30 held flat after 30 years."""
    mats = sorted(par)
    xs = np.array(mats, float)
    ys = np.array([par[m] for m in mats], float)
    n_max = int(min(30, max(mats)))
    par_n = np.interp(np.arange(1, n_max + 1), xs, ys)
    df = np.zeros(61)
    df[0] = 1.0
    acc = 0.0
    for n in range(1, n_max + 1):
        c = par_n[n - 1]
        df[n] = (1.0 - c * acc) / (1.0 + c)
        acc += df[n]
    fwd = df[n_max - 1] / df[n_max] - 1.0
    for n in range(n_max + 1, 61):
        df[n] = df[n - 1] / (1.0 + fwd)
    spot = np.zeros(61)
    spot[1:] = df[1:] ** (-1.0 / np.arange(1, 61)) - 1.0
    return spot


def discount_factors(spot: np.ndarray, times: np.ndarray, spread: float = 0.0) -> np.ndarray:
    """Discount factors at arbitrary times (years) from annual spot rates, log-linear in DF, plus a flat spread."""
    yrs = np.arange(0, 61, dtype=float)
    df_nodes = np.ones(61)
    df_nodes[1:] = (1.0 + spot[1:]) ** (-yrs[1:])
    t = np.clip(times, 0, 60)
    ldf = np.interp(t, yrs, np.log(df_nodes))
    return np.exp(ldf) * (1.0 + spread) ** (-t)


# ---------------------------------------------------------------------------------------------------- annuities
def annuity_factor(spot, spread, q1, q2=None, survivor_pct=1.0, defer_years=0, certain_years=0,
                   cola=0.0, life=True, horizon_years=None) -> float:
    """PV of 1 a year paid monthly in arrears (1/12 a month).
    q1, q2: q paths of the annuitant and the joint annuitant (from their current ages).
    defer_years: income starts after this many years (first payment one month later).
    certain_years: payments guaranteed for this many years after the start, then life contingent.
    life=False with certain_years>0: a period-certain annuity (no life contingency).
    cola: yearly growth of the payment (from the second payment year on)."""
    months = 12 * (horizon_years if horizon_years else (OMEGA + 1))
    m = np.arange(1, months + 1)
    t = m / 12.0
    start = 12 * defer_years
    pay = m > start
    if not life:
        pay &= m <= start + 12 * certain_years
    S1 = monthly_survival(q1, months)
    if q2 is not None:
        S2 = monthly_survival(q2, months)
        # expected payment share: 1 while both live, survivor_pct while exactly one lives
        S_all = survivor_pct * (S1 + S2) + (1.0 - 2.0 * survivor_pct) * S1 * S2
        alive_any = S1 + S2 - S1 * S2
    else:
        S_all = S1
        alive_any = S1
    S = S_all[1:]
    p_start = alive_any[start]          # someone is alive when income starts (deferred contracts)
    if life and certain_years > 0:
        in_certain = (m > start) & (m <= start + 12 * certain_years)
        S = np.where(in_certain, p_start, S)   # the certain payments are paid in full once income has started
    if not life:
        S = np.full(months, p_start if defer_years > 0 else 1.0)
    growth = (1.0 + cola) ** np.floor(np.maximum(m - start - 1, 0) / 12.0)
    df = discount_factors(spot, t, spread)
    return float(np.sum(pay * S * df * growth) / 12.0)


def rop_death_benefit_cost(spot, spread, q1, defer_years: int) -> float:
    """PV of a return-of-premium death benefit (premium 1, paid at mid-year of death) during the deferral."""
    if defer_years <= 0:
        return 0.0
    S = survival_curve(q1)
    k = np.arange(defer_years)
    df = discount_factors(spot, k + 0.5, spread)
    return float(np.sum(S[k] * q1[k] * df))


# ---------------------------------------------------------------------------------------------------- options
def bs_call(K, T, r, q, vol):
    if T <= 0:
        return max(1.0 - K, 0.0)
    d1 = (math.log(1.0 / K) + (r - q + 0.5 * vol * vol) * T) / (vol * math.sqrt(T))
    d2 = d1 - vol * math.sqrt(T)
    return math.exp(-q * T) * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)


def bs_put(K, T, r, q, vol):
    if T <= 0:
        return max(K - 1.0, 0.0)
    d1 = (math.log(1.0 / K) + (r - q + 0.5 * vol * vol) * T) / (vol * math.sqrt(T))
    d2 = d1 - vol * math.sqrt(T)
    return K * math.exp(-r * T) * norm.cdf(-d2) - math.exp(-q * T) * norm.cdf(-d1)


def _solve(fun, lo, hi):
    flo, fhi = fun(lo), fun(hi)
    if flo * fhi > 0:
        return None
    return brentq(fun, lo, hi, xtol=1e-10)


def solve_cap(budget, T, r, q, vol, max_cap=1.0):
    """Cap c with C(1) - C(1+c) = budget (0% floor, 100% participation). None if the budget buys no cap (<=0);
    max_cap if even an uncapped call is affordable."""
    if budget <= 0:
        return 0.0
    full = bs_call(1.0, T, r, q, vol)
    if budget >= full - bs_call(1.0 + max_cap, T, r, q, vol):
        return max_cap
    return _solve(lambda c: bs_call(1.0, T, r, q, vol) - bs_call(1.0 + c, T, r, q, vol) - budget, 1e-8, max_cap)


def solve_participation(budget, T, r, q, vol):
    if budget <= 0:
        return 0.0
    return budget / bs_call(1.0, T, r, q, vol)


def solve_spread(budget, T, r, q, vol):
    """Spread s with C(1+s) = budget (credited = max(R - s, 0), uncapped)."""
    if budget <= 0:
        return None
    if budget >= bs_call(1.0, T, r, q, vol):
        return 0.0
    return _solve(lambda s: bs_call(1.0 + s, T, r, q, vol) - budget, 0.0, 3.0)


def solve_buffer_cap(buffer, zcb, margin_pv, T, r, q, vol, max_cap=1.0):
    """Buffer product: payoff 1 + [C(1) - C(1+c)] - P(1-b). Price = zcb + C(1) - C(1+c) - P(1-b) = 1 - margin_pv."""
    target = 1.0 - margin_pv - zcb + bs_put(1.0 - buffer, T, r, q, vol)
    if target <= 0:
        return 0.0
    if target >= bs_call(1.0, T, r, q, vol) - bs_call(1.0 + max_cap, T, r, q, vol):
        return max_cap
    return _solve(lambda c: bs_call(1.0, T, r, q, vol) - bs_call(1.0 + c, T, r, q, vol) - target, 1e-8, max_cap)


def solve_floor_cap(floor_loss, margin_pv, T, r, q, vol, max_cap=1.0):
    """Floor product: credited = min(max(R, -f), c). Payoff = S + P(1-f) - C(1+c).
    Price = e^{-qT} + P(1-f) - C(1+c) = 1 - margin_pv."""
    target = math.exp(-q * T) + bs_put(1.0 - floor_loss, T, r, q, vol) - 1.0 + margin_pv
    if target <= bs_call(1.0 + max_cap, T, r, q, vol):
        return max_cap
    if target >= bs_call(1.0, T, r, q, vol):
        return 0.0
    return _solve(lambda c: bs_call(1.0 + c, T, r, q, vol) - target, 1e-8, max_cap)


# ---------------------------------------------------------------------------------------------------- crediting
def credit_cap(R, cap, floor=0.0, par=1.0, spread=0.0):
    return min(max(par * R - spread, floor), cap) if cap is not None else max(par * R - spread, floor)


def credit_buffer(R, buffer, cap):
    up = min(R, cap) if R > 0 else 0.0
    if R >= 0:
        return up
    return 0.0 if R >= -buffer else R + buffer


def credit_floor(R, floor_loss, cap):
    return min(max(R, -floor_loss), cap)
