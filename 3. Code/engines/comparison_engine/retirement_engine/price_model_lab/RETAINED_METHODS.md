# Narrowed methods by asset class: after the stage 3 daily comparison (18 Nov 2026)

Supersedes `RETAINED_STRATEGIES_DAILY.md` for the classes below (that file holds the first daily pass; this one adds 7 new one-class strategies, rate and curve models, covariance candidates, single-stock variants and 11 generators). Evidence: `RESULTS_DAILY_STAGE3_ONECLASS.md`, `..._RATES.md`, `..._COV.md`, `..._STOCKS.md`, `..._MISC.md`, `..._GENERATORS.md`. **None of this changes the averages (RE-36) and none of it is a forecast.** One fund per class; 1,244 scored days; nominal daily returns.

**Two different jobs.** *Predict* = score the next day's return (the one-step score). *Generate* = simulate a 10-year path that looks like the real decade (the team's checks). A method can win the first and fail the second, and that happened here, so each class has both.

## 1. Class by class

| Class | Best one-step predictor | Also retained (t <= 2) | Tail-calibrated among retained | **Recommended for generation** | Why |
|---|---|---|---|---|---|
| `us_large_cap` | EGARCH-t | GJR-t (1.3), filtered historical simulation (1.7) | GJR-t, FHS | **GJR-t** | EGARCH-t inflates swings 43% when simulated; GJR-t within 10% |
| `us_growth_nasdaq` | EGARCH-t | FHS (1.7) | EGARCH-t, FHS | **GJR-t** (t = 2.6, near) | same |
| `us_total_mid_small` | EGARCH-t | GJR-t (1.1), FHS (1.7) | GJR-t, FHS | **GJR-t** | same |
| `international_equity` | EGARCH-t | GJR-t (1.7) | both | **GJR-t** | |
| `balanced_target_date` | EGARCH-t | FHS (1.7) | FHS | **GJR-t** (t = 2.5, near); its own series beats any 60/40 composite | the composite scores 3 standard errors worse, but the 60/40 split is confirmed (Sharpe weight 0.60/0.40) |
| `real_estate_listed` | EGARCH-t | GJR-t (0.7), GARCH-t, EWMA-t (both), skew-t, FHS | six of seven | **GJR-t** | |
| `gold_and_commodities` | EGARCH-t | eight others, including GJR-t, GARCH-t, bootstrap | EGARCH-t, EWMA97-t, FHS (the only tail-calibrated ones) | **GJR-t** | EGARCH-t scores best and is tail-calibrated, but fails as a generator |
| `bonds_nominal` | EWMA97-t | EWMA94-t (0.1), EGARCH-t (1.4), FHS (1.8) | all four | **EGARCH-t with its constant corrected** | EWMA-t has no long-run level and drifts to −23% swing when simulated; corrected EGARCH-t matches the swing (+1%) |
| `tips` | EWMA97-t | six others: EWMA94, EGARCH, GJR, GARCH, skew-t, FHS | all seven | **GJR-t** (retained, and the best generator fit: 0 of 8 statistics off); corrected EGARCH-t also fits (used in the g11 mix) | EWMA-t drifts to −25% swing when simulated |
| `cash_and_t_bills` | bootstrap | none (FHS is 7.6 behind) | bootstrap only (p = 0.017) | **none passes**: keep bootstrap, or GARCH-t with the cash-specific misses flagged | cash returns are an accrual with a monthly payment jump; no strategy fits, and the bill-rate accrual model scored worse |
| `crypto` | skew-t GARCH | GARCH-t (0.7), GJR (1.1), EGARCH (0.6), EWMA94, EWMA97, HAR, FHS | six of eight | **GARCH-t** | all within noise of the best; GARCH-t is the simplest that passes |
| `bank_deposit_cd` | random walk (with Student-t shape) | all models tested | n/a | **random walk on the rate** | weak data: 148 changes, long unchanged runs |
| `individual_stock` | Method B, Student-t shape, GARCH market variance, EWMA company shock | none (next is 4.1 behind) | 9.0% outside the band | **Method B with Student-t (4 to 5 df)**, market part by the class model, company shock by EWMA 0.97 | "stock = class return" and pooled all-stock medians are far worse |
| `annuity` | not a market class | | | contract terms | |

## 2. Dependence between classes
| Strategy | Daily score, all 11 classes | Retained |
|---|---|---|
| **EWMA covariance, decay 0.99** (best) and **0.98** | t = 0.5 apart | yes, both |
| EWMA decay 0.97 | 2.8 behind | no (but best on the core 5) |
| DCC | 2.2 behind (retained in the first daily pass) | no on 11, yes on core 5 |
| Constant sample table, EWMA volatility with constant correlation, stress-switch, principal-component factor models (2 and 3), shrinkage toward a constant correlation | 5 to 16 behind | no |

**Recommendation:** EWMA covariance with decay 0.98 as the dependence estimate; for generated 10-year paths a constant correlation (copula) of the standardised shocks. Not tested inside a generator: a dynamic correlation process (average correlation is underestimated, 0.28 simulated against 0.34 real).

## 3. Rates (the yield itself)
| Series | 1-day change | 21-day change |
|---|---|---|
| 13-week bill | **GARCH-t on the change** (only one retained) | Student-t random walk; zero-bound regime and Nelson-Siegel regression also retained |
| 10-year Treasury | GARCH-t on the change | CIR-type best; all eight models retained |
| 10-year real yield | GARCH-t on the change | Student-t random walk; seven retained |
| Deposits (savings, 12-month CD) | | random walk; all retained |

Mean reversion, the Nelson-Siegel factor regression and the term-spread regression add nothing over a random walk at 1 or 21 days. What does matter is volatility clustering in the yield change.

## 4. Generator verdicts (stage 3, 1,500 paths, the team's checks)
Pass checks 1, 2 and 5: **GARCH-t per class**, **GJR-t per class**, **the mix** (GJR-t for equity-like classes and gold, corrected EGARCH-t for bonds and TIPS, GARCH-t for cash and crypto). Fail: plain or corrected EGARCH-t for all classes, EWMA-t for bonds and TIPS, joint filtered historical simulation. The stationary bootstrap passes 1 and 2 and narrowly fails 5 (0.11 against 0.10). Check 3 (can it make the real worst day): GJR and GARCH yes for 11 of 11 classes; the mix 10 of 11.

**Combinations I suggest, not decided:**
1. **Main generator:** the mix above, with a constant-correlation copula (shocks Student-t per class) and the borrowed averages applied on top.
2. **Second model (Package C):** the stationary bootstrap, plus GARCH-t per class as a simpler alternative.
3. **Single stocks at run time:** Method B, Student-t shock, company-shock size from the stock's own history with EWMA decay 0.97, widening 1.2 with 1.0 and 1.5 sensitivities (your decision, L-33).
4. **Dependence for forecasts and risk reports:** EWMA 0.98.

## 5. What this does not tell you
One fund per class, one decade, survivor stock list, in-sample generator checks (L-28), nominal returns only (the mean and the inflation link are not part of this comparison, L-5 and L-34), long-run support only monthly and only for shares and bonds (`monthly/`), and borderline check results that vary by one or two statistics between identical reruns (L-51). Not built: a dynamic correlation process inside the generator, skew-t in the generator, a fix for cash and the 21-day behaviour of cash, annual compounding to real returns (Package B).
