# Stage 1 results: one-class strategies, walk-forward

Each strategy predicts the next month's real log return from the months before it, all with the same location (lab L-5). Score = average log predictive density (higher is better). `t vs best` = paired t-statistic of the score gap to the best strategy; **retained** = t <= 2 and tail coverage not rejected at 1% (lab L-8). Tail events = months outside the predicted 5% to 95% band (10% expected). Thin data: 117 months per class, 57 scored. Not a forecast.

## us_large_cap
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **ar1_normal**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| ar1_normal | 1.656 | 0.000 | 0.00 | 4 (5.7) | 0.657 | yes |
| normal | 1.651 | 0.005 | 0.23 | 6 (5.7) | 0.825 | yes |
| garch11_t | 1.636 | 0.020 | 0.38 | 10 (5.7) | 0.073 | yes |
| regime2_vol | 1.632 | 0.024 | 0.50 | 5 (5.7) | 1.000 | yes |
| bootstrap_kde | 1.632 | 0.024 | 0.48 | 6 (5.7) | 0.825 | yes |
| student_t | 1.603 | 0.052 | 1.43 | 7 (5.7) | 0.508 | yes |

## us_growth_nasdaq
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| garch11_t | 1.329 | 0.000 | 0.00 | 9 (5.7) | 0.179 | yes |
| regime2_vol | 1.327 | 0.002 | 0.09 | 8 (5.7) | 0.273 | yes |
| normal | 1.311 | 0.018 | 0.49 | 8 (5.7) | 0.273 | yes |
| bootstrap_kde | 1.309 | 0.020 | 0.41 | 6 (5.7) | 0.825 | yes |
| student_t | 1.305 | 0.024 | 0.67 | 8 (5.7) | 0.273 | yes |
| ar1_normal | 1.299 | 0.030 | 0.80 | 10 (5.7) | 0.073 | yes |

## us_total_mid_small
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **ar1_normal**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| ar1_normal | 1.637 | 0.000 | 0.00 | 5 (5.7) | 1.000 | yes |
| normal | 1.634 | 0.003 | 0.18 | 7 (5.7) | 0.508 | yes |
| regime2_vol | 1.617 | 0.020 | 0.39 | 5 (5.7) | 1.000 | yes |
| bootstrap_kde | 1.605 | 0.032 | 0.69 | 6 (5.7) | 0.825 | yes |
| garch11_t | 1.603 | 0.035 | 0.59 | 10 (5.7) | 0.073 | yes |
| student_t | 1.579 | 0.059 | 1.50 | 7 (5.7) | 0.508 | yes |

## international_equity
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **bootstrap_kde**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| bootstrap_kde | 1.686 | 0.000 | 0.00 | 6 (5.7) | 0.825 | yes |
| normal | 1.673 | 0.014 | 0.51 | 5 (5.7) | 1.000 | yes |
| ar1_normal | 1.671 | 0.015 | 0.53 | 5 (5.7) | 1.000 | yes |
| student_t | 1.648 | 0.038 | 1.52 | 7 (5.7) | 0.508 | yes |
| garch11_t | 1.647 | 0.039 | 1.24 | 6 (5.7) | 0.825 | yes |
| regime2_vol | 1.642 | 0.044 | 1.32 | 6 (5.7) | 0.825 | yes |

## balanced_target_date
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **bootstrap_kde**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| bootstrap_kde | 1.931 | 0.000 | 0.00 | 6 (5.7) | 0.825 | yes |
| normal | 1.927 | 0.004 | 0.08 | 6 (5.7) | 0.825 | yes |
| ar1_normal | 1.920 | 0.011 | 0.19 | 7 (5.7) | 0.508 | yes |
| regime2_vol | 1.917 | 0.014 | 0.29 | 6 (5.7) | 0.825 | yes |
| garch11_t | 1.893 | 0.038 | 0.55 | 10 (5.7) | 0.073 | yes |
| student_t | 1.864 | 0.067 | 1.65 | 8 (5.7) | 0.273 | yes |

## bonds_nominal
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| garch11_t | 2.382 | 0.000 | 0.00 | 9 (5.7) | 0.179 | yes |
| regime2_vol | 2.301 | 0.080 | 1.39 | 10 (5.7) | 0.073 | yes |
| bootstrap_kde | 2.256 | 0.126 | 1.83 | 12 (5.7) | 0.012 | yes |
| student_t | 2.218 | 0.164 | 2.05 | 16 (5.7) | 0.000 | no |
| normal | 2.207 | 0.174 | 1.73 | 16 (5.7) | 0.000 | no |
| ar1_normal | 2.168 | 0.213 | 2.10 | 16 (5.7) | 0.000 | no |

