# Daily stage 2a results: how the classes move together

2504 daily returns (2016-11-11 to 2026-10-30), 1244 scored, refit every 126 days. Gaussian multivariate score of the next day's log returns, same running-mean location for every strategy (L-5); Newey-West standard errors with 21 lags (L-35). Retained = t <= 2 against the best. Strategies are described in `covariance.py`; EWMA is run at decay 0.94 and 0.97.

## All 11 classes
best = **ewma97**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| ewma97 | 47.93 | 0.00 | 0.00 | yes |
| dcc | 47.67 | 0.27 | 1.28 | yes |
| ccc_sample | 46.98 | 0.96 | 4.15 | no |
| ewma94 | 46.97 | 0.97 | 10.63 | no |
| ccc_lw | 46.70 | 1.23 | 5.07 | no |
| sample | 46.63 | 1.30 | 5.76 | no |
| lw_constcorr | 45.25 | 2.68 | 9.33 | no |

## Core 5 (US large, international, bonds, gold, listed real estate)
best = **ewma97**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| ewma97 | 17.78 | 0.00 | 0.00 | yes |
| dcc | 17.76 | 0.02 | 0.56 | yes |
| ewma94 | 17.68 | 0.10 | 4.83 | no |
| ccc_lw | 17.58 | 0.20 | 4.00 | no |
| ccc_sample | 17.57 | 0.21 | 4.16 | no |
| sample | 17.32 | 0.45 | 4.57 | no |
| lw_constcorr | 17.32 | 0.46 | 4.65 | no |

## Correlation shrinkage on the full sample
Average pairwise correlation 0.34; shrinkage intensity toward the constant correlation 0.035 (L-22).

## Co-movement on bad US share days (description)
Worst 250 days of `us_large_cap` against the other 2254. Average pairwise correlation across the 11 classes: worst days 0.38, other days 0.31. Average daily return on the worst days: share-like classes -1.82%, bonds -0.03%, gold -0.10%, cash +0.009%.

## Balanced fund (VBIAX): own series, or built from US large shares (VOO) and bonds (BND)
Estimated weights, last window: shares 0.60, bonds 0.33 (regression slopes, not forced to sum to 1). The engine assumes 60/40 (RE-36f).

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| fixed_60_40 | 3.54 | 0.00 | 0.00 | yes |
| direct_normal | 3.54 | 0.00 | 0.02 | yes |
| estimated_weights | 3.54 | 0.00 | 0.02 | yes |

