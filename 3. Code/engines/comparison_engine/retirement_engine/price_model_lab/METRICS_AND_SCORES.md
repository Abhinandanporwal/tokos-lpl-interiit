# Metrics, and the scores of every method by asset class (18 Nov 2026)

Everything below is generated from the saved results (`daily_stage3_scores.csv`, `class_generator_scores.csv` and the `RESULTS_DAILY_STAGE3_*.md` files) by `build_metrics_md.py`. Data: `ASSET_DATA_V2`, daily, one fund per class, nominal returns on common dates, 2016-11 to 2026-10. Nothing here is a forecast and none of it changes the RE-36 averages.

## 1. The metrics

Each method is judged on two jobs. **Predicting**: how well does it describe the next day's return? **Generating**: do 10-year paths simulated with it look like the real decade?

### Score 1: next-day predictive score (all methods)
- **Walk-forward.** Fit on all earlier days (1,260-day warm-up of about 5 years, refit every 126 days), predict the next day, repeat for 1,244 scored days.
- **Log score** = average of log(probability density the method gave to the return that happened). Higher is better.
- **Same location for every method** (the running mean), so the comparison is about swing size, fat tails and clustering, not about guessing the decade's average (L-5).
- **Gap** = best score minus this score. **t vs best** = gap divided by its Newey-West standard error (21 lags, because daily gaps cluster, L-35).
- **Retained** = t <= 2 (the best is always retained). **Tail calibrated** = the share of days outside the method's own predicted 5%-95% band (10% expected) is not rejected at 1%; a flag, not a filter (L-38).

### Score 2: generator fit (the 7 methods that have a generator)
Simulate 500 ten-year daily histories of all 11 classes with that method for every class (same constant-correlation copula for the parametric methods), then compare with the real decade, class by class:
- **Swing miss** = simulated yearly swing / real yearly swing - 1 (0% is best).
- **Stats off (of 8)** = how many of the class's 8 statistics (yearly swing, 21-day swing, worst day, worst 21 days, worst 252 days, deepest fall, tail thickness, clustering of squared returns) have the real value outside the simulated 2.5%-97.5% range (0 is best; about 0.4 is expected by chance).
- Methods with no generator built (Student-t alone, regime, skew-t, HAR) show `n/a`. The bootstrap resamples the real days, so its fit is close to automatic (L-28).

### Whole-generator checks (the team's list, `PRICE_MODEL_SPEC.md` section 8)
Check 1: largest class miss in yearly swing <= 10%. Check 2: at most 15% of the 89 statistics outside the simulated range. Check 3: the generator can produce the real worst day. Check 5: medians stable to 0.1 of their spread when paths double. Results for 11 whole generators are in `RESULTS_DAILY_STAGE3_GENERATORS.md`; passing all of 1, 2 and 5: GARCH-t, GJR-t, and the GJR/EGARCH mix. The pass marks 10%, 15% and 0.1 are my choices (15% and 0.1 you confirmed, L-30 and L-31).

## 2. Summary: best method per class

| Class | Best predictor (Score 1) | Recommended generator (Score 2) |
|---|---|---|
| `us_large_cap` | EGARCH-t: a big down day raises tomorrow's swing (leverage); GJR-t and filtered historical simulation are statistically tied. | GJR-t: swing within 6% of real, 1 of 8 statistics off; EGARCH-t overstates the swing by 44%. |
| `us_growth_nasdaq` | EGARCH-t; filtered historical simulation tied, GJR-t just misses (t = 2.6). | GJR-t: swing -5%, 0 of 8 off; EGARCH-t +26%. |
| `us_total_mid_small` | EGARCH-t; GJR-t and filtered historical simulation tied. | GJR-t: swing -6%, 0 of 8 off; EGARCH-t +38%. |
| `international_equity` | EGARCH-t; GJR-t tied. | GJR-t: swing -3%, 0 of 8 off; EGARCH-t +16%. |
| `balanced_target_date` | EGARCH-t; filtered historical simulation tied; the fund's own series beats any 60/40 composite. | GJR-t: swing -8%, 0 of 8 off (corrected EGARCH-t over-corrects to -39%). |
| `bonds_nominal` | EWMA 0.97-t: bond volatility is persistent and moves slowly, so a simple memory beats a fitted GARCH (t = 3.7 behind). | Corrected EGARCH-t (swing +0%, 3 of 8 off, retained one-step) or GARCH-t (swing -2%, 2 of 8 off, not retained one-step): near equal; EWMA is not a generator (swing -26%). |
| `tips` | EWMA 0.97-t; seven methods tied with it. | GJR-t: swing -2%, 0 of 8 off and retained one-step; EWMA drifts to -25%. |
| `cash_and_t_bills` | Bootstrap: cash return is a slow accrual with a monthly payment jump that no formula fits; 7.6 or more standard errors ahead of every other method. | Bootstrap (1 of 8 off); every parametric generator leaves 3 to 5 of 8 statistics off. |
| `real_estate_listed` | EGARCH-t; GJR-t, GARCH-t, EWMA, skew-t and filtered historical simulation tied. | GJR-t: swing -3%, 2 of 8 off (the bootstrap is 0 of 8 but resamples the real days). |
| `gold_and_commodities` | EGARCH-t, which is also tail-calibrated (as are EWMA 0.97 and filtered historical simulation, the only ones that are); eight others tied. | GJR-t: swing -3%, 0 of 8 off. |
| `crypto` | GARCH skew-t; seven others within noise (t <= 1.8). | GARCH-t: swing -4%, 0 of 8 off; simplest of the tied methods. |
| `individual_stock` | Method B, Student-t shock, GARCH market variance, EWMA company shock (section 4) | same recipe at run time; "stock = class return" scores far worse |
| `bank_deposit_cd` | random walk on the rate (all models tied, 148 changes) | random walk on the rate |
| `annuity` | not a market class | contract terms |

