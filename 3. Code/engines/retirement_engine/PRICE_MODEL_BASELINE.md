# BASELINE PRICE MODEL: Monte Carlo

Written 15 Nov 2026. **Design only: the baseline is not built (a fixed-rate placeholder is).** Exact formats: `PRICE_MODEL_SPEC.md`. This is the first model to sit in the framework of `PRICE_MODEL.md`. It is deliberately plain: every later model (from research papers or from the distinctive ideas) is compared against it. Rule IDs point to `ASSUMPTIONS.md`, which wins if the two disagree. All recommendations here are mine and not confirmed unless tagged [User].

## 1. What it does, in plain words

It imagines many possible futures. In each one, every month, each asset class gets a random return. The randomness is tuned so that, over many futures, each class shows the long-run average we chose, the size of swings it had in our data, and the same tendency to move with the other classes. Twelve months are compounded into a year and handed to the engine.

## 2. The recipe

| Step | What happens | Where the number comes from |
|---|---|---|
| 1 | Pick the classes to simulate: the 11 asset classes that have price data | CI `exposure_class`; table in section 3 |
| 2 | Give each class a long-run average return above inflation | the stand-in table (RE-36), not our ten-year window |
| 3 | Give each class a size of swing | our own monthly history, 2016 to 2026 (section 3) |
| 4 | Give each pair of classes a co-movement figure | our own monthly history (section 3) |
| 5 | Each month, draw one random return per class so that steps 2 to 4 hold | a standard method for correlated random draws, from a fixed seed |
| 6 | Compound 12 months into a yearly return | arithmetic |
| 7 | Split each yearly return into income and price change | the holding's yield and tax character from the data |
| 8 | Map the class to each holding | subtract the fund's fee (RE-52); add extra swing for a single stock; contract terms for annuities and deposits |
| 9 | Store the scenario set | seed, settings, hash (RE-54) |

### 2.1 Choices inside the recipe

| ID | Choice | Why |
|---|---|---|
| RE-58 | Returns are drawn on a compounding scale (the logarithm of growth), not as plain percentages | a return can then never be worse than minus 100%, and months compound correctly |
| RE-59 | The stand-in average is read as a **compound** yearly rate (what an investor actually earned per year over the period) | that is how the figures were measured from the long-run file |
| RE-60 | Each month is independent of the last | in our data the month-to-month carry-over is close to zero for every risky class (section 3.3) |
| RE-61 | Cash is **not** random: it earns its average every month | its swing is tiny (1.2% a year) and its returns carry over strongly from month to month (0.68), so independent random draws would misdescribe it |
| RE-62 | One fixed co-movement table for all market conditions | simplest; the data gives limited support for anything richer (section 3.2) |
| RE-63 | The averages are treated as known exactly | simplest; "uncertain averages" is distinctive idea 2 in `PRICE_MODEL.md` and is built on top |
| RE-64 | Classes not simulated: `individual_stock` rides on the US shares class plus its own extra swing (O-24); `annuity` and `bank_deposit_cd` follow their contract or deposit rate | no class-level price series exists for them |
| RE-65 | Inflation is the team's fixed Path A (RE-100), not random | it is the team's decided path; see `INFLATION_REVIEW.md` |

## 3. What our data says (scratch calculation, 15 Nov 2026)

One representative fund per class, monthly returns above inflation, payments included, December 2016 to October 2026 (117 months; bitcoin 88 months from 2019). One price source and one payment source per product, as the data's rules require. The script is in the scratchpad, not in the project. **These are evidence for the design, not adopted inputs:** the real data layer will use every product in a class, not one.

### 3.1 Swings, and why the averages cannot be used

