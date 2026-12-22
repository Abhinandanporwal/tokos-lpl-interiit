# DECISIONS: path generator, monthly (19 Nov 2026)

One list of what was decided, by whom, and where it is recorded. Assumptions that are mine and not yet confirmed are in `ASSUMPTIONS.md` (RE-139 to RE-141).

## Decided by the project owner
| # | Decision | Recorded in |
|---|---|---|
| D1 | Monthly output only; the owner will change the engine to read it | `CONTEXT.md` section 2 |
| D2 | Month 1 = the month after the valuation date (December 2026); last month = December of the year the last age is reached | `CONTEXT.md` |
| D3 | New folder `path_generator`;  stays untouched | `README.md` |
| D4 | Single-stock shock monthly = yearly size x widen (1.2) / sqrt(12) | RE-139 |
| D5 | 's yearly adjustments redone "monthly-appropriate" (monthly correlation and swing, slow components for the  yearly targets) | RE-140 |
| D6 | Inflation is a monthly PREDICTION of US inflation, not random and not Path A cut into 12 equal slices | RE-141 |
| D7 | Seasonality in monthly inflation: a setting, default ON | RE-141, `HOW_TO_USE.md` |
| D8 | Inflation independent of asset returns for now | RE-141, RE-126 |
| D9 | Use our own data only; ask before any external data | RE-141 |
| D10 | **The final monthly inflation is the fitted model's path for December 2026 to December 2100, stored as `config/inflation_monthly_path.csv`; the generator reads this file** (the Excel copy is `docs/inflation_monthly_path_2026-12_to_2100-12.xlsx`) | RE-141, `ARCHITECTURE.md` section 4 |

## Made by me, to confirm (details and numbers in `ASSUMPTIONS.md`)
| # | Choice | Sensitivity |
|---|---|---|
| A1 | Long-run inflation 2.40% a year (the Trustees' figure used by Path A) | the data's own mean is 3.60%; `tools/build_monthly_inflation_forecast.py --long-run-pct`, then `tools/export_monthly_inflation_path.py` |
| A2 | CPI-U dynamics applied to a CPI-W long-run level | the two differ by about 0.03 points a year |
| A3 | October 2025 CPI (not collected) interpolated | two monthly changes split equally |
| A4 | Seasonal factors from 2010 to 2026, summing to zero over a year | yearly inflation is the same with or without them |
| A5 | The path covers December 2026 to December 2100 only; a longer or earlier run stops with a message (use a client rate or `inflation_case = path_a`) | |
| A6 | Slow memory 0.95 (cash 0.96), the 15% rule, the data-based monthly cap (1.5x the largest real 21-day move), dependence weight 0.5 | RE-140 |

## What the final inflation is, and is not
It is a point forecast: one line, the same in every simulated path, so no path carries inflation risk. Year 1 is 3.68% (Path A 3.39%), year 5 2.66% (2.58%), equal to Path A's 2.40% from year 15; the price level after 74 years is 6.006 against 5.946 under Path A. Back-test: `docs/INFLATION_FORECAST_BACKTEST.md`; method: `docs/INFLATION_MONTHLY_STUDY.md`.
`settings.inflation_case = "path_a"` (annual Path A as 12 equal monthly rates) and a client's own constant rate remain available.

## Open for the owner
- The engine must read monthly sets and this monthly inflation (it still reads yearly sets).
- Whether to add inflation risk (a stochastic part around this line) and a link between inflation and returns: not built; the study (`docs/INFLATION_MONTHLY_STUDY.md` section 5) describes the option.
- The long-run level (A1) and whether external expectations (surveys) may be used for the first two years: needs approval.
- The engine's inflation-hash check should ignore line endings (proposed, not applied).
