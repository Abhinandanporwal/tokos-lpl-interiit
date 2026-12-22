# Gold and crypto: literature models against the current models (19 Nov 2026)

**Verdict: none of the models found is significantly better than the current ones.** Current models: gold = GJR-GARCH-t, crypto = GARCH-t (the shipped generator). Nothing was adopted or integrated.

## Models found and implemented (`gc_models.py`, numpy and scipy only, Student-t shocks, 8 tests in `test_gc_models.py`)
Sources are from a web search (result titles and snippets only; none of the papers was opened in full, and the older references are cited from memory, so check before quoting).
| Model | Class tested | Source |
|---|---|---|
| Beta-t-EGARCH (score-driven / GAS Student-t, log variance, bounded influence, leverage) | gold, crypto | Harvey and Chakravarty 2008; Harvey 2013; Creal, Koopman and Lucas 2013. Bitcoin: Troster, Tiwari, Shahbaz and Macedo 2019, Finance Research Letters 30:187-193 (GAS with heavy tails best out of sample in VaR) |
| Two-component GARCH | gold, crypto | Engle and Lee 1999; crypto study "During extreme market conditions: a comparative study of advanced GARCH specifications" (Intellectual Economics, 2025) |
| Two-regime Markov-switching GARCH-t (Haas-Mittnik-Paolella form) | crypto | Haas, Mittnik and Paolella 2004; Ardia, Bluteau and Ruede 2019 (Bitcoin); Frontiers in Applied Mathematics and Statistics 2025 |
| APARCH | crypto | Ding, Granger and Engle 1993 |
| GARCH-t with a calendar-gap variance multiplier | crypto | proposed by the independent reviewer (Bitcoin trades seven days a week; the data fold weekends into Monday returns: 450 three-day, 70 four-day and 27 two-day gaps in 2,504 returns) |
| FIGARCH(1,d,1), truncated | implemented, **not tested** | Baillie, Bollerslev and Mikkelsen 1996; Segnon and Bekiros 2020. Dropped on the reviewer's advice: its unconditional variance is undefined and the truncation sets the long-run level |
Found but **not implemented**: SVCJ stochastic volatility with jumps (Hou, Wang, Chen and Haerdle 2020, arXiv 2009.11007; needs MCMC and high-frequency data), GARCH-MIDAS for gold (Li et al. 2021, Journal of Forecasting; needs a low-frequency macro variable), logistic smooth-transition GARCH for gold (Alemohammad 2018).

## Protocol (rule fixed before any out-of-sample result was seen, after an independent review by Opus)
Walk-forward one-step forecasts, first fit on 1,500 days, forecasts for the last 1,004 days, refit every 20 days; **rolling 1,500-day window primary** (Giacomini-White setting, valid for nested models), expanding window supplementary. Test family fixed in advance: gold {Beta-t-EGARCH, component GARCH}; crypto {Beta-t-EGARCH, component GARCH, Markov-switching GARCH-t, APARCH, gap multiplier}. A candidate counts as **significantly better** only if all hold: (1) log-score gain (each model's own predictive density) one-sided HAC (21 lags) p below 0.05 after Holm across the class's candidates, both raw and after a real-time level correction (variance scaled by the mean of e^2/h over the previous 250 days, so a model is not credited for a lower level); (2) quasi-likelihood gain of the same sign (for gold also Holm-significant; for crypto only a sign check, since e^2/h has infinite variance for nu below 4); (3) same sign in both halves; (4) gain of at least 0.005 nats a day; (5) at most 5% failed refits. Generator criteria (not worse on the lab's checks, in sample and out of sample; no worse maximum simulated variance) were to be applied to survivors; there were none.

## Results (rolling window; full tables in `GOLD_CRYPTO_FORECAST_RESULTS.md`, `gc_forecast_tests.csv`)
| Class | Model | Log-score gain, nats a day (t) | Holm p raw / level-corrected | Passes |
|---|---|---|---|---|
| gold | Beta-t-EGARCH | -0.0006 (-0.25) | 0.95 / 1.00 | no |
| gold | component GARCH | +0.0004 (+0.07) | 0.95 / 1.00 | no |
| crypto | Beta-t-EGARCH | -0.0042 (-1.31) | 1.00 / 1.00 | no |
| crypto | component GARCH | +0.0008 (+1.76) | 0.19 / 0.10 | no (gain below 0.005) |
| crypto | Markov-switching GARCH-t | -0.0019 (-0.37) | 1.00 / 1.00 | no |
| crypto | APARCH | -0.0026 (-0.83) | 1.00 / 1.00 | no |
| crypto | gap multiplier | +0.0093 (+1.78) | 0.19 / 0.10 | **no (fails the Holm step)** |
The expanding window agrees (gap multiplier +0.0095, t +1.77, Holm p 0.19). No refit failed for any model. All other candidates are no better than the current model or worse.

**Near miss, settled by one confirmatory test on an independent series.** The gap multiplier is better in both halves and in both windows; its unadjusted one-sided p is 0.04, but it was one of five crypto candidates, so it fails the pre-specified correction. As a single pre-specified hypothesis it was tested on Ether (`run_gc_confirm_eth.py`, rolling 1,000-day window, 1,253 forecast days, `GC_ETH_CONFIRMATION.txt`): gain +0.0055 nats a day (t +1.08, p 0.141), +0.0080 after the level correction (t +1.62, p 0.053), quasi-likelihood +2.2%, the first half flat and the second positive; fitted multiplier theta 0.39 to 0.82 (1 would mean variance grows with calendar days). **Not confirmed** (it needed p below 0.05 on both versions). The direction is consistent on both series; the evidence is not strong enough to call it significant.

## Limits
One decade of one fund per class, daily closes only (no intraday realised variance); the Ether test has 1,253 forecast days; forecasts, not simulation: the models were not run as 34-year generators because none qualified. The level-correction and the 0.005 nats threshold are my choices (from the review), not from a paper. Not tested: SVCJ, GARCH-MIDAS, jump models, a different test period. Assumptions are logged as L-57 (lab list) and RE-138 (engine list).

## Reproduce
```
python -B -m unittest discover -s price_model_lab -p "test_gc_models.py"
python -I price_model_lab/run_gc_forecast.py --window rolling   --data path/to/ASSET_DATA_V2     # about 3 minutes on 16 cores
python -I price_model_lab/run_gc_forecast.py --window expanding --data path/to/ASSET_DATA_V2
python -I price_model_lab/analyze_gc.py
python -I price_model_lab/run_gc_confirm_eth.py --data path/to/ASSET_DATA_V2
```
