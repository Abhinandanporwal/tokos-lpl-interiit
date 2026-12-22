# Stage 3 results (daily): dependence between classes

2504 daily returns, 1244 scored. Gaussian multivariate score of the next day's log returns, same running-mean location (L-5), Newey-West errors with 21 lags (L-35). Retained = t <= 2 against the best. `ewma_vol_constcorr`: EWMA 0.97 variances with the full-history correlation; `pca2_diag` and `pca3_diag`: two or three principal factors plus a diagonal; `stress_switch`: calm or turbulent covariance by the market's last 21-day swing.

## All 11 classes
best = **ewma99**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| ewma99 | 48.13 | 0.00 | 0.00 | yes |
| ewma98 | 48.10 | 0.02 | 0.54 | yes |
| ewma97 | 47.93 | 0.19 | 2.84 | no |
| dcc | 47.67 | 0.46 | 2.22 | no |
| stress_switch | 46.87 | 1.26 | 5.22 | no |
| ewma_vol_constcorr | 46.80 | 1.32 | 5.49 | no |
| sample | 46.63 | 1.49 | 7.44 | no |
| pca3_diag | 44.49 | 3.63 | 12.66 | no |
| pca2_diag | 44.18 | 3.95 | 16.25 | no |

## Core 5 (US large, international, bonds, gold, listed real estate)
best = **ewma97**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| ewma97 | 17.78 | 0.00 | 0.00 | yes |
| ewma98 | 17.77 | 0.00 | 0.36 | yes |
| dcc | 17.76 | 0.02 | 0.56 | yes |
| ewma99 | 17.72 | 0.05 | 2.05 | no |
| ewma_vol_constcorr | 17.46 | 0.32 | 5.06 | no |
| sample | 17.32 | 0.45 | 4.57 | no |
| stress_switch | 17.22 | 0.56 | 4.58 | no |
| pca2_diag | 17.06 | 0.71 | 5.88 | no |
| pca3_diag | 16.98 | 0.79 | 6.48 | no |

