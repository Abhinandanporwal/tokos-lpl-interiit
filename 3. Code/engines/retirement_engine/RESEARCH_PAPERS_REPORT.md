# RESEARCH PAPERS: what each offers, and whether it is worth using

Written 15 Nov 2026. **A report only. Nothing here is implemented, and no paper has been chosen** [User, 15 Nov]. The three PDFs are in `research_papers/`. **How much of each paper was read:** paper 1 (a scanned copy): all 14 pages. Paper 2 (54 pages): the abstract and introduction, the data section, the conclusion of the yearly tests, the opening of the five-year tests, the table of earnings and dividend ratios, the part on the Campbell and Thompson restrictions, and the final conclusion; the remaining tables and sections were not read line by line. Paper 3 (24 pages): the introduction, the review of methods, the data and test results, the choice of block length, the ranking example and the conclusions; the derivations and the bias tables in its section 4.1 to 4.3 were skimmed, not checked. "Slot" refers to the generator slots in `PRICE_MODEL.md` section 2.1. Where a statement is my own reading or arithmetic and not the paper's, it says so.

| # | Paper | One-line content | Fit for us |
|---|---|---|---|
| 1 | Cooley, Hubbard, Walz (2003), *A comparative analysis of retirement portfolio success rates: simulation versus overlapping periods*, Financial Services Review 12, 115-128 | Runs the same withdrawal question through a Monte Carlo and through rolling slices of real history, and shows where the two disagree | A ready-made test for our engine, and the case for running more than one model |
| 2 | Goyal and Welch (2008), *A comprehensive look at the empirical performance of equity premium prediction*, Review of Financial Studies 21(4), 1455-1508 | Tests the published predictors of stock returns and finds that almost none beats the plain historical average | Tells us what not to build, and supports how we set the averages |
| 3 | Cogneau and Zakamulin (draft dated June 2012), *Block bootstrap methods and the choice of stocks for the long run*, Quantitative Finance | Shows that resampling blocks of history gives biased long-run risk unless the block length is chosen carefully, and how to reduce the bias | The rulebook for a "resample real history" model, if we build one |

---

## Paper 1. Cooley, Hubbard, Walz (2003)

### What it does
- **Question:** what share of retirement periods does a portfolio survive, for a given withdrawal rate, mix and length?
- **Two methods on the same inputs.** *Simulation:* random monthly returns drawn from fitted distributions, 1,000 runs per case. *Overlapping periods:* every 15, 20, 25 or 30-year slice of real history, each started one year after the last.
- **Data:** monthly, 1946 to 2001: the S&P 500, long-term high-grade corporate bonds, and consumer prices.
- **Cases:** withdrawal rates 3% to 12% of the starting value; five mixes from all shares to all bonds, rebalanced monthly; fixed-dollar withdrawals and inflation-adjusted withdrawals.
- **Its simulation is richer than a plain one:** shares, bonds and inflation are drawn separately with their co-movement (shares and bonds 0.39; inflation with shares -0.16, with bonds 0.11 in size, the sign being unreadable in the scan); inflation carries over from month to month (0.46); share returns are given a pull back toward their average.

### What it finds
- At low withdrawal rates the two methods agree. At higher rates, longer periods and bond-heavy mixes they diverge sharply: up to **47 points** (69% success by simulation against 22% by history, for 25% shares, 30 years, 7% fixed withdrawals).
- **Why:** the rolling-history method uses the middle years far more often than the first and last. January 1946 appears in one 30-year slice; January 1973 appears in all of them. The poor 1970 to 1981 stretch therefore dominates. Random simulation makes such a long bad run with high inflation unlikely.
- With inflation-adjusted withdrawals, both methods support about 4% for a half-shares portfolio over 30 years, taking 75% success as acceptable; wanting 90% lowers the rate by at least a point.
- The authors do not name a winner: it depends on which better describes the future, which cannot be known. They do give guidance: for long retirements an analyst may prefer simulation, because history offers only 27 overlapping 30-year slices, none independent of the others; for short periods at reasonable withdrawal rates the two agree, and rolling history may be preferred for being easier to explain than a "black box".

