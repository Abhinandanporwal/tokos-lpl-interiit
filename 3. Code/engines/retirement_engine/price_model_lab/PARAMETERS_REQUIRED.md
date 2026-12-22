# Parameters required by the narrowed methods (18 Nov 2026)

For the methods kept in `RETAINED_METHODS.md`. **Fitted values for every retained method and class are in `PARAMETERS_FITTED.md` and `calibration_daily_candidate.json`** (measurements on one decade of daily data from `ASSET_DATA_V2`, nominal, one fund per class; not forecasts). This file says what each parameter is, how it is obtained and how sure we are. Status tags: `measured` from our data; `borrowed` from outside the data (needs your confirmation); `assumed` a choice of mine; `open` undecided.

## A. Per-class volatility and shape (one set per class)

| Method (where used) | Parameter | Meaning | Unit | Obtained by | Status |
|---|---|---|---|---|---|
| **GJR-GARCH-t** (generation: equity-like classes, gold, REIT, balanced) | `alpha` | response of tomorrow's variance to today's squared shock | number, 0 to 0.5 | maximum likelihood on daily log returns | measured |
| | `gamma_leverage` | extra response to a negative shock (a positive shock for gold, where the fit is negative) | number | maximum likelihood | measured |
| | `beta` | persistence of variance | number, below 1 | maximum likelihood | measured |
| | `nu` | Student-t degrees of freedom (tail thickness; lower = fatter) | number, 2.5 to 60 | maximum likelihood | measured |
| | `long_run_daily_variance` | variance the process reverts to (variance targeting) | daily variance | sample variance of the fitted window | measured |
| **EGARCH-t, corrected** (generation: bonds, TIPS) | `alpha`, `gamma_leverage`, `beta`, `nu` | as above, on log variance | numbers | maximum likelihood | measured |
| | `long_run_log_variance` | level of log variance | log daily variance | sample variance, then a **correction constant** found by pilot simulation so the simulated swing matches the sample (L-46) | measured + assumed correction |
| **GARCH(1,1)-t** (generation: cash, crypto; alternative everywhere) | `alpha`, `beta`, `nu`, `long_run_daily_variance` | as above, symmetric | | maximum likelihood | measured |
| GARCH with skewed-t (one-step winner for crypto) | + `lambda_skew` | asymmetry of the shock distribution, -1 to 1 | number | maximum likelihood | measured; not in any generator yet |
| EWMA-t (one-step winner for bonds, TIPS; **not** a generator) | `lambda` (0.94 or 0.97), `nu`, `long_run_daily_variance` | decay of the variance memory; tail thickness | numbers | `lambda` chosen, `nu` by grid | assumed `lambda`, measured `nu` |
| Bootstrap and filtered historical simulation | the past days themselves; mean block length 126 days (bootstrap) | | days | resampling of the fitted window | assumed block length (L-29) |
| Location | `mu` per class | the average return | not fitted here | **RE-36** borrowed real averages, O-16 for gold and crypto; the lab used a running mean only for comparison (L-5) | **borrowed / open** |

Fitted facts worth knowing: persistence (alpha + gamma/2 + beta) is about 0.98 for US shares and 0.93 to 0.99 for the others; Student-t degrees of freedom are about 5 to 6 for US shares, 3 to 4 for crypto and 8 for bonds and TIPS; the leverage term is large and positive for US shares (0.25 for GJR) and slightly negative for gold.

## B. Dependence between classes

| Parameter | Meaning | Unit | Obtained by | Status |
|---|---|---|---|---|
| EWMA decay | memory of the covariance estimate | 0.98 recommended (0.97 to 0.99 all close) | chosen from a daily comparison | assumed (not tuned beyond three values) |
| EWMA seed window | days used to start the recursion | 60 | chosen | assumed |
| Covariance matrix (11 x 11) | today's covariance of daily log returns | daily | EWMA over the sample | measured |
| Correlation matrix of standardised shocks (11 x 11) | constant dependence used in generated paths (Gaussian copula) | -1 to 1 | correlation of GARCH-standardised residuals | measured; average 0.34 real against 0.28 simulated |
| Copula type and tail dependence | how shocks of different classes are linked | Gaussian copula with Student-t margins | chosen | assumed; tail dependence not tested |
| Crisis switch | calm or turbulent covariance | not used (it lost the comparison) | | rejected |

## C. Single stock (Method B, per stock)