| Asset class | Fund used | Average a year in our window | Swing a year | Worst month | Worst 12 months | Deepest fall |
|---|---|---|---|---|---|---|
| US large shares | VOO | 9.6% (see note) | 15.6% | -12.5% | -24.4% | -28.7% |
| Growth shares | QQQ | 16.4% | 19.4% | -13.9% | -36.6% | -36.6% |
| Total, mid and small shares | VTI | 10.7% | 15.9% | -13.5% | -24.4% | -28.7% |
| International shares | VXUS | 5.6% | 15.2% | -15.9% | -30.8% | -34.6% |
| Balanced funds | VBIAX | 5.8% | 10.7% | -8.1% | -22.7% | -25.5% |
| Bonds | BND | -1.8% | 5.6% | -4.6% | -21.6% | -30.3% |
| Inflation-protected bonds | TIP | -0.9% | 5.4% | -7.0% | -18.4% | -22.3% |
| Cash and bills | BIL | -1.1% | 1.2% | -1.2% | -8.2% | -14.3% |
| Listed real estate | VNQ | 2.3% | 17.8% | -18.9% | -30.7% | -38.7% |
| Gold | GLD | 7.9% | 15.6% | -11.8% | -15.4% | -29.0% |
| Bitcoin | BTC | 50.1% | 74.9% | -38.0% | -72.0% | -75.2% |

All figures are after inflation. The window averages show why stand-ins are needed: growth shares at 16% and bitcoin at 50% a year cannot be projected for 30 years, and bonds and cash lost value after inflation in this decade, which is not their long-run behaviour either.

Note on VOO: most of its payment rows have no ex-dividend date, so my calculation picked up only part of its dividends and its average is understated. The swing is not affected. The data layer must fall back to the record or payable date (O-26).

### 3.2 Co-movement (1 = move together exactly, 0 = unrelated), 88 common months

| | Large | Growth | Total | Intl | Balanced | Bonds | TIPS | Cash | Real estate | Gold | Bitcoin |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Large shares | 1.00 | 0.91 | 1.00 | 0.84 | 0.98 | 0.49 | 0.58 | 0.07 | 0.80 | 0.20 | 0.34 |
| Bonds | 0.49 | 0.47 | 0.50 | 0.57 | 0.65 | 1.00 | 0.89 | 0.40 | 0.63 | 0.41 | 0.24 |
| Gold | 0.20 | 0.17 | 0.18 | 0.39 | 0.25 | 0.41 | 0.42 | 0.22 | 0.24 | 1.00 | 0.16 |
| Bitcoin | 0.34 | 0.31 | 0.36 | 0.24 | 0.36 | 0.24 | 0.31 | 0.10 | 0.33 | 0.16 | 1.00 |

