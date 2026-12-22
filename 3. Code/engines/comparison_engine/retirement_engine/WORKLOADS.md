# WORKLOADS: four independent packages for the price model and what follows

Written 17 Nov 2026. Each package can start now, needs no other package to finish first, and ends in a file or a module with a stated interface. Decisions stay with the project lead; each package lists the decisions it will raise, with a suggestion. Read `CONTEXT.md`, then `PRICE_MODEL_SPEC.md`, before starting.

**The shared contract (so the packages fit together):** the engine reads a scenario set (`PRICE_MODEL_SPEC.md`, section 2): for every path and year, one real total return per asset class (14 classes) and one inflation rate, plus labels. **Since 18 Nov 2026 the price model also supplies the same returns by month** (`class_return_monthly[path][year][month][class]`, RE-144; the months of a year must compound to the yearly figure); estimation uses daily history (RE-138). Nobody changes that format without telling the others.

| # | Package | Type | Needs from the others |
|---|---|---|---|
| A | Parameters: how to find each class's average, volatility, correlations (and fund-level extras: tracking error, own yield), with sources | research | nothing |
| B | Baseline model: plain Monte Carlo and the simple ideas (bootstrap, paired draws), and the checks | execution | only the contract; placeholder inputs until A delivers |
| C | Path generation beyond the baseline and the distinctive ideas: richer generators (factor model, regimes, uncertain averages), paired-difference statistics, several-models-one-verdict, the research-paper map | research and prototype | only the contract; fake paths until B exists |
| D | Remaining engine rules and testing: rebalancing, tax gaps, fund splits, coverage | execution | nothing |

**Revised 17 Nov 2026 on the user's reading:** A finds the parameters, D does the remaining rules and testing, B builds the baseline and the simple ideas, C works on path generation beyond the baseline and on what the paths are used for. The sections below keep their detail; where B and C overlap, B owns "a working generator" and C owns "a better or different one, and the statistics read from it".

**What a path is (all packages):** one simulated future of the market: for every year, one return for every asset class (and inflation). A path contains no portfolio. A portfolio is run on a path by growing each of its holdings by that holding's return (its class return, less its expense ratio, plus any fund-specific term). Many portfolios run on the same path; that is what makes the comparison fair.

## A. Parameters and calibration research (research)

**Also decide with the project lead: the level of the model.** Start at asset class (14 classes) with a fund's own expense ratio and income yield; research a fund-level term (beta to its class and tracking error, measured from the fund's own monthly history) as an optional layer, and a single-stock extra swing (O-24).

**Goal:** a short, sourced note and a small table file that say what average, volatility and co-movement each asset class should have, and how sure we are.

- Use only data we hold (`inputs/ASSET_DATA`, the long-run shares and bonds file inside it) and what the team supplies; no web sources.
- Questions to answer: how long is the usable history per class; which classes need a proxy; how large is the gap between the ten-year window and the long run (`config/fixed_rates.json` has both tables); what are the volatility and correlation matrices from daily history (RE-138), also on monthly data (14 classes), with and without 2020 and 2022; what spread do the long-run averages carry (idea 2, uncertain averages).
- Gold and crypto have no long-run stand-in (O-16). Propose options with their weaknesses; do not choose.
- Single stock: how much extra swing over its class (O-24), from each stock's own history.
- Output: `CALIBRATION.md` plus `config/calibration.json` (averages, volatilities, correlation matrix, uncertainty ranges, each cell labelled with its source and confidence). Raise decisions RE-36, O-16, O-24 with a suggestion.
- Done when every cell of the table has a source or is labelled "assumed", and the numbers can be rebuilt by a script in `tools/`.

## B. Baseline generator (execution)

**Goal:** a function that returns a valid scenario set with many paths, from calibration inputs.

