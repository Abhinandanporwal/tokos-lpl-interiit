# AR-SARV for crypto against the current crypto model (19 Nov 2026)

**Verdict in one paragraph.** The paper's models (AR-SARV and SR-SARV, Koch, Jeleskovic and Younas 2024) were implemented for the crypto class only and run in the paper's own design (parameters re-estimated every day, expanding and rolling windows, AR(1) mean, MAE / MSE / QL losses, Diebold-Mariano tests) against the current crypto model (GARCH-t). In that raw test AR-SARV **with the paper's normal constants** edges GARCH-t a little (MSE better by 2.7%, significant in expanding windows; quasi-likelihood better by 2%, significant at 5% in one of four cases). **That edge is a difference in forecast level, not in timing:** GARCH-t over-forecasts crypto variance by 16% to 33% in the test period against -5% to +10% for AR-SARV with normal constants, and once every model's forecasts are scaled to the realised level the gains shrink to 1% or less and only 1 of 16 comparisons stays significant (about 0.4 expected by chance). The Student-t version of AR-SARV and SR-SARV are no better, and the t version with the state uncertainty added is significantly worse. As a crypto path generator AR-SARV is **not better**: it matches the same number of real statistics (0 to 1 of 8 outside the simulated range for all models), understates the yearly swing as much as GARCH-t does, and reproduces volatility clustering worse (0.03 against the real 0.09; GARCH-t 0.09). Its one advantage is smaller extreme tails, which the shipped generator already limits. **Recommendation: keep GARCH-t for crypto.** AR-SARV was not integrated into the shipped generator.

A separate finding about the shipped crypto model, not about AR-SARV, is in section 5.

Tables: `AR_SARV_CRYPTO_RESULTS.md` (generated). Code: `sarv.py` (AR-SARV and SR-SARV, 8 tests in `test_sarv.py`), `run_sarv_crypto.py`, `build_sarv_crypto_report.py`. Data: Bitcoin daily, the class's fund, 2,504 trading days (2016-11 to 2026-10).

