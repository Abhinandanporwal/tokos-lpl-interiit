# The inflation path: how it is modelled, how good it is, and how it is used here

Written 16 Nov 2026. Reviews the team's **Path A** (`inputs/INFLATION_PATH_2026-11-16/`, pulled from the `main` branch, commit `e5bb33c`, three files, byte-identical to the repository). The team's own explanation is `inputs/INFLATION_PATH_2026-11-16/explanation.md`; this file is my check of it and my record of how it is wired into the engine. Rule IDs point to `ASSUMPTIONS.md`, which wins if the two disagree. Statements marked **[general knowledge]** are mine and not checked against a file here.

## 1. What it is

One deterministic line of yearly inflation rates for 74 projection years (about 2027 to 2100), plus the "price level" they build up (what costs 1 today costs 5.946 at the end). No randomness.

```
rate(n) = 2.40% + (3.93% - 2.40%) x 0.65^n          n = 1 ... 74
price level: P(0) = 1,  P(n) = P(n-1) x (1 + rate(n))
```

| Number | Value | What it is | Where it comes from |
|---|---|---|---|
| START | 3.93% | the latest measured yearly change of the CPI-W (urban wage earners), September 2026 | our own CPI-W series |
| LONG_RUN | 2.40% | the Social Security Trustees' assumed ultimate yearly rise of the CPI-W, middle case | the Trustees' 2026 long-range assumptions (a document I do not have here) |
| PERSISTENCE | 0.65 | how much of a year's gap from the long-run level carries into the next year | fitted by the team on December-to-December CPI-W changes, 1915 to 2025 |

In words: inflation starts at today's measured rate and the gap to 2.40% shrinks to 65% of itself each year (half-life about 1.6 years). The first years are 3.39%, 3.05%, 2.82%, 2.67%, 2.58%; from about year 20 it is flat at 2.40%.

## 2. How it is used in this engine

