# Monthly inflation in our own data: results of `tools/study_monthly_inflation.py`

Monthly CPI-U, not seasonally adjusted 1913-02 to 2026-09 (1363 months) and seasonally adjusted 1947-02 to 2026-09 (955 months), from the teammate table in ASSET_DATA_V2. Monthly inflation = log change, annualised (x12) where stated.

## A. Behaviour by period (seasonally adjusted, annualised)

| Period | Mean | Monthly swing (sd) | Lag-1 autocorrelation | Autocorrelation of squares (volatility clustering) | Swing of December-to-December inflation |
|---|---|---|---|---|---|
| 1947-1965 | 2.06% | 4.54% | +0.42 | +0.33 | 2.38% |
| 1966-1982 | 6.59% | 4.02% | +0.60 | +0.33 | 3.07% |
| 1983-2007 | 3.09% | 2.57% | +0.32 | +0.20 | 1.09% |
| 2008-2019 | 1.68% | 3.51% | +0.50 | +0.43 | 0.80% |
| 2020-2026 | 3.95% | 3.81% | +0.51 | +0.33 | 2.08% |
| 1947-2026 | 3.45% | 4.08% | +0.57 | +0.41 | 2.71% |
| 1983-2026 | 2.83% | 3.16% | +0.46 | +0.41 | 1.42% |

Whole period: skewness +0.56, excess kurtosis 4.1; since 1983: skewness -0.91, excess kurtosis 8.8. Monthly inflation is not independent from month to month, its swing clusters, its mean changes between regimes and its tails are heavy.

## B. Seasonal pattern (not seasonally adjusted minus seasonally adjusted month-on-month, annualised percentage points)

| Period | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1950-1969 | -0.4 | -1.6 | +1.1 | +0.6 | -0.2 | +1.1 | +2.3 | -1.0 | -0.3 | +0.7 | -0.6 | -1.8 |
| 1990-2009 | +1.4 | +1.8 | +3.1 | +1.3 | +0.1 | -0.2 | -1.5 | -0.4 | -0.0 | -0.4 | -2.2 | -3.4 |
| 2010-2026 | +2.3 | +2.4 | +3.3 | +1.9 | +1.7 | +0.5 | -1.1 | -1.0 | -0.7 | -2.1 | -3.8 | -3.6 |

The pattern is large (about +3 points annualised in January to April, -3.5 in November and December since 2010), it nets to about zero over a year, and it has changed over time. It matters for a monthly consumer of the NOT seasonally adjusted index (cost-of-living adjustments use that one).

## C. Annual persistence (AR(1) coefficient of December-to-December inflation)

| Window | Coefficient | Years |
|---|---|---|
| 1915-2025 | 0.64 | 110 |
| 1960-2025 | 0.73 | 65 |
| 1985-2025 | 0.32 | 40 |

Path A uses 0.65 (1915-2025, CPI-W). This table, on CPI-U, gives 0.64 for the same window.

## D. A stationary ARMA(1,1) with a constant mean (what a simple monthly model gives)

| Period | phi | theta | Lag-1 it implies | Lag-1 in the data | Annual AR(1) it implies |
|---|---|---|---|---|---|
| 1947-2026 | 0.747 | -0.278 | 0.56 | 0.57 | 0.16 |
| 1983-2026 | 0.206 | 0.341 | 0.47 | 0.46 | 0.03 |
| 1966-1982 | 0.946 | -0.635 | 0.62 | 0.60 | 0.62 |

A stationary monthly model with a constant mean matches the month-to-month behaviour but loses the slow regimes: it implies yearly persistence of 0 to 0.16 where the data give 0.3 to 0.7 (only inside the 1966-1982 regime does it get 0.61). A slow component is needed.

## E. State-space model: slow mean-reverting trend + fast AR(1) + noise (Kalman-filter maximum likelihood)

`inflation_t = mu + slow_t + fast_t + noise_t`, `slow_t = phi_s slow_t-1 + e_t`, `fast_t = phi_f fast_t-1 + u_t`. phi_s is per month; the annual equivalent is phi_s^12.

| Period | mu | phi_s (annual equivalent, half-life) | sd slow | phi_f | sd fast | sd noise | Implied lag-1 (data) | Implied annual AR(1) | Implied swing of annual inflation (data) |
|---|---|---|---|---|---|---|---|---|---|
| 1947-2026 | 3.61% | 0.9676 (0.67, 1.8 years) | 0.66 | 0.31 | 3.00 | 0.00 | 0.58 (0.57) | 0.64 | 2.75% (2.71%) |
| 1983-2026 | 2.88% | 0.9741 (0.73, 2.2 years) | 0.18 | 0.43 | 2.76 | 0.00 | 0.47 (0.46) | 0.25 | 1.54% (1.42%) |

On the full 1947-2026 sample the slow trend has an annual persistence of 0.67 (half-life 1.8 years), the number Path A obtained independently from annual data (0.65, half-life 1.6), and the model reproduces the month-to-month autocorrelation (0.58 against 0.57), the yearly persistence (0.63 against 0.64) and the swing of annual inflation (2.78% against 2.71%). Since 1983 the slow trend is more persistent (0.73) but much smaller, and the fast component carries most of the swing. The fast component is persistent for about a month and a half (phi_f 0.3 to 0.4); no separate noise is needed.