## tips
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| garch11_t | 2.462 | 0.000 | 0.00 | 11 (5.7) | 0.027 | yes |
| regime2_vol | 2.448 | 0.014 | 0.54 | 13 (5.7) | 0.004 | no |
| student_t | 2.380 | 0.082 | 1.53 | 11 (5.7) | 0.027 | yes |
| bootstrap_kde | 2.248 | 0.214 | 1.10 | 10 (5.7) | 0.073 | yes |
| normal | 2.239 | 0.223 | 1.30 | 11 (5.7) | 0.027 | yes |
| ar1_normal | 2.187 | 0.275 | 1.43 | 11 (5.7) | 0.027 | yes |

## cash_and_t_bills
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **ar1_normal**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| ar1_normal | 4.337 | 0.000 | 0.00 | 7 (5.7) | 0.508 | yes |
| bootstrap_kde | 4.204 | 0.133 | 0.76 | 7 (5.7) | 0.508 | yes |
| normal | 4.114 | 0.222 | 1.24 | 6 (5.7) | 0.825 | yes |
| regime2_vol | 4.091 | 0.246 | 1.48 | 5 (5.7) | 1.000 | yes |
| garch11_t | 4.076 | 0.260 | 1.77 | 8 (5.7) | 0.273 | yes |
| student_t | 4.076 | 0.261 | 1.43 | 7 (5.7) | 0.508 | yes |

## real_estate_listed
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **ar1_normal**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| ar1_normal | 1.433 | 0.000 | 0.00 | 7 (5.7) | 0.508 | yes |
| normal | 1.424 | 0.009 | 0.33 | 7 (5.7) | 0.508 | yes |
| garch11_t | 1.407 | 0.026 | 0.44 | 10 (5.7) | 0.073 | yes |
| regime2_vol | 1.394 | 0.039 | 0.69 | 2 (5.7) | 0.121 | yes |
| bootstrap_kde | 1.360 | 0.073 | 2.31 | 6 (5.7) | 0.825 | no |
| student_t | 1.318 | 0.115 | 2.54 | 9 (5.7) | 0.179 | no |

## gold_and_commodities
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| garch11_t | 1.543 | 0.000 | 0.00 | 9 (5.7) | 0.179 | yes |
| regime2_vol | 1.509 | 0.034 | 0.96 | 10 (5.7) | 0.073 | yes |
| bootstrap_kde | 1.493 | 0.050 | 0.64 | 11 (5.7) | 0.027 | yes |
| normal | 1.470 | 0.073 | 1.40 | 14 (5.7) | 0.001 | no |
| student_t | 1.468 | 0.075 | 1.50 | 14 (5.7) | 0.001 | no |
| ar1_normal | 1.467 | 0.076 | 1.43 | 13 (5.7) | 0.004 | no |

## crypto
2016-12 to 2026-10, representative fund; 117 months, 57 scored, best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| garch11_t | 0.397 | 0.000 | 0.00 | 2 (5.7) | 0.121 | yes |
| regime2_vol | 0.386 | 0.011 | 0.89 | 2 (5.7) | 0.121 | yes |
| ar1_normal | 0.349 | 0.048 | 1.75 | 1 (5.7) | 0.042 | yes |
| student_t | 0.343 | 0.054 | 2.31 | 1 (5.7) | 0.042 | no |
| normal | 0.339 | 0.059 | 2.42 | 1 (5.7) | 0.042 | no |
| bootstrap_kde | 0.300 | 0.097 | 3.16 | 1 (5.7) | 0.042 | no |

## us_shares_1871_2023
Shiller monthly, 1871 to 2023; 1832 months, 1472 scored, best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| garch11_t | 1.879 | 0.000 | 0.00 | 140 (147.2) | 0.572 | yes |
| regime2_vol | 1.844 | 0.035 | 2.54 | 143 (147.2) | 0.761 | no |
| student_t | 1.831 | 0.048 | 4.86 | 146 (147.2) | 0.965 | no |
| ar1_normal | 1.736 | 0.143 | 3.09 | 128 (147.2) | 0.099 | no |
| normal | 1.701 | 0.178 | 3.78 | 125 (147.2) | 0.056 | no |
| bootstrap_kde | 1.357 | 0.522 | 1.61 | 140 (147.2) | 0.572 | yes |

## us_bonds_1871_2023
Shiller monthly, 1871 to 2023; 1832 months, 1472 scored, best = **garch11_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail events (expected) | Tail p | Retained |
|---|---|---|---|---|---|---|
| garch11_t | 2.867 | 0.000 | 0.00 | 145 (147.2) | 0.896 | yes |
| regime2_vol | 2.819 | 0.048 | 2.87 | 140 (147.2) | 0.572 | no |
| student_t | 2.756 | 0.112 | 9.23 | 175 (147.2) | 0.019 | no |
| ar1_normal | 2.748 | 0.119 | 4.31 | 138 (147.2) | 0.460 | no |
| bootstrap_kde | 2.707 | 0.160 | 3.79 | 152 (147.2) | 0.664 | no |
| normal | 2.681 | 0.187 | 6.52 | 150 (147.2) | 0.794 | no |

