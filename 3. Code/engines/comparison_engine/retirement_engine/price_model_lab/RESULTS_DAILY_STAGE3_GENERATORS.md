# Stage 3 results (daily): generators and the team's checks at a larger path count

Real data: 2504 days, 11 classes. 1500 simulated 10-year daily histories per generator (3,000 for the doubling), seed 20261118. Fitted on the same days (L-28). Pass marks: check 2 at 15% or fewer of the 89 statistics outside the simulated 2.5%-97.5% range; check 5 when every median swing and worst-252-day shifts by under 0.1 of its spread when paths double (L-30, L-31).

| Generator | Check 1: swings (largest miss; 21-day swing) | Check 2: real stats outside range | Check 3: real worst day makeable | Check 5: stable at 2N |
|---|---|---|---|---|
| g3_ccc_garch_t | pass (7%; 55%) | pass (12 of 89 = 13%) | 11 of 11 classes | pass (swing 0.03, worst-252d 0.05) |
| g4_stationary_bootstrap | pass (1%; 19%) | pass (0 of 89 = 0%) | 11 of 11 classes | FAIL (swing 0.05, worst-252d 0.11) |
| g5_ccc_egarch_t | FAIL (42%; 54%) | FAIL (17 of 89 = 19%) | 11 of 11 classes | pass (swing 0.09, worst-252d 0.05) |
| g6_ccc_gjr_t | pass (9%; 55%) | pass (10 of 89 = 11%) | 11 of 11 classes | pass (swing 0.06, worst-252d 0.05) |
| g7_fhs_garch | FAIL (21%; 56%) | FAIL (14 of 89 = 16%) | 11 of 11 classes | pass (swing 0.04, worst-252d 0.06) |
| g8_mix_ccc | FAIL (42%; 55%) | FAIL (17 of 89 = 19%) | 11 of 11 classes | pass (swing 0.08, worst-252d 0.06) |
| g5b_ccc_egarch_corrected | FAIL (39%; 55%) | FAIL (17 of 89 = 19%) | 9 of 11 classes | pass (swing 0.08, worst-252d 0.06) |
| g9_mix_gjr | FAIL (24%; 55%) | pass (11 of 89 = 12%) | 11 of 11 classes | pass (swing 0.06, worst-252d 0.05) |
| g10_mix_egarch_corrected | FAIL (39%; 55%) | FAIL (17 of 89 = 19%) | 10 of 11 classes | pass (swing 0.08, worst-252d 0.06) |
| g11_mix_gjr_egc_bonds | pass (9%; 55%) | pass (12 of 89 = 13%) | 10 of 11 classes | pass (swing 0.06, worst-252d 0.06) |

### g3_ccc_garch_t: statistics where the real decade falls outside the simulated 95% range

- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real at the 100.0% point
- worst_day bonds_nominal: real -0.056, simulated median -0.020, real at the 2.4% point
- worst_day cash_and_t_bills: real -0.000, simulated median -0.001, real at the 98.3% point
- worst_day real_estate_listed: real -0.195, simulated median -0.078, real at the 2.1% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.018, real at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real at the 1.3% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median +4.310, real at the 99.0% point
- excess_kurtosis real_estate_listed: real +26.759, simulated median +4.118, real at the 98.5% point
- sq_autocorr us_large_cap: real +0.476, simulated median +0.219, real at the 98.1% point
- sq_autocorr bonds_nominal: real +0.490, simulated median +0.209, real at the 99.6% point
- sq_autocorr cash_and_t_bills: real -0.032, simulated median +0.018, real at the 1.1% point
- avg_pairwise_corr: real +0.341, simulated median +0.282, real at the 100.0% point

### g4_stationary_bootstrap: statistics where the real decade falls outside the simulated 95% range

- none

### g5_ccc_egarch_t: statistics where the real decade falls outside the simulated 95% range

- vol us_large_cap: real +0.181, simulated median +0.245, real at the 1.9% point
- vol us_total_mid_small: real +0.184, simulated median +0.244, real at the 2.4% point
- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real at the 100.0% point
- worst_day bonds_nominal: real -0.056, simulated median -0.025, real at the 1.5% point
- worst_day real_estate_listed: real -0.195, simulated median -0.093, real at the 2.3% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.017, real at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real at the 1.0% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median +4.060, real at the 99.7% point
- excess_kurtosis tips: real +15.026, simulated median +3.757, real at the 98.3% point
- excess_kurtosis real_estate_listed: real +26.759, simulated median +4.464, real at the 99.2% point
- sq_autocorr us_large_cap: real +0.476, simulated median +0.180, real at the 98.3% point
- sq_autocorr us_total_mid_small: real +0.427, simulated median +0.185, real at the 98.1% point
- sq_autocorr international_equity: real +0.347, simulated median +0.147, real at the 98.4% point
- sq_autocorr bonds_nominal: real +0.490, simulated median +0.172, real at the 100.0% point
- sq_autocorr tips: real +0.370, simulated median +0.158, real at the 99.4% point
- sq_autocorr cash_and_t_bills: real -0.032, simulated median +0.023, real at the 0.8% point
- avg_pairwise_corr: real +0.341, simulated median +0.275, real at the 100.0% point

