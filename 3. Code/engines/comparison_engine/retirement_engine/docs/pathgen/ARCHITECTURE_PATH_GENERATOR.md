# ARCHITECTURE: how the monthly path generator works

 keeps 's daily core and adds a monthly layer on top. The daily models, the copula, the caps on daily shocks and the variance ceiling are explained in `docs/v1/ARCHITECTURE.md` (sections 4.1 to 4.4a); this file covers what is new. Code: `retirement/path_generator.py`.

## 1. The picture
```
daily shocks of 11 classes ( core: copula + t shocks + GJR/GARCH/EGARCH, daily cap 10 sd, variance ceiling)
        |  sum every 21 days                                     12 months = one 252-day block
        v
monthly fast shocks (12 x paths x 11)
        |  x M          monthly re-colouring: correlation toward the real 21-day one, cash and crypto swing to the real one
        |  + slow       slow persistent component for bonds, TIPS, cash, crypto (own random streams)
        |  clip         each month at 1.5 x the largest real 21-day move of the class
        |  scale        each 12-month block at 5 yearly standard deviations
        v
monthly real return of a class = exp(shock + ln(1 + RE-36 average) / 12) - 1      12 months compound to the yearly average
```
Why a monthly layer and not just "sum the  yearly numbers into months": 's yearly adjustment multiplies each year's shock to reach a yearly swing. At the monthly scale the real data say something different (measured on 119 blocks of 21 days): the monthly swing is already right for every class except cash (2.2 times the model) and crypto (1.28 times); bonds and TIPS have no month-to-month persistence even though their yearly swing is larger; cash is almost perfectly persistent. Scaling each month would make the months wrong. So  fixes the monthly scale first, then reaches 's yearly targets with slow components that barely touch the monthly swing.

## 2. The horizon and the calendar
`horizon_months`: month 1 is the month after the valuation date, the last month is December of the year the primary person reaches last_age. The first month's calendar position goes into the set (`first_month`); `month_labels` turns it into `'2026-12', '2027-01',...`. Randomness is consumed in blocks of 12 months (one 252-day year of daily draws), so a horizon that ends mid-year simply uses part of the last block, and a longer horizon extends a path without changing its early months (tested).

## 3. The monthly adjustment (`config/monthly_adjustment.json`, built by `tools/build_monthly_adjustment.py`)
- **Re-colouring map M.** Same mathematics as 's yearly map (the least-distortion linear map between two covariances), now on the monthly shocks: from the daily model's monthly covariance (pilot of 2,000 paths x 10 years) to a target made of a target swing per class and a target correlation half-way (weight 0.5) between the model's own and the real 21-day correlation. The target swing is the model's own, except where the real 21-day swing is more than 15% higher (cash, crypto). It uses no random numbers.
- **Slow components.** For bonds, TIPS, cash and crypto: `x_t = rho x_t-1 + e_t`, rho 0.95 (cash 0.96). Their variance is solved so that the YEARLY swing equals 's target: yearly variance = (daily model's yearly-to-monthly variance ratio) x 12 x (monthly variance - slow variance) + slow variance x g(rho), with g(rho) = 12 + 2 sum (12 - k) rho^k. At most 90% of a class's monthly variance can be slow (cash: 90%, bonds: 8%, TIPS 6%, crypto 7%). The slow innovations are correlated like the daily shocks of those classes, start from the stationary distribution, and come from their own random streams (spawn key 3), so they never move the daily draws or the classes without one (tested).
- **Caps.** Each month's shock is clipped at 1.5 times the largest real 21-day move of its class (US large cap 52% log, crypto 139%); each 12-month block is scaled back as a whole if its sum exceeds 5 yearly standard deviations. A uniform 5-monthly-standard-deviation cap was tried first and removed 6% of the swing of US shares, because monthly sums of volatility-clustered daily shocks have kurtosis 38; the data-based cap removes at most 1.6%.

## 4. Return, inflation and the derived classes
- Monthly real return: `exp(month's zero-mean log shock + ln(1 + RE-36 average) / 12) - 1`. Zero volatility reproduces the fixed-rate model exactly: 12 months compound to RE-36 (tested to 12 decimals).
- `individual_stock` copies the `us_large_cap` shocks, `bank_deposit_cd` the cash shocks (each with its own average). Annuity is not generated.
- Inflation (RE-141): a monthly FORECAST of US CPI inflation, not Path A cut into 12 slices. A slow mean-reverting trend plus a fast AR(1) are fitted by Kalman-filter maximum likelihood on seasonally adjusted monthly CPI-U (1947 to September 2026, our own data); the filtered state at the last observation starts the forecast, which settles at 2.40% a year (the Trustees' figure Path A uses) with the slow persistence 0.67 a year (Path A: 0.65). So the average line stays close to Path A (year 1 3.68% against 3.39%, equal from year 15) but is monthly and starts from all the monthly data. The seasonal pattern of the not-adjusted CPI (about +2 to +3 points annualised in January to April, -3.5 in November and December, net zero over a year) is added by default. It is one line, the same in every path, looked up by calendar month from the final path file `config/inflation_monthly_path.csv` (December 2026 to December 2100, monthly rates and price level; the fitted model's forecast written out by `tools/export_monthly_inflation_path.py`; hash-checked after line-ending normalisation); `inflation_case = path_a` gives Path A as 12 equal monthly rates; a client's own constant rate overrides both as in the engine. Method and back-test: `docs/INFLATION_MONTHLY_STUDY.md`, `docs/INFLATION_FORECAST_BACKTEST.md`.
- Single stocks (Method B, monthly): `r = r_market + (beta - 1)(r_market - r_cash) + shock`, `shock = yearly shock size x 1.2 / sqrt(12)` per month, seeded per (seed, path, ticker); a monthly shock never reaches the -99% floor in practice, which removes the yearly form's floor problem.

## 5. What did not change (and is tested the same way)
Determinism, path-count independence, portfolio independence (two portfolios share identical class paths), the contract check, derived classes, settings validation, the fees flag, the 74-year inflation limit and the client-rate override.

## 6. What the design cannot do
| Limit | Cause |
|---|---|
| Equities' real month-to-month autocorrelation (-0.15 to -0.30 on this decade) is absent | the daily models have no mean reversion; only cash (and the slow parts) are persistent |
| Cash persistence 0.86 against 0.96 real; cash yearly swing 1.7% against the 2.0% target | the fast part keeps 10% of cash's variance; the slow share is capped at 90% |
| Crypto's monthly tail is set by the cap (best month +302%), not by the model | the t shocks (nu 3.6) have no upper limit; the cap is 1.5 x the largest real 21-day move |
| No crisis tightening of correlation; paths start at long-run volatility | one constant correlation;  limits 4 and 5 |
| The slow components are a device | only the bond swing has an independent check (8.7% over 152 years) |
| The engine does not read monthly sets yet | by decision: the owner will change the engine |

**30 Nov 2026 (retirement_engine, RE-168):** the average in the monthly formula is now the `equilibrium` table by default (cash + beta x the US market premium measured on these paths, `retirement/equilibrium.py`); RE-36 stays selectable as `return_table = "borrowed_long_run"`.
