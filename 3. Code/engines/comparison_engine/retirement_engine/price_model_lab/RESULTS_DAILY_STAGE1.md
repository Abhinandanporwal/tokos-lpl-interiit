# Daily stage 1 results: one-class strategies, walk-forward on daily returns

2504 daily returns (2016-11-11 to 2026-10-30), nominal, representative fund per class, aligned on common dates (L-34). First 1260 days are warm-up, 1244 days scored, refit every 126 days. Each strategy predicts the next day's log return with the same location (L-5). Score = mean log predictive density. `t vs best` uses a Newey-West standard error with 21 lags, because daily score gaps and tail misses cluster (L-35). **Retained** = t <= 2 against the best (the best is always retained). **Tail calibrated** = the share of days outside the predicted 5%-95% band (10% expected) is not rejected at 1%, tested the same way; it is a separate flag (L-38). One bad price print was removed before scoring (L-36).

## us_large_cap
best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch11_t | 3.2369 | 0.0000 | 0.00 | 153 (124) | 0.005 | yes | no |
| regime2_vol | 3.1785 | 0.0584 | 5.41 | 117 (124) | 0.490 | no | yes |
| bootstrap_kde | 3.1775 | 0.0594 | 4.35 | 116 (124) | 0.669 | no | yes |
| student_t | 3.1621 | 0.0747 | 4.49 | 145 (124) | 0.359 | no | yes |
| normal | 3.1070 | 0.1299 | 4.01 | 77 (124) | 0.002 | no | no |
| ar1_normal | 3.0953 | 0.1415 | 4.42 | 83 (124) | 0.013 | no | yes |

## us_growth_nasdaq
best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch11_t | 2.8934 | 0.0000 | 0.00 | 152 (124) | 0.006 | yes | no |
| regime2_vol | 2.8617 | 0.0318 | 3.38 | 124 (124) | 0.973 | no | yes |
| student_t | 2.8192 | 0.0743 | 4.08 | 156 (124) | 0.179 | no | yes |
| normal | 2.8016 | 0.0918 | 3.00 | 117 (124) | 0.700 | no | yes |
| bootstrap_kde | 2.7983 | 0.0951 | 2.10 | 129 (124) | 0.820 | no | yes |
| ar1_normal | 2.7907 | 0.1027 | 3.46 | 118 (124) | 0.742 | no | yes |

## us_total_mid_small
best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch11_t | 3.2070 | 0.0000 | 0.00 | 148 (124) | 0.026 | yes | yes |
| regime2_vol | 3.1521 | 0.0549 | 5.00 | 116 (124) | 0.434 | no | yes |
| bootstrap_kde | 3.1426 | 0.0644 | 4.39 | 115 (124) | 0.637 | no | yes |
| student_t | 3.1301 | 0.0769 | 4.44 | 144 (124) | 0.392 | no | yes |
| normal | 3.0770 | 0.1300 | 3.63 | 83 (124) | 0.013 | no | yes |
| ar1_normal | 3.0679 | 0.1392 | 4.00 | 84 (124) | 0.016 | no | yes |

## international_equity
best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch11_t | 3.2211 | 0.0000 | 0.00 | 148 (124) | 0.008 | yes | no |
| regime2_vol | 3.1972 | 0.0239 | 2.32 | 140 (124) | 0.173 | no | yes |
| student_t | 3.1857 | 0.0354 | 3.02 | 140 (124) | 0.372 | no | yes |
| bootstrap_kde | 3.1850 | 0.0361 | 2.86 | 130 (124) | 0.735 | no | yes |
| normal | 3.1461 | 0.0751 | 3.63 | 87 (124) | 0.010 | no | yes |
| ar1_normal | 3.1402 | 0.0809 | 3.56 | 87 (124) | 0.008 | no | no |

## balanced_target_date
best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch11_t | 3.6270 | 0.0000 | 0.00 | 154 (124) | 0.005 | yes | no |
| regime2_vol | 3.5685 | 0.0585 | 5.57 | 128 (124) | 0.757 | no | yes |
| bootstrap_kde | 3.5656 | 0.0613 | 3.56 | 132 (124) | 0.701 | no | yes |
| student_t | 3.5451 | 0.0819 | 3.93 | 158 (124) | 0.150 | no | yes |
| normal | 3.5298 | 0.0972 | 3.28 | 94 (124) | 0.076 | no | yes |
| ar1_normal | 3.5178 | 0.1091 | 3.68 | 107 (124) | 0.381 | no | yes |