| Where | What the engine does |
|---|---|
| `config/inflation.json`, `inflation_case = path_a` (the default) | The engine reads the rates from the CSV, one per projected year (`price_models.inflation_series`), and checks the file's year numbering, the range of the rates and its hash |
| Price level | The engine multiplies the yearly rates into a price level (`inflation_index`, shown in each row's `nominal` figures) |
| Cost basis | Taxable lots and the after-tax basis of IRAs lose value in 2026 dollars each year by that year's rate, so gains are real gains |
| Fixed payments | A pension or annuity with no cost-of-living rule is a fixed nominal sum: its real value falls by the path's rates. Test case 3's annuity pays 6,000 / 1.095491 = 5,477 at the start of 2030 |
| Annuity crediting | An annuity's contract rate is converted to a real return with that year's inflation |
| Spending and Social Security | Held constant in 2026 dollars, which is the same as rising with this path (the team's items 1 and 2) |
| Returns | The price model supplies returns **after inflation**, so adding the path back (the team's item 3) would be undone again; the two routes give the same real figures |
| Tax thresholds | **A choice, see section 6.** The engine has two settings: `indexed_with_inflation` (the default, what the engine did before) and `frozen_2026` (the team's item 4) |

The path covers 74 years. A run that needs more (a client young enough to still be running past 2100) stops with a stated reason; the path is not extended.

## 3. What I checked, and the result

| # | Check | Result |
|---|---|---|
| 1 | The CSV equals its own formula for all 74 years, and each year's start price level equals the previous end level | **Yes**, largest difference 5 x 10^-7 percentage points |
| 2 | The CSV's hash equals the one the team states | **Yes** (`1181a959054aff14...`) |
| 3 | START from our own CPI-W: September 2025 318.139, September 2026 330.654 | **Yes**, 3.9338%. October 2025 is blank in our file, as the team says, so September is the latest clean twelve-month change |
| 4 | The team's printed averages (5, 10, 30, 74 years: 2.90, 2.68, 2.49, 2.44) | **Yes**, identical |
| 5 | Price level 5.946 at 74 years; 2.65 against 2.59 after 40 years if persistence were 0.24 | **Yes**, 5.946; 2.655 against 2.594 |
| 6 | "About 2.75% apart from the Trustees' near-term path (2.46% in 2027 then 2.40%)" | **Yes**, 2.75% after 74 years. The near-term rates themselves are the team's unverified teammate file |
| 7 | Market expectations in our data on 6 Nov 2026: 5-year 2.29%, 10-year 2.23% | **Yes**. The path averages 2.90% and 2.68% over the same spans, 0.4 to 0.6 points above the market |
| 8 | PERSISTENCE 0.65 | **Not reproduced on CPI-W**: our copy of the data holds CPI-U monthly back to 1913 but CPI-W monthly only from 2016 (CPI-W annual averages go back to 1913). On CPI-U (December to December, 1915 to 2025) I get **0.645**, consistent |
| 9 | The Trustees' 2.40% and the PDF's hash | **Not checked.** The PDF is not in this project and I may not use the web (RE-31). It agrees with what I recall of recent Trustees reports **[general knowledge]** |
| 10 | "As the organisers said, tax thresholds stay at today's amounts" | **Not found** in the organiser answers I could read in the project's earlier context file. It may be in material I do not have |
| 11 | "In a simulation the probability of lasting differed by at most 0.3 points between the two paths" | **Not reproducible**: their simulation is not provided |

## 4. How good is it

**As a central line: reasonable and well documented.** It is the expected path of a simple model in which inflation drifts back to a long-run level, which fits how inflation has behaved: a high year is usually followed by a somewhat high year.

**Tested against history (my test, CPI-U December to December).** At the end of each year from 1950 to 2015 I forecast the average inflation of the next 1, 5 and 10 years, using only the history up to then. The method (same shape, persistence 0.65, long-run level taken as the average so far) was scored against two simple rivals. Typical error in points a year (root mean square; lower is better):

| Forecast | 1 year | 5-year average | 10-year average |
|---|---|---|---|
| This method, made 1950 to 2015 | 1.94 | **2.00** | **2.04** |
| A flat long-run average | 2.92 | 2.45 | 2.27 |
| Last year repeated | 2.03 | 2.36 | 2.58 |
| This method, made 1985 to 2015 | 1.36 | **0.99** | **0.98** |
| A flat long-run average | 1.51 | 1.20 | 1.07 |
| Last year repeated | 1.55 | 1.24 | 1.37 |

So it beats both simple rivals at every horizon, but **its typical miss is 1 to 2 points a year on a five- or ten-year average**, which is large next to the 2.40% it is trying to hit. After 1985 it ran 0.7 to 0.8 points too high on average because the long-run average it used still contained the 1970s. This tests the shape, not the 2.40% figure.

**Where it is weaker:**

1. **Persistence and level come from different places.** The same regression that gives persistence 0.645 also implies a long-run level of **3.31%** (1915 to 2025), 2.77% (from 1985) and 2.55% (from 1992), yet the path settles at 2.40%. The speed is taken from history and the level from the Trustees. That is a deliberate choice, not an error, but it is not a fit.
2. **Persistence depends on the window**: 0.61 (from 1930), 0.73 (from 1960), 0.33 (from 1985), 0.29 (from 1992) on CPI-U. The team found 0.24 on CPI-W from 1985. Over 40 years this changes the price level by about 2% (2.655 against 2.594, verified), so the speed hardly matters.
3. **The level matters far more.** Average inflation over 10-year windows in CPI-U ran from -2.7% to 8.7% (tenth to ninetieth percentile -1.3% to 6.2%); over 30-year windows from 0.7% to 5.4% (median 3.15%, tenth to ninetieth 1.5% to 5.1%). The path's 2.40% sits below the 30-year median, near the post-1985 experience and the market's 2.23%. Three years since 1985 had inflation above 6% (1990, 2021, 2022).
4. **There are no shocks.** A single line cannot show an inflation spike or a long high-inflation stretch, which is the inflation risk that hurts a retiree most. The engine can only say "if inflation follows this line".
5. **The Trustees' level is a judgement** that the Trustees themselves chose between averages of 2.20%, 2.96% and 3.62% for different windows.

## 5. How much it matters here

On the three test cases to age 100 (fixed-rate placeholder returns, real tax, sample dividends; wealth at 100 in 2026 dollars):

| Case | Constant 2.23% (my earlier rate), indexed | **Path A, indexed (default)** | Path A, frozen thresholds | Constant 2.23%, frozen |
|---|---|---|---|---|
| 1, single retiree: wealth at 100 | 812,218 | **811,977** | 752,235 | 765,343 |
| lifetime tax | 45,446 | **45,599** | 95,741 | 85,487 |
| 2, working couple: wealth at 100 | 6,597,223 | **6,593,355** | 4,213,395 | 4,524,252 |
| lifetime tax | 1,587,606 | **1,588,276** | 2,346,108 | 2,221,200 |
| 3, early-retired couple: wealth at 100 | 580,395 | **556,317** | 530,064 | 558,223 |
| lifetime tax | 1,384 | **1,384** | 19,753 | 17,128 |

Two readings. **First, swapping my constant for the team's path changes almost nothing** (under 0.1% in cases 1 and 2; 4% in case 3, because its annuity pays a level amount and the path's early years are higher). The engine works in 2026 dollars with returns already after inflation, so inflation touches only fixed payments, cost basis and the nominal figures. **Second, the tax-threshold choice changes a lot**: freezing the thresholds cuts case 2's wealth at 100 by 36% and raises its lifetime tax by 48%; case 1's lifetime tax doubles. Under frozen thresholds the inflation level also starts to matter (case 2's wealth at 100: 5.02 million at 1.67%, 4.21 million on Path A, 3.55 million at 3.16%).

## 6. The one conflict with our engine: tax thresholds (O-36)

The team's note says thresholds "stay at today's amounts" and that this "costs some accuracy in later years, because incomes in future dollars drift into higher brackets". Our engine, built before the path arrived, works in 2026 dollars and applies the 2026 amounts to real income. That is the same as letting every threshold rise with inflation (RE-12). The two treatments give very different tax (section 5). I did not change the default silently. Both are built, switched by `tax_thresholds` in `config/settings.json` (or `--thresholds` in `run_case.py`), and every result says which one it used.

**Which is right is a decision for you and the team.** Frozen is what the team's note assumes and is conservative (it overstates tax if the law keeps indexing, as US law does for the brackets and the standard deduction **[general knowledge]**; the Social Security taxation bases and the capital-loss limit are already fixed in dollars by law, so both settings treat them the same way). Indexed matches how the law behaves for most amounts. My suggestion is `indexed_with_inflation` for the central case and `frozen_2026` as the stated stress case, unless the organisers' rule is confirmed in writing. I could not find that rule in the material I have.

## 7. Assumptions in this integration (mine unless noted)

| ID | Assumption |
|---|---|
| RE-100 | [User] Path A replaces my temporary constants as the default inflation. The old constants (2.23%, 1.67%, 3.16%) stay as labelled comparison cases only; the team states it uses no second path |
| RE-101 | The frozen-threshold treatment multiplies the year's facts by the price level at the start of the year, taxes them under the unchanged 2026 amounts, and divides the tax back. A carried capital loss is a fixed nominal sum. Both federal and state amounts are frozen. [Me, not confirmed] |
| RE-102 | Year *n* of the path is the engine's calendar year 2026 + *n*. The team defines year 1 as the twelve months after the valuation date (7 Nov 2026); the engine's year 1 starts on 1 January 2027, about two months later. The difference is under 0.5% of a year's inflation. [Me] |
| RE-103 | Price level and inflation are applied at the start and over the whole of each year, with withdrawals at the start of the year (RE-73). [Me] |
| RE-104 | A run longer than 74 years stops; it is not extended at 2.40%. [Me, not confirmed] |
| RE-105 | The persona field `profile.client_inflation_rate` (a client's own view) is not used; no record fills it. The team's note says it should override the default. Not built (O-37) |

## 8. Limitations

1. One path and no shocks: results are conditional on inflation following the line.
2. Start rate is one reading (3.93% over twelve months); the six-month annualised rate to October 2026 on the same series is 2.84% and the three-month 5.04%, so "the current rate" is uncertain by well over a point.
3. The long-run 2.40% is the Trustees' judgement; our own history gives 2.5% to 3.8% depending on the window; the market gives 2.23%.
4. The persistence was fitted on CPI-W and could not be reproduced on it here.
5. Everything is the CPI-W index. Persona amounts are in "2026 dollars" without saying which index; the team measures the CPI-U to CPI-W difference since 1990 as 0.03 points.
6. The path ends in 2100.
7. Inflation does not move with returns. The price model for returns is not built; when it is, the link between inflation and markets (slot D of `PRICE_MODEL_SPEC.md`) is a separate question.
8. In the default (indexed) setting inflation barely affects the result; it matters through fixed payments, cost basis and, if frozen thresholds are chosen, through tax.

## 9. Decisions and questions

| ID | Question | Suggestion |
|---|---|---|
| O-36 | **Frozen or indexed tax thresholds?** | Indexed as the central case, frozen as a stated stress case, until the organisers' rule is found in writing |
| O-37 | Should a client's own inflation rate (`profile.client_inflation_rate`) override the path? | Yes, as a constant for that run; not built |
| O-38 | A second, stressed path (an inflation shock) to show inflation risk, since one line cannot | The team says no second path; I suggest asking, because inflation risk is what a retiree fears |
| O-39 | Ask the team for CPI-W monthly history before 2016 and the Trustees' document, so persistence and the 2.40% can be checked here | Yes |