## 3. Every method, class by class

### us_large_cap

Why: EGARCH-t: a big down day raises tomorrow's swing (leverage); GJR-t and filtered historical simulation are statistically tied. Generator: GJR-t: swing within 6% of real, 1 of 8 statistics off; EGARCH-t overstates the swing by 44%.

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| EGARCH-t | 3.2597 | 0.0000 | 0.00 | yes | no | +44% | 2 |
| GJR-GARCH-t | 3.2557 | 0.0040 | 1.31 | yes | yes | -6% | 1 |
| Filtered hist. simulation | 3.2465 | 0.0132 | 1.70 | yes | yes | +9% | 1 |
| GARCH skew-t | 3.2421 | 0.0176 | 2.71 | no | no | n/a | n/a |
| GARCH(1,1)-t | 3.2369 | 0.0228 | 4.86 | no | no | -6% | 1 |
| EWMA 0.94, t | 3.2327 | 0.0270 | 3.53 | no | no | n/a | n/a |
| HAR-style variance, t | 3.2207 | 0.0390 | 6.09 | no | yes | n/a | n/a |
| EWMA 0.97, t | 3.2176 | 0.0421 | 3.85 | no | yes | -35% | 1 |
| Two-state regime | 3.1785 | 0.0812 | 6.51 | no | yes | n/a | n/a |
| Bootstrap (kernel density) | 3.1775 | 0.0822 | 5.93 | no | yes | -1% | 0 |
| Student-t (constant swing) | 3.1621 | 0.0976 | 5.62 | no | yes | n/a | n/a |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | -8% | 1 |

### us_growth_nasdaq

Why: EGARCH-t; filtered historical simulation tied, GJR-t just misses (t = 2.6). Generator: GJR-t: swing -5%, 0 of 8 off; EGARCH-t +26%.

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| EGARCH-t | 2.9135 | 0.0000 | 0.00 | yes | yes | +26% | 2 |
| GJR-GARCH-t | 2.9056 | 0.0078 | 2.60 | no | yes | -5% | 0 |
| GARCH skew-t | 2.8963 | 0.0172 | 2.47 | no | no | n/a | n/a |
| GARCH(1,1)-t | 2.8934 | 0.0201 | 4.11 | no | no | -5% | 0 |
| Filtered hist. simulation | 2.8932 | 0.0203 | 1.67 | yes | yes | +20% | 0 |
| EWMA 0.94, t | 2.8925 | 0.0210 | 2.87 | no | no | n/a | n/a |
| EWMA 0.97, t | 2.8774 | 0.0360 | 3.38 | no | yes | -36% | 1 |
| HAR-style variance, t | 2.8743 | 0.0392 | 5.94 | no | no | n/a | n/a |
| Two-state regime | 2.8617 | 0.0518 | 4.78 | no | yes | n/a | n/a |
| Student-t (constant swing) | 2.8192 | 0.0943 | 5.01 | no | yes | n/a | n/a |
| Bootstrap (kernel density) | 2.7983 | 0.1151 | 2.45 | no | yes | -0% | 0 |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | -14% | 1 |

