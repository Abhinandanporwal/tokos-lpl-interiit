# Assumptions (each one is also stated in every result's disclosure where it applies)

| # | Assumption | Source / why | Where |
|---|---|---|---|
| A1 | Today's portfolio is replayed in every window | Back-test definition (team) | sim |
| A2 | 2026 tax law and today's household (ages, income, state) every year | Team rule: one present-law tax set | taxes |
| A3 | Fund expense ratios are inside fund prices and never charged again | Asset bundle note `NOTE_expense_ratio_do_not_double_count.md` | sim |
| A4 | Distributions are reinvested at the end of the month of their ex-date | Monthly panel | data |
| A5 | Rebalance by the shared rule by default (SR-2 since V17: look every 6 months, trade every class back to target when an asset group is more than 3 points off or the loss stop fires; SR-1 by settings); the older per-account rules (annual, quarterly, threshold) are options; lots sold least tax first | Architecture | sim |
| A6 | Tax is settled every 12 months from the window start and paid from the taxable accounts; no outside cash | User rule (no outside cash) | sim |
| A7 | After-tax value: taxable lots sold; tax-deferred money at the average tax of withdrawing it evenly to the plan-until age (on top of the household's income); Roth and HSA in full; the cash-out-today value (one year, early-withdrawal tax, surrender charges) beside it | B27, B32 | sim |
| A8 | Each taxable lot keeps today's basis-to-value ratio and holding period at every window start | B14 | intake |
| A9 | Unknown dividend character: base from the product's own known share (US stocks qualified; REITs and interest funds ordinary; else 0.5); band 0 to 1 | B19 | data |
| A10 | The PI pays the proposed LPL SAM fee, 1.00% a year (cost rule A01), on its managed accounts; the CI pays the fee its record states, and 1.00% too where its record states none (B50) | Cost data A01, user decision of 13 Nov | api.run_pair |
| A11 | Trade cost per rebalancing trade = the product's SAM trade charge + (half its full spread + its exchange fee per leg) × amount; the cost data's favours / against figures give the band | Transition engine cost rules; B42 | costs_bt |
| A12 | A deposit earns the FDIC national rate; a cash sleeve earns the 13-week T-bill rate; a fixed annuity its credited rate | Bundle series; CI record | intake |
| A13 | "Same" risk = the resampling test cannot tell the two volatilities apart (95% interval of the PI/CI ratio contains 1); no hand-picked tolerance | B39 | compare |
| A14 | Benchmarks: 60/40 VTI/BND monthly rebalanced, and IVV, gross | B16 | metrics |
| A15 | Risk-free rate: 13-week T-bill (coupon equivalent) observed at the previous month-end; inflation: CPI-U (not seasonally adjusted) | Bundle series | data |
| A16 | No plan-until age given: 95; no withdrawal-start age: the later of today's age and 59.5 (both flagged on the result) | B27 engine defaults | intake.client_facts |
| A17 | Cost basis not given: from `unrealized_gain`, or from the price history since `acquired`, else bought today (simple format) / since the first month of the data (CI lot with unknown basis); always flagged with a band | B40 | intake |
| A18 | Walk-forward: each re-chosen PI is free to switch to (re-transition costs not priced) | B33 | api.walk_forward |
| A19 | Rebalanced vs drift: drift = the same portfolio with no trades at all over the whole window | B41 | api |

## Reviewed by the user (17 Nov 2026): accepted as stated
A1, A2 (this is what a back-test means: today's law and portfolio projected over the past), A4, A6, A8, A9, A10 (PI fee fixed at 1.00%), A12, A14, A15, A16, A18, the IRA rule (B27, B9 working clients), state tax as the transition engine computes it, one decade of data, no 10-year window. Changed after the review: A11 (B42), A13 (B39), A17 (B40). See DECISIONS B43.
