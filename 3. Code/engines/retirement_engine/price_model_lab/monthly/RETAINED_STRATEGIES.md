# Retained price-modelling strategies, by class (17 Nov 2026)

What stayed after the walk-forward scores (stage 1, 2a, 2b, 2c) and the generator checks (2d). **Retained** means: not significantly worse than the best strategy (t <= 2) and its tail coverage was not rejected (lab L-8). More than one strategy is kept where the data cannot separate them. Evidence sits in `RESULTS_STAGE1.md`, `RESULTS_STAGE2A.md`, `RESULTS_STAGE2B.md`, `RESULTS_STAGE2C.md`, `RESULTS_STAGE2D.md`; every assumption is in `ASSUMPTIONS.md` (L-1 to L-33). **None of this changes the average returns (RE-36), and none of it is a forecast.**

## 1. Class by class (one fund per class, 57 scored months; shares and bonds also tested over 1,472 months from 1871)

| Class | Retained (best first) | Rejected, and why | How sure |
|---|---|---|---|
| `us_large_cap` | AR(1) (best by 0.005), normal, GARCH(1,1)-t, regime, bootstrap, Student-t | none rejected: all within noise | Ten-year data cannot separate them. Long-run US shares (1871 to 2023) says GARCH-t, clearly (t from 2.5 to 4.9 against all but the bootstrap) |
| `us_growth_nasdaq` | GARCH-t, regime, normal, bootstrap, Student-t, AR(1) | none | Same as above |
| `us_total_mid_small` | AR(1) (best by 0.003), normal, regime, bootstrap, GARCH-t, Student-t | none | Same as above |
| `international_equity` | bootstrap, normal, AR(1), Student-t, GARCH-t, regime | none | No long-run international series; borrows the US shares evidence |
| `individual_stock` | **Method B**: beta times the market plus a zero-mean company shock, parameters measured per stock | `class_only` (today's engine rule, t = 9.6), pooled all-stock medians (t = 6.2) | Strong against the rejected two; Method B's variants (shrink beta, widen shock, Student-t shape) are within noise of each other |
| `real_estate_listed` | AR(1), normal, GARCH-t, regime | bootstrap and Student-t (t = 2.3 and 2.5) | Thin |
| `bonds_nominal` | GARCH-t, regime, bootstrap | normal, Student-t, AR(1): too many months outside the predicted band (16 against about 6 expected, the 2022 fall) | GARCH-t also best on long-run bonds (1871 to 2023); the long-run bond series is built from yields, see L-17 |
| `tips` | GARCH-t, Student-t, bootstrap, normal, AR(1) | regime (tail coverage) | Weak: little separates them |
| `cash_and_t_bills` | AR(1) (best), bootstrap, normal, regime, GARCH-t, Student-t | none | AR(1) matches the team's carry-over finding (RE-61) |
| `bank_deposit_cd` | random walk or a swing proportional to the square root of the level (CIR-type) on the deposit rate | partial adjustment toward the bill rate gave no gain (t about 0.4) | Weak: deposit rates sat near zero for half the window |
| `balanced_target_date` | build from shares and bonds with weights near 0.61 and 0.41 (the 60/40 assumption holds), or the fund's own series as normal | none rejected | The two forms score the same |
| `gold_and_commodities` | GARCH-t, regime, bootstrap | normal, Student-t, AR(1): tail coverage | Moderate; the average stays an assumption (O-16) |
| `crypto` | GARCH-t, regime, AR(1) | Student-t, normal, bootstrap | Weak: the bitcoin series choice (RE-120) is still open |
| `annuity` | none tested | n/a | Contract terms, not a market class; no model |

Rates (the yield itself, stage 2b): a random walk is as good as mean reversion for the 13-week bill and the real 10-year yield (t about 1); the 10-year nominal yield is slightly better with a swing proportional to the square root of its level, not significantly. A swing that scales with the yield level did **not** help the bond, TIPS or cash returns (fitted exponent 0.19, -0.02 and -0.15).

## 2. Correlation between the 11 classes (stage 2a)
| Strategy | Verdict |
|---|---|
| Exponentially weighted covariance (decay 0.97) | **Best** on all 11 (t >= 2.9 against the next) and on the core 5 |
| Constant sample covariance (the team's fixed table, RE-62) | Second on 11 classes; keep as the baseline and as the long-run table |
| GARCH volatility with constant correlation (CCC), shrunk or not; dynamic correlation (DCC) | Worse than the constant table on 11 classes (t 4 to 9); DCC ties the best on the core 5 |
| Shrinking correlations toward their average | Hurt (cash and gold are nearly unrelated to shares); rejected |
In the worst 11 months for US large caps, the average correlation across classes was lower (0.37) than in other months (0.43): no crisis tightening in this decade by this measure, though 11 months can't support a rule. Share-like classes fell 7.9% a month then, bonds 1.4% and gold 1.2%.

## 3. Generators checked against the real decade (stage 2d, in-sample, L-28)
| Generator | Check 1 swings | Check 2 real stats in range | Check 5 stable | Verdict |
|---|---|---|---|---|
| Independent normal, sample covariance (baseline) | pass | **fail** (16 of 67 outside) | pass | Keep only as the baseline; it cannot make 2022's bond fall or clustering |
| Student-t copula | pass | pass (9 of 67) | pass | Retained; misses clustering and the 2022 bond, TIPS and cash falls |
| **CCC-GARCH(1,1)-t** | pass | pass (2 of 67) | pass | **Retained as the main one**: only misses cash's worst 12 months and the average correlation |
| Stationary bootstrap (mean block 6) | pass | pass (0 of 67) | fail by a hair (0.11 against 0.10) | Retained as a second model; its pass is close to automatic (L-28) |

## 4. What I would carry into Package B (not decided; these are suggestions for you)
1. Main generator: CCC-GARCH-t on the 11 classes, with the constant sample correlation table and the borrowed averages applied on top (RE-36).
2. Second model for "several models, one verdict" (Package C idea 3): the stationary bootstrap, plus the Student-t copula as a cheaper alternative.
3. Single stocks: Method B at run time, per-stock beta and shock size, seeded from (run seed, path, year, ticker); widen between 1.0 and 1.2 left open (L-33).
4. Cash: AR(1) month-to-month carry-over, or the team's fixed behaviour (RE-61).

## 5. What this does not tell you
Ten years and one fund per class, a survivor stock list, one market path, a long-run bond series built from yields, and the bitcoin and TIPS data gaps (RE-120, RE-119). A fatter-tailed multivariate shape, a crisis-regime correlation, a three-factor yield curve and a stock-level sector fallback were not tested (L-19, L-20, L-26).