### us_total_mid_small

Why: EGARCH-t; GJR-t and filtered historical simulation tied. Generator: GJR-t: swing -6%, 0 of 8 off; EGARCH-t +38%.

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| EGARCH-t | 3.2285 | 0.0000 | 0.00 | yes | no | +38% | 1 |
| GJR-GARCH-t | 3.2250 | 0.0035 | 1.12 | yes | yes | -6% | 0 |
| GARCH skew-t | 3.2118 | 0.0167 | 2.40 | no | no | n/a | n/a |
| Filtered hist. simulation | 3.2105 | 0.0180 | 1.74 | yes | yes | +5% | 1 |
| GARCH(1,1)-t | 3.2070 | 0.0215 | 4.28 | no | yes | -6% | 0 |
| EWMA 0.94, t | 3.2030 | 0.0255 | 3.28 | no | yes | n/a | n/a |
| HAR-style variance, t | 3.1942 | 0.0343 | 5.29 | no | yes | n/a | n/a |
| EWMA 0.97, t | 3.1884 | 0.0401 | 3.56 | no | yes | -35% | 1 |
| Two-state regime | 3.1521 | 0.0764 | 5.91 | no | yes | n/a | n/a |
| Bootstrap (kernel density) | 3.1426 | 0.0859 | 5.59 | no | yes | -1% | 0 |
| Student-t (constant swing) | 3.1301 | 0.0984 | 5.41 | no | yes | n/a | n/a |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | -2% | 1 |

### international_equity

Why: EGARCH-t; GJR-t tied. Generator: GJR-t: swing -3%, 0 of 8 off; EGARCH-t +16%.

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| EGARCH-t | 3.2363 | 0.0000 | 0.00 | yes | yes | +16% | 1 |
| GJR-GARCH-t | 3.2314 | 0.0049 | 1.71 | yes | yes | -3% | 0 |
| GARCH(1,1)-t | 3.2211 | 0.0151 | 3.29 | no | no | -2% | 0 |
| GARCH skew-t | 3.2188 | 0.0175 | 2.55 | no | yes | n/a | n/a |
| EWMA 0.94, t | 3.2181 | 0.0181 | 2.42 | no | yes | n/a | n/a |
| EWMA 0.97, t | 3.2141 | 0.0222 | 2.37 | no | yes | -27% | 1 |
| HAR-style variance, t | 3.2130 | 0.0233 | 3.72 | no | yes | n/a | n/a |
| Filtered hist. simulation | 3.2071 | 0.0292 | 2.25 | no | yes | -5% | 0 |
| Two-state regime | 3.1972 | 0.0390 | 3.27 | no | yes | n/a | n/a |
| Student-t (constant swing) | 3.1857 | 0.0505 | 3.68 | no | yes | n/a | n/a |
| Bootstrap (kernel density) | 3.1850 | 0.0513 | 3.41 | no | yes | -0% | 0 |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | -1% | 1 |

### balanced_target_date

Why: EGARCH-t; filtered historical simulation tied; the fund's own series beats any 60/40 composite. Generator: GJR-t: swing -8%, 0 of 8 off (corrected EGARCH-t over-corrects to -39%).

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| EGARCH-t | 3.6482 | 0.0000 | 0.00 | yes | no | +34% | 1 |
| GJR-GARCH-t | 3.6412 | 0.0071 | 2.45 | no | yes | -8% | 0 |
| GARCH skew-t | 3.6289 | 0.0193 | 3.00 | no | no | n/a | n/a |
| EWMA 0.94, t | 3.6289 | 0.0193 | 2.90 | no | yes | n/a | n/a |
| GARCH(1,1)-t | 3.6270 | 0.0213 | 4.40 | no | no | -9% | 0 |
| HAR-style variance, t | 3.6166 | 0.0317 | 5.03 | no | yes | n/a | n/a |
| EWMA 0.97, t | 3.6162 | 0.0320 | 3.29 | no | yes | -38% | 1 |
| Filtered hist. simulation | 3.6041 | 0.0442 | 1.69 | yes | yes | +13% | 0 |
| Two-state regime | 3.5685 | 0.0798 | 6.89 | no | yes | n/a | n/a |
| Bootstrap (kernel density) | 3.5656 | 0.0826 | 4.62 | no | yes | -0% | 0 |
| Student-t (constant swing) | 3.5451 | 0.1031 | 4.73 | no | yes | n/a | n/a |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | -39% | 2 |

### bonds_nominal

