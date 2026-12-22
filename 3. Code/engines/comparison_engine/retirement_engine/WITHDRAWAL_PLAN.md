# WITHDRAWAL PLAN: design

Written 15 Nov 2026, annotated 16 Nov. **The plan is built (`retirement/engine.py`) and tested; the text below is the design as written on 15 Nov, with the 16 Nov decisions marked in place and listed in sections 10 and 11.** This file is the detail behind section 4 of `PLAN.md`. Every rule has an ID in `ASSUMPTIONS.md`; if the two disagree, `ASSUMPTIONS.md` wins. Tags: [User] decided by the user; [Me] my recommendation, not confirmed.

## 1. How to decide a withdrawal plan (the short brief)

A withdrawal plan is four decisions, taken in this order. Each later one matters less than the one before.

| Step | Question | Why it comes here | Where we stand |
|---|---|---|---|
| 1 | **How much each year?** | It decides whether the money lasts. In the tests below, spending level and the amount rule moved the result far more than anything else. | Decided: the persona's `withdrawal_rate`, then the same buying power each year |
| 2 | **What counts toward that amount?** | The same rate means different things if Social Security is inside it or on top of it. | Decided: Social Security and pensions come on top |
| 3 | **Which account first?** | It changes the tax bill, not the amount. In the tests it moved sustainable spending by about 1 to 4%. | Recommended: one simple order, with a second plan kept for comparison |
| 4 | **What exceptions does law or a contract force?** | Age rules and contract dates override the order whether we like it or not. | Designed in section 5; one data gap blocks it |

Two things a withdrawal plan is not: it is not a forecast (the price model does that), and it is not advice on what to buy (the proposed portfolio does that).

## 2. What "static" means here (RE-27 [User], RE-38 [Me])

The plan is a set of rules fixed on day one. It never contains a price trigger: no "sell if an asset falls 5%", no market timing, no judgement about which holding is better.

Allowed, because the rule is fixed and only the arithmetic uses a balance: a required distribution (law says balance divided by a factor), selling holdings in proportion to their value, and the first-year amount of someone who retires in the future (the rate times whatever the wealth is then).

Not allowed: changing the amount, the order or the holdings because of what markets did.

## 3. How much (the amount rule)

| ID | Rule | Tag |
|---|---|---|
| RE-2, RE-21 | First withdrawal year: `withdrawal_rate` times total wealth (portfolio plus excluded wealth) in that year. | [User] |
| RE-39 | **Someone already past `withdrawal_start_age` on the valuation date** (17 of the 54 personas, counted 15 Nov): the rate is applied to wealth on the valuation date, because their wealth in the true first year is not in the data. | [User] |
| RE-13 | Every later year: the same amount in 2026 dollars, so it rises with inflation in future dollars. | [User], confirmed 16 Nov |
| ~~RE-23~~ RE-84 | **Replaced 16 Nov: the amount is AFTER tax** (the client receives it after tax; the gross withdrawal and its tax are shown beside it). | [User] |
| O-15 | `spending_pattern: declining` has no rule in the persona files. All 54 personas are `constant_real` (counted 15 Nov), so it is not designed now. | [Open, parked] |

**Your question "will 4% be too little by 90?"** No: the amount keeps its buying power every year. Whether the money then lasts is what the engine reports, and section 7 shows a first illustration.

## 4. What counts toward the amount (RE-37 [User], confirmed 15 Nov; replaces what `PLAN.md` said before)

The rate is a share of wealth, so the amount is **money taken out of the portfolio**.

| Counts toward the amount (it leaves the portfolio) | Comes on top (it never was in the portfolio) |
|---|---|
| required distributions | Social Security |
| payments from an annuity held in the portfolio | pensions |
| ordinary draws from any pool | anything in the persona's `retirement.other_income` |

So a client's spendable money in a year is: the withdrawal amount, plus outside income, minus tax.

The earlier wording in `PLAN.md` subtracted Social Security from the amount. That would shrink portfolio withdrawals for anyone with a benefit, which is not what a share-of-wealth rate means. Corrected here and in `PLAN.md`.

## 5. From what (the source rules)

### 5.1 The pools and their order (RE-14, RE-22, RE-40 [Me])

