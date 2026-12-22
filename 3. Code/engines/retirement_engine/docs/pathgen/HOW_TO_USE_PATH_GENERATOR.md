# HOW TO USE: path generator  (monthly)

Run everything from this folder (`path_generator/`). Needs Python, numpy, scipy (`DEPENDENCIES.md`).

## 1. One-minute start (command line)
```
python -I tools/generate_paths.py test_cases/case_1_single_retiree --paths 200 --seed 1 --last-age 100
```
Writes `generated_paths/case_1_single_retiree/` with `scenario_set_monthly.json` (the set), `scenario_set_monthly.npz` (the same numbers as arrays) and `holding_paths.json` (monthly paths of single-stock holdings). 200 paths for 22 years (265 months) take about 1.5 seconds on a laptop-class machine.

| Flag | Default | Meaning |
|---|---|---|
| `case` | required | folder holding `ci.json` (the portfolio) and `persona.json` |
| `--paths` | 200 | number of paths |
| `--seed` | 1 | random seed (same seed, same set) |
| `--last-age` | 100 | the age to simulate to |
| `--start-age` | from the persona | override: 12 x (last_age - start_age + 1) months, no calendar |
| `--copula` | `gaussian` | `t` for a Student-t copula (joint tail dependence) |
| `--widen` | 1.2 | single-stock yearly shock multiplier (sensitivities 1.0, 1.5) |
| `--out` | `generated_paths/<case>` | output folder |

## 2. The horizon
Month 1 is the month AFTER the valuation date; the last month is December of the year the primary person reaches `last_age`. Valuation 2026-11-07, born 1948, last age 100: December 2026 to December 2048 = 265 months. A December valuation starts in January. The rest of the valuation month is not simulated. `months = 12 (birth_year + last_age - valuation_year) + (12 - valuation_month)`.

## 3. From Python
```python
from retirement import path_generator as G

out = G.generate_for_portfolio(portfolio, persona, last_age=100, paths=200, seed=1)
scen = out["scenario_set"]       # frequency "monthly": class_return[path][month][class], inflation[path][month], first_month {year, month}
out["holding_paths"]             # {holding_id: [[monthly returns] per path]} for single stocks (separate output)
out["horizon"]                   # {"months": 265, "first_month": {"year": 2026, "month": 12},...}
G.month_labels(scen["first_month"], scen["months"])      # ['2026-12', '2027-01',...]
arrays, classes = G.to_arrays(scen)                      # numpy: arrays["class_return"] is paths x months x classes

G.generate_monthly(months=120, paths=500, seed=7)        # no portfolio: all class paths for a number of months
G.horizon_months(None, 100, valuation_date="2026-12-15", birth_year=1960)    # (months, first_month) without a persona
G.generate_monthly(120, 500, 7, settings={"copula": "t", "copula_df": 6})
G.generate_monthly(120, 500, 7, settings={"monthly_adjustment": False})      # the daily model's own monthly behaviour, for comparison
G.generate_monthly(120, 500, 7, settings={"dependence_weight": 1.0})         # correlation fully at the real 21-day level (0 = the model's own)
G.generate_monthly(120, 500, 7, settings={"inflation_case": "path_a"})      # annual Path A as 12 equal monthly rates instead of the monthly forecast
G.generate_monthly(120, 500, 7, settings={"inflation_seasonality": False})  # monthly forecast without the seasonal pattern
G.monthly_inflation_forecast((2027, 1), 24)                                  # the monthly inflation rates alone: (numpy array, notes)
G.check_scenario_set(scen)       # raises ValueError if the set breaks the contract
```
`portfolio` and `persona` are the parsed JSON of `ci.json` and `persona.json` (examples in `test_cases/`). Without a persona give `start_age` or `valuation_date` and `birth_year`.

## 4. The rules for using the paths
1. **Use the same scenario set for every portfolio you compare** (current and proposed). The class paths do not depend on the portfolio, so one seed gives identical paths (RE-16).
2. A longer horizon extends each path without changing its earlier months (also when the horizon is not a whole number of years); a different number of paths does not change path `p`.
3. Returns are REAL (above inflation). Inflation is separate: a monthly FORECAST of US inflation (the same line in every path, with the seasonal pattern; RE-141), looked up by calendar month in `config/inflation_monthly_path.csv` (December 2026 to December 2100; beyond that give a client rate or `inflation_case = path_a`). **Fund expense ratios are yearly: subtract ratio / 12 each month** unless `fees_already_in_returns`.
4. The output is **not a forecast**: averages are the borrowed RE-36 values, swings are one decade's. Read the limits in `README.md` and `docs/GENERATOR_VALIDATION.md`.
5. A few hundred paths give the median and spread; use 2,000 or more for tail statistics.

## 5. Output format (scenario set, monthly only)
```
{"model": "path_generator", "frequency": "monthly", "paths": P, "months": N, "seed": S, "first_month": {"year": 2026, "month": 12},
 "class_return": [P][N]{class: real return of the month},      # 13 classes: 11 simulated + 2 derived
 "inflation": [P][N]   (monthly rates of the inflation forecast, with seasonality; the same in every path),
 "income_yield": {}, "excluded_wealth_class": "cash_and_t_bills", "fees_already_in_returns": false, "notes": [...], "settings": {...}}
```
There are no `years` or yearly arrays: to get a year, compound its 12 months. The notes state the model, calibration hashes, caps, the monthly adjustment and the monthly conventions.

## 6. Tests and rebuilds
```
python -B -m unittest discover -s tests          # 31 monthly tests (about 15 seconds) + the price-data tests
```
| Task | Command | Needs |
|---|---|---|
| Refresh `PARAMETERS.md` | `python -I tools/build_parameters_md.py` | nothing more |
| Write the final monthly inflation path (run after the forecast is rebuilt) | `python -I tools/export_monthly_inflation_path.py` | `config/inflation_monthly_forecast.csv` |
| Rebuild the monthly inflation forecast (e.g. another long-run level; then export the path) | `python -I tools/build_monthly_inflation_forecast.py [--data path/to/ASSET_DATA] [--long-run-pct 2.40] [--backtest]` | the data folder (monthly CPI) |
| Study monthly inflation in our data | `python -I tools/study_monthly_inflation.py [--data path/to/ASSET_DATA]` | the data folder |
| Rebuild the monthly adjustment | `python -I tools/build_monthly_adjustment.py [--data path/to/ASSET_DATA]` | the data folder, the lab, `config/yearly_adjustment.json` |
| Validate against the real decade | `python -I tools/validate_generator.py [--data path/to/ASSET_DATA]` | the data folder |
| Rebuild the frozen daily calibration | `python -I tools/build_calibration.py` | the data folder, the lab (then rebuild `yearly_adjustment.json` with 's tool, then the monthly file) |
