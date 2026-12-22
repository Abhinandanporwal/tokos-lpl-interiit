# Stage 3 results (daily): rates and yield-curve factors

2497 common days (2016-11-10 to 2026-11-06) for the curves. Each model keeps its own mean (L-23). `dns_direct` regresses the future change on the three Nelson-Siegel factors of the current curve; `term_spread` on the slope. Newey-West lags 21 (1-day), 42 (21-day, overlapping), 4 (deposits). Retained = t <= 2 against the best.

## bill_13wk, 1-day change
1236 scored, Newey-West lags 21, best = **rw_garch_t**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| rw_garch_t | 2.336 | 0.000 | 0.00 | yes |
| rw_t | 2.098 | 0.238 | 6.66 | no |
| zlb_regime | 1.701 | 0.636 | 6.04 | no |
| rw_level_vol | 1.653 | 0.684 | 7.45 | no |
| dns_direct | 1.597 | 0.739 | 4.85 | no |
| random_walk | 1.592 | 0.744 | 4.86 | no |
| vasicek | 1.581 | 0.755 | 4.92 | no |
| term_spread | 1.567 | 0.769 | 4.89 | no |
| cir | 1.481 | 0.855 | 11.03 | no |

## treasury_10y, 1-day change
1236 scored, Newey-West lags 21, best = **rw_garch_t**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| rw_garch_t | 1.387 | 0.000 | 0.00 | yes |
| cir | 1.313 | 0.073 | 4.24 | no |
| rw_t | 1.284 | 0.103 | 5.21 | no |
| random_walk | 1.262 | 0.125 | 3.87 | no |
| zlb_regime | 1.262 | 0.125 | 3.87 | no |
| vasicek | 1.261 | 0.126 | 3.87 | no |
| term_spread | 1.260 | 0.127 | 3.94 | no |
| dns_direct | 1.255 | 0.132 | 4.12 | no |
| rw_level_vol | 1.198 | 0.189 | 3.44 | no |

## real_10y, 1-day change
1236 scored, Newey-West lags 21, best = **rw_garch_t**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| rw_garch_t | 1.528 | 0.000 | 0.00 | yes |
| rw_t | 1.421 | 0.107 | 4.63 | no |
| random_walk | 1.347 | 0.182 | 3.24 | no |
| term_spread | 1.346 | 0.183 | 3.24 | no |
| vasicek | 1.346 | 0.183 | 3.24 | no |
| dns_direct | 1.345 | 0.183 | 3.25 | no |
| zlb_regime | 1.293 | 0.236 | 2.81 | no |
| rw_level_vol | 1.250 | 0.278 | 2.65 | no |
| cir | 0.706 | 0.823 | 14.01 | no |

## bill_13wk, 21-day change
1216 scored, Newey-West lags 42, best = **rw_t**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| rw_t | 0.150 | 0.000 | 0.00 | yes |
| dns_direct | 0.094 | 0.056 | 0.49 | yes |
| random_walk | -0.074 | 0.224 | 3.11 | no |
| vasicek | -0.195 | 0.345 | 3.64 | no |
| term_spread | -0.313 | 0.463 | 2.82 | no |
| cir | -0.457 | 0.607 | 4.47 | no |
| zlb_regime | -0.470 | 0.620 | 1.54 | yes |
| rw_level_vol | -0.534 | 0.684 | 3.28 | no |

## treasury_10y, 21-day change
1216 scored, Newey-West lags 42, best = **cir**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| cir | -0.247 | 0.000 | 0.00 | yes |
| rw_level_vol | -0.275 | 0.028 | 0.86 | yes |
| random_walk | -0.278 | 0.031 | 0.59 | yes |
| zlb_regime | -0.278 | 0.031 | 0.59 | yes |
| rw_t | -0.280 | 0.034 | 0.58 | yes |
| vasicek | -0.294 | 0.048 | 0.78 | yes |
| term_spread | -0.340 | 0.093 | 1.09 | yes |
| dns_direct | -0.450 | 0.203 | 1.37 | yes |

## real_10y, 21-day change
1216 scored, Newey-West lags 42, best = **rw_t**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| rw_t | -0.212 | 0.000 | 0.00 | yes |
| random_walk | -0.321 | 0.109 | 1.25 | yes |
| vasicek | -0.361 | 0.149 | 1.38 | yes |
| term_spread | -0.366 | 0.154 | 1.38 | yes |
| dns_direct | -0.389 | 0.177 | 1.40 | yes |
| zlb_regime | -0.454 | 0.243 | 1.23 | yes |
| rw_level_vol | -0.488 | 0.277 | 1.25 | yes |
| cir | -1.173 | 0.961 | 4.40 | no |

## deposit_savings (own dates)
147 scored, Newey-West lags 4, best = **rw_t**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| rw_t | 3.687 | 0.000 | 0.00 | yes |
| zlb_regime | -7.264 | 10.951 | 1.51 | yes |
| cir | -7.940 | 11.627 | 1.28 | yes |
| random_walk | -8.611 | 12.298 | 1.48 | yes |
| partial_adjust | -9.040 | 12.727 | 1.47 | yes |
| asym_adjust | -9.182 | 12.869 | 1.48 | yes |
| vasicek | -10.706 | 14.393 | 1.71 | yes |
| rw_level_vol | -17.183 | 20.870 | 1.82 | yes |

## deposit_cd_12m (own dates)
147 scored, Newey-West lags 4, best = **rw_t**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| rw_t | 2.029 | 0.000 | 0.00 | yes |
| rw_level_vol | -6.138 | 8.167 | 1.47 | yes |
| zlb_regime | -7.402 | 9.431 | 1.50 | yes |
| cir | -8.481 | 10.510 | 1.42 | yes |
| random_walk | -10.700 | 12.728 | 1.48 | yes |
| vasicek | -10.894 | 12.922 | 1.50 | yes |
| partial_adjust | -11.614 | 13.643 | 1.45 | yes |
| asym_adjust | -12.272 | 14.301 | 1.50 | yes |

