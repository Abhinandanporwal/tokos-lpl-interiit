# Stage 3 results (daily): balanced-fund composition and a cash accrual model

## A. Balanced fund (VBIAX) built from VOO and BND, or its own series

1244 scored days. Estimated shares weight on the last day: 0.60 (bonds 0.40); engine assumes 0.60/0.40. best = **direct_egarch_t**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| direct_egarch_t | 3.6482 | 0.0000 | 0.00 | yes |
| fixed_60_40_ewma_t5 | 3.6190 | 0.0292 | 3.06 | no |
| sharpe_ewma_t5 | 3.6183 | 0.0300 | 3.10 | no |
| direct_ewma97_t | 3.6162 | 0.0320 | 3.29 | no |
| fixed_60_40_sample_t5 | 3.5878 | 0.0604 | 4.59 | no |
| sharpe_sample_t5 | 3.5875 | 0.0607 | 4.58 | no |
| direct_normal | 3.5298 | 0.1185 | 3.81 | no |

## B. Cash (BIL): bill-rate accrual or the running mean

1244 scored days. Accrual models use their own location (L-45); running-mean strategies use the shared location. best = **running_mean_bootstrap_kde**

| Strategy | Mean log score | Gap to best | t vs best | Retained |
|---|---|---|---|---|
| running_mean_bootstrap_kde | 7.4495 | 0.0000 | 0.00 | yes |
| running_mean_ewma97_t | 7.2538 | 0.1956 | 15.96 | no |
| running_mean_normal | 7.1689 | 0.2806 | 16.68 | no |
| accrual_ewma_t5 | 7.1161 | 0.3334 | 15.87 | no |
| accrual_normal | 7.0555 | 0.3940 | 17.01 | no |
| accrual_t5 | 7.0489 | 0.4006 | 19.46 | no |

