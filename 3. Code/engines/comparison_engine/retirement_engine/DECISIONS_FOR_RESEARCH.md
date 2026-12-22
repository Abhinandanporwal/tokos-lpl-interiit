# DECISIONS_FOR_RESEARCH: choices that can vary a lot and must be tested, not guessed

Opened 18 Nov 2026 on the project lead's instruction: every decision where the options can give very different results is listed here, gets a default so the engine runs, and is later decided by measurement. Each default is a placeholder, **not** a finding. Anything with an assumed number (a floor, a band) is also in `ASSUMPTIONS.md`.

**How every item is tested (one method, so results compare):**
1. Same scenario set (same paths) for every option: differences are then paired path by path, which removes most of the noise.
2. Choose on one set of paths, confirm on a **fresh set drawn with another seed** (hold-out). An option that wins only on the first set is noise.
3. Use a coarse grid of values, not a fine one, and look for a **plateau** (a region where results barely move) rather than a sharp peak. Between near-equal options pick the simpler or cheaper one unless the gap clearly exceeds the interval.
4. Repeat under more than one price model (package C idea 3): a winner that depends on one model's averages is a property of the model, not of the option.
5. Measures reported for each option (facts only; the engine never says "better"): ending wealth (mean and low percentiles), years the money lasts, total tax, total trading cost, number of trades, drift from target, tax paid because of the option.
6. Number of paths: no fixed number is right. Start with 1,000 per option; the noise in a paired difference falls with the square root of the path count, so look at the interval of the difference and add paths until it is narrow compared with the effect you care about. Keep as many again, with a new seed, for the hold-out. Latency decides what is affordable (O-12; the tax-team speed-up of `policy.find` would cut it a lot).

| ID | Decision | Options | Default now | Why it is open | Status |
|---|---|---|---|---|---|
| R-1 | Rebalancing on or off | off / calendar / bands / both / via cash flows | off in the engine; the user's test setting: calendar 3 months + band 10% | rebalancing controls risk, does not reliably raise return; tax and cost can outweigh it | to test |
| R-2 | Check interval | 1, 3, 6, 12 months | 3 | more frequent: more trades, costs, short-term gains | to test |
| R-3 | Band size | relative 5 / 10 / 20 / 25%, absolute 3 / 5 points, both ("5/25" style) | relative 10% | scale and cost trade-off; no source in our data | to test |
| R-4 | Band shape | relative to target, absolute points, hybrid | relative | small classes trip often under relative bands; large classes under absolute ones are slow | to test |
| R-5 | Trade size when triggered | back to target / back to the band edge | back to target (user) | the edge variant trades less | to test |
| R-6 | Minimum trade size | none / share of portfolio / dollars / cost rule | see plan section 9 | tiny trades cost more than they fix | to test |
| R-7 | Account order for trades | tax-advantaged first / taxable first / proportional | tax-advantaged first (user) | changes when tax is triggered and which account grows | to test |
| R-8 | Lot order when selling | oldest first / highest basis first | oldest first (user) | highest basis first defers gain to later sales; benefit depends on later tax years and is not a saving by itself | to test |
| R-9 | Lot order for rebalancing vs for withdrawals | same / separate | separate settings, both oldest first | rebalancing could use a different rule than the drawdown | to test |
| R-10 | Trading cost case and programme | favours / base / against column of `COSTS_V2`; whose per-trade charge (SAM's is used, RE-150) and whether trades inside a retirement account are charged at all | base, SAM charges on every trade | the client's programme is unknown | sensitivity |
| R-11 | Spread floor where data is missing or shows 0.00 | ETF shown as 0.00%: 0.01% full spread; no row or no spread: 0.05%; mutual and money-market funds: none (net asset value); crypto and unknown tickers: the 0.05% floor | as listed, flagged on every run that trades | the cost note says never use zero | assumed (RE-147) |
| R-12 | Use cash flows to steer (`via_cash_flows`) | off / on | off | works only as far as the cash flow allows | to test |
| R-13 | Withdrawal pool order (RE-40) | fixed order / proportional / other | the order set in `settings.json` | very large effect on lifetime tax | to test |
| R-14 | Frozen or indexed tax thresholds (O-36) | frozen / indexed | indexed with frozen as a sensitivity (RE-112) | project lead's major pending decision | pending (RE-140) |
| R-15 | Return averages (RE-36, O-16) | borrowed long run / ten-year window / package A's table / equilibrium on the paths | equilibrium on the paths (RE-168) | package A | **decided 30 Nov 2026 (V16): equilibrium, RE-168** |
| R-16 | Number of paths (O-12) | 200 / 1,000 / 5,000 | 200 for tests | tax-engine time | pending |
| R-17 | Trade timing and month counter | end of month after growth, counter from the first projected month vs a calendar anchored at 1 January | end of month, counter from the first projected month (RE-151) | changes which months rebalancing happens in; matters once real monthly paths exist | to test |
| R-18 | Cost treatment for tax | trading cost reduces a taxable gain vs not | not reduced (slightly overstates gain) | small, but a tax-engine input | to decide |
| R-19 | Return to the band edge instead of the target | target only built | target | the user chose full return to target (RE-143); the edge variant could trade less | not built |
| R-20 | Headline wealth statistic of the summary | mean / median and tenths / utility | median and tenths; the mean reported with its standard error only | the engine shows what is left for a typical client, not the return | **decided 1 Dec 2026 (V20): median and tenths, RE-169** |
| R-21 | Rate for carrying unpaid spending to the last age | zero / cash 1.96% / TIPS 2.50% / the portfolio's return | TIPS (equilibrium table) | an unpaid need is a near-certain real obligation; a rate that follows the scenario table would make the measure drift | **decided 1 Dec 2026 (V20): TIPS real risk-free rate, RE-170** |
| R-22 | Weight of a dollar of unpaid spending against a dollar left over | par (1 to 1) / needs weighted more / a utility with risk aversion | par | a missed need may hurt more than a smaller bequest; the weight is a judgement about the client, not a measurement | pending (RE-171) |
| R-23 | Comparison engine's wealth criterion | after-tax terminal wealth floored at zero / the same net of per-path unfunded spending | floored (comparison_engine_V24) | the floored median is 0 when half the paths run out and cannot tell portfolios apart; changing it changes verdicts, and the dominance rule is the project lead's | pending |
| R-24 | How the yearly spending amount is set | withdrawal rate x wealth in the first withdrawal year / the stated income need / one derived from the other / a rate on one projected path | two independent modes, `withdrawal_rate` the default | the rate keeps a plan affordable, the need is the client's own figure; the projected-path base was rejected | **decided 1 Dec 2026 (V21): two independent modes, RE-172** |

Keep this table current: when an item is decided, change its status, record the evidence (which runs, which seed, which interval) and update `ASSUMPTIONS.md` the same day.
