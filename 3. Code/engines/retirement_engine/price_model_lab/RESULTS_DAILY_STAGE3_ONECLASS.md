# Stage 3 results (daily): new one-class strategies against the earlier best

2504 daily returns (2016-11-11 to 2026-10-30), nominal, one fund per class, 1244 days scored after a 1260-day warm-up, refit every 126 days. Same location for every strategy (L-5); Newey-West errors with 21 lags (L-35). **Retained** = t <= 2 against the best (the best is always retained); **tail calibrated** = share of days outside the predicted 5%-95% band (10% expected) not rejected at 1%. New strategies are described in `strategies_ext.py`: gjr_garch_t, egarch_t (leverage), garch_skewt (skew), fhs_garch (filtered historical simulation), har_t (HAR-style variance), ewma94_t and ewma97_t.

## us_large_cap
best = **egarch_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| egarch_t | 3.2597 | 0.0000 | 0.00 | 92 (124) | 0.000 | yes | no |
| gjr_garch_t | 3.2557 | 0.0040 | 1.31 | 134 (124) | 0.320 | yes | yes |
| fhs_garch | 3.2465 | 0.0132 | 1.70 | 126 (124) | 0.846 | yes | yes |
| garch_skewt | 3.2421 | 0.0176 | 2.71 | 155 (124) | 0.003 | no | no |
| garch11_t | 3.2369 | 0.0228 | 4.86 | 153 (124) | 0.005 | no | no |
| ewma94_t | 3.2327 | 0.0270 | 3.53 | 158 (124) | 0.009 | no | no |
| har_t | 3.2207 | 0.0390 | 6.09 | 158 (124) | 0.017 | no | yes |
| ewma97_t | 3.2176 | 0.0421 | 3.85 | 160 (124) | 0.025 | no | yes |
| regime2_vol | 3.1785 | 0.0812 | 6.51 | 117 (124) | 0.490 | no | yes |
| bootstrap_kde | 3.1775 | 0.0822 | 5.93 | 116 (124) | 0.669 | no | yes |
| student_t | 3.1621 | 0.0976 | 5.62 | 145 (124) | 0.359 | no | yes |

## us_growth_nasdaq
best = **egarch_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| egarch_t | 2.9135 | 0.0000 | 0.00 | 104 (124) | 0.024 | yes | yes |
| gjr_garch_t | 2.9056 | 0.0078 | 2.60 | 144 (124) | 0.042 | no | yes |
| garch_skewt | 2.8963 | 0.0172 | 2.47 | 156 (124) | 0.001 | no | no |
| garch11_t | 2.8934 | 0.0201 | 4.11 | 152 (124) | 0.006 | no | no |
| fhs_garch | 2.8932 | 0.0203 | 1.67 | 128 (124) | 0.681 | yes | yes |
| ewma94_t | 2.8925 | 0.0210 | 2.87 | 158 (124) | 0.010 | no | no |
| ewma97_t | 2.8774 | 0.0360 | 3.38 | 156 (124) | 0.040 | no | yes |
| har_t | 2.8743 | 0.0392 | 5.94 | 159 (124) | 0.006 | no | no |
| regime2_vol | 2.8617 | 0.0518 | 4.78 | 124 (124) | 0.973 | no | yes |
| student_t | 2.8192 | 0.0943 | 5.01 | 156 (124) | 0.179 | no | yes |
| bootstrap_kde | 2.7983 | 0.1151 | 2.45 | 129 (124) | 0.820 | no | yes |