### Where we could use it
| Use | How | Slot |
|---|---|---|
| **A known-answer test for our engine** | Switch off tax, fees and our withdrawal extras, feed in the paper's stated inputs for a two-asset portfolio, and check that our simulation lands near its published success rates | the checks in `PRICE_MODEL.md` section 4 |
| **The argument for "several models, one verdict"** | The paper is direct evidence that the method chosen can move the answer by tens of points | distinctive idea 3 |
| **A template for inflation that moves with markets** | Its inflation has month-to-month carry-over and co-movement with shares and bonds | D |
| **A second model: rolling real history** | Possible only for shares, bonds and inflation, from the long-run file in our data (1871 to 2023, monthly). Our ten-year price data cannot give even one 15-year slice | G |

### Assumptions the paper makes
No taxes, no fees, no trading costs; monthly rebalancing; two asset classes; withdrawals at month end; one fixed length of retirement; the 1946 to 2001 statistics hold in the future; returns follow a bell curve on a compounding scale.

### Limitations for us
- **It has none of what makes our engine hard:** taxes, account types, required distributions, fees. So it can test our price model and withdrawal arithmetic, not the whole engine.
- **Monthly rebalancing** is the opposite of our no-rebalancing rule (RE-30). A test against the paper must switch rebalancing on for that test only.
- **Its numbers are from 1946 to 2001** and must not become our inputs. They are for reproducing its tables.
- **1,000 runs** leaves a few points of noise in each published figure, so a match can only be approximate.
- **The pull toward the average in share returns is weak evidence:** the paper itself reports it is not statistically different from zero after 1969.
- The rolling-history method needs decades of data per asset class, which we have for two classes only.

### Is it worth it?
**Yes, as a test and as an argument; cheap.** Reproducing a published table is the strongest outside check we can get without the web, and it costs little because the inputs are printed in the paper. As a source of a new model it adds little beyond what paper 3 covers better.

---

## Paper 2. Goyal and Welch (2008)

### What it does
- **Question:** can any of the well-known signals (dividend yield, earnings yield, the ten-year earnings ratio, book-to-market, interest rates and spreads, inflation, share issuance, and others) predict the stock market's return over cash?
- **Method:** each signal is tested the same way, on the same data to 2005 (yearly from 1871, monthly from 1927), both on the data it was fitted to and on later data it had not seen, against one benchmark: **the average return so far**.

### What it finds
- Most signals predict poorly, are unstable, and **do worse than the plain historical average** on data they had not seen. Much of their past success came from the 1973 to 1975 oil shock years.
- From 1975 to 2005 no signal worked reliably. One (share issuance) is left open; a few deserve a look at five-year horizons.
- Its conclusion for an investor: assuming the premium is "like it always has been" would have done as well as any model.
- Figures it reports for the average return of shares over cash: 4.85% a year (yearly swing 17.79%) for 1872 to 2005; 6.04% (19.17%) for 1927 to 2005; 4.03% (15.70%) for 1965 to 2005.

### Where we could use it
| Use | How | Slot |
|---|---|---|
| **Justifies our way of setting averages** | We use a long-run historical average (RE-36), not a forecast. This paper is the citation for that choice | calibration |
| **A caution on building a valuation signal for shares** | The ten-year earnings ratio is the share half of my own "today's starting point" idea (`PRICE_MODEL.md` section 6, idea 4). The paper's record for it is **mixed, not simply bad**: on yearly data it beat the historical average on unseen data when forecasts start in 1902, and did clearly worse when they start in 1965; on five-year returns it did worse from both starts; on monthly data from 1965 it did slightly worse. So it worked over the full century and failed in the last forty years of the sample. That weakens the idea; it does not rule it out. The bond half (start bonds from today's yields) is not what the paper tests | E |
| **Sizes the doubt about the average** | The average differs by about two points between its three periods. My arithmetic from its figures: with a 17.79% yearly swing over 134 years, the average itself is uncertain by about 1.5 points either way. That is a direct input for "uncertain averages" | F |

### Assumptions the paper makes
The tests are of one-year (and some monthly and five-year) predictions; mostly straight-line relationships; United States only; the return measured is shares over cash, not shares over inflation.