| Parameter | Meaning | Unit | Obtained by | Status |
|---|---|---|---|---|
| `beta_i` | sensitivity of stock `i` to the market | number | regression of daily excess returns on the market's (French factors) | measured per stock; median 0.96, middle 80% 0.52 to 1.41 |
| `shock_vol_i` | yearly size of the company-specific shock | share a year | residual standard deviation x sqrt(252); median 25.4%, middle 80% 19.8% to 41.7% | measured per stock |
| EWMA decay of the shock | how fast the company shock size follows recent residuals | 0.97 | chosen | assumed |
| `nu_stock` | Student-t degrees of freedom of the shock | 4 to 5 (4 slightly better with constant variances) | grid | measured, coarse |
| Market variance process | the market's own GARCH-t (`alpha`, `beta`, `nu`, long-run variance) | as in A | maximum likelihood on the French market series | measured |
| `widen` | multiplier on `shock_vol_i` for survivorship | 1.2 default; 1.0 and 1.5 as sensitivities | **your decision, L-33** | decided (default), measured evidence does not support it on next-day density |
| Alpha | excess return of the stock | 0, never simulated | | rule |
| Failure or delisting probability | yearly chance of total loss | % a year | none in our data | **open** |
| Dividend yield and tax character | income part of the return | % and qualified share | `distributions.csv`; character assumed qualified for ordinary stocks, ordinary for REITs | measured yield, assumed character |
| Fallback for under 756 days (13 stocks) | stand-in beta and shock size | all-stock medians (beta 0.96, shock 25.4%) | | **open** (sector table not used, L-26) |
| Seed | shock identical for every portfolio compared | from (run seed, path, year, ticker) | | rule |

## D. Rates, cash and deposits

| Parameter | Meaning | Unit | Obtained by | Status |
|---|---|---|---|---|
| Yield-change process (bill, 10-year, 10-year real) | random walk with GARCH-t swing (`alpha`, `beta`, `nu`, long-run variance of the daily change) | percentage points | maximum likelihood | measured; **only needed if a rate-driven bond or cash model is built** |
| Zero-bound threshold | level below which the rate is treated as pinned | 0.25% | chosen | assumed (L-44); not used by the narrowed methods |
| Cash return | bootstrap of past days (or GARCH-t) | | | measured; known weak fit |
| Deposit rate | random walk on the rate; (asymmetric adjustment speeds `k_up`, `k_down` to the bill rate tested, no gain) | percentage points | regression | measured, weak (148 changes) |
| Duration of a bond fund | sensitivity of the fund to yield changes, if a yield-based bond model is built | years | regression of the fund's return on 10-year yield changes | not built; not needed by the narrowed methods |

## E. Balanced fund
Weight on shares: **0.60** (estimated 0.60 with bonds 0.40 by constrained regression; engine assumption RE-36f confirmed); not needed if the fund's own series is modelled.

## F. Conversion to what the engine reads (Package B)
| Parameter | Meaning | Status |
|---|---|---|
| Yearly real average per class | RE-36 borrowed values (shares 6.92%, bonds 2.44%, TIPS 2.63%, cash 1.96%, balanced 5.13%, gold and crypto 0%) | **borrowed, open** |
| Inflation | the team's fixed Path A (RE-100); nominal-to-real: real = (1 + nominal) / (1 + inflation) - 1 | decided (RE-100); checksum issue open (3.39% against 3.93% start) |
| Daily mean from a yearly real mean | the daily location that makes the compounded real yearly average equal RE-36 under Path A | needs a rule; **decision needed** |
| Compounding | 252 trading days a year (the data's calendar), or weekly or monthly aggregation | assumed; checked at the 21-day level only |
| Burn-in | days discarded so the volatility starts at its long-run level, not today's | assumed (none used in the lab) |

## G. Run controls
Paths (O-12; 200 to 1,500 tested), horizon in years, seed (reproducible, identical for every portfolio compared), block length for the bootstrap (126 days), copula and shock degrees of freedom, fee handling (`fees_already_in_returns`, RE-52), classes to simulate (`PRICE_MODEL_SPEC.md` section 5), `excluded_wealth_class` (cash).

## H. Data sources for every measured parameter
`ASSET_DATA_V2`: fund prices and payments (`PRODUCT_CATALOGUE.csv` and the domain folders), Treasury par and real yield curves and 13-week bill rates (`03`, `04`, `05` `series.csv`), FDIC deposit rates (`05`), French daily factors for the market and risk-free rate (`01` `series.csv`), stock prices and dividends (`01`). Single price and payment source per product; one bad price print dropped (L-36).