Why: EWMA 0.97-t: bond volatility is persistent and moves slowly, so a simple memory beats a fitted GARCH (t = 3.7 behind). Generator: Corrected EGARCH-t (swing +0%, 3 of 8 off, retained one-step) or GARCH-t (swing -2%, 2 of 8 off, not retained one-step): near equal; EWMA is not a generator (swing -26%).

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| EWMA 0.97, t | 4.2084 | 0.0000 | 0.00 | yes | yes | -26% | 3 |
| EWMA 0.94, t | 4.2082 | 0.0002 | 0.08 | yes | yes | n/a | n/a |
| EGARCH-t | 4.2019 | 0.0065 | 1.42 | yes | yes | +20% | 3 |
| GJR-GARCH-t | 4.1904 | 0.0180 | 3.54 | no | yes | -3% | 2 |
| GARCH(1,1)-t | 4.1900 | 0.0185 | 3.72 | no | no | -2% | 2 |
| GARCH skew-t | 4.1899 | 0.0185 | 3.23 | no | yes | n/a | n/a |
| Filtered hist. simulation | 4.1737 | 0.0347 | 1.78 | yes | yes | -3% | 2 |
| HAR-style variance, t | 4.1079 | 0.1006 | 8.23 | no | no | n/a | n/a |
| Two-state regime | 4.0544 | 0.1540 | 6.99 | no | yes | n/a | n/a |
| Bootstrap (kernel density) | 4.0494 | 0.1590 | 5.74 | no | no | -0% | 0 |
| Student-t (constant swing) | 4.0247 | 0.1838 | 6.17 | no | no | n/a | n/a |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | +0% | 3 |

### tips

Why: EWMA 0.97-t; seven methods tied with it. Generator: GJR-t: swing -2%, 0 of 8 off and retained one-step; EWMA drifts to -25%.

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| EWMA 0.97, t | 4.2487 | 0.0000 | 0.00 | yes | yes | -25% | 1 |
| EWMA 0.94, t | 4.2474 | 0.0012 | 0.43 | yes | yes | n/a | n/a |
| EGARCH-t | 4.2463 | 0.0024 | 0.47 | yes | yes | +15% | 2 |
| GJR-GARCH-t | 4.2424 | 0.0062 | 1.18 | yes | yes | -2% | 0 |
| GARCH(1,1)-t | 4.2421 | 0.0066 | 1.27 | yes | yes | -2% | 1 |
| GARCH skew-t | 4.2411 | 0.0076 | 1.45 | yes | yes | n/a | n/a |
| Filtered hist. simulation | 4.2300 | 0.0187 | 1.71 | yes | yes | -9% | 1 |
| HAR-style variance, t | 4.2276 | 0.0211 | 3.51 | no | yes | n/a | n/a |
| Two-state regime | 4.1797 | 0.0690 | 5.14 | no | yes | n/a | n/a |
| Bootstrap (kernel density) | 4.1312 | 0.1175 | 4.52 | no | yes | -0% | 0 |
| Student-t (constant swing) | 4.1231 | 0.1255 | 4.78 | no | yes | n/a | n/a |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | -2% | 2 |

### cash_and_t_bills

Why: Bootstrap: cash return is a slow accrual with a monthly payment jump that no formula fits; 7.6 or more standard errors ahead of every other method. Generator: Bootstrap (1 of 8 off); every parametric generator leaves 3 to 5 of 8 statistics off.

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| Bootstrap (kernel density) | 7.4495 | 0.0000 | 0.00 | yes | yes | -1% | 1 |
| Filtered hist. simulation | 7.3308 | 0.1186 | 7.59 | no | yes | -4% | 5 |
| HAR-style variance, t | 7.2619 | 0.1875 | 17.00 | no | no | n/a | n/a |
| GJR-GARCH-t | 7.2574 | 0.1921 | 16.63 | no | no | +0% | 5 |
| GARCH(1,1)-t | 7.2544 | 0.1951 | 17.10 | no | no | +0% | 5 |
| EGARCH-t | 7.2543 | 0.1952 | 17.26 | no | no | +2% | 5 |
| EWMA 0.97, t | 7.2538 | 0.1956 | 15.96 | no | no | -18% | 3 |
| Two-state regime | 7.2480 | 0.2015 | 15.76 | no | no | n/a | n/a |
| GARCH skew-t | 7.2475 | 0.2020 | 18.54 | no | yes | n/a | n/a |
| EWMA 0.94, t | 7.2413 | 0.2082 | 16.99 | no | no | n/a | n/a |
| Student-t (constant swing) | 7.2247 | 0.2248 | 22.15 | no | no | n/a | n/a |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | +0% | 4 |

