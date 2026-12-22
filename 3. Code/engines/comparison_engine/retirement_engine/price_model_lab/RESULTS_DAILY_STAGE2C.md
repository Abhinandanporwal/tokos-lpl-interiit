# Daily stage 2c results: a single US stock

494 stocks with prices (excluded products and the index dropped); 2483 trading days (2016-11-11 to 2026-09-30); 1223 scored days after a 1260-day warm-up; about 470 stocks scored per day (each needs 756+ past days). Score = mean over stocks of the log density of the stock's next-day excess return; parameters refit every 21 days; same location for every strategy (L-5); Newey-West standard errors, 21 lags (L-35). **Survivor list**: today's stocks only; scores are optimistic (context file section 7).

| Strategy | Mean log score | Gap to best | t vs best | Stock-days outside 5%-95% band (10% expected) |
|---|---|---|---|---|
| b_student_t5 | 2.5651 | 0.0000 | 0.00 | 8.8% |
| method_b | 2.4706 | 0.0946 | 11.81 | 7.7% |
| own_total_normal | 2.4705 | 0.0946 | 11.83 | 7.7% |
| b_shrink_beta | 2.4687 | 0.0964 | 11.92 | 7.7% |
| b_widen_1_2 | 2.4559 | 0.1092 | 14.16 | 5.5% |
| b_pooled | 2.3512 | 0.2139 | 13.13 | 9.9% |
| class_only | 1.7810 | 0.7841 | 10.48 | 23.3% |

## Full-sample calibration (daily data; the monthly run in `monthly/` and the context file used monthly returns)

- stocks calibrated: 481; fewer than 756 days of history: 13
- beta: median 0.96; middle 80% 0.52 to 1.41 (monthly: 1.00; 0.46 to 1.50)
- company-shock size a year: median 25.4%; middle 80% 19.8% to 41.7% (monthly: 23.6%; 17.4% to 41.1%); market swing 18.6%