| Order | Pool | CI tax bucket and account types | Tax when drawn |
|---|---|---|---|
| 1 | Excluded wealth | not in the CI (`wealth_reconciliation.excluded_value`) | whole amount ordinary income, flagged "assumed" (RE-5 [User]) |
| 2 | Taxable | `taxable`: brokerage, bank deposit | only the gain; long or short term by lot |
| 3 | Non-qualified annuity with no scheduled income | `after_tax_deferred_growth` | gain comes out first, as ordinary income |
| 4 | Tax-deferred | `tax_deferred`: IRAs, 401(k), 403(b), 457(b), qualified annuity with no scheduled income | whole amount ordinary income (less any after-tax basis) |
| 5 | Roth | `tax_free`: Roth IRA, Roth 401(k) | none, if qualified |
| never | An annuity with a scheduled income (`income_start_age` or date, or already paying) | either annuity type | it is left alone to pay its income (RE-41 [Me]) |
| never | Health savings account | `tax_free`, type `hsa` | tax-free only for medical costs, so it is not general spending money (RE-42 [Me]) |
| never | Restricted accounts | 529, ABLE, UTMA, inherited IRA, equity compensation | not the client's own spending money (RE-26 [Me]) |

Held-away accounts are drawn like any other (RE-26).

### 5.2 Inside a pool (RE-28, RE-29 [Me])
- Across accounts and holdings: in proportion to value.
- Inside a holding: oldest lot first.
- A holding inside its surrender-charge period goes last in its pool; if it must be drawn, the charge is applied and the year is flagged.

### 5.3 Exceptions forced by age

