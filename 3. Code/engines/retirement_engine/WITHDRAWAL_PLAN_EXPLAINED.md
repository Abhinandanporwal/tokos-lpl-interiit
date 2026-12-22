# The withdrawal plan, explained

Written 15 Nov 2026. A reading guide to `WITHDRAWAL_PLAN.md`: what each decision is, why it was made, how it works, what else it could have been, and how much it matters. Nothing here is a new decision; the rule IDs (RE-n) point to `ASSUMPTIONS.md`. Terms in *italics* are explained in section 6.

**Status (16 Nov):** the plan is built and tested in `retirement/engine.py`. "Tested" in the ratings below means the earlier scratch test on a made-up client (federal tax only, one return for every account), which shows direction, not numbers. The 16 Nov decisions are marked in the tables.

## 1. The plan in one view

Each retirement year the engine does this, in order:

1. Work out the year's **amount**: the client's *withdrawal rate* times their wealth in the first withdrawal year, kept at the same buying power afterwards.
2. Add any **one-off need** the client stated for that year.
3. Take what the law forces out first: *required distributions*. Payments from an annuity in the portfolio also count toward the amount.
4. Draw the rest from the accounts in a fixed order: excluded wealth, taxable, tax-deferred, Roth.
5. Add **Social Security and pensions on top**. They are not part of the amount.
6. Pay the year's tax out of that money.
7. If every account is empty, record a shortfall. The first such age is the *depletion age*.

The plan never looks at prices. It is the same set of rules whatever markets do.

## 2. A small example (made-up numbers)

A client retires at 67 with 1,000,000 and a rate of 0.04. Social Security pays 24,000.

