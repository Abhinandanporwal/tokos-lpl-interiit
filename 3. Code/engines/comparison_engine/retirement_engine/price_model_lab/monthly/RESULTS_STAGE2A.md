# Stage 2a results: how the classes move together

117 common months (2016-12 to 2026-10), 57 scored, expanding window, refit every 3. Gaussian multivariate score on next month's real log returns, same running-mean location for every strategy (L-5). Strategies are described in `covariance.py`. Retained = t <= 2 against the best (L-8).

## All 11 classes
best = **ewma97**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| ewma97 | 29.47 | 0.00 | 0.00 | yes |
| sample | 29.01 | 0.46 | 2.88 | no |
| dcc | 27.40 | 2.07 | 5.08 | no |
| ccc_sample | 26.90 | 2.57 | 4.05 | no |
| ccc_lw | 26.23 | 3.24 | 8.61 | no |
| lw_constcorr | 25.95 | 3.52 | 9.25 | no |

## Core 5 (US large, international, bonds, gold, listed real estate)
best = **ewma97**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| ewma97 | 10.13 | 0.00 | 0.00 | yes |
| dcc | 10.11 | 0.02 | 0.13 | yes |
| ccc_lw | 9.95 | 0.18 | 1.27 | yes |
| sample | 9.92 | 0.21 | 3.18 | no |
| lw_constcorr | 9.87 | 0.26 | 2.43 | no |
| ccc_sample | 9.84 | 0.29 | 2.28 | no |

## Correlation shrinkage on the full sample
Average pairwise correlation 0.47; shrinkage intensity toward the constant correlation 0.21 (L-22).

## Co-movement in bad US share months (description only, too few months to build a rule on)
Worst 11 months of `us_large_cap` against the other 106. Average pairwise correlation across all 11 classes: worst months 0.37, other months 0.43. Average return of the share-like classes in the worst months: -7.9% a month; bonds -1.4%, gold -1.2%, cash -0.1%.

## Balanced fund (VBIAX): own series, or built from US large shares (VOO) and bonds (BND)
Estimated weights, last window: shares 0.61, bonds 0.41 (weights are regression slopes, not forced to sum to 1). The engine assumes 60/40 (RE-36f).

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| estimated_weights | 1.93 | 0.00 | 0.00 | yes |
| direct_normal | 1.93 | 0.00 | 1.34 | yes |
| fixed_60_40 | 1.92 | 0.01 | 1.03 | yes |

