# PRICE MODELLING: what it must do, what goes in, what comes out, and what to search for

Written 16 Nov 2026. **A specification, not code.** Nothing here is built except the fixed-rate placeholder (`retirement/price_models.py`). The framework, the baseline recipe and the research-paper report are in `PRICE_MODEL.md`, `PRICE_MODEL_BASELINE.md` and `RESEARCH_PAPERS_REPORT.md`; this file is the one to work from when you search for methods and data, because its input and output formats are taken from what the engine actually reads today (`retirement/engine.py`, `_run_path`). Rule IDs point to `ASSUMPTIONS.md`, which wins if the two disagree. Statements marked **[general knowledge]** come from my background knowledge, not from a file in this project, and have not been checked here.

## 0. The short version

**Price modelling answers one question: "what could the markets do over the next 40 to 70 years?" It answers it as many possible futures, not one.** For each future (a "path") and each year it supplies, for every asset class the client holds: the return after inflation, and that year's inflation. The engine then runs the client's money through each future and counts how often the plan survives.

Without it the engine has no futures at all. Today it runs one placeholder future in which every asset class earns the same fixed return every year (`price_models.fixed_rate`). **That is why the engine's "wealth at 100" is not a forecast: it is what happens if that one assumed future comes true, and it has no spread.** The engine now says so in its own output (`summary.how_to_read_this`). With price modelling the same figure becomes a distribution (a lowest tenth, a middle, a highest tenth), and "does the money last" becomes a share of paths.

## 1. What price modelling has to do

