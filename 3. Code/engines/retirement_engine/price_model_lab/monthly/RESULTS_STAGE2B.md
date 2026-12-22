# Stage 2b results: yield-based ideas for bonds, TIPS, cash and deposits

Yields are the last observation of each month (percent). `level_vol`: next month's swing = c x yield^g, fitted on past months (L-24).

## Part 1. Returns: does the swing depend on the yield level? (same location for all strategies, L-5)

### bonds_nominal (yield used: `treasury_10y`)
best = **garch11_t**; last fit of the swing exponent g = 0.19 (0 = constant swing; 1 = swing proportional to the yield)

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| garch11_t | 2.382 | 0.000 | 0.00 | yes |
| normal | 2.207 | 0.174 | 1.73 | no |
| ar1_normal | 2.168 | 0.213 | 2.10 | no |
| level_vol | 2.166 | 0.216 | 1.71 | no |

### tips (yield used: `real_10y`)
best = **garch11_t**; last fit of the swing exponent g = -0.02 (0 = constant swing; 1 = swing proportional to the yield)

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| garch11_t | 2.462 | 0.000 | 0.00 | yes |
| normal | 2.239 | 0.223 | 1.30 | yes |
| ar1_normal | 2.187 | 0.275 | 1.43 | yes |
| level_vol | 2.104 | 0.358 | 1.37 | yes |

### cash_and_t_bills (yield used: `bill_13wk`)
best = **ar1_normal**; last fit of the swing exponent g = -0.15 (0 = constant swing; 1 = swing proportional to the yield)

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| ar1_normal | 4.337 | 0.000 | 0.00 | yes |
| normal | 4.114 | 0.222 | 1.24 | yes |
| garch11_t | 4.076 | 0.260 | 1.77 | yes |
| level_vol | 4.059 | 0.277 | 1.51 | yes |

## Part 2. The rate itself: next month's change (each model keeps its own mean, L-23)

### bill_13wk
59 scored months, best = **random_walk**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| random_walk | -0.041 | 0.000 | 0.00 | yes |
| vasicek | -0.077 | 0.037 | 0.99 | yes |
| cir | -0.371 | 0.331 | 1.74 | yes |
| rw_level_vol | -0.767 | 0.727 | 1.21 | yes |

### treasury_10y
59 scored months, best = **cir**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| cir | -0.250 | 0.000 | 0.00 | yes |
| rw_level_vol | -0.276 | 0.026 | 1.00 | yes |
| random_walk | -0.313 | 0.063 | 1.14 | yes |
| vasicek | -0.324 | 0.074 | 1.27 | yes |

### real_10y
59 scored months, best = **random_walk**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| random_walk | -0.426 | 0.000 | 0.00 | yes |
| vasicek | -0.445 | 0.019 | 1.09 | yes |
| rw_level_vol | -0.583 | 0.157 | 1.16 | yes |
| cir | -0.980 | 0.554 | 2.31 | no |

### deposit_savings
59 scored months, best = **cir**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| cir | -2.845 | 0.000 | 0.00 | yes |
| random_walk | -3.984 | 1.139 | 0.35 | yes |
| partial_adjust_to_bill | -4.258 | 1.413 | 0.40 | yes |
| vasicek | -4.477 | 1.632 | 0.50 | yes |
| rw_level_vol | -7.344 | 4.499 | 0.93 | yes |

### deposit_cd_12m
59 scored months, best = **cir**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| cir | -2.877 | 0.000 | 0.00 | yes |
| random_walk | -4.118 | 1.241 | 0.48 | yes |
| rw_level_vol | -4.207 | 1.329 | 1.12 | yes |
| vasicek | -4.231 | 1.354 | 0.52 | yes |
| partial_adjust_to_bill | -4.617 | 1.740 | 0.55 | yes |

