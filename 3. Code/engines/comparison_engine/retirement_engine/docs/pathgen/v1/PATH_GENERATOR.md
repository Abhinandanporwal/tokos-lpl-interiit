# PATH_GENERATOR: portfolio and last age in, joint paths out (V1, 18 Nov 2026)

Code: `retirement/path_generator.py`. Frozen parameters: `config/calibration.json` (rebuilt by `tools/build_calibration.py`). Tests: `tests/test_path_generator.py` (19). Yearly and horizon checks: `GENERATOR_VALIDATION.md` (and `GENERATOR_VALIDATION_corr21.md` for the alternative correlation). Method evidence and parameters: `price_model_lab/` (`RETAINED_METHODS.md`, `PARAMETERS_REQUIRED.md`). Decisions: `ASSUMPTIONS.md` RE-124 to RE-130.

> **Update 19 Nov 2026 (audit).** Sections 1 to 8 below describe V1 as built on 18 Nov. Since then: the fees flag, client inflation rate, single-stock note and settings validation were fixed (RE-133); two caps on extreme shocks were added (RE-131); a yearly adjustment now moves the yearly swing of bonds, TIPS, cash and crypto and the cross-class dependence half-way toward the real decade (RE-132, `settings["yearly_top_up"]`, `["dependence_weight"]`). Limits 1 and 2 in section 6 are therefore partly addressed (limit 1: large against bonds 0.04 to 0.30 against 0.54 real; limit 2: bond swing 5.5% to 7.2% against 8.7% long-run). Results: `GENERATOR_VALIDATION.md` (section E), `CLASS_SCORECARD.md`. The figures in sections 5 and 6 below are the V1 ones.

## 1. What it does
```python
from retirement import path_generator as G
out = G.generate_for_portfolio(portfolio, persona, last_age=100, paths=200, seed=1)   # start age from the persona; or start_age=N
scen = out["scenario_set"]       # the format the engine reads: class_return[path][year][class], inflation[path][year], ...
out["holding_paths"]             # Method B paths for single-stock holdings (separate output; the scenario-set format is unchanged)
G.generate(years, paths, seed)   # class paths only
```
Command line: `python -I tools/generate_paths.py test_cases/case_5_rich_single_concentrated_stocks --paths 200 --seed 1 --last-age 100 [--run-engine N]`.
200 paths for 40 years take about 2 seconds; the real tax engine is what makes a full engine run slow (O-12).

