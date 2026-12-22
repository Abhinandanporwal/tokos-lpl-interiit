# Daily stage 2d results: generators against the real decade, and the team's checks

Real data: 2504 days (2016-11-11 to 2026-10-30), 11 classes, nominal log returns. 500 simulated 10-year daily histories per generator, seed 20261118. Generators are fitted on these same days, so this checks the fit of the shape (L-28), not forecasting. 89 statistics: 8 per class (daily swing, swing of 21-day returns, worst day, worst 21 days, worst 252 days, deepest fall, daily excess kurtosis, clustering of squares) plus the average correlation.

| Generator | Check 1: swings reproduced (largest miss) | Check 2: real stats outside 2.5%-97.5% | Check 3: can it make the real worst day? | Check 5: stable at 2N |
|---|---|---|---|---|
| g1_normal_cov | pass (0%; 21-day swing 55%) | FAIL (44 of 89 = 49%) | 1 of 11 classes | FAIL (largest median shift: swing 0.14, worst-252d 0.06) |
| g2_student_t_copula | pass (5%; 21-day swing 55%) | FAIL (21 of 89 = 24%) | 11 of 11 classes | FAIL (largest median shift: swing 0.11, worst-252d 0.09) |
| g3_ccc_garch_t | pass (9%; 21-day swing 55%) | pass (12 of 89 = 13%) | 11 of 11 classes | FAIL (largest median shift: swing 0.11, worst-252d 0.14) |
| g4_stationary_bootstrap | pass (2%; 21-day swing 20%) | pass (1 of 89 = 1%) | 11 of 11 classes | FAIL (largest median shift: swing 0.07, worst-252d 0.15) |

### g1_normal_cov: statistics where the real decade falls outside the simulated 95% range

- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real sits at the 100.0% point
- vol_21d crypto: real +0.783, simulated median +0.666, real sits at the 99.6% point
- worst_day us_large_cap: real -0.125, simulated median -0.039, real sits at the 0.0% point
- worst_day us_growth_nasdaq: real -0.128, simulated median -0.049, real sits at the 0.0% point
- worst_day us_total_mid_small: real -0.121, simulated median -0.040, real sits at the 0.0% point
- worst_day international_equity: real -0.118, simulated median -0.037, real sits at the 0.0% point
- worst_day balanced_target_date: real -0.075, simulated median -0.024, real sits at the 0.0% point
- worst_day bonds_nominal: real -0.056, simulated median -0.012, real sits at the 0.0% point
- worst_day tips: real -0.029, simulated median -0.012, real sits at the 0.0% point
- worst_day real_estate_listed: real -0.195, simulated median -0.045, real sits at the 0.0% point
- worst_day gold_and_commodities: real -0.108, simulated median -0.036, real sits at the 0.0% point
- worst_day crypto: real -0.465, simulated median -0.143, real sits at the 0.0% point
- worst_21d us_large_cap: real -0.401, simulated median -0.154, real sits at the 0.0% point
- worst_21d us_growth_nasdaq: real -0.324, simulated median -0.189, real sits at the 0.0% point
- worst_21d us_total_mid_small: real -0.417, simulated median -0.158, real sits at the 0.0% point
- worst_21d international_equity: real -0.392, simulated median -0.148, real sits at the 0.0% point
- worst_21d balanced_target_date: real -0.252, simulated median -0.095, real sits at the 0.0% point
- worst_21d tips: real -0.088, simulated median -0.049, real sits at the 0.0% point
- worst_21d real_estate_listed: real -0.552, simulated median -0.182, real sits at the 0.0% point
- worst_21d crypto: real -0.810, simulated median -0.564, real sits at the 0.6% point
- worst_252d bonds_nominal: real -0.184, simulated median -0.109, real sits at the 1.6% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.017, real sits at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real sits at the 0.0% point
- excess_kurtosis us_large_cap: real +16.630, simulated median -0.007, real sits at the 100.0% point
- excess_kurtosis us_growth_nasdaq: real +7.455, simulated median -0.005, real sits at the 100.0% point
- excess_kurtosis us_total_mid_small: real +15.461, simulated median -0.009, real sits at the 100.0% point
- excess_kurtosis international_equity: real +16.457, simulated median -0.009, real sits at the 100.0% point
- excess_kurtosis balanced_target_date: real +14.462, simulated median -0.002, real sits at the 100.0% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median -0.006, real sits at the 100.0% point
- excess_kurtosis tips: real +15.026, simulated median -0.007, real sits at the 100.0% point
- excess_kurtosis cash_and_t_bills: real +1.046, simulated median -0.009, real sits at the 100.0% point
- excess_kurtosis real_estate_listed: real +26.759, simulated median -0.008, real sits at the 100.0% point
- excess_kurtosis gold_and_commodities: real +7.862, simulated median -0.004, real sits at the 100.0% point
- excess_kurtosis crypto: real +9.873, simulated median -0.015, real sits at the 100.0% point
- sq_autocorr us_large_cap: real +0.476, simulated median -0.001, real sits at the 100.0% point
- sq_autocorr us_growth_nasdaq: real +0.362, simulated median +0.001, real sits at the 100.0% point
- sq_autocorr us_total_mid_small: real +0.427, simulated median -0.001, real sits at the 100.0% point
- sq_autocorr international_equity: real +0.347, simulated median -0.001, real sits at the 100.0% point
- sq_autocorr balanced_target_date: real +0.381, simulated median -0.001, real sits at the 100.0% point
- sq_autocorr bonds_nominal: real +0.490, simulated median -0.000, real sits at the 100.0% point
- sq_autocorr tips: real +0.370, simulated median +0.000, real sits at the 100.0% point
- sq_autocorr real_estate_listed: real +0.299, simulated median -0.000, real sits at the 100.0% point
- sq_autocorr gold_and_commodities: real +0.157, simulated median +0.000, real sits at the 100.0% point
- sq_autocorr crypto: real +0.088, simulated median -0.001, real sits at the 100.0% point

