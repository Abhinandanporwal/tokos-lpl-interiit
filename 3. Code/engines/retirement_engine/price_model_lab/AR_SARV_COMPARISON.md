# AR-SARV against the current generator models (19 Nov 2026)

**Verdict in one paragraph.** AR-SARV (Koch, Jeleskovic and Younas 2024, arXiv 2401.03393, after Fleming and Kirby 2003) was implemented and tested on all 11 asset classes. It did **not** beat the current models. As a one-step variance forecaster it is significantly worse on 8 of 11 classes, not distinguishable on 2 or 3, and significantly better on none once its level is calibrated (one class, cash, is marginally better, by 0.7%, in one half of the test period only). As a path generator it fails the lab's check 2 (25 of 89 statistics outside the simulated range against 9 for the current mix) and puts 15 of 22 yearly comparisons inside the 5% to 95% range against 18 for the current mix. Its one real advantage is lighter extreme tails, which the shipped generator already obtains from its caps and variance ceiling (RE-131, RE-134). **It was therefore not integrated into the shipped generator.** It stays in the lab as a tested alternative.

Tables: `AR_SARV_COMPARISON_RESULTS.md` (generated from the CSV files). Code: `sarv.py`, `run_sarv_compare.py`, `build_sarv_report.py`, tests `test_sarv.py` (7). Data: `ASSET_DATA_V2`, daily, one fund per class, 2016-11 to 2026-10 (2,504 days).

## 1. What AR-SARV is
A stochastic autoregressive volatility model. The volatility itself follows an AR(1) with its own random innovation: `sigma_t = m + beta (sigma_t-1 - m) + q u_t-1`. The returns are `sigma_t z_t`. Volatility is not observed, so it is extracted by a Kalman filter from the absolute return `|e_t|` (`E|e_t| = b sigma_t`, with heteroscedastic observation noise). Parameters (m, beta, q) are found by least squares on the one-step prediction errors of `|e_t|` (Nelder-Mead, three starts). The forecast of tomorrow's variance is the square of the filtered one-step volatility. Differences from GARCH: the volatility has noise of its own (GARCH's is a deterministic function of past returns), and it is fitted on absolute returns, not the likelihood.