## 2. Are the asset classes independent? No, but the link is thin
- **Linked:** one correlation matrix (11 x 11, measured on the models' standardised shocks) joins every day's shocks through a Gaussian copula. In the output, US large and total markets correlate about 0.98 and US shares and bonds about 0.02. A Student-t copula (`settings={"copula": "t"}`) adds joint tail dependence.
- **Not linked:** each class's volatility reacts only to its own shocks, so when US shares spike, bond volatility does not jump with it. The correlation never tightens in a crisis (the real decade's average correlation is 0.34 and the simulation's about 0.28). A Gaussian copula has no tail dependence. Inflation is the team's fixed Path A and does not move with returns. Single stocks are linked to the market only through beta.
- **Always joint:** all classes are simulated together in every run, never only the ones in a portfolio. The portfolio only chooses the horizon and the holdings to map. That is what keeps a current and a proposed portfolio on identical paths (RE-16).

## 3. How it is built (the design rules the build follows)
1. **Joint, full class set, then subset** (above).
2. **One random generator per path, consumed year by year.** Path `p` is the same whatever the number of paths, and a longer horizon extends a path without changing its early years (tested).
3. **Streaming yearly aggregation.** The daily recursion (252 steps a year) runs vectorised over paths; only the yearly sum of shocks is kept.
4. **Frozen parameters.** The generator reads `config/calibration.json`, `config/fixed_rates.json` and `config/inflation.json`; it never fits on `ASSET_DATA_V2`, so the engine and its tests run without that data.
5. **The engine's contract is unchanged.** Per-holding paths go in a separate output.
6. **Yearly real return of a class** = exp(sum of the year's zero-mean daily log shocks + log(1 + RE-36 average)) - 1, so the compound yearly average equals RE-36 (the RE-59 reading). Inflation is separate, so the fitted nominal swings are used as real swings.
7. **Zero volatility reproduces the fixed-rate model exactly** (tested), so the new generator can be checked against the old one.

## 4. Which model each class uses
| Class | Model (config/calibration.json) | Note |
|---|---|---|
| us_large_cap, us_growth_nasdaq, us_total_mid_small, international_equity, balanced_target_date, real_estate_listed, gold_and_commodities | GJR-GARCH-t | leverage; passed the lab's generator checks |
| tips | GJR-GARCH-t | retained and best generator fit (`RETAINED_METHODS.md`) |
| bonds_nominal | corrected EGARCH-t | EWMA-t and plain EGARCH-t fail as generators |
| cash_and_t_bills, crypto | GARCH-t | cash fits poorly (lab: no strategy does); bootstrap cannot sit inside a copula |
| individual_stock | follows us_large_cap unless the per-stock layer is used (RE-64) | |
| bank_deposit_cd | follows cash (own average, same shocks) | a random walk on the rate is unbounded over 70 years |
| annuity | not generated | contract terms |
Single stocks held in the portfolio: Method B, r = market + (beta - 1)(market - cash) + shock; market class `us_total_mid_small`; beta and shock size per stock (481 tickers); shock normal with yearly size widened by 1.2 (your decision L-33; `settings["widen"]`), seeded per (seed, path, ticker); an unlisted ticker uses all-stock medians and says so (L-26 open).

## 5. Build order, and what each step proved
| Step | Check | Result |
|---|---|---|
| 1. Freeze the calibration | rebuilds from the lab's fits; correlation matrix valid | done (`tools/build_calibration.py`, sha256 `6e2488a63bd9`); an alternative with 21-day-sum correlation is `config/calibration_corr21.json` |
| 2. `generate()` | same seed, same set; a longer horizon extends a path; a path does not depend on the path count; the class paths do not depend on the portfolio; zero volatility equals `fixed_rate`; compound mean equals RE-36 within sampling error; contract check | 19 tests pass |
| 3. Yearly and horizon validation | **A** yearly swing against the generator's own daily model (consistency only); **A2** real yearly swing against the daily-implied swing; **B** real decade against simulated 9-year histories; **C** long-run reference; **D** correlation at the daily, 21-day and yearly scale | A: ratios 0.94 to 1.05. A2 and D show the real data differ from the daily model (section 6, items 1 and 2) |
| 4. Portfolio mapping | holdings read from the CI file; the horizon equals the engine's formula; single stocks by Method B | done |
| 5. Engine smoke test | 5 paths through `retirement.project`, test case 1, last age 100 (22 years) | status ok, 66 s (about 13 s a path). Wealth at age 100 across the 5 paths: lowest tenth 286,373; middle 729,527; highest tenth 1,091,189; average 702,507. The fixed-rate run of the same case gave 811,977 (one path, no swings), so the swings lower the typical outcome. 5 paths show that the set is accepted and runs; they are not a result |
| Suite | `python -B -m unittest discover -s tests` | 62 of 63 pass; the one failure is `InflationPath.test_the_path_is_the_default_and_matches_the_teams_printed_values`: the committed inflation file hashes to `7f5396...`, the config expects `1181a9...` (the known open checksum item, RE-100; not caused by this work) |

## 6. Known limits (read before using results)
1. **Dependence is understated at the horizons a retiree lives in. This is the most important limit.** The copula carries the daily correlation into longer horizons. Real data: US large and bonds correlate 0.15 daily, **0.54 on 21-day sums, 0.69 yearly**; large and TIPS 0.07, 0.65, 0.83; large and listed real estate 0.72, 0.84, 0.88. The generator gives 0.02 to 0.04 for large and bonds at every scale (0.34 against 0.84 for real estate at 21 days). So a 60/40 portfolio looks safer in these paths than this decade was. The simulated average correlation across all classes is 0.25 at 21 days against 0.48 real. Part of this may be noise in nine years (the 119 blocks give about plus or minus 0.08), and part is the structure: each class's volatility reacts only to its own shocks, so crises do not tighten correlation. The alternative calibration (correlation of 21-day sums of the standardised shocks) only partly closes it (large and bonds 0.12 at 21 days against 0.54 real) because standardising each class by its own volatility strips out the turbulent periods that drive the real correlation. A fuller fix is not built (section 8, question 1).
2. **Yearly swing in bonds, TIPS and cash is understated; in US shares it is overstated.** The generator reproduces its own daily model, but the real data differ: nine yearly windows give a swing of 7.3% against 5.6% implied for bonds (ratio 1.30), 7.0% against 5.7% for TIPS (1.22), cash 2.0% against 0.3%, crypto 1.49, while US large caps give 12.7% against 18.1% (0.70, noisy). Shiller's 1871 to 2023 annual real bond swing is 8.7% against the simulated 5.5%. Real nine-year worst years for bonds and TIPS sit at the 5th percentile of the simulation. A retirement plan with bonds is exposed to exactly this (2022-type years). See `GENERATOR_VALIDATION.md` and RE-127.
3. **Cash** is a placeholder: no strategy fits its daily return well (lab), and its real yearly swing is far above the simulated.
4. **Paths start at long-run volatility, not today's.** Starting from today's estimate would make the first years riskier in turbulent markets (not built).
5. **One decade, one fund per class,** fitted and checked on the same days (lab L-28); correlation is constant; no crisis tightening; a Gaussian copula has no joint tail dependence (the Student-t switch adds some).
6. **Single stocks are not in the engine's results yet.** The per-stock paths are produced as a separate output, but the engine applies the class return to every holding (RE-64). For a concentrated-stock portfolio (test case 5), the engine's results therefore contain no single-stock risk until `holding_paths` is wired into `engine.py` (a change to the scenario-set contract, which needs your approval).
7. **Inflation** is one fixed path, the same in every path (and the client's own rate overrides it, RE-114). The path covers 74 projection years; with last age 100 a client would need to be under about 27 at the first projection year to exceed it. None of the 54 personas does (the youngest is 36, a 65-year horizon).
8. **Averages are the borrowed RE-36 values**, not confirmed (O-16 for gold and crypto).

## 7. How to use it, and what comes back
`generate_for_portfolio` returns `scenario_set` (pass it to `retirement.project(persona, portfolio, scenario_set=...)`; pass the SAME set for every portfolio you compare), `holding_paths`, the mapped `holdings` and `notes`. Every run states its model, calibration hash, copula, averages and limits in `scenario_set["notes"]`, so the engine copies them into each result's flags.

## 8. Decisions I need from you (each with my recommendation)
1. **Dependence at longer horizons (limit 1).** (a) Keep V1 as it is; (b) use `config/calibration_corr21.json` (built, partial improvement); (c) calibrate the copula by simulation so the 21-day correlations match the real ones (matches by construction, raises the daily correlation, not built), or add a common volatility factor. *Recommend (c), with (b) as the interim and a stated limit.*
2. **Bond, TIPS and balanced swings (limit 2).** (a) Scale their yearly swings to the long-run yearly swing; (b) add a yield-level or persistence term for bonds; (c) keep V1 and report the limit. *Recommend (a) as a labelled interim, then (b).*
3. **Wire `holding_paths` into `engine.py`** (a contract change). *Recommend yes, after 1 and 2.*
4. **Starting volatility:** long-run (now) or today's estimated volatility. *Recommend today's, built as a hybrid after 1 and 2.*
5. **L-26:** sector fallback for stocks outside the table: all-stock medians (now) or a sector table. *Recommend keeping the medians.*
6. **The failing inflation checksum test** (RE-100): reconcile the file and the expected hash, or update the expected hash after review.