| | Age 67 | Age 75 |
|---|---|---|
| Amount from the portfolio | 40,000 | 40,000 in 2026 dollars (more in that year's dollars, because prices rose) |
| Of which forced out by law | 0 | say 15,000 from the IRA |
| Of which drawn in the fixed order | 40,000 | 25,000 |
| Social Security, on top | 24,000 | 24,000 |
| Money before tax | 64,000 | 64,000 |

## 3. Every decision: what, why, how, alternatives, how much it matters

"Matters" is my judgement, backed by the scratch test only where it says "tested".

### A. How much

| # | Decision | Why | How it works | Other choices | Matters | Decided by |
|---|---|---|---|---|---|---|
| A1 | The persona's `withdrawal_rate` sets the amount (RE-2) | It is the input the problem statement asks us to document for each persona | rate times wealth | Use the persona's income need in dollars | **Very high.** Tested: raising spending by about a quarter took the share of failed market paths from about 2% to 25 to 30% | You |
| A2 | The rate applies to wealth in the first withdrawal year (RE-21) | A 40-year-old's wealth today says little about wealth at 67 | The amount is fixed in the year withdrawals start, separately on each simulated path | Wealth today | High for anyone still working (37 of 54 personas) | You |
| A3 | Already-retired clients use today's wealth (RE-39) | Their first-year wealth is not in the data | rate times wealth on the valuation date | Ask the client for their current withdrawal | Medium: affects 17 personas | You |
| A4 | Total wealth includes excluded wealth (RE-3) | You decided it can be spent | Portfolio value plus the excluded amount | Portfolio only | Medium: excluded wealth is about 12% of wealth on average | You |
| A5 | The same buying power every later year (RE-13) | It is what the persona's `constant_real` setting means, and it answers "is 4% too little by 90" | The amount stays fixed in 2026 dollars | The same dollars with no rise; a share of the balance each year; an amount that falls with age | **High.** Tested: without the rise, spending fell by about 29% by age 90 | Me, not confirmed |
| A6 | **The amount is after tax (RE-84, decided 16 Nov; replaces RE-23)** | You decided the client must receive the amount after tax | The engine solves, each year, for the gross withdrawal whose own tax leaves exactly the amount | A before-tax amount (simpler, but the client's income wobbles with tax) | High: larger withdrawals and money lasting less long (test case 1, first year: 24,393 taken from the portfolio to deliver 22,400, against 22,400 before) | You |
| A7 | One-off needs are extra withdrawals in their year (RE-50) | The client told us the expense is coming | `liquidity.needs` amounts are added in their year, same account order | Ignore them | Low to medium: filled for 36 personas, usually small sums | You |
| A8 | Nothing changes when a spouse dies (RE-49) | You dropped the idea; no persona states a death year | No rule | Cut the amount by the survivor share | None for the current personas | You |
| A9 | `life_events` is ignored for now (RE-51) | You parked it | Runs on those personas are flagged | Model state moves and inheritances | Low now: 2 personas have entries | You |

### B. What counts toward the amount

| # | Decision | Why | How it works | Other choices | Matters | Decided by |
|---|---|---|---|---|---|---|
| B1 | Social Security and pensions come on top (RE-37) | The rate is a share of wealth, and these are not wealth the client holds | They are added to the client's money after the withdrawal | Subtract them from the amount, so the portfolio is drawn less | **High**: it changes how fast the portfolio is drawn for every client with a benefit (all 54 have one) | You |
| B2 | Required distributions and portfolio annuity payments count inside the amount (RE-37) | That money leaves the portfolio, so it is a withdrawal | They are taken first; the fixed order covers only the rest | Treat them as extra | Medium: grows with age and IRA size | You |
| B3 | A required distribution above the amount pays its own tax, and the rest is reinvested (RE-46) | Otherwise that tax eats the client's spending. Tested: an IRA-heavy client's spendable money fell from about 59,900 to 52,500 by 90 | Surplus, less its tax, goes into the taxable account | Let the client spend the surplus | Medium for IRA-heavy clients | Me, not confirmed |

### C. Which account first

| # | Decision | Why | How it works | Other choices | Matters | Decided by |
|---|---|---|---|---|---|---|
| C1 | Order: excluded wealth, taxable, non-qualified annuity, tax-deferred, Roth (RE-40) | The widely used order, easy to explain: spend the least tax-sheltered money first and let sheltered money grow longest | Each pool is emptied before the next is touched | In proportion from every pool; Roth first; filling a tax bracket from the IRA each year | **Low.** Tested: all six orders tried were within about 1 to 4% of each other | Me, not confirmed |
| C2 | Excluded wealth goes first (RE-22) | It grows slowest (a cash rate), so spending it first keeps faster-growing money invested | First pool in the order | Last | Low to medium; costs more tax early because of C3 | Me, not confirmed |
| C3 | Excluded wealth is taxed in full as ordinary income (RE-5) | We do not know what it is made of, and overstating tax is the safe direction | Whole withdrawal added to ordinary income, flagged "assumed" | Tax by component, once the portfolio format gives a breakdown | Medium for clients with a lot of excluded wealth | You |
| C4 | Inside a pool, sell each holding in proportion to its value, oldest *lot* first (RE-28) | No judgement about which holding is better; the tax engine only supports oldest-first | Pro-rata across holdings, first-in-first-out within one | Sell losers first, or highest-cost lots first, to cut tax | Low to medium: smarter lot choice saves some tax | Me, not confirmed |
| C5 | A second plan drawing in proportion from every pool is also built (RE-48) | It did as well or better in the test, and the real tax engine should judge | Same interface, different order rule | Build only one | Low: it is a comparison, not a change | Me, not confirmed |
| C6 | No rebalancing (RE-30) | Rebalancing means assuming the client sells and buys, which a static plan may not assume | Holdings drift with the market | Yearly rebalancing to the starting mix | Medium: the mix of shares and bonds drifts over decades | Me, not confirmed |

### D. What law or a contract forces

| # | Decision | Why | How it works | Other choices | Matters | Decided by |
|---|---|---|---|---|---|---|
| D1 | Required distributions are taken first, from the age the tax table gives (RE-45) | It is the law; missing one is penalised | Prior year-end balance divided by the factor for the owner's age | None | High in later years. The factors for ages 72 to 120 are in the tax data since the 15 Nov merge | Me, not confirmed |
| D2 | Before 59 and a half, penalised accounts move to the end of the order (RE-43) | Drawing them early costs an extra 10% | Tax-deferred, Roth and non-qualified annuity go last until the owner reaches the age | Model the legal exceptions to the penalty | Medium, for 3 personas who withdraw at 55 to 57 | Me, not confirmed |
| D3 | The whole Roth counts as penalised before 59 and a half (RE-44) | The portfolio format does not record Roth contributions, which could come out free | Roth treated like the other penalised pools | Add a contributions field to the format | Low to medium; overstates the penalty | Me, not confirmed |
| D4 | An annuity with a scheduled income is never drawn (RE-41) | It was bought to pay that income; cashing it defeats it and may cost a surrender charge | Left alone; its payments count toward the amount | Allow it as a last resort | Low | Me, not confirmed |
| D5 | A holding inside its surrender period is drawn last in its pool (RE-29) | Avoids a charge that a dated contract term makes avoidable | Skipped until the period ends or nothing else is left | Draw it pro rata and pay the charge | Low | Me, not confirmed |
| D6 | Health savings and restricted accounts are never drawn (RE-42, RE-26) | They are not general spending money | Carried and reported only | Count them | Low: no persona's portfolio is known to hold them | Me, not confirmed |

### E. The frame around it

| # | Decision | Why | How it works | Matters | Decided by |
|---|---|---|---|---|---|
| E1 | The plan is static (RE-27) | We cannot assume how a client reacts to markets | Rules fixed on day one, no price trigger | **Very high**, see section 4 | You |
| E2 | 2026 tax law every year (RE-1) | One fixed present-law set, as the project decided | The tax part applies 2026 rules to every year | Medium | You |
| E3 | Everything in 2026 dollars (RE-12) | Matches the personas and the fixed tax law | Inflation only touches fixed payments and cost basis | Medium | Me, not confirmed |

## 4. What could change the result most

Ranked by my judgement of size. Only the first three were touched by the scratch test.

| Rank | Choice | Why it is big | Open to us? |
|---|---|---|---|
| 1 | **The rate itself** | It decides whether money lasts far more than any rule here | It is a client input. The engine can report the highest rate that survives, as a fact |
| 2 | **Static versus flexible spending** | A plan that cuts spending after bad markets survives far more often. This is the largest design lever in retirement planning | Closed by your static rule. A fixed schedule that falls with age is still allowed |
| 3 | **Before-tax or after-tax amount** (A6) | Decides whether the client or the portfolio absorbs tax swings | Open |
| 4 | **Social Security claim age** | Claiming later raises the benefit for life | A client input, not ours |
| 5 | **Moving IRA money to a Roth in low-income years** | Can cut lifetime tax for IRA-heavy clients | Not assumed. A proposed portfolio could state it as an action |
| 6 | **What excluded wealth really is** (C3) | Full taxation overstates tax; a breakdown would fix it | Needs a change to the portfolio format |
| 7 | **State tax** | Varies from zero to high by state, and changes which account is cheapest | Comes with the real tax engine |
| 8 | **Account order** (C1) | Small: about 1 to 4% in the test | Open, cheap to compare |

## 5. What you can improve, in order of usefulness

1. (Done 15 Nov: the required-distribution factors arrived with the main-branch merge.) **Set the last age the projection runs to**, now that the personas carry no plan-until age.
2. (Decided 16 Nov: after tax, A6.)
3. **Confirm or change the "not confirmed" rows above.** The ones with real effect are A5, B3, C1, C6 and D2.
4. **Pension amounts.** 20 personas list a pension and every amount is 0. If real pensions are meant, the amounts are needed.
5. **Ask the portfolio owner for two fields:** a breakdown of excluded wealth, and Roth contributions. They remove two deliberate overstatements (C3, D3).
6. **Allow a falling-with-age amount** as a second static amount rule, if you want something between "fixed" and "flexible".

## 6. Terms

### Financial
| Term | Meaning |
|---|---|
| Withdrawal rate | The share of wealth taken out in the first year of withdrawals |
| Buying power (real terms) | What money can buy after allowing for rising prices. "2026 dollars" means amounts stated in today's prices |
| Taxable account | An ordinary investment or bank account. Dividends and gains are taxed as they happen |
| Tax-deferred account | An IRA or 401(k). No tax while the money is inside; withdrawals are taxed as ordinary income |
| Roth | An account funded with already-taxed money. Qualified withdrawals are tax-free |
| Annuity | A contract with an insurer that later pays an income. "Non-qualified" means bought with already-taxed money |
| Surrender charge | A fee for taking money out of an annuity in its early years |
| Required distribution | The minimum the law makes an owner take from tax-deferred accounts each year from a set age |
| 10% additional tax | An extra tax on most withdrawals from retirement accounts before age 59 and a half |
| Excluded wealth | Client wealth with no price data (life-insurance cash value, trusts, savings bonds, pension lump sums). Not in the portfolio record |
| Lot | One purchase of a holding, with its own date and cost |
| Cost basis | What was paid for a holding. Gain is the sale price minus this |
| Ordinary income | Income taxed at the normal rates, as opposed to long-term gains, which have lower rates |
| Rebalancing | Selling and buying to bring a portfolio back to its intended mix |
| Depletion age | The age at which the money runs out |
| Shortfall | The part of a year's amount that could not be paid |

### Technical
| Term | Meaning |
|---|---|
| Static plan | Rules fixed at the start that never react to prices |
| Pool | All accounts with the same tax treatment, drawn as one group |
| Pro rata | In proportion to size |
| First-in-first-out | The oldest lot is sold first |
| Simulated path | One possible future run of market returns produced by the price model |
| Persona | The client record: age, income, wealth, plans |
| CI | The portfolio record: accounts, holdings, lots |
| Flag | A label attached to a result saying an assumption was used |
| Scratch test | A throwaway calculation used to compare ideas; not part of the engine |
