# Path generator V2 (monthly): validation against the real decade

1000 simulated paths x 30 years of months (seed 20261120) from `retirement/path_generator.py`, calibration sha256 6e2488a63bd9..., monthly adjustment sha256 1f12f7f53546.... Real data: `ASSET_DATA_V2`, daily, one fund per class, 2016-11 to 2026-10, aggregated to non-overlapping 21-day blocks (119) and nine 252-day windows. 'Daily model alone' = the same daily models before the monthly adjustment and slow components. Not a forecast.

## A. Monthly swing (standard deviation of monthly log returns)

| Class | Real 21-day | Daily model alone | V2 | V2 / real |
|---|---|---|---|---|
| us_large_cap | 5.02% | 4.80% | 4.71% | 0.94 |
| us_growth_nasdaq | 5.85% | 6.17% | 6.03% | 1.03 |
| us_total_mid_small | 5.29% | 4.91% | 4.83% | 0.91 |
| international_equity | 5.38% | 4.85% | 4.80% | 0.89 |
| balanced_target_date | 3.48% | 2.98% | 2.96% | 0.85 |
| bonds_nominal | 1.66% | 1.60% | 1.60% | 0.96 |
| tips | 1.80% | 1.62% | 1.62% | 0.90 |
| cash_and_t_bills | 0.16% | 0.07% | 0.16% | 1.00 |
| real_estate_listed | 6.48% | 5.93% | 5.88% | 0.91 |
| gold_and_commodities | 4.76% | 4.66% | 4.59% | 0.97 |
| crypto | 22.59% | 17.66% | 22.36% | 0.99 |

## B. Yearly swing from the aggregated months (log), and where the real decade sits

Targets are V1's yearly targets (RE-132). Percentile = share of simulated nine-year histories whose sample swing is below the real decade's (5% to 95% is fine); worst year = lowest yearly log return below its own average.

| Class | Real 9 windows | Yearly target | Daily model alone | V2 | Percentile of the real swing | Percentile of the real worst year |
|---|---|---|---|---|---|---|
| us_large_cap | 12.7% | 16.5% | 16.6% | 16.0% | 38% | 36% |
| us_growth_nasdaq | 20.4% | 21.7% | 21.5% | 20.7% | 61% | 18% |
| us_total_mid_small | 13.8% | 16.9% | 17.0% | 16.5% | 44% | 33% |
| international_equity | 14.1% | 17.1% | 17.0% | 16.4% | 42% | 38% |
| balanced_target_date | 10.5% | 10.4% | 10.3% | 10.1% | 68% | 15% |
| bonds_nominal | 7.3% | 7.3% | 5.6% | 7.2% | 68% | 9% |
| tips | 7.0% | 7.0% | 5.6% | 7.0% | 66% | 6% |
| cash_and_t_bills | 2.0% | 2.0% | 0.3% | 1.7% | 92% | 28% |
| real_estate_listed | 16.0% | 20.4% | 20.6% | 20.2% | 32% | 55% |
| gold_and_commodities | 17.4% | 16.1% | 16.1% | 15.9% | 74% | 61% |
| crypto | 99.5% | 99.5% | 61.3% | 99.0% | 67% | 17% |

22 of 22 percentile comparisons inside 5% to 95%.

## C. Correlation of monthly returns

Real = 21-day blocks. Average over all pairs: real 0.48, daily model alone 0.27, V2 0.38.

| Pair | Real 21-day | Daily model alone | V2 |
|---|---|---|---|
| us_large_cap / bonds_nominal | 0.54 | 0.03 | 0.28 |
| us_large_cap / tips | 0.65 | 0.05 | 0.34 |
| us_large_cap / international_equity | 0.89 | 0.70 | 0.80 |
| us_large_cap / real_estate_listed | 0.84 | 0.43 | 0.64 |
| bonds_nominal / tips | 0.88 | 0.74 | 0.81 |
| us_large_cap / gold_and_commodities | 0.23 | 0.08 | 0.16 |
| us_large_cap / crypto | 0.44 | 0.18 | 0.31 |
| bonds_nominal / cash_and_t_bills | 0.08 | 0.02 | 0.02 |

## D. Month-to-month persistence (lag-1 autocorrelation of monthly returns)

| Class | Real 21-day | Daily model alone | V2 |
|---|---|---|---|
| us_large_cap | -0.22 | +0.00 | -0.00 |
| us_growth_nasdaq | -0.15 | +0.00 | -0.00 |
| us_total_mid_small | -0.22 | +0.00 | -0.00 |
| international_equity | -0.17 | +0.00 | -0.00 |
| balanced_target_date | -0.21 | +0.00 | -0.00 |
| bonds_nominal | -0.10 | -0.00 | +0.07 |
| tips | -0.26 | -0.00 | +0.06 |
| cash_and_t_bills | +0.96 | -0.00 | +0.86 |
| real_estate_listed | -0.30 | +0.00 | -0.00 |
| gold_and_commodities | -0.03 | -0.00 | -0.00 |
| crypto | +0.07 | -0.00 | +0.07 |

The real equity classes show negative month-to-month autocorrelation (-0.15 to -0.30 on this decade); the generator has none (about zero). Only cash is modelled as persistent.

## E. Tails (simulated paths, all months and years)

Return = the class's simple monthly or yearly real return.

| Class | Real worst / best 21-day | Simulated worst / best month | Simulated worst / best year | Simulated 99.9th percentile year |
|---|---|---|---|---|
| us_large_cap | -28.5% / +19.7% | -40.3% / +69.5% | -56.7% / +138.7% | +61.0% |
| us_growth_nasdaq | -24.8% / +22.2% | -35.9% / +57.8% | -65.6% / +158.9% | +88.2% |
| us_total_mid_small | -30.4% / +20.6% | -42.6% / +76.2% | -57.3% / +128.9% | +64.8% |
| international_equity | -32.2% / +19.3% | -44.5% / +82.0% | -54.6% / +123.5% | +67.7% |
| balanced_target_date | -20.2% / +14.6% | -29.3% / +42.6% | -40.2% / +84.8% | +40.2% |
| bonds_nominal | -5.1% / +8.5% | -11.2% / +13.1% | -28.7% / +37.9% | +28.7% |
| tips | -8.4% / +11.0% | -14.1% / +16.9% | -27.7% / +43.3% | +28.4% |
| cash_and_t_bills | -0.0% / +0.5% | -0.3% / +0.6% | -3.2% / +7.4% | +7.1% |
| real_estate_listed | -36.6% / +21.6% | -49.6% / +100.6% | -62.3% / +194.7% | +92.8% |
| gold_and_commodities | -12.3% / +14.3% | -19.0% / +23.5% | -56.3% / +128.9% | +111.2% |
| crypto | -48.3% / +163.1% | -75.1% / +302.2% | -99.3% / +12121.9% | +2701.4% |

## What this does not show
- One fund per class, one decade; the generator was fitted on the same days it is compared with (lab L-28).
- Month-to-month mean reversion of equities and any crisis tightening of correlation are not modelled; paths start at long-run volatility.
