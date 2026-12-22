# Stage 2d results: generators against the real decade, and the team's checks

Real data: 117 months (2016-12 to 2026-10), 11 classes, real log returns. 2000 simulated 117-month histories per generator, seed 20261117. Generators are fitted on these same months, so this checks the fit of the shape (L-28); it does not test forecasting. Statistics per class: yearly swing, worst month, worst 12 months, deepest fall, excess kurtosis, month-to-month link of squared returns (clustering); plus the average pairwise correlation (67 in all).

| Generator | Check 1: swings reproduced (largest miss) | Check 2: real stats outside 2.5%-97.5% | Check 3: can it make the real worst month? | Check 5: stable at 2N |
|---|---|---|---|---|
| g1_normal_cov | pass (0%) | FAIL (16 of 67 = 24%) | 8 of 11 classes: the generator makes a month as bad as the real worst in at least 1% of paths | pass (largest median shift: swing 0.04, worst-12m 0.09 of a standard deviation) |
| g2_student_t_copula | pass (1%) | pass (9 of 67 = 13%) | 11 of 11 classes: the generator makes a month as bad as the real worst in at least 1% of paths | pass (largest median shift: swing 0.08, worst-12m 0.09 of a standard deviation) |
| g3_ccc_garch_t | pass (4%) | pass (2 of 67 = 3%) | 11 of 11 classes: the generator makes a month as bad as the real worst in at least 1% of paths | pass (largest median shift: swing 0.04, worst-12m 0.09 of a standard deviation) |
| g4_stationary_bootstrap | pass (3%) | pass (0 of 67 = 0%) | 11 of 11 classes: the generator makes a month as bad as the real worst in at least 1% of paths | FAIL (largest median shift: swing 0.06, worst-12m 0.11 of a standard deviation) |

### g1_normal_cov: statistics where the real decade falls outside the simulated 95% range

- worst_month international_equity: real -0.173, simulated median -0.107, real sits at the 0.1% point
- worst_month tips: real -0.073, simulated median -0.040, real sits at the 0.1% point
- worst_month real_estate_listed: real -0.210, simulated median -0.129, real sits at the 0.3% point
- worst_12m bonds_nominal: real -0.244, simulated median -0.131, real sits at the 0.1% point
- worst_12m tips: real -0.203, simulated median -0.120, real sits at the 1.1% point
- worst_12m cash_and_t_bills: real -0.085, simulated median -0.035, real sits at the 0.0% point
- excess_kurtosis us_total_mid_small: real +0.899, simulated median -0.117, real sits at the 97.9% point
- excess_kurtosis international_equity: real +1.787, simulated median -0.121, real sits at the 99.7% point
- excess_kurtosis tips: real +3.389, simulated median -0.125, real sits at the 100.0% point
- excess_kurtosis real_estate_listed: real +1.580, simulated median -0.128, real sits at the 99.4% point
- sq_autocorr us_large_cap: real +0.354, simulated median -0.021, real sits at the 100.0% point
- sq_autocorr us_total_mid_small: real +0.366, simulated median -0.021, real sits at the 100.0% point
- sq_autocorr balanced_target_date: real +0.286, simulated median -0.019, real sits at the 99.7% point
- sq_autocorr bonds_nominal: real +0.277, simulated median -0.017, real sits at the 99.6% point
- sq_autocorr cash_and_t_bills: real +0.470, simulated median -0.019, real sits at the 100.0% point
- sq_autocorr real_estate_listed: real +0.211, simulated median -0.023, real sits at the 98.8% point

### g2_student_t_copula: statistics where the real decade falls outside the simulated 95% range

- worst_12m bonds_nominal: real -0.244, simulated median -0.130, real sits at the 0.4% point
- worst_12m tips: real -0.203, simulated median -0.115, real sits at the 2.4% point
- worst_12m cash_and_t_bills: real -0.085, simulated median -0.036, real sits at the 0.0% point
- sq_autocorr us_large_cap: real +0.354, simulated median -0.023, real sits at the 99.9% point
- sq_autocorr us_total_mid_small: real +0.366, simulated median -0.024, real sits at the 99.9% point
- sq_autocorr balanced_target_date: real +0.286, simulated median -0.023, real sits at the 99.7% point
- sq_autocorr bonds_nominal: real +0.277, simulated median -0.022, real sits at the 99.6% point
- sq_autocorr cash_and_t_bills: real +0.470, simulated median -0.024, real sits at the 100.0% point
- sq_autocorr real_estate_listed: real +0.211, simulated median -0.024, real sits at the 98.5% point

### g3_ccc_garch_t: statistics where the real decade falls outside the simulated 95% range

- worst_12m cash_and_t_bills: real -0.085, simulated median -0.033, real sits at the 1.1% point
- avg_pairwise_corr: real +0.474, simulated median +0.405, real sits at the 98.3% point

### g4_stationary_bootstrap: statistics where the real decade falls outside the simulated 95% range

- none

