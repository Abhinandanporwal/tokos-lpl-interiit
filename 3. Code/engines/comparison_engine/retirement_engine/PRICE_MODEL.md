# PRICE MODEL: framework for simulating future prices

Written 15 Nov 2026. **Design; only a fixed-rate placeholder is built.** This is the detail behind section 5 of `PLAN.md`. **For exact input and output formats and what to search for, read `PRICE_MODEL_SPEC.md`.** Rule IDs point to `ASSUMPTIONS.md`, which wins if the two disagree. Monte Carlo is the baseline only (RE-6); the framework is built so that methods from research papers can replace one part at a time.

## 1. What the price model must deliver

One thing: a **scenario set**. For each simulated path and each year it gives, for each holding, a price change and an income amount by tax character, plus that year's inflation and cash rate. The rest of the engine reads the scenario set and never sees how it was made.

Everything is in 2026 dollars (RE-12), so the returns it delivers are returns above inflation.

## 2. Architecture: five layers, each replaceable

```
 inputs/ASSET_DATA, COSTS, the inflation table
        |
 [1 Data]         clean return history per product and per asset class
        |
 [2 Calibration]  the numbers a generator needs: averages, swings, co-movement
        |
 [3 Generator]    produces paths of asset-class returns    <-- papers plug in here
        |
 [4 Mapping]      asset class -> each holding in the portfolio
        |
 [5 Scenario set] stored, reproducible, the same for every portfolio
        |
 [Checks]         run at every layer; a failed check stops the run
```

| Layer | Job | Fixed or replaceable |
|---|---|---|
| 1 Data | Builds a monthly history of total return (price change plus payments) for each product, takes out inflation, groups products into the 14 asset classes, and joins a labelled proxy where a product's history is short (RE-35) | Fixed; proxies come from a register |
| 2 Calibration | Works out each class's average return (from the stand-in table, RE-36), its swings and its co-movement with the others (from our own prices, RE-18) | Replaceable: a paper may estimate these differently |
| 3 Generator | Produces the random paths | **Replaceable: the main slot for research methods** |
| 4 Mapping | Turns a class return into each holding's return: subtracts the fund's expense ratio where the average came from a stand-in (RE-52), adds extra swing for a single stock, splits income by tax character, applies contract terms for annuities and deposits | Fixed rules |
| 5 Scenario set | Stores the paths with the seed, the model name, the settings and a hash | Fixed format |

### 2.1 The generator is itself made of slots

A research paper usually improves one of these, not all. Keeping them separate lets one be swapped without touching the rest.

| Slot | Question it answers | Baseline | What a paper could bring |
|---|---|---|---|
| A Shape of one year | How likely are extreme years? | bell curve | fat tails: crashes more frequent |
| B Co-movement | How do classes move together? | one fixed correlation table | classes falling together in a crisis more than in calm times |
| C Change over time | Does this year depend on the last? | no: each year independent | calm and crisis states; swings that cluster; pull back toward a long-run level |
| D Inflation link | Does inflation move with markets? | no: the team's fixed Path A alone (RE-100) | inflation and returns simulated together |
| E Starting point | Do today's conditions matter? | no | today's bond yields and share valuations set the first years |
| F Certainty of the inputs | Are the averages known exactly? | yes | each path draws its own average, because ten years cannot pin it down |
| G Source of randomness | Formula or history? | formula | drawing blocks of real past months, which keeps real co-movement |

### 2.2 Time step
Revised 18 Nov (RE-138, user): the data is **daily** and is used as daily for estimation (for example co-movement of hundreds of single stocks, where monthly gives only about 120 points). The path step (day, month or year) is a separate choice for packages A to C; the engine still receives **yearly** totals (RE-15).

## 3. Rules every model must obey

| # | Rule | Why | ID |
|---|---|---|---|
| 1 | Same scenario set for the current and every proposed portfolio | a difference must come from the portfolio, not from luck | RE-16 |
| 2 | Same seed, same output, on any machine | results must be reproducible | RE-54 |
| 3 | No return is ever typed into a portfolio | a proposal cannot win by assumption | RE-19 |
| 4 | Simulate asset classes, then map to holdings | 775 products cannot each be fitted on ten years | RE-15 |
| 5 | A fund's expense ratio is subtracted only where the average is a stand-in | fund history already contains the fee | RE-20, RE-52 |
| 6 | An indexed annuity is flagged "return not modelled from data"; a fixed annuity or deposit follows its contract rate | CI schema rule 10 | n/a |
| 7 | Every input number carries its source and whether it is assumed | graded on transparency | RE-55 |
| 8 | A model is used only after it passes the checks in section 4 | a wrong model gives confident wrong answers | RE-56 |

## 4. Checks a model must pass before its results are used

