# PARAMETERS: every number the path generator uses

Generated from `config/calibration.json` (sha256 `6e2488a63bd9...`), `config/fixed_rates.json` and `retirement/path_generator.py` by the script described in HOW_TO_USE.md section 6. All values are frozen measurements of one decade (2016-11-11 to 2026-10-30, 2504 days, one fund per class), not forecasts. Daily model fitted on nominal returns; the generator centres them and sets the average from RE-36.

## 1. Settings you can change at run time (`settings={...}` or the command-line flags)

| Setting | Default | Meaning |
|---|---|---|
| `copula` | `gaussian` | How the 11 classes' daily shocks are joined. `t` adds joint tail dependence |
| `copula_df` | 8.0 | Degrees of freedom when `copula` is `t` (lower = heavier joint tails) |
| `volatility_scale` | 1.0 | Multiplies every daily shock. 0 reproduces the fixed-rate model exactly (a test) |
| `widen` | 1.2 | Single-stock yearly shock size multiplier (L-33). Sensitivities: 1.0, 1.5 |
| `return_table` | `borrowed_long_run` | Which average table: RE-36 values, or `ten_year_window` (each class's own decade) |
| `inflation_case` | `default` | `default` (= `monthly_forecast`) the monthly US inflation forecast of  (RE-141); `path_a` the annual Path A as 12 equal monthly rates; or a constant comparison case in `config/inflation.json` |
| `inflation_seasonality` | True | add the seasonal pattern of the not-adjusted CPI to the monthly forecast (net zero over a year); False = seasonally adjusted |
| `stock_layer` | True | Produce per-stock paths for single-stock holdings (separate output) |
| `shock_cap` | 10.0 | Cap on each daily standardised shock, in standard deviations (RE-131); `None` = no cap |
| `monthly_cap_factor` | 1.5 | Cap on each month's shock: this multiple of the largest real 21-day move of the class (RE-140); `None` = no cap |
| `yearly_cap_sd` | 5.0 | Cap on each 12-month block's summed shock, in yearly standard deviations (RE-131, RE-140); `None` = no cap |
| `variance_ceiling` | True | Cap each class's conditional variance at 1.5 times the largest value fitted on the real decade (RE-134); False = no ceiling |
| `monthly_adjustment` | True | Apply the monthly correlation / swing map (section 6, RE-140); False = the daily model's own monthly behaviour |
| `slow_component` | True | Add the slow persistent components of bonds, TIPS, cash and crypto (section 6); needs `monthly_adjustment` |
| `dependence_weight` | 0.5 | How far the correlation target moves from the daily model's own (0) to the real 21-day correlation (1) |
| `paths`, `seed`, `last_age`, `start_age` | 200, 1, 100, from persona | Number of paths, random seed, last age simulated, optional start-age override ( horizon: from the month after the valuation date to December of the year last_age is reached) |

Fixed in code: 252 trading days per year = 12 months of 21; market class for Method B `us_total_mid_small`; cash class `cash_and_t_bills`; derived classes `individual_stock` follows `us_large_cap`, `bank_deposit_cd` follows `cash_and_t_bills` (own average, same shocks); `annuity` is not generated (contract terms).

## 2. Yearly real average per class (RE-36, borrowed, not confirmed)

| Class | Compound yearly real average |
|---|---|
| us_large_cap | 6.92% |
| us_growth_nasdaq | 6.92% |
| us_total_mid_small | 6.92% |
| international_equity | 6.92% |
| individual_stock | 6.92% |
| real_estate_listed | 6.92% |
| bonds_nominal | 2.44% |
| tips | 2.63% |
| cash_and_t_bills | 1.96% |
| bank_deposit_cd | 1.96% |
| balanced_target_date | 5.13% |
| gold_and_commodities | 0.00% |
| crypto | 0.00% |

Excluded wealth class: `cash_and_t_bills`. Income yield: {}.

## 3. Daily model per class (frozen)

`alpha` reaction to yesterday's shock; `gamma` extra reaction to a negative shock (GJR leverage, EGARCH asymmetry); `beta` persistence; `nu` Student-t degrees of freedom of the standardised shock; `long_run variance` is the level volatility returns to (daily variance for GARCH and GJR; log variance for EGARCH); `shift` is the pilot-simulation constant correction of the corrected EGARCH (zero for the others); `yearly sd` = daily sd x sqrt(252).

| Class | Fund | Model | alpha | gamma | beta | nu | long-run variance | shift | daily sd | yearly sd |
|---|---|---|---|---|---|---|---|---|---|---|
| us_large_cap | VOO | gjr | 0.0043 | 0.2474 | 0.8536 | 5.85 | 1.297e-04 | 0.0000 | 1.139% | 18.1% |
| us_growth_nasdaq | QQQ | gjr | 0.0137 | 0.1894 | 0.8742 | 6.26 | 2.040e-04 | 0.0000 | 1.428% | 22.7% |
| us_total_mid_small | VTI | gjr | 0.0043 | 0.2431 | 0.8557 | 6.20 | 1.338e-04 | 0.0000 | 1.157% | 18.4% |
| international_equity | VXUS | gjr | 0.0197 | 0.1499 | 0.8846 | 6.86 | 1.164e-04 | 0.0000 | 1.079% | 17.1% |
| balanced_target_date | VBIAX | gjr | 0.0209 | 0.1837 | 0.8745 | 6.38 | 5.055e-05 | 0.0000 | 0.711% | 11.3% |
| bonds_nominal | BND | egarch_c | 0.1969 | -0.0246 | 0.9888 | 8.53 | -1.131e+01 | -0.0045 | 0.351% | 5.6% |
| tips | TIP | gjr | 0.0834 | 0.0375 | 0.8794 | 8.20 | 1.301e-05 | 0.0000 | 0.361% | 5.7% |
| cash_and_t_bills | BIL | garch | 0.0148 | - | 0.9796 | 10.56 | 2.543e-08 | 0.0000 | 0.016% | 0.3% |
| real_estate_listed | VNQ | gjr | 0.0310 | 0.1118 | 0.8966 | 7.12 | 1.727e-04 | 0.0000 | 1.314% | 20.9% |
| gold_and_commodities | GLD | gjr | 0.0766 | -0.0495 | 0.9388 | 6.10 | 1.089e-04 | 0.0000 | 1.043% | 16.6% |
| crypto | BTC | garch | 0.0798 | - | 0.8990 | 3.59 | 1.766e-03 | 0.0000 | 4.203% | 66.7% |

## 4. Correlation matrix of the standardised daily shocks (11 x 11)

| |us_large_cap|us_growth_nasdaq|us_total_mid_small|international_equity|balanced_target_date|bonds_nominal|tips|cash_and_t_bills|real_estate_listed|gold_and_commodities|crypto|
|---|---|---|---|---|---|---|---|---|---|---|---|
| us_large_cap |1.00|0.91|0.99|0.79|0.97|0.05|0.07|0.01|0.54|0.11|0.24|
| us_growth_nasdaq |0.91|1.00|0.90|0.71|0.88|0.08|0.07|-0.00|0.39|0.10|0.24|
| us_total_mid_small |0.99|0.90|1.00|0.80|0.98|0.05|0.07|0.01|0.56|0.11|0.25|
| international_equity |0.79|0.71|0.80|1.00|0.80|0.10|0.13|0.01|0.49|0.27|0.23|
| balanced_target_date |0.97|0.88|0.98|0.80|1.00|0.22|0.22|0.01|0.60|0.17|0.25|
| bonds_nominal |0.05|0.08|0.05|0.10|0.22|1.00|0.81|0.02|0.29|0.37|0.07|
| tips |0.07|0.07|0.07|0.13|0.22|0.81|1.00|-0.01|0.27|0.41|0.06|
| cash_and_t_bills |0.01|-0.00|0.01|0.01|0.01|0.02|-0.01|1.00|0.01|0.03|-0.00|
| real_estate_listed |0.54|0.39|0.56|0.49|0.60|0.29|0.27|0.01|1.00|0.16|0.15|
| gold_and_commodities |0.11|0.10|0.11|0.27|0.17|0.37|0.41|0.03|0.16|1.00|0.12|
| crypto |0.24|0.24|0.25|0.23|0.25|0.07|0.06|-0.00|0.15|0.12|1.00|

`config/calibration_corr21.json` is the alternative with the correlation taken from 21-day sums (RE-130).

## 5. Single-stock layer (Method B)

`r_stock = r_market + (beta - 1)(r_market - r_cash) + shock`; shock normal, MONTHLY size = the stock's measured yearly size x `widen` / sqrt(12), seeded per (seed, path, ticker), capped at -99%.

Table: 481 tickers in `config/calibration.json` -> `single_stock.table` as `ticker: [beta, shock_vol_yearly]`. A ticker outside the table uses the all-stock medians `{"beta": 0.9587, "shock_vol_yearly": 0.2545, "note": "all-stock medians for a ticker outside the table (open decision L-26)"}` and the run says so (L-26 open).

## 6. Yearly targets and variance ceilings (`config/yearly_adjustment.json`, inherited from: RE-132, RE-134)

Target yearly swing per class (the real nine-window swing replaces the model's own only where it exceeds the daily-implied swing by more than 15%), sha256 `72bfe851638f...`, built for calibration `6e2488a63bd9...`:

| Class | Model yearly sd | Real nine-window sd | Real / daily-implied | Target sd | Raised | Variance ceiling (x long-run, RE-134) |
|---|---|---|---|---|---|---|
| us_large_cap | 16.5% | 12.7% | 0.70 | 16.5% |  | 85.7 |
| us_growth_nasdaq | 21.8% | 20.4% | 0.90 | 21.8% |  | 45.2 |
| us_total_mid_small | 16.9% | 13.8% | 0.75 | 16.9% |  | 80.3 |
| international_equity | 17.1% | 14.1% | 0.82 | 17.1% |  | 68.4 |
| balanced_target_date | 10.4% | 10.5% | 0.93 | 10.4% |  | 69.7 |
| bonds_nominal | 5.6% | 7.2% | 1.30 | 7.2% | yes | 42.8 |
| tips | 5.7% | 7.0% | 1.22 | 7.0% | yes | 40.9 |
| cash_and_t_bills | 0.2% | 2.0% | 7.85 | 2.0% | yes | 2.6 |
| real_estate_listed | 20.4% | 16.0% | 0.77 | 20.4% |  | 71.4 |
| gold_and_commodities | 16.1% | 17.4% | 1.05 | 16.1% |  | 12.6 |
| crypto | 60.0% | 99.5% | 1.49 | 99.5% | yes | 16.3 |

The file also holds the daily model's yearly covariance (pilot of 2000 paths x 10 years) and the real 21-day correlation matrix (119 blocks). Target correlation = `dependence_weight` x real 21-day + (1 - weight) x the model's own. Caps (RE-131) and this adjustment are assumptions of the 19 Nov audit, not fits.

## 7. Monthly adjustment and slow components (`config/monthly_adjustment.json`,, RE-140)

Per class: the daily model's monthly swing, the real 21-day swing, the monthly swing aimed at (the real one only where it exceeds the model's by more than 15%), the share of the monthly variance that is slow, its memory, the predicted yearly swing and 's yearly target, and the monthly cap (1.5 x the largest real 21-day move). sha256 `1f12f7f53546...`.

| Class | Model monthly sd | Real 21-day sd | Target monthly sd | Slow share of variance | Memory (rho) | Predicted yearly sd | Yearly target | Monthly cap (log) |
|---|---|---|---|---|---|---|---|---|
| us_large_cap | 4.87% | 5.02% | 4.87% | 0% | - | 17.0% | 16.5% | 0.522 |
| us_growth_nasdaq | 6.28% | 5.85% | 6.28% | 0% | - | 22.0% | 21.8% | 0.450 |
| us_total_mid_small | 4.98% | 5.29% | 4.98% | 0% | - | 17.4% | 16.9% | 0.561 |
| international_equity | 4.87% | 5.38% | 4.87% | 0% | - | 17.2% | 17.1% | 0.594 |
| balanced_target_date | 3.05% | 3.48% | 3.05% | 0% | - | 10.6% | 10.4% | 0.351 |
| bonds_nominal | 1.61% | 1.66% | 1.61% | 8% | 0.95 | 7.2% | 7.2% | 0.121 |
| tips | 1.64% | 1.80% | 1.64% | 6% | 0.95 | 7.0% | 7.0% | 0.154 |
| cash_and_t_bills | 0.07% | 0.16% | 0.16% | 90% | 0.96 | 1.7% | 2.0% | 0.004 |
| real_estate_listed | 5.91% | 6.48% | 5.91% | 0% | - | 20.8% | 20.4% | 0.691 |
| gold_and_commodities | 4.67% | 4.76% | 4.67% | 0% | - | 16.0% | 16.1% | 0.211 |
| crypto | 17.66% | 22.59% | 22.59% | 7% | 0.95 | 99.5% | 99.5% | 1.392 |

Slow components for bonds_nominal, tips, cash_and_t_bills, crypto; their innovations are correlated like the daily shocks of those classes. The monthly correlation target is `dependence_weight` x the real 21-day correlation + (1 - weight) x the model's own.

## 8. Where each number comes from

- Daily model parameters, correlation, single-stock table: `price_model_lab` fits on `inputs/ASSET_DATA` (not shipped), frozen by `tools/build_calibration.py`.
- Yearly targets, variance ceilings and the 21-day correlation: `config/yearly_adjustment.json`, inherited from  (built by 's `tools/build_yearly_adjustment.py`); monthly targets and slow components: `tools/build_monthly_adjustment.py` from the same data.
- Averages: RE-36 (`config/fixed_rates.json`). Inflation: `config/inflation.json` -> `inputs/INFLATION_PATH_2026-11-16/inflation_path_A_2027_2100.csv`.
- Full list of parameters the lab needed and fitted per method: `price_model_lab/PARAMETERS_REQUIRED.md`, `price_model_lab/PARAMETERS_FITTED.md`; per-class methods: `docs/ASSET_CLASS_METHODS_AND_PARAMETERS.md`.
