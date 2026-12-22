"""Study of US monthly inflation in our own data (ASSET_DATA_V2), to choose a method for a MONTHLY inflation generator. Run from the folder root:
    python -I tools/study_monthly_inflation.py [--data path/to/ASSET_DATA_V2] [--out docs/INFLATION_MONTHLY_STUDY_RESULTS.md]
Reads the colleague table other_tables/12_Cross_cutting_inflation_and_reference/index_series/us_inflation_database_teammates__calculations/monthly_inflation.csv (monthly CPI-U, not
seasonally adjusted 1913-2026 and seasonally adjusted 1947-2026). No external data. Sections:
  A  behaviour by period: mean, swing, month-to-month autocorrelation, volatility clustering, tails, swing of annual inflation
  B  seasonal pattern (not seasonally adjusted minus seasonally adjusted month-on-month, by calendar month)
  C  annual persistence (AR(1) of December-to-December inflation), the number behind Path A (0.65)
  D  a stationary ARMA(1,1) with a constant mean (what a simple monthly model gives)
  E  a state-space model: slow mean-reverting trend + fast AR(1) + noise, fitted by Kalman-filter maximum likelihood; what it implies for months and for years."""
import argparse
import csv
import math
import pathlib

import numpy as np
from scipy import optimize, stats

ROOT = pathlib.Path(__file__).resolve().parent.parent
REL = "other_tables/12_Cross_cutting_inflation_and_reference/index_series/us_inflation_database_teammates__calculations/monthly_inflation.csv"
PERIODS = ((1947, 1965), (1966, 1982), (1983, 2007), (2008, 2019), (2020, 2026), (1947, 2026), (1983, 2026))