## us_total_mid_small
best = **egarch_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| egarch_t | 3.2285 | 0.0000 | 0.00 | 87 (124) | 0.000 | yes | no |
| gjr_garch_t | 3.2250 | 0.0035 | 1.12 | 140 (124) | 0.097 | yes | yes |
| garch_skewt | 3.2118 | 0.0167 | 2.40 | 155 (124) | 0.003 | no | no |
| fhs_garch | 3.2105 | 0.0180 | 1.74 | 121 (124) | 0.690 | yes | yes |
| garch11_t | 3.2070 | 0.0215 | 4.28 | 148 (124) | 0.026 | no | yes |
| ewma94_t | 3.2030 | 0.0255 | 3.28 | 152 (124) | 0.032 | no | yes |
| har_t | 3.1942 | 0.0343 | 5.29 | 149 (124) | 0.075 | no | yes |
| ewma97_t | 3.1884 | 0.0401 | 3.56 | 151 (124) | 0.085 | no | yes |
| regime2_vol | 3.1521 | 0.0764 | 5.91 | 116 (124) | 0.434 | no | yes |
| bootstrap_kde | 3.1426 | 0.0859 | 5.59 | 115 (124) | 0.637 | no | yes |
| student_t | 3.1301 | 0.0984 | 5.41 | 144 (124) | 0.392 | no | yes |

## international_equity
best = **egarch_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| egarch_t | 3.2363 | 0.0000 | 0.00 | 113 (124) | 0.147 | yes | yes |
| gjr_garch_t | 3.2314 | 0.0049 | 1.71 | 136 (124) | 0.186 | yes | yes |
| garch11_t | 3.2211 | 0.0151 | 3.29 | 148 (124) | 0.008 | no | no |
| garch_skewt | 3.2188 | 0.0175 | 2.55 | 139 (124) | 0.070 | no | yes |
| ewma94_t | 3.2181 | 0.0181 | 2.42 | 146 (124) | 0.056 | no | yes |
| ewma97_t | 3.2141 | 0.0222 | 2.37 | 137 (124) | 0.356 | no | yes |
| har_t | 3.2130 | 0.0233 | 3.72 | 145 (124) | 0.059 | no | yes |
| fhs_garch | 3.2071 | 0.0292 | 2.25 | 132 (124) | 0.324 | no | yes |
| regime2_vol | 3.1972 | 0.0390 | 3.27 | 140 (124) | 0.173 | no | yes |
| student_t | 3.1857 | 0.0505 | 3.68 | 140 (124) | 0.372 | no | yes |
| bootstrap_kde | 3.1850 | 0.0513 | 3.41 | 130 (124) | 0.735 | no | yes |

## balanced_target_date
best = **egarch_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| egarch_t | 3.6482 | 0.0000 | 0.00 | 99 (124) | 0.002 | yes | no |
| gjr_garch_t | 3.6412 | 0.0071 | 2.45 | 143 (124) | 0.047 | no | yes |
| garch_skewt | 3.6289 | 0.0193 | 3.00 | 149 (124) | 0.007 | no | no |
| ewma94_t | 3.6289 | 0.0193 | 2.90 | 147 (124) | 0.061 | no | yes |
| garch11_t | 3.6270 | 0.0213 | 4.40 | 154 (124) | 0.005 | no | no |
| har_t | 3.6166 | 0.0317 | 5.03 | 149 (124) | 0.042 | no | yes |
| ewma97_t | 3.6162 | 0.0320 | 3.29 | 150 (124) | 0.079 | no | yes |
| fhs_garch | 3.6041 | 0.0442 | 1.69 | 127 (124) | 0.770 | yes | yes |
| regime2_vol | 3.5685 | 0.0798 | 6.89 | 128 (124) | 0.757 | no | yes |
| bootstrap_kde | 3.5656 | 0.0826 | 4.62 | 132 (124) | 0.701 | no | yes |
| student_t | 3.5451 | 0.1031 | 4.73 | 158 (124) | 0.150 | no | yes |