### Limitations for us
- **Its figures are not our figures.** Its averages are returns over cash; our stand-in (6.92%) is over inflation, from a different calculation. They cannot be swapped.
- **Data end in 2005.**
- **It is a contested result.** The paper itself tests the restrictions proposed by Campbell and Thompson (for example, never forecasting a negative premium) and reports that four signals then stay positive both on fitted and on unseen data (a consumption-based measure, share issuance, the dividend-price ratio and the Treasury-bill rate), with a fifth close. Later work, which is not in our folder and which I am recalling without a source here, has argued that combining many signals does somewhat better. None of that restores large, reliable predictability.
- **It says nothing about bonds, other asset classes, swings or co-movement.**
- It tests short-horizon prediction. It does not prove that today's valuations carry no information about the next thirty years; it shows that the published ways of using them did not work on unseen data.

### Is it worth it?
**Yes, and it costs nothing to use: there is nothing to implement.** Its value is as a defence of a simple choice and as a brake on an expensive one. If you wanted to stand out by adding return forecasting, this paper is the reason to spend that effort elsewhere.

---

## Paper 3. Cogneau and Zakamulin (2012 draft)

### What it does
- **Problem:** to judge risk over 15 or 20 years from a few decades of data, researchers resample history. Drawing single years at random destroys any link between one year and the next, so they draw **blocks** of consecutive years instead. Nobody had checked what block length is right.
- **Data:** yearly returns before inflation, 1946 to 2009 (63 observations), of four United States share portfolios from the Kenneth French data library: small, large, growth and value companies.
- **Step 1, is there a link between years?** A reshuffling test finds strong evidence that small and value shares pull back toward a trend (significant at horizons of 12 to 18 years for small, and 3 to 9 years for value), and **no such evidence for large and growth shares**.
- **Step 2, how wrong can blocks go?** Using a standard model (a price made of a permanent random part and a temporary part that fades), it measures the error of each resampling rule against the known true answer.

### What it finds
- Block resampling is **generally biased**. Fixed five-year blocks, and blocks as long as the horizon, both mislead.
- The direction: improper use **understates the risk** of a portfolio whose years are unrelated, and **overstates the risk** of one that pulls back toward its trend.
- The right block length depends on the horizon, the sample length and how strong the temporary part is: it shrinks toward one year when years are unrelated, and approaches the horizon when the temporary part dominates. So it cannot be chosen without a view of how returns behave.
- Different block lengths **change which portfolio ranks best**.
- **Recommendations:** prefer the version with random block lengths (the "stationary bootstrap" of Politis and Romano) because its results vary less and are generally less biased; prefer longer blocks to shorter; or apply a standard bias correction.

### Where we could use it
| Use | How | Slot |
|---|---|---|
| **The rulebook for a "resample real history" model** | If such a model is built, use random block lengths, justify the average length, and report the bias | G |
| **A warning label for that model** | With ten years of data a resampling model must not be presented as capturing long-run behaviour | limitations |
| **Support for independent years in the baseline** | It finds no year-to-year link in large and growth shares, which matches our own data and RE-60 | C |
| **A caution for the comparison engine** | A modelling choice can flip a ranking, which is the question the comparison engine asks | distinctive ideas 1 and 3 |

### What resampling could do with our data (my assessment, not the paper's)
- **On our ten years, all asset classes:** resampling whole months across every class at once keeps the real co-movement and the real extreme months, which the bell-curve baseline cannot. That is a real gain. But blocks can only be months long, so nothing about multi-year behaviour is learned, and the paper's bias results apply in full to any claim beyond that.
- **On the long-run file, shares, bonds and inflation (1871 to 2023, monthly):** here the paper's guidance applies properly. Resampling the three together would also carry the link between inflation and markets, and the bad stretches our ten years lack. It covers only those classes.
- **Either way the averages must be reset.** Resampled history reproduces the average of the period resampled. From our ten years that is the unusually high one, so the stand-in averages would have to be imposed on top. The paper does not deal with this.

### Assumptions the paper makes
Returns behave the same way throughout the sample; one portfolio at a time; the investor cares only about average and swing; the specific two-part price model, with a fixed fading rate; yearly data.

### Limitations for us
- **It studies one series at a time.** Our need is many asset classes together; the paper says the methods allow that but does not test it.
- **Its sample is 63 years and its horizons 2 to 20 years.** Ours is ten years and horizons of thirty or more. Its tables of best block lengths do not carry over.
- **The "best" block length rests on a model nobody can verify,** as the authors say themselves.
- It ranks portfolios by a reward-to-risk ratio, not by whether withdrawals survive.
- The copy is a draft dated June 2012; the published version may differ.