| # | Job | Why the engine needs it |
|---|---|---|
| 1 | **Decide what to simulate:** one return series for each asset class the portfolio holds (up to 13, section 5), plus inflation | The engine maps each holding to its class (`exposure_class`) and applies that class's return |
| 2 | **Set each class's long-run average return** | Over 30 or more years this is the most sensitive number in the engine (one point a year is about 28% more wealth after 25 years, `PRICE_MODEL_BASELINE.md` section 4). Our own ten years cannot supply it (RE-18, RE-36) |
| 3 | **Set how much each class swings from year to year** | Drives the spread of outcomes and the share of paths where money runs out |
| 4 | **Set how the classes move together** | Decides how much mixing shares, bonds and gold helps |
| 5 | **Set how one year relates to the next** (independent, mean-reverting, clustered, regime-switching) | Decides whether long bad runs can happen, which is what hurts a retiree most (sequence risk) |
| 6 | **Generate the paths** reproducibly from a seed | Same seed, same paths, so portfolios can be compared on identical markets (RE-16, RE-54) |
| 7 | **Generate inflation** (now the team's fixed Path A; later possibly random and linked to returns) and keep it consistent with the returns | The engine works in 2026 dollars; inflation deflates cost basis, fixed payments and annuity income, and the returns it receives are already after inflation |
| 8 | **Supply the cash rate** | Excluded wealth grows like cash (RE-4), and deposits follow it |
| 9 | **Say how much of each class's return is income** (dividends, interest) and of what tax character | Income is taxed every year in taxable accounts. Today the yield comes from each holding's own record, or is missing (RE-77, RE-94) |
| 10 | **Record where every number came from and whether it is assumed** | Graded on transparency (RE-55) |
| 11 | **Pass its own checks before it is used** | A wrong model gives confident wrong answers (RE-56, section 8) |

What the engine does **not** ask of it: tax, withdrawals, fees on the client's accounts, annuity contract terms, or anything about the client. Those stay outside.

## 2. The contract with the engine today

### 2.1 Where it plugs in

```
project(persona, portfolio, settings, scenario_set=None)
```

If `scenario_set` is not passed, the engine builds a fixed-rate one. **A price model is any code that returns a scenario set in the format below.** To compare portfolios, call the model once and pass the same set to every `project()` call; the result's `run_record.comparison_key` is a hash of the set and must match for two results to be comparable.

### 2.2 The scenario set (output of price modelling, input of the engine)

Python signature the model should have:

```python
def generate(years: int, paths: int, seed: int, classes: list[str], settings: dict) -> dict
```

Rough sketch of what it returns (this is exactly what `engine._run_path` reads):

```json
{
  "model": "monte_carlo_baseline",
  "paths": 1000,
  "years": 70,
  "seed": 20261116,
  "class_return": [
    [ {"us_large_cap": 0.071, "bonds_nominal": 0.012, "cash_and_t_bills": 0.019, "...": 0.0},
      {"us_large_cap": -0.184, "bonds_nominal": -0.031, "cash_and_t_bills": 0.015, "...": 0.0},
      "... one dict per year, 70 of them ..." ],
    "... one list per path, 1000 of them ..."
  ],
  "inflation": [ [0.0223, 0.0231, "..."], "... one list per path ..." ],
  "income_yield": {"us_large_cap": 0.0125, "bonds_nominal": 0.034},
  "excluded_wealth_class": "cash_and_t_bills",
  "fees_already_in_returns": false,
  "notes": ["free-text lines that are copied into every result's flags"]
}
```

| Field | Type and meaning | What the engine does with it |
|---|---|---|
| `model` | text | Printed in the result; part of the comparison key |
| `paths` | whole number | The engine runs every path in turn |
| `years` | whole number | **At least as many years as the run needs** (the run stops with an error if fewer). Year 1 is the calendar year after the valuation date. For a client born in 1986 and a last age of 100 that is 60 years (2027 to 2086) |
| `seed` | whole number or null | Recorded; part of the comparison key |
| `class_return[p][t][class]` | decimal, **real total return** of that class in year *t* of path *p*: price change plus income, after inflation, before the client's own fees. 0.07 means 7% | Applied to every holding of that class. The engine subtracts the fund's expense ratio only when `fees_already_in_returns` is false (RE-52) |
| `class_return_monthly[p][t][m][class]` (OPTIONAL, RE-144) | decimal, real total return of that class in month *m* (0 = January) of year *t* of path *p*, same meaning as `class_return` | Authoritative when present: the twelve months must compound to `class_return[p][t]` within 1e-6, else the engine stops. Used by the monthly steps of rebalancing. Inflation stays yearly. Agreed by the project lead on 18 Nov 2026: the price model supplies monthly returns; the other packages are told this shape |
| `inflation[p][t]` | decimal, that year's inflation rate | Deflates the cost basis of taxable lots, after-tax basis of IRAs and annuity investment; sets the buying power of fixed payments (an annuity with no cost-of-living rule); converts an annuity's crediting rate to a real return; builds the `inflation_index` shown in the nominal figures |
| `income_yield[class]` | decimal per year, **constant over time and paths today**, optional | Share of a holding's value paid out as income each year, used only when the holding's own record gives no `trailing_yield`. The engine pays it as dividends or interest (taxed that year), reinvests it, and treats the rest of the return as price growth |
| `excluded_wealth_class` | class name | Which class's return the excluded-wealth pool earns (RE-4: `cash_and_t_bills`) |
| `fees_already_in_returns` | true or false | True when the returns were measured on fund prices, which already contain the fund's fee |
| `notes` | list of text | Appended to the flags of every result |

**Classes the model must cover.** Every `exposure_class` that appears on a holding outside an annuity account, plus `excluded_wealth_class`. The engine stops with a named error if one is missing. Holdings inside an annuity account are not read from this table at all: they grow at the contract's crediting rate (RE-64). The class list is in section 5.

**Conventions to keep exactly:**
- All returns **real** (above inflation). The projection is in 2026 dollars because the tax law is frozen at 2026 (RE-1, RE-12). If a model works in nominal terms internally it must convert: real = (1 + nominal) / (1 + inflation) - 1.
- One value per class per year, **annual**. A model may work in months inside (RE-53) and compound twelve of them into the year.
- Timing inside a year: the engine withdraws at the start of the year and then applies the whole year's return to what is left (RE-73).
- Decimals, not percentages.

### 2.3 What the engine does not use yet (extensions the model could feed later)

| Not used today | What it would add | Needs an engine change? |
|---|---|---|
| A price and income split of each class return that varies by year and path | Income taxed at its true level in every future | Yes: `income_yield` would become `income_yield[p][t][class]` |
| The tax character of income per class (qualified share, interest share) | Correct split between ordinary and qualified income without per-holding fields | Yes: today each holding carries its own shares (`income.qualified_dividend`, ...) and a missing one is taxed as ordinary |
| A separate cash rate per year (the 13-week bill) for excluded wealth | RE-4 says "the 13-week bill rate"; today the excluded pool earns the `cash_and_t_bills` class return, which is a borrowed average, not the bill series | Small |
| Holding-specific returns (a fund's own history, a stock's own swing) | Differences between two funds in the same class | Yes: today every holding of a class earns that class's return less its fee (RE-15, RE-64, O-24) |
| Market-linked changes in dividends, fees or contract rates | | Yes |

### 2.4 Size and speed

| | Number |
|---|---|
| Numbers in a scenario set | paths x years x classes: 1,000 x 70 x 13 is about 0.9 million, trivial in memory |
| The expensive part | **The tax engine, not the price model.** About 25 to 35 ms per yearly call on average (two measurements on 16 Nov differed by that much; `LATENCY.md`); in the three test cases a projected year needed 3 to 9 calls (the withdrawal has to be solved by trial). At 1,000 paths of 40 years that is roughly one to three hours of tax time with the real tax engine (arithmetic from the measured figures, not a measured run), so the number of paths is a budget question (O-12), not a price-model question |
| Reproducibility | Same `seed`, same `settings`, same machine type, same output |

### 2.5 Alternative: supply the scenario set as a file

If the model is built elsewhere (for example by you, or from a paper's code), it can hand over two plain files and a small loader (not written yet) can turn them into the dictionary above.

`scenario_returns.csv`, one row per path, year and class:

```
path,year_index,asset_class,real_total_return
0,1,us_large_cap,0.0714
0,1,bonds_nominal,0.0121
0,2,us_large_cap,-0.1842
```

`scenario_inflation.csv`:

```
path,year_index,inflation
0,1,0.0223
0,2,0.0231
```

plus a one-line `scenario_meta.json` with `model`, `seed`, `fees_already_in_returns` and `notes`. Your future inflation dataset can enter the same way (one row per path and year, or three rows per year for base, low and high).

## 3. What the model needs in order to run

### 3.1 Inputs

| Input | Form | Where it is or who supplies it | Status |
|---|---|---|---|
| **Horizon** | years = last age (setting `last_age`, now 100) minus the primary person's age, plus 1 | settings | built |
| **Number of paths, seed** | whole numbers | settings | O-12 open |
| **The class list** | the `exposure_class` values in the portfolio, plus the excluded-wealth class | the portfolio record | built |
| **Long-run average real return per class** | decimal per class, with source and "assumed" mark | borrowed table RE-36 in `config/fixed_rates.json`; **not confirmed** | O-16, RE-36 open |
| **History to estimate swings and co-movement** | monthly or daily total-return series per class, December 2016 to October 2026 | `inputs/ASSET_DATA_V2` (prices, payments, splits already adjusted; one price source and one payment source per product) | available |
| **Inflation history** | monthly consumer price index | `inputs/ASSET_DATA_V2/12_Cross_cutting_inflation_and_reference/series.csv` (CPIAUCSL and about 30 other CPI series, 2016-11 to 2026-10) | available |
| **Inflation going forward** | rates per year (and per path if random) | the team's Path A, 74 years, in `inputs/INFLATION_PATH_2026-11-16` and `config/inflation.json` (RE-100); reviewed in `INFLATION_REVIEW.md`. One line for every path, no shocks | built; a random or stressed inflation would replace it |
| **Cash history** | 13-week Treasury bill yield, daily | `03_Bonds_and_nominal_Treasuries/series.csv` and `05_Cash_and_T-bills/series.csv` | available |
| **Long-run history** | monthly US shares and bond total returns and consumer prices, 1871-01 to 2023-09 | `other_tables/01_Equities_and_indices/index_series/shiller_long_run/shiller_ie_data__Data.csv` | available, shares and bonds only |
| **Deposit rates** | weekly national rates, 2016-11 to 2026-10 | `05_Cash_and_T-bills/series.csv` (FDIC series) | available |
| **A gold history** | long price series | none in our data | **you** (O-16) |
| **Each fund's expense ratio** | decimal | `inputs/COSTS_V2/COST_TABLE_BY_PRODUCT.csv` (251 of 775 products), or the portfolio record | available |
| **Proxies for short histories** | which series stands in for a product that starts late | `inputs/CI_FINAL/reference/proxy_register.csv` (five Treasury proxies decided 12 Nov) and the portfolio's `performance_source` fields | partly; RE-35 |
| **Settings of the method itself** | for example swing sizes, correlation table, regime probabilities, tail thickness | estimated in the calibration layer from the history above, or taken from a paper | per method |

### 3.2 A configuration file the model could read (rough sketch, not built)

```json
{
  "model": "monte_carlo_baseline",
  "paths": 1000,
  "seed": 20261116,
  "time_step": "monthly_inside_yearly_out",
  "return_distribution": "lognormal",
  "average_return_source": "config/fixed_rates.json:real_return",
  "swing_and_comovement_source": {"window": "2016-12..2026-10", "representatives": "every product in the class, value-weighted"},
  "inflation_source": "config/inflation.json",
  "inflation_linked_to_returns": false,
  "cash_class_is_random": false,
  "uncertain_averages": false,
  "stress_overlays": []
}
```

## 4. Output the model must be able to show (besides the scenario set)

| Output | Purpose |
|---|---|
| **A calibration report** | For each class: average, swing, worst month and worst 12 months in the history, and the numbers the model was given. Lets a reader see what the model believes |
| **The co-movement table** | And a statement of whether it is a valid table for random draws, and the repair made if not |
| **The check results** | Section 8, each pass or fail, with the numbers |
| **A source line per number** | File, column and date, or the paper and page; "assumed" where it is |
| **The scenario-set hash and seed** | So a result can be reproduced |

## 5. The asset classes, and what the data holds for each

The portfolio format enumerates 14 classes (`inputs/CI_FINAL/schema/CI_SCHEMA.md` section 3.3). The model supplies 13; `annuity` is handled by the contract.

| Class (`exposure_class`) | Products with prices (catalogue, 16 Nov) | History in our data | Borrowed average now (above inflation, RE-36; unconfirmed) | What is missing or weak |
|---|---|---|---|---|
| `us_large_cap`, `us_growth_nasdaq`, `us_total_mid_small`, `international_equity` | the ETF and mutual-fund folder holds 195 products for all fund classes together (all with payments; the catalogue does not split them by class) | Dec 2016 to Oct 2026 | 6.92% (the US shares figure for all four) | One average for four classes; ten years of swings; foreign shares have no long-run series |
| `individual_stock` | 502 stocks, 7 excluded (53 start after 2016) | Dec 2016 to Oct 2026 for most | 6.92% | Treated as US large caps (RE-64); a single stock's own extra swing (O-24) |
| `real_estate_listed` | 22 | from Nov 2016 (one starts Oct 2017) | 6.92% | No long-run series |
| `bonds_nominal` | 28 (3 start after 2016, one as late as Oct 2017) | Dec 2016 to Oct 2026 | 2.44% | The decade included the 2022 fall: bonds moved with shares (0.5), unlike most of history |
| `tips` | 5 | Nov 2016 to Nov 2026 | 2.63% (today's 10-year real yield) | One day's level |
| `cash_and_t_bills` | 5 (one starts May 2020) | Nov 2016 to Nov 2026; plus daily bill yields | 1.96% (today's 3-month yield less inflation) | One day's level; money-market funds show no payments in our data (a gap) |
| `bank_deposit_cd` | FDIC national rate series, weekly | Nov 2016 to Oct 2026 | 1.96% (as cash) | The national rate, not any bank's |
| `balanced_target_date` | within the funds above | Dec 2016 to Oct 2026 | 5.13% (assumed 60/40) | Each fund's real split is not read |
| `gold_and_commodities` | 11 (two start after 2016) | Nov 2016 to Nov 2026 | **0.0%, assumed** | No long history anywhere in our data (O-16); the decade was exceptional (15% a year) |
| `crypto` | 7 (6 start after 2016, one excluded) | my scratch run found 88 monthly returns for bitcoin, from 2019 | **0.0%, assumed** | No long history exists; swings above 70% a year |
| `annuity` | not a market class | contract terms in the portfolio record | not applicable | Payout rates by age and sex are not in our data; indexed annuities are flagged "return not modelled from data" |

Data details a model builder must know [Data, checked in `inputs/ASSET_DATA_V2/README.md` and while building the scratch statistics]:
- Prices are already split-adjusted; do not apply splits again. Fund prices and payments already contain the fund's expense ratio.
- For one product use **one** price source and **one** payment source: sources overlap and must not be added.
- A blank cell means unknown, never zero. Some payment rows have no ex-dividend date (many VOO rows); use the record date, then the payable date (O-26).
- Eight products are flagged `excluded_product` and must be skipped.
- Total return in the scratch work was price plus payments over the previous price; no total-return series is stored.
- Short histories (SGOV from May 2020, QQQM from October 2020, bitcoin ETFs from 2024, bitcoin itself with gaps) need a labelled proxy before their start (RE-35).

## 6. The decisions a price model has to make (each is a slot a paper or an idea can fill)

| Slot | Question | Baseline | Choices to look for |
|---|---|---|---|
| A. Shape of one year | How likely are extreme years? | bell curve on the compounding scale | fatter tails; skew |
| B. Co-movement | How do classes move together? | one fixed table | table that tightens in crises; changing correlations |
| C. Change over time | Does this year depend on the last? | no | mean reversion; clusters of calm and wild years; calm/crisis regimes |
| D. Inflation link | Does inflation move with returns? | no (fixed table) | inflation modelled with returns; your inflation dataset |
| E. Starting point | Do today's conditions matter? | no | bond returns starting from today's yields (not shares: see `RESEARCH_PAPERS_REPORT.md`, paper 2) |
| F. Certainty of the inputs | Are the averages known exactly? | yes | each path draws its own average |
| G. Source of randomness | Formula or real history? | formula | resampled blocks of real months (paper 3's rules apply) |
| H. Income | What part of the return is income, and of what character? | per holding | per class, varying by year |
| I. Cash and rates | Is the cash rate random? | no (earns its average) | a rate model, with bond prices linked to it |

## 7. How a method would be judged for use

Ask of any candidate method or paper, in order:
1. **Which slot does it fill, and does it replace the baseline or run beside it?**
2. **What data does it need?** Compare with section 3: do we hold it, at what frequency, for how many years, for which classes?
3. **How many parameters does it estimate, against how many observations?** We have about 117 monthly observations per class (fewer for some). A model with dozens of parameters fitted on that is not trustworthy, however elegant.
4. **Does it give annual real returns per class in the format of section 2.2?** If it works in nominal terms, monthly, or on index levels, what is the conversion?
5. **Is it reproducible from a seed, and how fast?** (Section 2.4.)
6. **Which of its assumptions fail on our data?** For example it may assume 50 or more years of history.
7. **Does it change the engine, or only the scenario set?** Prefer the second.
8. **What would it add that the baseline cannot show?** Name the specific weakness (rare crashes, crisis co-movement, long bad stretches, inflation link, doubt about the averages).

## 8. Checks before any model's output is used (RE-56)

1. **Reproduces its own inputs:** averages, swings and co-movement measured on the generated paths match what was configured, within sampling error.
2. **Looks like the real decade:** each class's 2016 to 2026 behaviour falls inside the range the model generates.
3. **Sane extremes:** no return below -100%; the worst generated year, and how it compares with the worst real one, is stated.
4. **Fee invariant:** the same portfolio with a higher fee ends worse on every path (already a test in `tests/test_engine.py`).
5. **Stable:** doubling the number of paths does not move the headline results beyond a stated tolerance.
6. **Fixed-rate twin:** with randomness switched off it reproduces the hand-checkable fixed path (`price_models.fixed_rate`).
7. **Contract check (new):** `class_return` has one dictionary per year for every path, every class the portfolio needs is present, inflation has the same shape, `years` is large enough, all numbers are finite decimals.

## 9. What to search for

I cannot search the web in this project (RE-31); this is the list for you and your team. Search phrases are my suggestions from general knowledge.

### 9.1 Data and numbers to obtain

| What | Why | Form |
|---|---|---|
| **Inflation beyond the single path** (your dataset or a method) | The team's Path A (RE-100) has no shocks and does not move with returns | A stressed path, or a monthly history long enough to model; CPI-W monthly before 2016 (O-39) |
| **A long gold price history** (decades) | O-16 | Yearly or monthly prices with source |
| **Long-run returns for international shares, small and mid companies, growth shares, listed real estate** | They share the US figure today | Yearly total returns, 40 or more years, with source |
| **Long-run bond returns by type** (Treasury, corporate, inflation-protected) | One figure covers all bonds today | Same |
| **Each money-market fund's payments** | None found for VMFXX in the last 12 months | The fund's yield history |
| **Whether the persona and portfolio owners will add:** a split of excluded wealth, Roth contributions, fund splits for balanced funds | Removes overstatements in the engine | Fields |

### 9.2 Methods to read about (search phrases)

| Slot | Search for | What to take from it |
|---|---|---|
| Whole approach | "economic scenario generator" (actuarial; the Wilkie model is the classic one **[general knowledge]**); "retirement income Monte Carlo methodology" | A full design: asset classes, inflation, interest rates together |
| A, B | "fat tails Student-t returns portfolio simulation"; "dynamic conditional correlation" or "DCC GARCH"; "copula tail dependence assets" **[general knowledge]** | Whether extreme months and crisis co-movement can be captured with few parameters |
| C | "regime switching asset returns" (Hamilton-type models); "volatility clustering GARCH"; "mean reversion stock returns" | Calm/crisis states and their probabilities, estimated on short data |
| D | "inflation and asset returns joint model"; "stock bond correlation and inflation regime" | How inflation should move with returns |
| E | "bond return forecast from yield"; for shares, "equity premium prediction" and "valuation ratios" (paper 2 is the evidence that these are unreliable) | Whether starting yields are a safe input for bonds |
| F | "parameter uncertainty Monte Carlo retirement"; "Bayesian estimation expected returns"; "estimation error portfolio" | How to let each path draw its own average |
| G | "stationary bootstrap" (Politis and Romano 1994, cited in paper 3); "block bootstrap financial returns"; "historical simulation retirement" (the rolling-period method of paper 1) | Rules for resampling real history |
| Retirement context | "sequence of returns risk"; "safe withdrawal rate Monte Carlo"; "success probability retirement portfolio" | What outputs advisers and regulators expect |
| Calibration practice | "backtesting scenario generator"; "model validation Monte Carlo coverage" | Checks beyond section 8 |

### 9.3 What to extract from each paper you add (so I can assess it quickly)

1. The slot it fills (section 6) and whether it replaces or sits beside the baseline.
2. The model equations or algorithm, and every parameter.
3. The data it was fitted on: years, frequency, markets, asset classes.
4. How it was validated, and what it was compared with.
5. Its stated limits and the conditions where it fails.
6. What our data would have to look like to run it (section 7, questions 2 and 3).

## 10. Known limits that apply to any model built here

1. Ten years of market history, mostly rising (RE-18).
2. Averages cannot come from that history; they are borrowed (RE-36) and several classes share one figure.
3. Gold and crypto have no long-run average at all (O-16).
4. The engine reads one return per class; holding-specific behaviour is not used (section 2.3).
5. The tax engine, not the price model, sets how many paths are affordable (section 2.4).
6. Inflation is one deterministic path (the team's Path A) with no shocks, and it does not move with returns.

## 11. What I will do when you have chosen

1. Write the data layer: monthly total-return series per class from `inputs/ASSET_DATA_V2`, with a coverage report and the proxies labelled.
2. Show you the calibration report (section 4) before any generation.
3. Build the baseline and run the section 8 checks, including a reproduction of one published table from paper 1 if you take that combination.
4. Add each chosen method behind the same `generate()` signature, shown beside the baseline on the three test cases.

## 12. Open items for this file

| ID | Question |
|---|---|
| RE-36, O-16 | Confirm the borrowed averages; gold and crypto |
| O-12 | Number of paths, given the tax-engine speed |
| O-21 | Monthly steps inside (decided 18 Nov: monthly returns are supplied, RE-144; estimation on daily data, RE-138) |
| O-22, O-23 | Distinctive ideas; which papers |
| O-24, O-27, O-28 | Single-stock swing; representative products; months used for co-movement |
| O-34 (new) | Should `income_yield` and the tax character of income come from the price model (per class, per year) instead of from each holding's record? My suggestion: yes later; the holding's own record first |
| O-35 (new) | Should the excluded-wealth pool earn the actual bill-rate path instead of the cash class's return? My suggestion: yes, once a rate model exists |
