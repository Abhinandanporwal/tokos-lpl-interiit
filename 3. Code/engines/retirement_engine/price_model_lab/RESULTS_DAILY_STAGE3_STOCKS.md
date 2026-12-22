# Stage 3 results (daily): single US stock variants

494 stocks, 2483 trading days (2016-11-11 to 2026-09-30), 1223 scored days after a 1260-day warm-up; stocks need 756+ past days; parameters refit every 21 days. Score = mean over stocks of the log density of the next day's excess return; same location for all (L-5); Newey-West errors, 21 lags (L-35). **Survivor list** (context file section 7): scores are optimistic. Variants are described in the script header.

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