## 2. What was implemented and where it departs from the paper
| # | Choice | Why / effect |
|---|---|---|
| 1 | Kalman filter and least squares as in the paper's equations 15 to 20, initial values as in the paper | faithful |
| 2 | **Student-t shocks** with the class's own fitted degrees of freedom; `b = E|z|` of the unit-variance t (not the normal's 0.798) | the generator's shocks are t; using the normal constant would bias the volatility level |
| 3 | **Refit every 40 days**, not daily (the paper refits daily) | cost; the paper's design is otherwise kept (expanding window) |
| 4 | **Same location for every method** (the sample mean seen so far) instead of a fitted ARMA | lab rule L-5: only the variance model differs |
| 5 | Least squares only; the paper's weighted least squares not run | an earlier replication on Bitcoin (another working session, not in this folder) found weighted least squares unstable (bounds hit, variance over-forecast 4 to 24 times) |
| 6 | Paper's loss functions (QL, MSE, MAE against e^2) plus a Student-t log score, Diebold-Mariano tests with Newey-West errors (21 lags, lab L-35) | paper's test plus the lab's |
| 7 | **Variants of the variance forecast:** `s^2` (the paper's reading), `s^2 + P` (adds the state uncertainty), and `s^2` rescaled by the in-sample ratio of realised to forecast variance (past data only) | the first showed a positive bias of 13% to 29% on equity classes; the rescaled variant exists to give AR-SARV its best chance. **All three lose** |
| 8 | **Simulation (not in the paper, which has no shock distribution):** sigma floored at 0.05 m (a Gaussian AR(1) can go negative); optional variance targeting (`sarv_vt`: sigma multiplied so that its second moment equals the sample variance, as GARCH's variance targeting does); raw version `sarv_raw` | needed to use it as a generator |
| 9 | Generator test uses the **same** Gaussian copula on each model's own standardised shocks, the **same** t shocks, the same fit days, 1,500 paths x 10 years, the lab's own harness and pass marks (L-30, L-31) | only the volatility model differs |
| 10 | The "current" generator in test B is the lab's daily model mix (GJR-GARCH-t, corrected EGARCH-t for bonds, GARCH-t for cash and crypto), **without** the audit's caps, ceiling and yearly adjustment | it is the like-for-like model comparison; the shipped extras are patches around the GJR model |

## 3. Results (details and per-class tables in `AR_SARV_COMPARISON_RESULTS.md`)
**A. Variance forecasts, 1,004 out-of-sample days (QL loss, lower is better; gain = current minus AR-SARV over current).**

| Class | Current model | QL gain of AR-SARV (calibrated variant) | Diebold-Mariano t |
|---|---|---|---|
| US large cap / total / growth | GJR | -21.9% / -22.9% / -5.5% | -6.3 / -5.1 / -3.5 |
| International, balanced | GJR | -14.8% / -14.9% | -4.6 / -7.2 |
| Bonds | corrected EGARCH-t | -26.9% | -6.3 |
| TIPS, listed real estate | GJR | -8.7% / -18.0% | -4.8 / -3.5 |
| Gold, crypto, cash | GJR, GARCH, GARCH | -1.8% / -0.2% / 0.0% | -1.0 / -0.3 / -0.1 |

Counts over the 11 classes (QL, 5% level): `s^2` variant better 1 / worse 8; `s^2 + P` better 1 / worse 9; calibrated better **0** / worse **8**. In both halves of the out-of-sample period AR-SARV is worse for every class where it is significantly worse. MSE, MAE and the log score agree (worse on 5 to 9 classes, better on at most 1).

**B. As a joint generator (lab checks, 1,500 paths).**

| Generator | Check 1 (largest swing miss) | Check 2 (statistics outside, of 89) | Check 5 |
|---|---|---|---|
| current mix | pass (9%) | **pass (9 = 10%)** | pass |
| AR-SARV, variance targeted | pass (10%) | **FAIL (25 = 28%)** | borderline (0.10) |
| AR-SARV, raw | **FAIL (538%)** | **FAIL (32 = 36%)** | borderline |

Per class (statistics outside of 8): equity classes 0 to 1 for the current mix against 1 to 2 for AR-SARV; real estate 0 against 4; bonds 3 against 5. The clustering of squared returns (real 0.48 for US large cap) is 0.20 in the current model and **0.12** in AR-SARV: it captures volatility clustering worse.

**C. Yearly level (what the engine receives), real nine-year decade against 1,500 simulated histories:** current 18 of 22 comparisons inside 5% to 95%, AR-SARV (variance targeted) 15 of 22. US large cap swing at the 13th percentile for AR-SARV (42nd for current): AR-SARV makes the real decade look relatively calm for equities, bonds at the 97th percentile (swing too small; current 87th), crypto 96th (current 94th). Neither model fixes bonds, TIPS or cash (this is what the audit's yearly adjustment does).

**What AR-SARV does better:** the **tails**. Its volatility cannot feed on itself, so the simulated extreme years are much smaller: crypto's largest simulated year +7,686% against +174,755% for the uncapped GARCH-t model, US large cap +188% against +344%. The shipped generator limits the same effect with its caps and variance ceiling (RE-131, RE-134); its extreme years were measured in a different simulation (1,000 paths x 30 years: US large cap -57% to +164%, crypto's largest year 144 times), so the numbers are not directly comparable. The lighter tails are a real advantage of AR-SARV that the shipped fixes narrow; on their own they do not outweigh worse forecasts and worse daily statistics.

## 4. Why it loses here (hypotheses consistent with the data; none separately tested)
- **Equity-like classes:** GJR's extra reaction to a fall is large (gamma 0.25 for US large cap, 0.15 international, 0.11 listed real estate) and AR-SARV has no asymmetric response; these classes are where it loses most (QL -15% to -23%).
- **Gold, crypto, cash tie.** Gold has no leverage (gamma -0.05), crypto and cash use plain GARCH, so there is nothing for AR-SARV to miss. This fits the leverage explanation.
- **Bonds and TIPS contradict leverage as the only reason:** their leverage is near zero (-0.03 and 0.04) yet AR-SARV loses 27% and 9%. Bond volatility is extremely persistent (EGARCH beta 0.989) and the real squared returns are heavy-tailed (excess kurtosis 36.7), which a least-squares fit on absolute returns tracks poorly. Not tested.
- **A cruder signal in general:** it fits `|e_t|` by least squares, while GARCH uses the full likelihood of the Student-t return. The real squared returns cluster strongly (0.48 for US large cap); AR-SARV paths cluster 0.12, the current model 0.20.
- The paper's data are Bitcoin from 2013 to 2019, a market with high volatility of volatility; Fleming and Kirby (2003) themselves called the gain over GARCH marginal for exchange rates and equity indices.

## 5. Assumptions made (to confirm)
All are recorded as L-55 in `ASSUMPTIONS.md` (lab list) and RE-136 in the engine's `ASSUMPTIONS.md`: refit every 40 days; first out-of-sample day 1,500; Student-t constants; common sample mean; variance floor 0.05 m; the three forecast variants; the current mix of test B without the audit patches. **Not tested:** weighted least squares; a daily refit; a rolling window; an ARMA mean; Gaussian shocks as in the paper; AR-SARV with leverage (a possible extension); a joint model across classes; the shipped generator with AR-SARV plus the same caps, ceiling and adjustment.

## 6. Limits and honest caveats
- One decade, one fund per class, the same days used to fit and check the generator (lab L-28); the forecast test is out of sample, the generator test is not.
- An earlier replication on Bitcoin alone (another working session) found AR-SARV better than GARCH-t on 501 out-of-sample days (Diebold-Mariano p = 0.002). This test, on 1,004 days with the lab's constants, finds crypto a tie (t = -0.3 to -0.6). The two differ in window length, refit interval and shock constants; neither shows AR-SARV better for equities or bonds.
- A negative result for AR-SARV does not mean the current generator is right everywhere: bonds, TIPS and cash remain weak in both models (see `docs/CLASS_SCORECARD.md`).

## 7. Reproduce
```
python -B -m unittest discover -s price_model_lab -p "test_sarv.py"
python -I price_model_lab/run_sarv_compare.py --part A --data path/to/ASSET_DATA_V2     # about 2 minutes on 16 cores
python -I price_model_lab/run_sarv_compare.py --part B --data path/to/ASSET_DATA_V2
python -I price_model_lab/build_sarv_report.py
```