## 1. What was implemented
- **AR-SARV:** the volatility follows an AR(1) with its own noise; a Kalman filter extracts it from absolute returns; least squares (paper eq. 15 to 20), Nelder-Mead from three starts. Variants: **normal constants** (the paper: `E|z| = 0.798`), **Student-t constants** (`E|z|` of the unit-variance t with the GARCH-t fit's degrees of freedom), and the t version forecasting `s^2 + P` (adds the state's uncertainty).
- **SR-SARV:** the same idea for the variance (state noise proportional to `sqrt(h)`), observed through `e^2`, normal moments as in the paper.
- **Current model:** GARCH(1,1) with Student-t shocks, refitted by the lab's own fitter each day.
- **Test design (the paper's):** daily re-estimation, expanding window and rolling window of 800 observations, AR(1) mean equation by OLS refitted each day, losses MAE, MSE and QL (centred form; same Diebold-Mariano ranking as the paper's) against `e^2`, Newey-West standard errors (21 lags), the last 1,004 days and, separately, the last 501 (the paper's 20% share).

## 2. Departures from the paper and what was not done
- **Not implemented: the paper's Markov-switching GARCH benchmark** (it compares SARV with that; here the benchmark is our own GARCH-t, the thing the team asked about).
- Only least squares (no weighted least squares: the paper itself reports instability, and an earlier replication on Bitcoin in another working session found it hitting parameter bounds).
- Different data and period (the paper's Bitcoin ends in June 2019; ours is 2016 to 2026), and a different test split (their 1,787 in-sample days, ours about 1,500 to 2,500 depending on the day).
- The variance model's shocks in the generator are Student-t (nu 3.59) for every model; the paper's SARV has no shock distribution.
All choices are logged as L-56 (lab list) and RE-137 (engine list).

## 3. Results in short (tables in `AR_SARV_CRYPTO_RESULTS.md`)
**A. Forecasts, last 1,004 days, expanding window.** Gain over GARCH-t (positive = better), Diebold-Mariano t in brackets:

| Model | MAE | MSE | QL | Bias of forecast level |
|---|---|---|---|---|
| GARCH-t (current) | | | | +26% |
| AR-SARV, normal constants | +9.0% (+7.6) | +2.7% (+3.3) | +1.9% (+2.0, p 0.044) | +6% |
| AR-SARV, t constants | -10.0% (-7.8) | -2.5% (-2.2) | -0.7% (-0.9) | +47% |
| AR-SARV, t constants, s^2 + P | -21.5% (-14.5) | -7.2% (-4.6) | -3.8% (-3.6) | +69% |
| SR-SARV | -17.3% (-9.6) | -2.7% (-1.6) | -4.1% (-3.1) | +61% |

Rolling window: AR-SARV (normal) QL +0.8% (t 0.7, not significant), MAE still better; the others tie. The last 501 days give the same picture (AR-SARV normal QL +2.1%, t 1.4, not significant). **After the level correction** (every model's forecasts scaled to the realised mean, a look-ahead used only as a diagnostic): gains between -0.1% and +1.4%, 1 of 16 comparisons significant, and the log-forecasts of all models correlate 0.86 to 0.97 with GARCH-t's: they track volatility in the same way.

**B. As a generator, 10-year histories, 1,500 paths** (real decade: swing of nine yearly windows 99.5%, worst year -186% log, excess kurtosis 9.9, clustering of squares 0.09):

| Model | Statistics outside the range (of 8) | Yearly swing: median / percentile of the real | Worst year percentile | Clustering of squares | Largest simulated year |
|---|---|---|---|---|---|
| GARCH-t, daily model alone | 0 | 57% / 94th | 4th | 0.09 | +31,682,809% |
| AR-SARV t, variance targeted | 0 | 63% / 96th | 4th | 0.03 | +83,725% |
| AR-SARV t, raw | 0 | 67% / 93rd | 5th | 0.03 | +118,549% |
| SR-SARV | 1 | 63% / 97th | 2nd | 0.01 | +31,480% |
| GARCH-t as shipped (caps, ceiling, yearly adjustment) | n/a | 91% / 61st | 22nd | n/a | +14,357% |

All daily models understate the real decade's yearly swing (the real decade is at the 93rd to 97th percentile) and its worst year (2nd to 5th). Only the shipped generator's yearly adjustment (RE-132) brings them into range. AR-SARV's tails are far lighter than the uncapped GARCH-t's, but that is the effect the shipped caps and variance ceiling already remove.

## 4. Why it comes out this way
- The paper's finding (SARV beats GARCH-type models on Bitcoin) is reproduced only in the raw loss comparison with the paper's constants, and there it is small. The level-correction shows it comes from AR-SARV forecasting a lower variance level in a period that turned out calmer than the fit period; GARCH-t, fitted on a volatile history, over-forecast.
- Weak volatility clustering in AR-SARV paths (0.03 against 0.09 real) is the same weakness as in the all-class test: the Kalman filter on absolute returns carries persistence less well than a GARCH likelihood.
- With 2,500 days and a heavy-tailed series (nu 3.6) differences of 1% to 2% in QL are within what chance gives.

## 5. A finding about the shipped crypto model (not about AR-SARV)
The shipped generator raises crypto's yearly swing to 99.5% (log) through the yearly adjustment (RE-132, target = the swing of nine real yearly windows). Over a 34-year retirement horizon with the 0% compound anchor (RE-36), this gives:

| Model | Arithmetic mean year | Median wealth multiple | 95th percentile | **Mean** wealth multiple |
|---|---|---|---|---|
| GARCH-t, daily model alone | +36% | 1.04 | 592 | 1,038 |
| AR-SARV t, variance targeted | +26% | 1.01 | 721 | 340 |
| SR-SARV | +24% | 0.93 | 676 | 287 |
| **GARCH-t as shipped** | **+80%** | 1.32 | 17,278 | **512,433** |

A compound return of 0% with a yearly log swing of 1.0 has an arithmetic mean year of +65% to +80%, and over 34 years the mean wealth is dominated by a few paths. The retirement engine's summary reports the average over paths next to the median and the 10th and 90th percentiles, so **any portfolio with crypto will show a meaningless average**. The median and percentiles stay interpretable. This follows from my own RE-132 assumption (the 99.5% target rests on nine yearly points including the 2017 rise), not from the choice of model. Options are in `SUGGESTIONS.md` item 9.

## 6. Limits
One decade of one series (Bitcoin), 2,504 trading-day returns with weekends folded into Mondays; the same days fit and test the generators (lab L-28), the forecast test is out of sample. Not tested: the paper's Markov-switching benchmark, weighted least squares, AR-SARV with leverage or jumps, AR-SARV integrated into the shipped generator with the same caps, ceiling and adjustment, a different test period. A negative result here is evidence against switching, not proof that GARCH-t is right for crypto: crypto's average (RE-36: 0%; ten-year window +50% real; open item O-16) matters far more than the volatility model.

## 7. Reproduce
```
python -B -m unittest discover -s price_model_lab -p "test_sarv.py"
python -I price_model_lab/run_sarv_crypto.py --part forecast  --data path/to/ASSET_DATA_V2     # 2,008 daily refits, about 10 minutes on 16 cores
python -I price_model_lab/run_sarv_crypto.py --part generator --data path/to/ASSET_DATA_V2
python -I price_model_lab/build_sarv_crypto_report.py --data path/to/ASSET_DATA_V2
```