(Four rows of the eleven shown; the full table is in the script's output.)

What stands out: the share classes move almost as one (0.84 to 1.00), so holding several of them diversifies little. **Bonds moved with shares (about 0.5) in this decade**, mostly because both fell in 2022. Over longer history bonds have often moved against shares, so this window may understate what bonds do for a portfolio. That is a limitation of our data, not something the baseline can fix.

In the eight worst months for US large shares, the other classes fell on average: growth -8.8%, international -8.1%, real estate -8.0%, balanced -5.7%, gold -2.0%, inflation-protected bonds -2.0%, bonds -1.6%, cash -0.1%, while bitcoin rose 2.5%. Eight months is too few to build a crisis rule on.

### 3.3 Is a plain bell curve good enough?

| Check | Bell curve predicts | Our data shows | Reading |
|---|---|---|---|
| Months more than 2 swings from the average | 4.6% | 3.4% to 6.0% for risky classes; 7.7% for cash | slightly more extreme months than a bell curve, not dramatically |
| Months more than 3 swings away | 0.3% | 0% to 1.1% | too few months to judge |
| Carry-over from one month to the next | 0 | -0.16 to +0.18 for risky classes; 0.68 for cash | independence is fair for risky classes, wrong for cash |

So the baseline's shape is a reasonable first model for monthly data. It will still understate rare disasters, which ten years of data cannot measure either way.

## 4. How each decision changes the output

The engine's main outputs are the middle outcome (typical ending wealth), the spread (how far good and bad futures are from it), and the failure share (how often money runs out). Sizes are arithmetic illustrations, not engine results.

| Decision | What it moves | Direction and rough size |
|---|---|---|
| **Long-run average of each class** (RE-36) | the middle outcome, strongly; the failure share | One point a year more is about 28% more wealth after 25 years, and 35% after 30. The most sensitive input in the whole engine |
| **Reading the average as compound, not simple** (RE-59) | the middle outcome | For shares the two readings differ by about 1.2 points a year (half the swing squared). The compound reading gives the higher outcomes |
| **One average for every share class** (RE-36b) | which portfolio looks better | Growth and international funds get no return edge over a broad fund; they differ only by swing and fee. A proposed portfolio cannot win by tilting to a class that did well recently |
| **Zero above inflation for gold and crypto** (O-16) | portfolios holding them | They add swing without growth, so they lower the middle outcome and raise the failure share in proportion to their weight |
| **Subtracting each fund's fee from its average** (RE-52) | fee differences between portfolios | A 1 point higher fee is about 22% less wealth after 25 years. Without this, fund fees would not show up at all |
| **Size of swings** (from our window) | the spread and the failure share; the middle barely | Larger swings widen the gap between good and bad futures and raise failures, most of all when withdrawals have started |
| **Co-movement table** (RE-62) | the spread of mixed portfolios | Higher co-movement means less benefit from mixing. Our window's bond figure (0.5 with shares) makes a balanced portfolio look riskier than a longer history might |
| **Bell-curve shape** (RE-58) | the worst futures | Understates rare disasters; little effect on the middle |
| **Independent months** (RE-60) | long-run spread | No "bad decade" clustering beyond chance, so long bad runs are rarer than in a model with crisis states |
| **Cash not random** (RE-61) | almost nothing | Cash-heavy portfolios show slightly too little spread |
| **Averages known exactly** (RE-63) | the spread and failure share | Understates both. With uncertain averages the worst tenth of outcomes gets clearly worse |
| **Inflation path** (RE-100) | fixed payments and tax on gains | Small: the projection is in 2026 dollars, so only annuity payments without a cost-of-living rule and cost basis are touched |
| **Monthly steps inside** (RE-53) | accuracy of fitting, not the yearly result | Negligible on outputs in this baseline |
| **Number of paths** (O-12) | how noisy the reported percentages are | A failure share of 8% from 1,000 paths is uncertain by about plus or minus 1.7 points; from 10,000 paths, about 0.5 |
| **Same paths for every portfolio** (RE-16) | comparisons | Makes the difference between two portfolios far less noisy than either result alone |
| **Representative fund or whole class** (O-27) | swings and co-movement | A single fund can be smoother or rougher than its class |
| **Which months are used for co-movement** (O-28) | co-movement | Using only months common to all classes (88) drops 2016 to 2019 for everything because bitcoin starts later |

## 5. What the baseline cannot show
1. Anything outside 2016 to 2026 behaviour in swings and co-movement.
2. Markets falling together more in a crisis than in normal times.
3. Rare disasters beyond a bell curve.
4. Long bad or good stretches beyond chance.
5. Doubt about the averages themselves.
6. Inflation that moves with markets.
7. Differences between share classes in long-run return.

Items 2 to 6 are exactly the slots in `PRICE_MODEL.md` section 2.1 where a research method can replace the baseline.

## 6. Checks before it is used
The six checks of `PRICE_MODEL.md` section 4, plus: the co-movement table must be mathematically valid for random draws (if not, the nearest valid table is used and the change reported).

## 7. Open decisions for the baseline

| ID | Question | My suggestion |
|---|---|---|
| RE-36, O-16 | stand-in averages; gold and crypto | as proposed; zero above inflation, flagged |
| RE-59 | read the stand-in as a compound rate | yes |
| O-24 | a single stock's extra swing | from its own ten-year history, with a floor |
| O-26 | payment rows with no ex-dividend date | use the record date, then the payable date, and report how many |
| O-27 | swings and co-movement from one representative fund, or from every product in the class | every product, value-weighted where a weight exists, else equal |
| O-28 | months used for co-movement | all months each pair shares, then repair the table if needed |
| O-12 | number of paths | decide after the tax call's speed is known; 1,000 while testing |