### g6_ccc_gjr_t: statistics where the real decade falls outside the simulated 95% range

- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real at the 100.0% point
- worst_day bonds_nominal: real -0.056, simulated median -0.020, real at the 2.1% point
- worst_day cash_and_t_bills: real -0.000, simulated median -0.001, real at the 99.9% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.018, real at the 0.0% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median +4.338, real at the 98.9% point
- excess_kurtosis cash_and_t_bills: real +1.046, simulated median +1.989, real at the 1.9% point
- sq_autocorr us_large_cap: real +0.476, simulated median +0.200, real at the 98.5% point
- sq_autocorr bonds_nominal: real +0.490, simulated median +0.207, real at the 99.6% point
- sq_autocorr cash_and_t_bills: real -0.032, simulated median +0.009, real at the 1.5% point
- avg_pairwise_corr: real +0.341, simulated median +0.279, real at the 100.0% point

### g7_fhs_garch: statistics where the real decade falls outside the simulated 95% range

- vol_21d cash_and_t_bills: real +0.006, simulated median +0.002, real at the 100.0% point
- worst_day real_estate_listed: real -0.195, simulated median -0.073, real at the 1.1% point
- worst_21d real_estate_listed: real -0.552, simulated median -0.224, real at the 1.7% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.017, real at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real at the 0.2% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median +5.090, real at the 98.1% point
- excess_kurtosis cash_and_t_bills: real +1.046, simulated median +0.509, real at the 99.6% point
- excess_kurtosis real_estate_listed: real +26.759, simulated median +3.493, real at the 99.0% point
- sq_autocorr us_large_cap: real +0.476, simulated median +0.225, real at the 98.5% point
- sq_autocorr international_equity: real +0.347, simulated median +0.174, real at the 97.5% point
- sq_autocorr bonds_nominal: real +0.490, simulated median +0.204, real at the 99.7% point
- sq_autocorr tips: real +0.370, simulated median +0.172, real at the 98.5% point
- sq_autocorr cash_and_t_bills: real -0.032, simulated median +0.012, real at the 0.7% point
- avg_pairwise_corr: real +0.341, simulated median +0.285, real at the 100.0% point

### g8_mix_ccc: statistics where the real decade falls outside the simulated 95% range

- vol us_large_cap: real +0.181, simulated median +0.244, real at the 1.9% point
- vol us_total_mid_small: real +0.184, simulated median +0.245, real at the 2.4% point
- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real at the 100.0% point
- worst_day bonds_nominal: real -0.056, simulated median -0.013, real at the 2.2% point
- worst_day cash_and_t_bills: real -0.000, simulated median -0.001, real at the 98.1% point
- worst_day real_estate_listed: real -0.195, simulated median -0.093, real at the 2.3% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.018, real at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real at the 1.4% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median +5.017, real at the 99.9% point
- excess_kurtosis real_estate_listed: real +26.759, simulated median +4.465, real at the 99.2% point
- sq_autocorr us_large_cap: real +0.476, simulated median +0.180, real at the 98.3% point
- sq_autocorr us_total_mid_small: real +0.427, simulated median +0.185, real at the 98.1% point
- sq_autocorr international_equity: real +0.347, simulated median +0.148, real at the 98.5% point
- sq_autocorr bonds_nominal: real +0.490, simulated median +0.153, real at the 99.9% point
- sq_autocorr tips: real +0.370, simulated median +0.153, real at the 99.6% point
- sq_autocorr cash_and_t_bills: real -0.032, simulated median +0.018, real at the 0.9% point
- avg_pairwise_corr: real +0.341, simulated median +0.272, real at the 100.0% point

### g5b_ccc_egarch_corrected: statistics where the real decade falls outside the simulated 95% range