def load(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    out = {}
    for sid in ("CUUR0000SA0", "CUSR0000SA0"):
        out[sid] = dict(sorted({r["observation_date"][:7]: float(r["current_value"]) for r in rows if r["series_id"] == sid and r["current_value"]}.items()))
    return out


def mom(d):
    k = sorted(d)
    return {k[i]: math.log(d[k[i]] / d[k[i - 1]]) for i in range(1, len(k)) if int(k[i][:4]) * 12 + int(k[i][5:]) - int(k[i - 1][:4]) * 12 - int(k[i - 1][5:]) == 1}


def arma11(x):
    x = x - x.mean()

    def css(p):
        e = np.zeros(len(x))
        for t in range(1, len(x)):
            e[t] = x[t] - p[0] * x[t - 1] - p[1] * e[t - 1]
        return (e[1:] ** 2).sum()
    return optimize.minimize(css, [0.9, -0.5], bounds=[(-0.99, 0.999), (-0.99, 0.99)], method="L-BFGS-B").x


def kalman_nll(p, y):
    mu, pt, pf, st, sf, sn = p[0], p[1], p[2], abs(p[3]), abs(p[4]), abs(p[5])
    F, Q, H = np.diag([pt, pf]), np.diag([st ** 2, sf ** 2]), np.array([1.0, 1.0])
    s, P, ll = np.zeros(2), np.diag([st ** 2 / (1 - pt ** 2), sf ** 2 / (1 - pf ** 2)]), 0.0
    for v in y:
        e = v - mu - H @ s
        S = H @ P @ H + sn ** 2
        ll += 0.5 * (math.log(S) + e * e / S)
        K = P @ H / S
        s, P = s + K * e, P - np.outer(K, H @ P)
        s, P = F @ s, F @ P @ F.T + Q
    return ll


def fit_ss(y):
    best = None
    for st in ([3.5, 0.96, 0.4, 0.2, 2.0, 2.5], [3.0, 0.99, 0.2, 0.15, 1.5, 3.0]):
        r = optimize.minimize(kalman_nll, st, args=(y,), method="L-BFGS-B", bounds=[(-5, 15), (0.8, 0.9995), (-0.5, 0.95), (1e-3, 5), (1e-3, 8), (1e-3, 8)])
        if best is None or r.fun < best.fun:
            best = r
    return best.x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "inputs" / "ASSET_DATA_V2"))
    ap.add_argument("--out", default="docs/INFLATION_MONTHLY_STUDY_RESULTS.md")
    a = ap.parse_args()
    D = load(pathlib.Path(a.data) / REL)
    nsa, sa = D["CUUR0000SA0"], D["CUSR0000SA0"]
    m_nsa, m_sa = mom(nsa), mom(sa)
    ann = {y: sum(m_nsa[f"{y}-{m:02d}"] for m in range(1, 13)) for y in sorted({int(k[:4]) for k in m_nsa}) if all(f"{y}-{m:02d}" in m_nsa for m in range(1, 13))}
    L = ["# Monthly inflation in our own data: results of `tools/study_monthly_inflation.py`", "",
         f"Monthly CPI-U, not seasonally adjusted {min(nsa)} to {max(nsa)} ({len(nsa)} months) and seasonally adjusted {min(sa)} to {max(sa)} ({len(sa)} months), from the colleague table in ASSET_DATA_V2. "
         "Monthly inflation = log change, annualised (x12) where stated.", "",
         "## A. Behaviour by period (seasonally adjusted, annualised)", "", "| Period | Mean | Monthly swing (sd) | Lag-1 autocorrelation | Autocorrelation of squares (volatility clustering) | Swing of December-to-December inflation |", "|---|---|---|---|---|---|"]
    for lo, hi in PERIODS:
        x = np.array([1200 * v for k, v in sorted(m_sa.items()) if lo <= int(k[:4]) <= hi])
        an = [100 * ann[y] for y in ann if lo <= y <= hi and y >= 1914]
        L.append(f"| {lo}-{hi} | {x.mean():.2f}% | {x.std():.2f}% | {np.corrcoef(x[1:], x[:-1])[0, 1]:+.2f} | {np.corrcoef((x[1:] - x.mean()) ** 2, (x[:-1] - x.mean()) ** 2)[0, 1]:+.2f} | {np.std(an):.2f}% |")
    x_all = np.array([1200 * v for k, v in sorted(m_sa.items())])
    L += ["", f"Whole period: skewness {stats.skew(x_all):+.2f}, excess kurtosis {stats.kurtosis(x_all):.1f}; since 1983: skewness {stats.skew(x_all[-(2026 - 1983 + 1) * 12:]):+.2f}, excess kurtosis {stats.kurtosis(x_all[-(2026 - 1983 + 1) * 12:]):.1f}. "
          "Monthly inflation is not independent from month to month, its swing clusters, its mean changes between regimes and its tails are heavy.", "",
          "## B. Seasonal pattern (not seasonally adjusted minus seasonally adjusted month-on-month, annualised percentage points)", "", "| Period | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for lo, hi in ((1950, 1969), (1990, 2009), (2010, 2026)):
        d = {m: [] for m in range(1, 13)}
        for k in sorted(m_nsa):
            if lo <= int(k[:4]) <= hi and k in m_sa:
                d[int(k[5:])].append(m_nsa[k] - m_sa[k])
        L.append(f"| {lo}-{hi} | " + " | ".join(f"{1200 * np.mean(d[m]):+.1f}" for m in range(1, 13)) + " |")
    L += ["", "The pattern is large (about +3 points annualised in January to April, -3.5 in November and December since 2010), it nets to about zero over a year, and it has changed over time. It matters for a monthly consumer of the NOT seasonally adjusted index (cost-of-living adjustments use that one).", "",
          "## C. Annual persistence (AR(1) coefficient of December-to-December inflation)", "", "| Window | Coefficient | Years |", "|---|---|---|"]
    ys = sorted(ann)
    for lo, hi in ((1915, 2025), (1960, 2025), (1985, 2025)):
        s = np.array([ann[y] for y in ys if lo <= y <= hi])
        L.append(f"| {lo}-{hi} | {np.polyfit(s[:-1], s[1:], 1)[0]:.2f} | {len(s)} |")
    L += ["", "Path A uses 0.65 (1915-2025, CPI-W). This table, on CPI-U, gives 0.64 for the same window.", "",
          "## D. A stationary ARMA(1,1) with a constant mean (what a simple monthly model gives)", "", "| Period | phi | theta | Lag-1 it implies | Lag-1 in the data | Annual AR(1) it implies |", "|---|---|---|---|---|---|"]
    rng = np.random.default_rng(1)
    for lo, hi in ((1947, 2026), (1983, 2026), (1966, 1982)):
        x = np.array([1200 * v for k, v in sorted(m_sa.items()) if lo <= int(k[:4]) <= hi])
        phi, th = arma11(x)
        e = rng.standard_normal(12 * 4000)
        y = np.zeros(len(e))
        for t in range(1, len(e)):
            y[t] = phi * y[t - 1] + e[t] + th * e[t - 1]
        an = y.reshape(-1, 12).sum(axis=1)
        L.append(f"| {lo}-{hi} | {phi:.3f} | {th:.3f} | {(1 + phi * th) * (phi + th) / (1 + 2 * phi * th + th ** 2):.2f} | {np.corrcoef(x[1:], x[:-1])[0, 1]:.2f} | {np.polyfit(an[:-1], an[1:], 1)[0]:.2f} |")
    L += ["", "A stationary monthly model with a constant mean matches the month-to-month behaviour but loses the slow regimes: it implies yearly persistence of 0 to 0.16 where the data give 0.3 to 0.7 (only inside the 1966-1982 regime does it get 0.61). A slow component is needed.", "",
          "## E. State-space model: slow mean-reverting trend + fast AR(1) + noise (Kalman-filter maximum likelihood)", "",
          "`inflation_t = mu + slow_t + fast_t + noise_t`, `slow_t = phi_s slow_t-1 + e_t`, `fast_t = phi_f fast_t-1 + u_t`. phi_s is per month; the annual equivalent is phi_s^12.", "",
          "| Period | mu | phi_s (annual equivalent, half-life) | sd slow | phi_f | sd fast | sd noise | Implied lag-1 (data) | Implied annual AR(1) | Implied swing of annual inflation (data) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for lo, hi in ((1947, 2026), (1983, 2026)):
        y = np.array([1200 * v for k, v in sorted(m_sa.items()) if lo <= int(k[:4]) <= hi])
        mu, pt, pf, st, sf, sn = fit_ss(y)
        n = 12 * 6000
        t, f = np.zeros(n), np.zeros(n)
        for i in range(1, n):
            t[i] = pt * t[i - 1] + abs(st) * rng.standard_normal()
            f[i] = pf * f[i - 1] + abs(sf) * rng.standard_normal()
        z = mu + t + f + abs(sn) * rng.standard_normal(n)
        an = z.reshape(-1, 12).mean(axis=1)
        data_sd = np.std([100 * ann[yy] for yy in ann if lo <= yy <= 2025 and yy >= 1914])
        L.append(f"| {lo}-{hi} | {mu:.2f}% | {pt:.4f} ({pt ** 12:.2f}, {math.log(0.5) / math.log(pt) / 12:.1f} years) | {abs(st):.2f} | {pf:.2f} | {abs(sf):.2f} | {abs(sn):.2f} | "
                 f"{np.corrcoef(z[1:], z[:-1])[0, 1]:.2f} ({np.corrcoef(y[1:], y[:-1])[0, 1]:.2f}) | {np.polyfit(an[:-1], an[1:], 1)[0]:.2f} | {an.std():.2f}% ({data_sd:.2f}%) |")
    L += ["", "On the full 1947-2026 sample the slow trend has an annual persistence of 0.67 (half-life 1.8 years), the number Path A obtained independently from annual data (0.65, half-life 1.6), and the model reproduces the month-to-month autocorrelation (0.58 against 0.57), the yearly persistence (0.63 against 0.64) and the swing of annual inflation (2.78% against 2.71%). "
          "Since 1983 the slow trend is more persistent (0.73) but much smaller, and the fast component carries most of the swing. The fast component is persistent for about a month and a half (phi_f 0.3 to 0.4); no separate noise is needed.", ""]
    (ROOT / a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