| Rule | What the plan does | ID |
|---|---|---|
| **Before age 59 and a half** (each owner's own age) | Tax-deferred, Roth and non-qualified annuity pools move to the end of the order. If they must still be drawn, the 10% additional tax applies and the year is flagged. Three personas are withdrawing now at 55 to 57 (P44, P46, P53). | RE-43 [Me] |
| Roth before 59 and a half | The CI has no field for the amount contributed to a Roth (which could come out free). So the whole Roth is treated as penalised before 59 and a half. This overstates the penalty. | RE-44 [Me] |
| **Required distributions** | Start at the age the tax table gives for the birth year (73, or 75 for later birth years). Taken first each year, per owner. | RE-45 [Me] |
| Required distribution larger than the amount | The surplus is reinvested in the taxable account (RE-24), **after paying its own tax** (RE-46, see section 7.1). | [Me] |
| Required distribution before withdrawals start (P38 and P54 work past 73) | Same: taken, taxed, the rest reinvested in the taxable account. | RE-47 [Me] |

### 5.4 When the money runs out
If every drawable pool is empty, the year is a shortfall: the amount not delivered is recorded, and the first such age is the depletion age. Outside income continues.

## 6. Couples and events
- Each owner's own age drives their accounts' age rules.
- A joint account is always a taxable account, so no age rule applies to it.
- **A spouse's death never changes the amount (RE-49 [User], 15 Nov).** `survivor_spending_fraction` is not used. A death enters a run only if the client gave `household.spouse_death_year` as a planning case; none of the 54 personas does. If given, only the filing status changes, for tax.
- **One-off needs are followed (RE-50 [User]).** Each entry in `liquidity.needs` (an amount, years from now, a purpose such as medical or education; filled for 36 of the 54 personas) is an extra withdrawal in its year, on top of the regular amount, in the same pool order. It applies in working years too.
- **`life_events` is ignored for now (RE-51 [User]).** It is a dated list (state move, home sale, inheritance, large purchase and others) filled for 2 personas. A run on such a persona is flagged.

## 7. Plans tested (scratch illustration, not engine results)

**What was run** (15 Nov 2026, script in the scratchpad, not in the project): a single person aged 67 with 24,000 a year of Social Security and 1,000,000 of wealth, two mixes. "Mixed": excluded 100,000, taxable 300,000 (basis 180,000), IRA 450,000, Roth 150,000. "IRA-heavy": 50,000, 100,000, 800,000, 50,000.

**Limits of the test, which are large:** federal tax only (2026 brackets, deductions and gain bands read from our tax table); one return for every pool (5.13% above inflation, a 60/40 mix of the RE-36 figures); excluded wealth at 1.96%; the yearly swing in the random test (11%) is an illustration, not project data; required-distribution factors for ages 73 to 100 were typed from memory because our tax data lacks them (O-19); no state tax; one filing status; the bracket-filling plan is a crude version. **Read the results as directions, not numbers.**

### 7.1 Amount rules (4% of wealth, first year about 59,900 to spend after tax)

Spendable money after tax, steady markets, mixed household:

| Amount rule | Static? | Age 67 | Age 80 | Age 90 | Lowest year, bad first two years |
|---|---|---|---|---|---|
| Same buying power (chosen) | yes | 59,900 | 60,900 | 59,300 | 59,900 |
| Same dollars, no inflation rise | yes | 59,900 | 51,200 | 42,500 | 46,300 |
| 4% of the balance every year | no (follows prices) | 59,900 | 65,900 | 68,500 | 49,500 |
| Falls 1% a year (an example of "declining") | yes | 59,900 | 56,200 | 50,700 | 53,500 |

None of the four ran out by 90 at a 4% rate in these two market paths.

**One finding against our own rule.** In the IRA-heavy household, "same buying power" still fell from 59,900 to 52,500 by age 90. Cause: required distributions grew past the amount, and under RE-23 (since replaced by the after-tax amount, RE-84) the tax on that surplus came out of the client's spending. Fix adopted as RE-46: the surplus pays its own tax before it is reinvested. The other fix would be an after-tax amount, which needs a circular calculation every year.

### 7.2 Source orders

Highest yearly after-tax spending each order could keep up to age 90 (so every order is judged on the same thing; this uses an after-tax target, which is not RE-23):

| Order | Mixed: steady | Mixed: bad start | Mixed: low 2% | IRA-heavy: steady | IRA-heavy: bad start | IRA-heavy: low 2% |
|---|---|---|---|---|---|---|
| A excluded, taxable, IRA, Roth (recommended) | 88,400 | 69,000 | 73,000 | 85,800 | 67,000 | 71,200 |
| B taxable, IRA, Roth, excluded | 85,700 | 67,600 | 72,800 | 84,400 | 66,400 | 71,200 |
| C taxable, excluded, IRA, Roth | 87,600 | 69,500 | 72,800 | 85,600 | 67,800 | 71,200 |
| D Roth, IRA, taxable, excluded | 85,100 | 67,500 | 72,300 | 84,000 | 66,400 | 71,000 |
| E in proportion from every pool | 88,300 | 69,900 | 73,500 | 85,400 | 67,200 | 71,300 |
| F fill the 12% bracket from the IRA first (crude) | 85,400 | 67,400 | 72,300 | 85,200 | 66,400 | 70,900 |

Share of 1,000 random market paths in which the money ran out before 90:

| Household, after-tax spending | A | B | C | D | E | F |
|---|---|---|---|---|---|---|
| Mixed, 60,000 | 2.3% | 1.6% | 1.5% | 1.7% | 1.1% | 1.7% |
| Mixed, 68,000 | 8.3% | 9.2% | 7.4% | 9.3% | 6.4% | 9.4% |
| Mixed, 76,000 | 25.4% | 29.0% | 25.6% | 30.0% | 23.7% | 29.7% |
| IRA-heavy, 60,000 | 2.5% | 2.4% | 2.5% | 2.4% | 2.3% | 2.4% |
| IRA-heavy, 68,000 | 11.6% | 11.8% | 11.7% | 12.0% | 11.1% | 11.7% |
| IRA-heavy, 76,000 | 30.5% | 32.1% | 30.2% | 33.7% | 30.0% | 32.1% |

### 7.3 What the tests support, and what they do not
- **Supported:** how much is spent matters far more than the order. Raising spending from 60,000 to 76,000 took the failure share from about 2% to 25 to 30%; changing the order moved it by a few points at most.
- **Supported:** the order changes sustainable spending by about 1 to 4%. That is the same size as the test's own crudeness.
- **Not supported:** any ranking between orders that are within a point or two of each other. The test neither confirms nor overturns the recommended order.
- **Worth noting:** drawing in proportion from every pool (E) was at or near the top throughout, and spending the Roth first (D) was at or near the bottom.
- **Not judged:** the bracket-filling plan; this version was too crude.

### 7.4 Recommendation
Build two static plans behind the same interface, so the real engine with the real tax can compare them:
1. **Baseline:** the order in section 5.1 (A). It is the widely used order and the easiest to explain to a client.
2. **Comparison:** in proportion from every pool (E), with the same exceptions.

## 8. Limitations and challenges

| # | Item | Effect |
|---|---|---|
| 1 | Resolved 15 Nov (late): the required-distribution factors for ages 72 to 120 are now in `inputs/TAX_DATA_FINAL` (merged from the main branch), with the joint table for a spouse more than ten years younger. The values typed from memory for the scratch test in section 7 all match the table. | None now (O-19 closed). |
| 2 | The start age for birth year 1959 is ambiguous in the table's two rows (73 for those who reach 73 before 2033, 75 for those who reach 74 after 2032). | One birth year could be read either way; flagged, not resolved. |
| 3 | (Replaced 16 Nov.) The amount is after tax (RE-84), so the gross withdrawal moves when tax moves, not the client's income. | The gross withdrawal, not the spendable amount, is uneven. |
| 4 | Roth contributions are not in the CI (RE-44). | Penalty overstated before 59 and a half. |
| 5 | Excluded wealth is taxed in full (RE-5) and drawn first (RE-22). | Early-year tax is overstated on purpose. |
| 6 | Required distributions are computed per owner on all their tax-deferred accounts together. | The law separates IRAs from each employer plan; the total is the same, the account it must come from is not. |
| 7 | Inherited accounts have their own required-distribution rules and are restricted. | Not modelled; reported as carried. |
| 8 | A much younger spouse changes the required-distribution factor. | Not modelled; the standard table is used. |
| 9 | Exceptions to the 10% additional tax (disability, separation from service at 55, a series of equal payments, and others). | Not modelled; the penalty is applied and flagged. P44, P46 and P53 are the personas affected. |
| 10 | The 59 and a half rule for a Roth also needs five years since the first contribution. | `first_contribution_year` is in the CI and will be checked; conversions each have their own five-year clock, not modelled. |
| 11 | Medicare premium surcharges and the taxation of Social Security depend on income, so the source order changes them. | Social Security taxation belongs to the tax part; premium surcharges are not in the plan. |
| 12 | No Roth conversions, no charitable distributions, no tax-loss harvesting. | These are choices a proposed portfolio or a later plan could state; none is assumed. |
| 13 | Yearly steps: the withdrawal happens once, at the start of the year (RE-73, decided). | A crash inside the year against a monthly draw is not seen. |
| 14 | The personas no longer carry a plan-until age or a life expectancy (schema 0.12.0). The projection runs to a last age set by the caller, 100 for now (RE-72, decided). | Results are "share of paths with money left at each age", not one pass or fail. |

## 9. Questions for the user

Answered on 15 Nov: already-retired clients use today's wealth (RE-39, yes); no drop after a spouse's death (RE-49); the user will supply the required-distribution factors for ages 73 to 100 (O-19).

Also answered on 15 Nov: Social Security and pensions come on top of the amount (RE-37 [User]); `liquidity.needs` is followed as extra dated withdrawals (RE-50 [User]); `life_events` is ignored for now (RE-51 [User]).

No question on the withdrawal plan is open, and nothing blocks building it: the required-distribution factors arrived with the main-branch merge on 15 Nov (O-19 closed).

## 10. Confirmed on 16 Nov 2026, and built

The user confirmed: the same buying power each year (RE-13); a required distribution above the amount pays its own tax and the rest is reinvested (RE-46); before 59 and a half the penalised accounts go last, the 10% additional tax applies with no exception, and the whole Roth counts as penalised (RE-43, RE-44); withdrawals at the start of the year (RE-73); no rebalancing for now (RE-30); no joint table for a much younger spouse (O-31); the last age is 100 for now and changeable (RE-72). The account order of section 5.1 stays for now and is to be confirmed later; it is a setting (`pool_order`, and `withdrawal_plan` = `ordered` or `proportional`, in `config/settings.json`).

This plan is implemented in `retirement/engine.py`. What the first build simplifies is listed in `ASSUMPTIONS.md` part C12 (RE-75 to RE-83).

## 11. Changed on 16 Nov 2026: the amount is after tax (RE-84, user)

Section 3 said the amount is before tax (RE-23). The user changed this: the rate times wealth is what the client receives **after tax**, and the before-tax withdrawal is shown beside it. Each year the engine finds the gross withdrawal whose own tax leaves exactly the amount. "Own tax" is the year's tax with the withdrawal less the tax on the household's other income without it (RE-85, mine). Consequences: larger withdrawals, money lasting less long, and an account order that now affects how long money lasts. The first finding of section 7.1 (spendable money falling for an IRA-heavy client) no longer applies in that form, because the after-tax amount is held constant and the portfolio absorbs the tax instead. Worked example and the remaining choices: `ASSUMPTIONS.md` part C13.