### g2_student_t_copula: statistics where the real decade falls outside the simulated 95% range

- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real sits at the 100.0% point
- worst_day cash_and_t_bills: real -0.000, simulated median -0.001, real sits at the 100.0% point
- worst_21d us_total_mid_small: real -0.417, simulated median -0.170, real sits at the 1.8% point
- worst_21d international_equity: real -0.392, simulated median -0.155, real sits at the 0.6% point
- worst_21d balanced_target_date: real -0.252, simulated median -0.103, real sits at the 1.6% point
- worst_21d real_estate_listed: real -0.552, simulated median -0.196, real sits at the 0.4% point
- worst_252d bonds_nominal: real -0.184, simulated median -0.107, real sits at the 2.4% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.018, real sits at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real sits at the 1.0% point
- excess_kurtosis crypto: real +9.873, simulated median +37.641, real sits at the 2.2% point
- sq_autocorr us_large_cap: real +0.476, simulated median -0.002, real sits at the 100.0% point
- sq_autocorr us_growth_nasdaq: real +0.362, simulated median -0.002, real sits at the 100.0% point
- sq_autocorr us_total_mid_small: real +0.427, simulated median -0.003, real sits at the 100.0% point
- sq_autocorr international_equity: real +0.347, simulated median -0.004, real sits at the 100.0% point
- sq_autocorr balanced_target_date: real +0.381, simulated median -0.003, real sits at the 100.0% point
- sq_autocorr bonds_nominal: real +0.490, simulated median -0.003, real sits at the 100.0% point
- sq_autocorr tips: real +0.370, simulated median -0.003, real sits at the 100.0% point
- sq_autocorr real_estate_listed: real +0.299, simulated median -0.003, real sits at the 100.0% point
- sq_autocorr gold_and_commodities: real +0.157, simulated median -0.004, real sits at the 99.8% point
- sq_autocorr crypto: real +0.088, simulated median -0.003, real sits at the 99.6% point
- avg_pairwise_corr: real +0.341, simulated median +0.318, real sits at the 99.8% point

### g3_ccc_garch_t: statistics where the real decade falls outside the simulated 95% range

- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real sits at the 100.0% point
- worst_day cash_and_t_bills: real -0.000, simulated median -0.001, real sits at the 98.6% point
- worst_day real_estate_listed: real -0.195, simulated median -0.078, real sits at the 1.8% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.018, real sits at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real sits at the 1.6% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median +4.402, real sits at the 98.4% point
- excess_kurtosis real_estate_listed: real +26.759, simulated median +4.051, real sits at the 98.6% point
- sq_autocorr us_large_cap: real +0.476, simulated median +0.222, real sits at the 97.8% point
- sq_autocorr bonds_nominal: real +0.490, simulated median +0.206, real sits at the 99.6% point
- sq_autocorr tips: real +0.370, simulated median +0.180, real sits at the 98.0% point
- sq_autocorr cash_and_t_bills: real -0.032, simulated median +0.017, real sits at the 1.2% point
- avg_pairwise_corr: real +0.341, simulated median +0.281, real sits at the 100.0% point

### g4_stationary_bootstrap: statistics where the real decade falls outside the simulated 95% range

- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real sits at the 2.0% point

