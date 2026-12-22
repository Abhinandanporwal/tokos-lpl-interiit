# Daily stage 2b results: yield-based ideas for bonds, TIPS, cash and deposits

Yields are percent. `level_vol`: next day's swing = c x yield^g, fitted on past days (L-24). Newey-West standard errors, 21 lags for daily series (L-35).

## Part 1. Returns: does the swing depend on the yield level? (same location, L-5)

### bonds_nominal
best = **garch11_t**; last fitted swing exponent g = -0.16 (0 = constant swing, 1 = proportional to the yield)

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| garch11_t | 4.190 | 0.000 | 0.00 | yes |
| normal | 4.118 | 0.072 | 3.56 | no |
| ar1_normal | 4.118 | 0.072 | 3.58 | no |
| level_vol | 3.654 | 0.536 | 3.21 | no |

### tips
best = **garch11_t**; last fitted swing exponent g = -0.05 (0 = constant swing, 1 = proportional to the yield)

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| garch11_t | 4.242 | 0.000 | 0.00 | yes |
| normal | 4.095 | 0.147 | 4.46 | no |
| ar1_normal | 4.063 | 0.180 | 4.44 | no |
| level_vol | 4.043 | 0.199 | 3.17 | no |

### cash_and_t_bills
best = **garch11_t**; last fitted swing exponent g = 0.05 (0 = constant swing, 1 = proportional to the yield)

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| garch11_t | 7.254 | 0.000 | 0.00 | yes |
| level_vol | 7.230 | 0.025 | 3.64 | no |
| normal | 7.169 | 0.086 | 4.76 | no |
| ar1_normal | 7.086 | 0.168 | 4.70 | no |

## Part 2. The rate itself: next change (each model keeps its own mean, L-23)

### bill_13wk
1236 scored changes (Newey-West lags 21), best = **rw_level_vol**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| rw_level_vol | 1.653 | 0.000 | 0.00 | yes |
| random_walk | 1.592 | 0.060 | 0.62 | yes |
| vasicek | 1.581 | 0.072 | 0.73 | yes |
| cir | 1.481 | 0.171 | 2.02 | no |

### treasury_10y
1236 scored changes (Newey-West lags 21), best = **cir**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| cir | 1.313 | 0.000 | 0.00 | yes |
| random_walk | 1.262 | 0.052 | 1.35 | yes |
| vasicek | 1.261 | 0.052 | 1.36 | yes |
| rw_level_vol | 1.198 | 0.116 | 1.97 | yes |

### real_10y
1236 scored changes (Newey-West lags 21), best = **random_walk**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| random_walk | 1.347 | 0.000 | 0.00 | yes |
| vasicek | 1.346 | 0.001 | 0.91 | yes |
| rw_level_vol | 1.250 | 0.096 | 1.77 | yes |
| cir | 0.706 | 0.641 | 7.16 | no |

### deposit_savings
148 scored changes (Newey-West lags 4), best = **cir**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| cir | -7.567 | 0.000 | 0.00 | yes |
| random_walk | -7.781 | 0.214 | 0.09 | yes |
| partial_adjust_to_bill | -8.197 | 0.630 | 0.29 | yes |
| vasicek | -8.580 | 1.012 | 0.45 | yes |
| rw_level_vol | -12.047 | 4.480 | 1.36 | yes |

### deposit_cd_12m
148 scored changes (Newey-West lags 4), best = **rw_level_vol**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| rw_level_vol | -5.938 | 0.000 | 0.00 | yes |
| cir | -8.139 | 2.200 | 1.11 | yes |
| random_walk | -10.045 | 4.106 | 1.13 | yes |
| vasicek | -10.261 | 4.322 | 1.19 | yes |
| partial_adjust_to_bill | -10.932 | 4.994 | 1.14 | yes |

