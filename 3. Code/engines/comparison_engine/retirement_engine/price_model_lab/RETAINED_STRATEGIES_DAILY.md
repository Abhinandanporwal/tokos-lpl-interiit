# Retained price-modelling strategies by asset class: daily data (18 Nov 2026)

**Superseded for the narrowed methods by `RETAINED_METHODS.md` (stage 3 adds new strategies and generator checks); kept as the first daily pass.**

This replaces `monthly/RETAINED_STRATEGIES.md` for everything that has daily data. Evidence: `RESULTS_DAILY_STAGE1.md`, `RESULTS_DAILY_STAGE2A.md`, `RESULTS_DAILY_STAGE2B.md`, `RESULTS_DAILY_STAGE2C.md`, `RESULTS_DAILY_STAGE2D.md`; assumptions L-1 to L-42 in `ASSUMPTIONS.md`. **None of this changes the average returns (RE-36), and none of it is a forecast.**

**How to read it.** Each strategy predicts the next day's return; the score is the average log of the probability it gave to what happened (higher is better). **Better** = highest score. **Retained** = the gap to the best is not statistically significant (t <= 2, Newey-West errors, L-35); the best is always retained. **Tail-calibrated** = the share of days outside the predicted 5%-95% band is not rejected at 1% (10% expected); it is a separate flag (L-38). One fund per class, 1,244 scored days (after a 1,260-day warm-up of about 5 years, ending Oct 2026), nominal returns on common dates (L-34).

## 1. Class by class: the one-class strategy

| Class | Better (best score) | Also retained | Close but not retained (t) | Tail-calibrated | Long-run support (monthly, 1871 to 2023) |
|---|---|---|---|---|---|
| `us_large_cap` | **GARCH(1,1)-t** | none | regime 5.4, bootstrap 4.4, Student-t 4.5 | not GARCH (12% vs 10% tail days); regime, bootstrap, Student-t, AR(1) yes | GARCH-t best for US shares |
| `us_growth_nasdaq` | **GARCH-t** | none | bootstrap 2.1, regime 3.4 | not GARCH; regime, Student-t, normal, bootstrap, AR(1) yes | same |
| `us_total_mid_small` | **GARCH-t** | none | regime 5.0, bootstrap 4.4 | all six yes | same |
| `international_equity` | **GARCH-t** | none | regime 2.3 | not GARCH; regime, Student-t, bootstrap, normal yes | none; borrows the US shares result |
| `individual_stock` | **Method B with Student-t (5 df) company shock**, per-stock beta and shock size | Method B with normal shock, the stock's own total swing (both t = 11.8 behind) are not retained | see section 2 | see section 2 | n/a |
| `real_estate_listed` | **GARCH-t** | none | bootstrap 2.1, Student-t 2.4 | GARCH, bootstrap, Student-t, regime yes | none |
| `bonds_nominal` | **GARCH-t** | none | normal 3.6, AR(1) 3.6 | normal, AR(1), regime yes; not GARCH | GARCH-t best for US bonds (series built from yields, L-17) |
| `tips` | **GARCH-t** | none | regime 4.9, bootstrap 4.2 | all six yes | none |
| `cash_and_t_bills` | **bootstrap (kernel density)** | none | GARCH-t 17.1 behind | only bootstrap | none |
| `bank_deposit_cd` | **no return strategy tested**; the rate itself: see section 3 | | | | |
| `balanced_target_date` | **GARCH-t** on its own series, or built from shares and bonds (60/40 ties) | none | regime 5.6, bootstrap 3.6 | regime, bootstrap, Student-t, normal, AR(1) yes | via its parts |
| `gold_and_commodities` | **GARCH-t** | **bootstrap** (t = 1.35) | regime 2.6 | **none**: every strategy puts 167 to 240 days in the tails against 124 expected | none |
| `crypto` | **GARCH-t** | none | regime 4.7, Student-t 3.9 | GARCH only | none |
| `annuity` | not a market class | | | | |

Reading the table:
- **GARCH(1,1) with Student-t shocks is the better strategy in 10 of 11 data classes**, usually by a wide margin (the next best is 2 to 6 standard errors behind). It is the only strategy not rejected in 9 of them. The ten-year monthly run could not separate strategies; 1,244 daily days can.
- **The tail flag is a warning for GARCH, not a rejection.** In 6 classes GARCH puts about 12% of days outside the band (10% expected), mildly too many; the other strategies mostly fail the score instead.
- **Cash is a different case.** Its daily return is mostly a slow accrual with a monthly payment jump, so none of the six strategies fits well; the bootstrap is the least bad and the only one that passes the tail test. A rate-based model is the sensible alternative (section 3).
- **Gold has no tail-calibrated strategy.** Every strategy under-predicts its extreme days. Treat any gold result as the weakest in the list.

## 2. Other parts of the model

