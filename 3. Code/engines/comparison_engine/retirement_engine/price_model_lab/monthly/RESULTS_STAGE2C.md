# Stage 2c results: a single US stock

494 stocks with prices in the catalogue's equity folder after dropping excluded products and the index; months 2016-12 to 2026-09 (French factor window); 58 scored months; 470 stocks scored per month on average (each needs 36+ past months). Score = mean over stocks of the log density of the stock's next-month excess return, then paired over months (stocks in one month share the same market shock, so months, not stock-months, are the independent units, L-27). Same location for all strategies (L-5). **Survivor list**: the 502 stocks are a present-day list; scores and averages are optimistic (context file section 7).

| Strategy | Mean log score | Gap to best | t vs best | Months outside 5%-95% band (10% expected) |
|---|---|---|---|---|
| b_widen_1_2 | 0.960 | 0.000 | 0.00 | 7.8% |
| b_student_t5 | 0.955 | 0.004 | 0.36 | 13.5% |
| b_shrink_beta | 0.953 | 0.007 | 0.97 | 11.4% |
| method_b | 0.950 | 0.009 | 1.34 | 11.7% |
| own_total_normal | 0.949 | 0.010 | 1.41 | 11.8% |
| b_pooled | 0.775 | 0.185 | 6.18 | 14.3% |
| class_only | -0.206 | 1.166 | 9.57 | 35.6% |

## Full-sample calibration (compare with the context file's section 6, which used a sector table and a Nov 2016 to Sep 2026 window)

- stocks calibrated: 482; short history (under 36 months): 12
- beta: median 1.00; middle 80% 0.46 to 1.50 (context file: 1.00; 0.46 to 1.50)
- company-shock size a year: median 23.6%; middle 80% 17.4% to 41.1% (context file: 23.6%; 17.4% to 41.1%); market swing 16.0%
- single-month moves beyond +-90% in the data: 23 (flagged, kept)