### real_estate_listed

Why: EGARCH-t; GJR-t, GARCH-t, EWMA, skew-t and filtered historical simulation tied. Generator: GJR-t: swing -3%, 2 of 8 off (the bootstrap is 0 of 8 but resamples the real days).

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| EGARCH-t | 3.0691 | 0.0000 | 0.00 | yes | no | +16% | 1 |
| GJR-GARCH-t | 3.0674 | 0.0017 | 0.66 | yes | yes | -3% | 2 |
| GARCH(1,1)-t | 3.0617 | 0.0073 | 1.78 | yes | yes | -2% | 2 |
| EWMA 0.97, t | 3.0606 | 0.0085 | 1.24 | yes | yes | -28% | 2 |
| EWMA 0.94, t | 3.0605 | 0.0086 | 1.63 | yes | yes | n/a | n/a |
| GARCH skew-t | 3.0581 | 0.0110 | 1.77 | yes | yes | n/a | n/a |
| HAR-style variance, t | 3.0573 | 0.0118 | 2.14 | no | yes | n/a | n/a |
| Bootstrap (kernel density) | 3.0342 | 0.0349 | 2.69 | no | yes | -1% | 0 |
| Student-t (constant swing) | 3.0273 | 0.0417 | 2.84 | no | yes | n/a | n/a |
| Two-state regime | 3.0208 | 0.0482 | 3.66 | no | yes | n/a | n/a |
| Filtered hist. simulation | 3.0201 | 0.0490 | 1.60 | yes | yes | -10% | 3 |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | -1% | 3 |

### gold_and_commodities

Why: EGARCH-t, which is also tail-calibrated (as are EWMA 0.97 and filtered historical simulation, the only ones that are); eight others tied. Generator: GJR-t: swing -3%, 0 of 8 off.

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| EGARCH-t | 3.1213 | 0.0000 | 0.00 | yes | yes | +10% | 0 |
| GJR-GARCH-t | 3.1184 | 0.0029 | 1.22 | yes | no | -3% | 0 |
| GARCH(1,1)-t | 3.1159 | 0.0054 | 1.14 | yes | no | -2% | 0 |
| GARCH skew-t | 3.1152 | 0.0062 | 1.21 | yes | no | n/a | n/a |
| EWMA 0.94, t | 3.1151 | 0.0062 | 1.22 | yes | no | n/a | n/a |
| EWMA 0.97, t | 3.1146 | 0.0068 | 1.09 | yes | yes | -30% | 0 |
| HAR-style variance, t | 3.1124 | 0.0090 | 2.00 | yes | no | n/a | n/a |
| Filtered hist. simulation | 3.1052 | 0.0161 | 1.43 | yes | yes | -6% | 0 |
| Two-state regime | 3.0716 | 0.0497 | 2.85 | no | no | n/a | n/a |
| Student-t (constant swing) | 3.0271 | 0.0942 | 3.55 | no | no | n/a | n/a |
| Bootstrap (kernel density) | 2.8339 | 0.2875 | 1.37 | yes | no | -0% | 0 |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | -2% | 0 |

### crypto

Why: GARCH skew-t; seven others within noise (t <= 1.8). Generator: GARCH-t: swing -4%, 0 of 8 off; simplest of the tied methods.

| Method | Score 1: log score | Gap to best | t vs best | Retained | Tail calibrated | Score 2: swing miss | Score 2: stats off (of 8) |
|---|---|---|---|---|---|---|---|
| GARCH skew-t | 2.1077 | 0.0000 | 0.00 | yes | yes | n/a | n/a |
| GARCH(1,1)-t | 2.1075 | 0.0002 | 0.74 | yes | yes | -4% | 0 |
| GJR-GARCH-t | 2.1068 | 0.0009 | 1.11 | yes | yes | -4% | 0 |
| EGARCH-t | 2.1062 | 0.0015 | 0.58 | yes | yes | +30% | 0 |
| EWMA 0.94, t | 2.0998 | 0.0080 | 1.81 | yes | yes | n/a | n/a |
| EWMA 0.97, t | 2.0992 | 0.0085 | 1.59 | yes | yes | -41% | 0 |
| HAR-style variance, t | 2.0967 | 0.0111 | 1.76 | yes | no | n/a | n/a |
| Filtered hist. simulation | 2.0885 | 0.0193 | 1.73 | yes | no | +15% | 0 |
| Two-state regime | 2.0650 | 0.0428 | 4.72 | no | no | n/a | n/a |
| Student-t (constant swing) | 2.0616 | 0.0461 | 3.89 | no | no | n/a | n/a |
| Bootstrap (kernel density) | 2.0498 | 0.0579 | 4.50 | no | no | -0% | 0 |
| EGARCH-t corrected (generator only) | same as EGARCH-t | | | | | -5% | 0 |