## bonds_nominal
best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch11_t | 4.1900 | 0.0000 | 0.00 | 151 (124) | 0.006 | yes | no |
| normal | 4.1184 | 0.0716 | 3.56 | 150 (124) | 0.174 | no | yes |
| ar1_normal | 4.1182 | 0.0718 | 3.58 | 150 (124) | 0.174 | no | yes |
| regime2_vol | 4.0544 | 0.1356 | 6.52 | 114 (124) | 0.443 | no | yes |
| bootstrap_kde | 4.0494 | 0.1406 | 5.16 | 231 (124) | 0.000 | no | no |
| student_t | 4.0247 | 0.1653 | 5.65 | 261 (124) | 0.000 | no | no |

## tips
best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch11_t | 4.2421 | 0.0000 | 0.00 | 139 (124) | 0.154 | yes | yes |
| regime2_vol | 4.1797 | 0.0624 | 4.86 | 130 (124) | 0.642 | no | yes |
| bootstrap_kde | 4.1312 | 0.1109 | 4.15 | 172 (124) | 0.069 | no | yes |
| student_t | 4.1231 | 0.1189 | 4.39 | 181 (124) | 0.041 | no | yes |
| normal | 4.0953 | 0.1467 | 4.46 | 125 (124) | 0.976 | no | yes |
| ar1_normal | 4.0626 | 0.1795 | 4.44 | 139 (124) | 0.499 | no | yes |

## cash_and_t_bills
best = **bootstrap_kde**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| bootstrap_kde | 7.4495 | 0.0000 | 0.00 | 158 (124) | 0.017 | yes | yes |
| garch11_t | 7.2544 | 0.1951 | 17.10 | 159 (124) | 0.000 | no | no |
| regime2_vol | 7.2480 | 0.2015 | 15.76 | 159 (124) | 0.000 | no | no |
| student_t | 7.2247 | 0.2248 | 22.15 | 176 (124) | 0.001 | no | no |
| normal | 7.1689 | 0.2806 | 16.68 | 168 (124) | 0.004 | no | no |
| ar1_normal | 7.0860 | 0.3635 | 11.34 | 189 (124) | 0.001 | no | no |

## real_estate_listed
best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch11_t | 3.0617 | 0.0000 | 0.00 | 128 (124) | 0.658 | yes | yes |
| bootstrap_kde | 3.0342 | 0.0275 | 2.11 | 125 (124) | 0.972 | no | yes |
| student_t | 3.0273 | 0.0344 | 2.39 | 130 (124) | 0.751 | no | yes |
| regime2_vol | 3.0208 | 0.0409 | 3.41 | 139 (124) | 0.237 | no | yes |
| normal | 2.9905 | 0.0712 | 4.69 | 74 (124) | 0.000 | no | no |
| ar1_normal | 2.9876 | 0.0742 | 4.90 | 75 (124) | 0.000 | no | no |

## gold_and_commodities
best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch11_t | 3.1159 | 0.0000 | 0.00 | 167 (124) | 0.001 | yes | no |
| regime2_vol | 3.0716 | 0.0443 | 2.57 | 188 (124) | 0.000 | no | no |
| student_t | 3.0271 | 0.0888 | 3.32 | 240 (124) | 0.000 | no | no |
| normal | 2.9100 | 0.2059 | 2.24 | 213 (124) | 0.000 | no | no |
| ar1_normal | 2.9072 | 0.2087 | 2.26 | 215 (124) | 0.000 | no | no |
| bootstrap_kde | 2.8339 | 0.2820 | 1.35 | 214 (124) | 0.000 | yes | no |

## crypto
best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch11_t | 2.1075 | 0.0000 | 0.00 | 130 (124) | 0.604 | yes | yes |
| regime2_vol | 2.0650 | 0.0426 | 4.70 | 54 (124) | 0.000 | no | no |
| student_t | 2.0616 | 0.0459 | 3.87 | 53 (124) | 0.000 | no | no |
| bootstrap_kde | 2.0498 | 0.0577 | 4.48 | 43 (124) | 0.000 | no | no |
| normal | 1.9136 | 0.1939 | 8.33 | 39 (124) | 0.000 | no | no |
| ar1_normal | 1.9135 | 0.1940 | 8.32 | 39 (124) | 0.000 | no | no |

## Bad print removed

- 2019-08-12: balanced_target_date moved -31.0% then +45.2% the next day; date dropped for all classes