- vol balanced_target_date: real +0.113, simulated median +0.067, real at the 99.3% point
- vol_21d balanced_target_date: real +0.120, simulated median +0.066, real at the 99.3% point
- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real at the 100.0% point
- worst_day bonds_nominal: real -0.056, simulated median -0.021, real at the 0.4% point
- worst_day real_estate_listed: real -0.195, simulated median -0.079, real at the 0.6% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.018, real at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real at the 0.7% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median +4.030, real at the 99.7% point
- excess_kurtosis tips: real +15.026, simulated median +3.756, real at the 98.3% point
- excess_kurtosis real_estate_listed: real +26.759, simulated median +4.472, real at the 99.2% point
- sq_autocorr us_large_cap: real +0.476, simulated median +0.178, real at the 98.3% point
- sq_autocorr us_total_mid_small: real +0.427, simulated median +0.183, real at the 98.1% point
- sq_autocorr international_equity: real +0.347, simulated median +0.147, real at the 98.5% point
- sq_autocorr bonds_nominal: real +0.490, simulated median +0.172, real at the 100.0% point
- sq_autocorr tips: real +0.370, simulated median +0.158, real at the 99.5% point
- sq_autocorr cash_and_t_bills: real -0.032, simulated median +0.023, real at the 0.8% point
- avg_pairwise_corr: real +0.341, simulated median +0.275, real at the 100.0% point

### g9_mix_gjr: statistics where the real decade falls outside the simulated 95% range

- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real at the 100.0% point
- worst_day bonds_nominal: real -0.056, simulated median -0.013, real at the 2.1% point
- worst_day cash_and_t_bills: real -0.000, simulated median -0.001, real at the 98.2% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.018, real at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real at the 1.3% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median +5.006, real at the 99.9% point
- sq_autocorr us_large_cap: real +0.476, simulated median +0.200, real at the 98.5% point
- sq_autocorr bonds_nominal: real +0.490, simulated median +0.154, real at the 99.9% point
- sq_autocorr tips: real +0.370, simulated median +0.152, real at the 99.6% point
- sq_autocorr cash_and_t_bills: real -0.032, simulated median +0.018, real at the 0.9% point
- avg_pairwise_corr: real +0.341, simulated median +0.275, real at the 100.0% point

### g10_mix_egarch_corrected: statistics where the real decade falls outside the simulated 95% range

- vol balanced_target_date: real +0.113, simulated median +0.067, real at the 99.3% point
- vol_21d balanced_target_date: real +0.120, simulated median +0.066, real at the 99.3% point
- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real at the 100.0% point
- worst_day bonds_nominal: real -0.056, simulated median -0.013, real at the 2.2% point
- worst_day cash_and_t_bills: real -0.000, simulated median -0.001, real at the 98.1% point
- worst_day real_estate_listed: real -0.195, simulated median -0.080, real at the 0.7% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.018, real at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real at the 1.4% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median +5.017, real at the 99.9% point
- excess_kurtosis real_estate_listed: real +26.759, simulated median +4.465, real at the 99.2% point
- sq_autocorr us_large_cap: real +0.476, simulated median +0.178, real at the 98.3% point
- sq_autocorr us_total_mid_small: real +0.427, simulated median +0.183, real at the 98.1% point
- sq_autocorr international_equity: real +0.347, simulated median +0.147, real at the 98.5% point
- sq_autocorr bonds_nominal: real +0.490, simulated median +0.153, real at the 99.9% point
- sq_autocorr tips: real +0.370, simulated median +0.153, real at the 99.6% point
- sq_autocorr cash_and_t_bills: real -0.032, simulated median +0.018, real at the 0.9% point
- avg_pairwise_corr: real +0.341, simulated median +0.272, real at the 100.0% point

### g11_mix_gjr_egc_bonds: statistics where the real decade falls outside the simulated 95% range

- vol_21d cash_and_t_bills: real +0.006, simulated median +0.003, real at the 100.0% point
- worst_day bonds_nominal: real -0.056, simulated median -0.021, real at the 0.4% point
- worst_day cash_and_t_bills: real -0.000, simulated median -0.001, real at the 98.2% point
- worst_252d cash_and_t_bills: real -0.001, simulated median +0.018, real at the 0.0% point
- max_drawdown cash_and_t_bills: real -0.002, simulated median -0.001, real at the 1.3% point
- excess_kurtosis bonds_nominal: real +36.683, simulated median +4.039, real at the 99.7% point
- excess_kurtosis tips: real +15.026, simulated median +3.753, real at the 98.3% point
- sq_autocorr us_large_cap: real +0.476, simulated median +0.200, real at the 98.5% point
- sq_autocorr bonds_nominal: real +0.490, simulated median +0.171, real at the 100.0% point
- sq_autocorr tips: real +0.370, simulated median +0.158, real at the 99.5% point
- sq_autocorr cash_and_t_bills: real -0.032, simulated median +0.018, real at the 0.9% point
- avg_pairwise_corr: real +0.341, simulated median +0.279, real at the 100.0% point