## bonds_nominal
best = **ewma97_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| ewma97_t | 4.2084 | 0.0000 | 0.00 | 133 (124) | 0.483 | yes | yes |
| ewma94_t | 4.2082 | 0.0002 | 0.08 | 133 (124) | 0.384 | yes | yes |
| egarch_t | 4.2019 | 0.0065 | 1.42 | 121 (124) | 0.712 | yes | yes |
| gjr_garch_t | 4.1904 | 0.0180 | 3.54 | 144 (124) | 0.040 | no | yes |
| garch11_t | 4.1900 | 0.0185 | 3.72 | 151 (124) | 0.006 | no | no |
| garch_skewt | 4.1899 | 0.0185 | 3.23 | 144 (124) | 0.031 | no | yes |
| fhs_garch | 4.1737 | 0.0347 | 1.78 | 147 (124) | 0.017 | yes | yes |
| har_t | 4.1079 | 0.1006 | 8.23 | 205 (124) | 0.000 | no | no |
| regime2_vol | 4.0544 | 0.1540 | 6.99 | 114 (124) | 0.443 | no | yes |
| bootstrap_kde | 4.0494 | 0.1590 | 5.74 | 231 (124) | 0.000 | no | no |
| student_t | 4.0247 | 0.1838 | 6.17 | 261 (124) | 0.000 | no | no |

## tips
best = **ewma97_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| ewma97_t | 4.2487 | 0.0000 | 0.00 | 131 (124) | 0.590 | yes | yes |
| ewma94_t | 4.2474 | 0.0012 | 0.43 | 137 (124) | 0.264 | yes | yes |
| egarch_t | 4.2463 | 0.0024 | 0.47 | 118 (124) | 0.498 | yes | yes |
| gjr_garch_t | 4.2424 | 0.0062 | 1.18 | 135 (124) | 0.257 | yes | yes |
| garch11_t | 4.2421 | 0.0066 | 1.27 | 139 (124) | 0.154 | yes | yes |
| garch_skewt | 4.2411 | 0.0076 | 1.45 | 135 (124) | 0.279 | yes | yes |
| fhs_garch | 4.2300 | 0.0187 | 1.71 | 140 (124) | 0.127 | yes | yes |
| har_t | 4.2276 | 0.0211 | 3.51 | 129 (124) | 0.692 | no | yes |
| regime2_vol | 4.1797 | 0.0690 | 5.14 | 130 (124) | 0.642 | no | yes |
| bootstrap_kde | 4.1312 | 0.1175 | 4.52 | 172 (124) | 0.069 | no | yes |
| student_t | 4.1231 | 0.1255 | 4.78 | 181 (124) | 0.041 | no | yes |

## cash_and_t_bills
best = **bootstrap_kde**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| bootstrap_kde | 7.4495 | 0.0000 | 0.00 | 158 (124) | 0.017 | yes | yes |
| fhs_garch | 7.3308 | 0.1186 | 7.59 | 132 (124) | 0.459 | no | yes |
| har_t | 7.2619 | 0.1875 | 17.00 | 160 (124) | 0.000 | no | no |
| gjr_garch_t | 7.2574 | 0.1921 | 16.63 | 157 (124) | 0.001 | no | no |
| garch11_t | 7.2544 | 0.1951 | 17.10 | 159 (124) | 0.000 | no | no |
| egarch_t | 7.2543 | 0.1952 | 17.26 | 152 (124) | 0.003 | no | no |
| ewma97_t | 7.2538 | 0.1956 | 15.96 | 168 (124) | 0.000 | no | no |
| regime2_vol | 7.2480 | 0.2015 | 15.76 | 159 (124) | 0.000 | no | no |
| garch_skewt | 7.2475 | 0.2020 | 18.54 | 134 (124) | 0.376 | no | yes |
| ewma94_t | 7.2413 | 0.2082 | 16.99 | 171 (124) | 0.000 | no | no |
| student_t | 7.2247 | 0.2248 | 22.15 | 176 (124) | 0.001 | no | no |

