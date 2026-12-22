# Implementation plan for the price-model methods, with what was done (18 Nov 2026)

Scope you set: every market class of `PRICE_MODEL_SPEC.md`; `ASSET_DATA` only, daily wherever it exists; numpy and scipy only; compare many methods and keep the better ones. Research and candidate list: `METHODS_BY_CLASS.md`. Results: `RESULTS_DAILY_STAGE1.md` to `RESULTS_DAILY_STAGE3_*.md`. Narrowed list: `RETAINED_METHODS.md`. Parameters: `PARAMETERS_REQUIRED.md`. Assumptions: `ASSUMPTIONS.md` (L-1 to L-54).

## 1. Pipeline and status

| Phase | What | Module | Status |
|---|---|---|---|
| P0 | Daily data: aligned nominal returns of one fund per class, bad-print rule | `daily_data.py` | done |
| P1 | One-class strategy library and walk-forward scoring with Newey-West errors (13 strategies) | `strategies.py`, `strategies_ext.py`, `run_daily_stage1.py`, `run_daily_stage3_oneclass.py` | done |
| P2 | Yield and rate models, deposit models | `run_daily_stage3_rates.py` | done |
| P3 | Dependence between classes (9 covariance strategies) | `covariance.py`, `run_daily_stage3_cov.py` | done |
| P4 | Single-stock variants (10) | `run_daily_stage2c.py`, `run_daily_stage3_stocks.py` | done |
| P5 | Balanced-fund composition, cash accrual | `run_daily_stage3_misc.py` | done |
| P6 | Generators (11) and the team's checks 1, 2, 3, 5 at 1,500 paths | `run_daily_stage3_generators.py` | done |
| P7 | Fit the parameters of the retained methods on the full sample | `fit_retained_parameters.py` | done (`PARAMETERS_FITTED.md`, `calibration_daily_candidate.json`) |
| P8 | Package B: a `generate` that returns the scenario set (yearly real returns per class, inflation, seed), reads the chosen model and parameters, and runs on 200 paths in `retirement.project` | `retirement/price_models.py` | **not started** |
| P9 | Checks 4 (fee invariant) and 6 (fixed-rate twin) on the generator inside the engine | `tests/` | **not started** |

## 2. Per class: what was implemented, and what was not

| Class | Implemented and compared | Not implemented, and why |
|---|---|---|
| `us_large_cap`, `us_growth_nasdaq`, `us_total_mid_small` | normal, Student-t, GARCH-t, GJR-t, EGARCH-t, skew-t GARCH, filtered historical simulation, HAR-style variance, EWMA(0.94, 0.97)-t, two-state regime, bootstrap | realised-variance HAR with intraday data, stochastic volatility and jumps: no intraday data |
| `international_equity` | same | crisis state with higher correlation inside the generator: not built (a stress-switch covariance was tested and lost); currency model: skip |
| `individual_stock` | Method B variants: class-only, normal shock, Student-t with 4, 5, 6, 8 df, EWMA company shock, GARCH market variance, widening 1.2 | time-varying beta, sector shocks, failure risk: no data or low gain |
| `real_estate_listed` | same one-class set | REIT-specific regime model with its own mean: no long-run series |
| `bonds_nominal` | one-class set; yield-change models: random walk, Vasicek, CIR, level-scaled, zero-bound regime, GARCH-t, Nelson-Siegel direct regression, term-spread regression (1 and 21 days) | arbitrage-free Nelson-Siegel, credit and municipal sub-classes: little data |
| `tips` | same; real-yield models | affine liquidity model: needs liquidity and survey data |
| `cash_and_t_bills` | one-class set; bill-rate accrual | none further |
| `bank_deposit_cd` | random walk, Vasicek, CIR, level-scaled, symmetric and asymmetric adjustment to the bill rate | pass-through with market-power terms: needs bank data |
| `balanced_target_date` | own series, fixed 60/40, Sharpe-constrained weights, each with sample or EWMA covariance | fund holdings splits: not in the data |
| `gold_and_commodities` | one-class set | GARCH-MIDAS with jump terms: needs macro and intraday inputs |
| `crypto` | one-class set | stochastic volatility with jumps, MS-AR-GJR: not built |
| Dependence | sample, EWMA (0.97, 0.98, 0.99), EWMA volatility with constant correlation, PCA 2 and 3 factors, stress-switch, DCC, CCC (with and without shrinkage) | nonlinear shrinkage DCC, composite-likelihood DCC: heavy and unnecessary at 11 dimensions |
| `annuity` | none | not a market class |

## 3. How the shortlist was made (decision gates)
1. **Gate 1, one-step score.** A method stays if its gap to the best on the next-day log score is not significant (t <= 2, Newey-West errors, 21 lags). The best always stays.
2. **Gate 2, tail calibration.** Shown as a flag, not a filter (L-38).
3. **Gate 3, generator checks.** A method that wins the one-step score only counts as a generator if the simulated 10-year histories reproduce the real decade (checks 1, 2 and 5; pass marks 10%, 15%, 0.1 which you confirmed, L-30 and L-31). **This gate changed the answer:** EGARCH-t and EWMA-t win the one-step score for several classes but fail as generators (swings inflated or drifting).
4. **Not tested by any gate:** forecasting skill beyond one day, stability of the parameters over time, and holding-level behaviour (one fund per class).

## 4. Combinations tested (generators)
| Combination | Result |
|---|---|
| GARCH-t per class + constant correlation | passes checks 1, 2, 5 |
| GJR-t per class + constant correlation | passes 1, 2, 5; fewest statistics outside the range (10 of 89) |
| **Mix: GJR-t for equity-like classes and gold, corrected EGARCH-t for bonds and TIPS, GARCH-t for cash and crypto** | passes 1, 2, 5; the worst day of one class cannot be reproduced |
| EGARCH-t per class (plain or corrected) | fails check 1 (swing +11% to +43%, or -39% for the balanced fund after correction) |
| EWMA-t for bonds and TIPS inside a mix | fails check 1 (swing -20% to -23%: the process has no long-run level) |
| Joint filtered historical simulation (resample whole days of standardised shocks) | fails checks 1 and 2 |
| Stationary bootstrap | passes 1 and 2, narrowly fails 5 (0.11 against 0.10); passes almost by construction |

## 5. What is left, and decisions needed from you
1. **Package B integration (P8, P9).** Compounding daily nominal paths into yearly **real** returns needs an agreed rule for the average (RE-36 borrowed values), inflation (Path A, a fixed path) and how a nominal daily mean is set from a real yearly mean (L-5 kept the mean out of this comparison). Decision needed before coding.
2. **Choice of generator.** The data support the GJR-t mix; the bootstrap is the natural second model for "several models, one verdict" (Package C). Which do you want first?
3. **More funds per class (O-27).** Every class result rests on one fund.
4. **Open items:** sector fallback for short-history stocks (L-26), bitcoin series (RE-120), widening factor default 1.2 with sensitivities (L-33, decided).