1. **Reproduces its own inputs:** the averages, swings and co-movement measured on the generated paths match what was fed in.
2. **Looks like the real decade:** the 2016 to 2026 history of each class falls inside the range the model generates, not outside it.
3. **Sane extremes:** no return below minus 100%; the worst generated year is stated and compared with the worst real one.
4. **Fee invariant:** the same portfolio with a higher fee ends worse on every path.
5. **Stable:** doubling the number of paths does not move the headline results beyond a stated tolerance.
6. **Fixed-rate twin:** with all randomness switched off the model gives the hand-checkable single path.

## 5. How a research paper gets added

For each paper I need three things from you: which slot it is for (section 2.1), which parts to implement and which to leave out, and whether it replaces the baseline or runs beside it.

Each added method then follows the same steps: (1) a one-page note of what the paper does and what data it needs, checked against what we hold; (2) the gaps, stated before any code; (3) built behind the same interface; (4) the checks in section 4; (5) results shown next to the baseline on the same test cases.

A method that needs data we do not have (for example fifty years of monthly returns for every class) is reported as not implementable as written, with the nearest version that is.

## 6. What could make this part distinctive

Ranked by how much I think each adds for the effort. All are compatible with the framework above; none is decided.

| # | Idea | What it is | Why it stands out | Data we hold for it |
|---|---|---|---|---|
| 1 | **Paired comparison with a confidence range** | Because every portfolio runs on the same paths, the engine can report the difference between the proposed and current portfolio path by path, with a range around it | It answers the project's real question, "is the proposal truly better or is it noise?", which a plain simulation of each side cannot | nothing extra |
| 2 | **Uncertain averages (slot F)** | Each path draws its own long-run average instead of assuming we know it | Honest about a ten-year dataset; most simulations understate risk by treating the average as certain | the long-run shares and bonds file gives the spread |
| 3 | **Several models, one verdict** | Run the same plan under different models and report whether the conclusion survives all of them | Shows the result does not depend on one modelling choice; papers you add become part of this | nothing extra |
| 4 | **Today's starting point (slot E)** | Bond returns start from today's yields; share returns are tempered when valuations are high | Forward-looking where most teams only look back | today's yield curves; share valuation history to 2023-09 in the long-run file |
| 5 | **Reverse stress test** | Search for the mildest market path that breaks the plan and report it in plain words | Turns "8% chance of failure" into "the plan fails if the first five years return less than X" | nothing extra |
| 6 | **Early-years risk made visible** | Report how much of the failures come from bad early retirement years | Explains to a client why two portfolios with the same average differ | nothing extra |
| 7 | **Fewer paths, same accuracy** | Paired and balanced random draws that cut noise | Lets the full tax engine run inside the time limit | nothing extra |
| 8 | **Crisis co-movement (slot B)** | Classes fall together more in bad times | Diversification benefits are not overstated | ten years only, including 2020 and 2022: thin |

My pick if only three are done: 1, 2 and 3. They need no new data, they are defensible with a short history, and they directly serve the comparison engine.

## 7. Limitations

| # | Limitation | Effect |
|---|---|---|
| 1 | Ten years of prices, mostly rising markets | swings and co-movement rest on one period; averages cannot come from it at all |
| 2 | Averages are stand-ins (RE-36), and several classes share one figure | differences between share classes are understated |
| 3 | Gold and commodities and crypto have no long-run average in our data (O-16) | whatever is chosen is an assumption |
| 4 | No web sources (RE-31) | no outside forecasts or longer histories unless the team supplies them |
| 5 | Asset-class level | a single stock is its class plus extra swing, not the real company |
| 6 | Fund payment character is unknown for many payments | income split by tax character is partly assumed |
| 7 | Variable-annuity sub-accounts have no prices; indexed annuities have no return data | proxies or client terms, flagged |
| 8 | Inflation is the team's single Path A (RE-100), with no shocks | a stressed or random inflation would need a method and data (O-38) |
| 9 | Each added paper method inherits limitation 1 | a sophisticated model fitted to ten years is still fitted to ten years |

## 8. Open decisions

| ID | Question | My suggestion |
|---|---|---|
| RE-36 | Confirm the stand-in table for averages | as proposed |
| O-16 | Average for gold and commodities and for crypto | zero above inflation, flagged "assumed", or a gold history from the team |
| O-21 | Monthly internal step (RE-53)? | decided 18 Nov: the model supplies monthly returns to the engine (RE-144) and estimates from daily history (RE-138) |
| O-22 | Which distinctive ideas from section 6 to take | 1, 2 and 3 |
| O-23 | Which papers, and which slot each is for | waiting for the papers |
| O-24 | Extra swing for a single stock: from its own ten-year history, or one figure for all stocks | its own history, with a floor |
| O-12 | Number of paths | set after the tax call's speed is known |

## 9. Build order for this part
1. Data layer: monthly return history per class, with a coverage report.
2. Calibration: the swings and co-movement table, shown to the user before use.
3. Fixed-rate generator (the hand-checkable twin).
4. Baseline Monte Carlo, passing the checks.
5. Paired comparison output (idea 1).
6. Paper methods, one at a time, each shown next to the baseline.