## real_estate_listed
best = **egarch_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| egarch_t | 3.0691 | 0.0000 | 0.00 | 95 (124) | 0.000 | yes | no |
| gjr_garch_t | 3.0674 | 0.0017 | 0.66 | 123 (124) | 0.869 | yes | yes |
| garch11_t | 3.0617 | 0.0073 | 1.78 | 128 (124) | 0.658 | yes | yes |
| ewma97_t | 3.0606 | 0.0085 | 1.24 | 140 (124) | 0.194 | yes | yes |
| ewma94_t | 3.0605 | 0.0086 | 1.63 | 136 (124) | 0.279 | yes | yes |
| garch_skewt | 3.0581 | 0.0110 | 1.77 | 129 (124) | 0.613 | yes | yes |
| har_t | 3.0573 | 0.0118 | 2.14 | 125 (124) | 0.951 | no | yes |
| bootstrap_kde | 3.0342 | 0.0349 | 2.69 | 125 (124) | 0.972 | no | yes |
| student_t | 3.0273 | 0.0417 | 2.84 | 130 (124) | 0.751 | no | yes |
| regime2_vol | 3.0208 | 0.0482 | 3.66 | 139 (124) | 0.237 | no | yes |
| fhs_garch | 3.0201 | 0.0490 | 1.60 | 131 (124) | 0.457 | yes | yes |

## gold_and_commodities
best = **egarch_t**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| egarch_t | 3.1213 | 0.0000 | 0.00 | 145 (124) | 0.086 | yes | yes |
| gjr_garch_t | 3.1184 | 0.0029 | 1.22 | 168 (124) | 0.001 | yes | no |
| garch11_t | 3.1159 | 0.0054 | 1.14 | 167 (124) | 0.001 | yes | no |
| garch_skewt | 3.1152 | 0.0062 | 1.21 | 164 (124) | 0.002 | yes | no |
| ewma94_t | 3.1151 | 0.0062 | 1.22 | 164 (124) | 0.001 | yes | no |
| ewma97_t | 3.1146 | 0.0068 | 1.09 | 158 (124) | 0.021 | yes | yes |
| har_t | 3.1124 | 0.0090 | 2.00 | 175 (124) | 0.000 | yes | no |
| fhs_garch | 3.1052 | 0.0161 | 1.43 | 144 (124) | 0.106 | yes | yes |
| regime2_vol | 3.0716 | 0.0497 | 2.85 | 188 (124) | 0.000 | no | no |
| student_t | 3.0271 | 0.0942 | 3.55 | 240 (124) | 0.000 | no | no |
| bootstrap_kde | 2.8339 | 0.2875 | 1.37 | 214 (124) | 0.000 | yes | no |

## crypto
best = **garch_skewt**

| Strategy | Mean log score | Gap to best | t vs best | Tail days (expected) | Tail p | Retained | Tail calibrated |
|---|---|---|---|---|---|---|---|
| garch_skewt | 2.1077 | 0.0000 | 0.00 | 131 (124) | 0.541 | yes | yes |
| garch11_t | 2.1075 | 0.0002 | 0.74 | 130 (124) | 0.604 | yes | yes |
| gjr_garch_t | 2.1068 | 0.0009 | 1.11 | 130 (124) | 0.596 | yes | yes |
| egarch_t | 2.1062 | 0.0015 | 0.58 | 119 (124) | 0.593 | yes | yes |
| ewma94_t | 2.0998 | 0.0080 | 1.81 | 146 (124) | 0.062 | yes | yes |
| ewma97_t | 2.0992 | 0.0085 | 1.59 | 149 (124) | 0.045 | yes | yes |
| har_t | 2.0967 | 0.0111 | 1.76 | 98 (124) | 0.009 | yes | no |
| fhs_garch | 2.0885 | 0.0193 | 1.73 | 95 (124) | 0.003 | yes | no |
| regime2_vol | 2.0650 | 0.0428 | 4.72 | 54 (124) | 0.000 | no | no |
| student_t | 2.0616 | 0.0461 | 3.89 | 53 (124) | 0.000 | no | no |
| bootstrap_kde | 2.0498 | 0.0579 | 4.50 | 43 (124) | 0.000 | no | no |