### Is it worth it?
**Only if a resampling model is built, and then it is essential.** On its own it adds no model. Its cost is low (it is guidance), but the model it guides is real work, and on ten years of data that model's honest claim is narrow: real co-movement and real extreme months, not long-run dynamics.

---

## Comparing the three

| | Paper 1 | Paper 2 | Paper 3 |
|---|---|---|---|
| Kind of contribution | a comparison of two methods | a negative finding | a correction to a method |
| Something to build? | a test; optionally a rolling-history model | nothing | nothing by itself; rules for a resampling model |
| Effort | low (test) | none | low alone; medium to high with the model |
| Works with our ten-year data? | the test: yes. Rolling history: no | yes (it is a citation) | partly: co-movement and extremes only |
| Needs the long-run file? | for rolling history | no | to be used properly |
| Covers taxes, accounts, fees? | no | no | no |
| Main risk in using it | treating its 1946 to 2001 inputs as ours | quoting its figures as ours | claiming long-run realism from short data |
| Value to the comparison engine | shows method choice moves results | keeps averages neutral between portfolios | shows method choice can flip a ranking |

**Where they agree.** All three point away from building year-to-year dependence for large United States shares: paper 1 reports its own effect vanishes after 1969, paper 2 finds return prediction unreliable, paper 3 finds no dependence in large and growth shares. That supports the baseline's independent months (RE-60).

**Where they pull apart.** Paper 1 builds a pull toward the average into shares; papers 2 and 3 give reasons to doubt it for large shares. Paper 1 is neutral between random simulation and real history; paper 3 says naive use of real history is biased.

**What none of them covers.** Fat tails, markets falling together in a crisis, calm and crisis states, any asset class other than shares and bonds, taxes. Of the seven generator slots, these papers speak to C (change over time), D (inflation link, paper 1 only), E (starting point, by warning against it), F (doubt about the averages, indirectly) and G (source of randomness). Slots A and B are untouched.

## Combinations

None is chosen. Effort is my rough judgement.

| Combination | What it is | What it gives | Effort | Weak point |
|---|---|---|---|---|
| **A. Baseline plus citations** | Baseline Monte Carlo; paper 2 cited for the averages and to size the doubt about them; paper 1's table reproduced as a test | A defensible, checked baseline. No new model | low | Not distinctive on its own |
| **B. A plus resampled recent history** | Add a second model: months resampled across all classes from our ten years, with random block lengths (paper 3) and averages reset to the stand-ins; results shown beside the baseline, in the spirit of paper 1 | Real co-movement and real extreme months for every asset class; a two-model verdict | medium | Still ten years; multi-year behaviour unknown |
| **C. B plus resampled long history** | Add a third model: shares, bonds and inflation resampled together from 1871 to 2023 | The bad decades, and the inflation link, that our ten years lack; paper 3 applied where it is valid | medium to high | Only three series; the other classes need a mapping rule, which is a new assumption |
| **D. Papers 1 and 2 only, no resampling** | A, plus paper 1's inflation design once your inflation dataset arrives | A richer inflation model without any resampling | low to medium | Leaves the co-movement limit of the baseline untouched |

**My view, if asked:** A is worth doing whatever else is chosen. B is the best value among the additions, because it fixes a real weakness of the baseline (bell-curve shape, one fixed co-movement table) with data we already hold, and it turns "several models, one verdict" into something concrete. C adds the most realism and the most new assumptions. This is a view, not a decision.

## What these papers do not change
The stand-in averages (RE-36), the static withdrawal plan, 2026 tax law, and the framework in `PRICE_MODEL.md` all stand as they were. One of my own earlier suggestions is weakened, not ruled out, by paper 2: tempering share returns by today's valuations (idea 4, share half).

## Handling note
Paper 1's scan carries the notice "Reproduced with permission of the copyright owner. Further reproduction prohibited without permission." The papers in `research_papers/` should not be pushed to a shared or public repository. The same holds for `inputs/ASSET_DATA`, whose own README says several inputs may not be redistributed.