| Part | Better | Also retained | Not retained | Evidence |
|---|---|---|---|---|
| **Correlation between the 11 classes** | **Exponentially weighted covariance, decay 0.97** | **Dynamic conditional correlation (DCC)** (t = 1.3 on 11 classes, 0.6 on the core 5) | decay 0.94 (t = 10.6), constant sample table (5.8), GARCH volatility with constant correlation (4.2 and 5.1), shrinkage toward a constant correlation (9.3) | `RESULTS_DAILY_STAGE2A.md` |
| **Balanced fund as a mix** | **Fixed 60/40, direct series and estimated weights all tie** (estimated: shares 0.60, bonds 0.33) | all three | none | the 60/40 assumption (RE-36f) is not contradicted |
| **Single stock shape** | **Method B with Student-t (5 df) shock** (8.8% of stock-days outside the band) | none | Method B with normal shock (t = 11.8), shrinking beta toward 1 (11.9), pooled all-stock medians (13.1), "stock = class return" (10.5, but its score is 0.78 per day lower) | `RESULTS_DAILY_STAGE2C.md` |
| **Widening of the company shock** | **1.0 scores better than 1.2** on next-day density (1.2 has 5.5% of stock-days outside the band, too few) | | | your decision stands (default 1.2, sensitivities 1.0 and 1.5, L-33): this metric does not test survivorship |
| **Swing that scales with the yield level** (bond, TIPS, cash returns) | **not supported**: GARCH-t beats it by t = 3.2 to 3.6 in all three; fitted exponent about 0 | | level-dependent swing | `RESULTS_DAILY_STAGE2B.md` |

## 3. Rates (the yield itself, daily; deposits at their own dates)

| Rate | Better | Also retained (t <= 2) | Not retained |
|---|---|---|---|
| 13-week bill | random walk with swing scaling by level | random walk, Vasicek (mean reverting) | CIR-type (t = 2.0) |
| 10-year Treasury yield | CIR-type (swing proportional to the square root of the level) | random walk, Vasicek, level-scaled random walk | none |
| 10-year real yield | random walk | Vasicek, level-scaled random walk | CIR-type (t = 7.2; real yields go negative) |
| Savings and 12-month CD deposit rates (148 scored changes) | CIR-type for savings; level-scaled random walk for CDs | all five, including partial adjustment to the bill rate | none |

Mean reversion does not beat a random walk for any of the three Treasury rates. The deposit results are weak: 148 observations and many unchanged months.

## 4. Generators: the team's checks on four ways of making 10-year daily histories (stage 2d)

| Generator | Check 1: swings reproduced | Check 2: real decade within the simulated range | Check 3: can it make the real worst day? | Check 5: stable when paths double |
|---|---|---|---|---|
| Independent normal, sample covariance | pass | **fail** (44 of 89 statistics outside) | **no** in 10 of 11 classes (a -12% day is far outside its range) | inconclusive |
| Student-t copula | pass | **fail** (21 of 89 = 24%) | yes, 11 of 11 | inconclusive |
| **CCC-GARCH(1,1)-t** | pass (largest miss 9%) | **pass** (12 of 89 = 13%) | yes, 11 of 11 | inconclusive |
| **Stationary bootstrap, mean block 126 days** | pass (2%) | **pass** (1 of 89) | yes, 11 of 11 | inconclusive |

- **Retained: CCC-GARCH-t and the stationary bootstrap.** The independent normal and the Student-t copula both fail check 2, so they are kept only as baselines.
- **Where CCC-GARCH-t still misses** (so its limits are explicit): cash (its 21-day swing is double the model's), the extreme kurtosis of bonds and listed real estate (real excess kurtosis 37 and 27 against about 4 simulated, driven by March 2020), the strength of volatility clustering in US large caps, bonds and TIPS (real link of squared returns 0.48, 0.49 and 0.37 against about 0.2 simulated), the average correlation (0.34 real against 0.28), and the worst day for listed real estate.
- **The bootstrap passes almost by construction** because it resamples the real days (L-28): its pass is weak evidence.
- **Check 5 is inconclusive, not failed.** Each generator's largest shift is between 0.11 and 0.15 against the 0.1 tolerance. With 500 simulated paths (1,000 for the doubling), the median of each statistic has sampling noise that alone produces a largest shift of roughly 0.16 across 22 comparisons (my arithmetic, not a separate run). The monthly run, with 2,000 paths, passed this check for three of the four generators (the bootstrap missed by 0.01). A rerun with at least about 1,500 paths would settle it.
- **A concern from earlier is mostly resolved:** the generators reproduce the 21-day swing of every class except cash (and crypto under the plain normal), so there is no sign that compounding daily returns overstates monthly risk (L-40). The market swing of 18.6% (daily) against 16.0% (monthly) is therefore not shown to matter at class level.

## 5. What to carry forward (suggestions, not decided)

1. **Main generator:** CCC-GARCH(1,1)-t on the 11 classes. Add the exponentially weighted covariance (decay 0.97) or DCC for the correlation step, since both scored better than the constant table the CCC generator uses.
2. **Second model for "several models, one verdict" (Package C):** the stationary bootstrap.
3. **Single stocks:** Method B with a Student-t shock, seeded from (run seed, path, year, ticker); widening 1.2 default with 1.0 and 1.5 shown (L-33).
4. **Cash:** bootstrap on the return series, or a rate-based model with the bill rate as a random walk (section 3).
5. **Do not use:** a swing that scales with the yield level, shrinkage toward a constant correlation, the plain normal generator.

## 6. What this does not tell you
- One fund per class, ten years, one market path, and a survivor stock list.
- The generators are scored on the same decade they were fitted to; none of this tests forecasting.
- Long-run (1871 to 2023) support exists only monthly, only for shares and bonds, and the bond series is built from yields (L-17).
- The ranking for gold, cash and the deposit rates is the least reliable (sections 1 and 3).
- Not built: a three-factor yield curve, a crisis regime for correlation, a skewed stock shock, the annuity, the fixed-rate twin check (L-19). The sector fallback for short-history stocks is still open (L-26).