- Module `retirement/price_models.py` gets a second model next to `fixed_rate`. Draw monthly correlated class returns, compound to yearly, subtract nothing (the engine subtracts fees), keep real returns (inflation is separate, `inflation_series` already exists).
- Draws must be reproducible from a seed and identical for every portfolio compared (one set, many calls).
- Inputs: the calibration file from A; until it exists use the current fixed-rate table plus a placeholder volatility, clearly labelled.
- Also build: antithetic (paired) draws to need fewer paths; a block-bootstrap variant of the same output format; income yields and a bill-rate path for cash (O-34, O-35) as optional outputs.
- Checks: simulated mean and volatility reproduce the inputs within sampling error; zero volatility reproduces `fixed_rate` exactly; same seed, same set; the set passes the format check and `retirement.project` accepts it.
- Raises: number of paths (O-12: the tax engine takes about 25 to 35 ms per call, so 1,000 paths over 40 years is about 3 hours; propose caching and a few hundred paths), monthly step (O-21).
- Done when `retirement.project(persona, portfolio, scenario_set=...)` runs on 200 paths for the seven test cases and the checks above pass as tests.

## C. Comparison statistics and distinctive ideas (research and prototype)

**Goal:** decide and prototype what the comparison engine should read from many paths, so results are more than a table of averages.

- Work on fake paths (any array of the contract's shape) so it does not wait for B.
- Prototype, in this order: (1) paired difference between two portfolios, path by path, with an interval; (2) uncertain averages: each path draws its own long-run average (works with A's ranges); (3) several models, one verdict: the same comparison under different models and a test whether the conclusion survives. Then, as time allows: reverse stress test, early-years risk, crisis co-movement (`PRICE_MODEL.md` section 6).
- Read `RESEARCH_PAPERS_REPORT.md`: report only, nothing chosen; map each paper to a slot, and say what each would cost to build and test.
- Output: `DISTINCTION.md` (what, why it matters, how to read it, what it needs) and `tools/compare_prototype.py`. Engine reports facts only; the statistics describe differences and uncertainty and never say "better".
- Raises: O-22 (which ideas), O-23 (which papers).

## D. Remaining engine rules and testing (execution)

**Revised 17 Nov 2026 after a check of the tax tables and the user's instruction that no more account types, persona changes or CI changes are added for now.** Details and reasons: `ASSUMPTIONS.md` part C22.

1. **Rebalancing** (top priority; RE-106, O-40) **BUILT 18 Nov 2026 (RE-152, `REBALANCING_PLAN.md`)** as independent switches (calendar months, relative and absolute bands, cash-flow steering, account order, lot order, always-on trading cost). Original list: `none`, `annual`, `bands`, `via_withdrawals`; rule sees only the calendar and current weights; taxable sales go to the tax engine; hand-worked tests including conservation. Needs full attention, so it goes after the side tasks below.
2. **Hand-off test for the comparison engine:** two portfolios on one scenario set, same `comparison_key`, results differ only by the portfolio.
3. **Latency:** re-run `tools/measure.py` after any change that adds tax calls (last run 19 Nov 2026, after rebalancing, which adds none).
4. **Balanced-fund stock shares** (small, may move to package A): a table of known funds with their stock share instead of one 60/40 for all; see C22.
5. **Handed to the tax team, not built here:** collectibles rate (the tax engine skips it), additional Medicare tax (not in the annual return total).
6. **Dropped for now (flags stay):** bank-certificate maturity and penalty, Roth conversion clocks, inherited-IRA rule, extra account types, two self-employed people in one household.

## Rules for everyone

- Write every decision into `ASSUMPTIONS.md` the same day, tagged `[User]`, `[Me]` or `[Open]`.
- Never present a fixed-return result as a forecast; never drop a flag.
- No hard-coded or absolute paths; the data folders are described in `SETUP_DATA.md`.
- **Before any push, run `python -I tools/check_names.py`: no personal name, username, e-mail, personal folder path or repository owner may appear in any file.**