## 4. Single stock (Score 1 only; the stock recipe is not part of the generator checks)

### Stage 3 results (daily): single US stock variants

| Strategy | Mean log score | Gap to best | t vs best | Retained | Stock-days outside 5%-95% band (10% expected) |
|---|---|---|---|---|---|
| b_t5_garch_mkt_ewma_idio | 2.5891 | 0.0000 | 0.00 | yes | 9.0% |
| b_t5_ewma_idio | 2.5792 | 0.0099 | 4.12 | no | 8.1% |
| b_t5_garch_mkt | 2.5765 | 0.0126 | 5.80 | no | 9.5% |
| b_t4 | 2.5698 | 0.0193 | 5.66 | no | 9.6% |
| b_t5 | 2.5651 | 0.0239 | 6.91 | no | 8.8% |
| b_t6 | 2.5597 | 0.0294 | 7.62 | no | 8.5% |
| b_t8 | 2.5505 | 0.0386 | 8.57 | no | 8.2% |
| b_t5_widen_1_2 | 2.5458 | 0.0433 | 8.25 | no | 6.4% |
| method_b_normal | 2.4706 | 0.1185 | 12.34 | no | 7.7% |
| class_only | 1.7810 | 0.8081 | 10.76 | no | 23.3% |

## 5. Dependence between classes (Score 1: multivariate log score)

### All 11 classes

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

### Core 5 (US large, international, bonds, gold, listed real estate)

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

## 6. Rates and deposits (Score 1: log score of the next change; each model keeps its own mean)

### bill_13wk, 1-day change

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

### treasury_10y, 1-day change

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

### real_10y, 1-day change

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

### bill_13wk, 21-day change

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

### treasury_10y, 21-day change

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

### real_10y, 21-day change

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

### deposit_savings (own dates)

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

### deposit_cd_12m (own dates)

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

## 7. Balanced fund and cash accrual (Score 1)

### A. Balanced fund (VBIAX) built from VOO and BND, or its own series

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| direct_egarch_t | 3.6482 | 0.0000 | 0.00 | yes |
| fixed_60_40_ewma_t5 | 3.6190 | 0.0292 | 3.06 | no |
| sharpe_ewma_t5 | 3.6183 | 0.0300 | 3.10 | no |
| direct_ewma97_t | 3.6162 | 0.0320 | 3.29 | no |
| fixed_60_40_sample_t5 | 3.5878 | 0.0604 | 4.59 | no |
| sharpe_sample_t5 | 3.5875 | 0.0607 | 4.58 | no |
| direct_normal | 3.5298 | 0.1185 | 3.81 | no |

### B. Cash (BIL): bill-rate accrual or the running mean

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| running_mean_bootstrap_kde | 7.4495 | 0.0000 | 0.00 | yes |
| running_mean_ewma97_t | 7.2538 | 0.1956 | 15.96 | no |
| running_mean_normal | 7.1689 | 0.2806 | 16.68 | no |
| accrual_ewma_t5 | 7.1161 | 0.3334 | 15.87 | no |
| accrual_normal | 7.0555 | 0.3940 | 17.01 | no |
| accrual_t5 | 7.0489 | 0.4006 | 19.46 | no |

## 8. What these metrics do not show
- Nothing scores forecasts of the average or direction of returns; the averages are RE-36. Nothing scores portfolio or retirement outcomes.
- One fund per class, one decade, a survivor stock list; Score 2 is in-sample (the generators are fitted on the days they are compared with).
- A method can win Score 1 and fail Score 2 (EGARCH-t, EWMA-t), which is why the generator column is separate.
- **Read the gap, not only the flag.** Where daily score differences are very spread out, a large gap can still give t <= 2 (the bootstrap on gold: gap 0.29, flagged retained). Treat such rows as weaker than the flag suggests (the same effect as L-18).
- Near-ties are common: with t <= 2 the data cannot separate the retained methods, and borderline generator counts move by one or two between identical reruns (L-51).

