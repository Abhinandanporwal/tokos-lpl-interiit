# Limitations and what is not built (updated 2026-11-30, engine 0.5.0)

The user reviewed every item on 17 Nov 2026. Items marked **accepted** stay as they are by the user's decision (B43).

## Not built
1. **Long-history (Shiller) check:** later, by the user's decision.
2. **PI fee** is 1.00% (accepted: the fee is fixed by the user; no band). A CI account whose record states no fee is assumed to pay the same 1.00% (B50); the CI-at-0% view is reported beside it.
3. **A fast after-tax model.** The batched simulator covers gross and net_fees only; net_tax runs in the reference loop (about 9 to 13 s for a full run with tax engine v2).

## Model limits (disclosed in every result)
4. Today's portfolio is replayed. It is not the trades the client made. **Accepted.**
5. 2026 law and today's household every year: ages do not advance. The deferred-money rule (B27) stacks the withdrawals on today's income, wages included, so for a client still working the IRA is taxed harder than in retirement, which favours Roth conversions (stated in every result's disclosure). **Accepted** (closes BQ9).
6. No cash flows (withdrawals and contributions belong to the projection engine). **Accepted.**
7. Distributions are reinvested at the end of their ex-date month, not on the day (PDBC 2021: -2.7 pp against Yahoo's adjusted series). **Accepted.**
8. Tax is settled every 12 months from the window start, not by calendar year (kept: it treats every rolling start alike). **Accepted.**
9. Wash sales are not modelled (monthly data cannot see 30 days). **Accepted.**
10. Tax-exempt municipal interest is untaxed, including by the state, and is left out of Social Security provisional income. **Accepted.**
11. Advisory fees are charged monthly at the account rate by a pro-rata sale. Tiered schedules are not modelled. **Accepted.**
12. Annuities: a fixed annuity grows at its credited rate in every window; variable annuity charges only where the record gives them; surrender charges only in the cash-out band. **Accepted.**
13. Survivorship: only products that still trade today are in the data. One decade, mostly a bull market. **Accepted** (the only data there is; disclosed).
14. Unknown dividend character for about half of fund payments (a range is reported). **Accepted.**
15. 32 stocks have corporate actions the data does not resolve; a portfolio holding one gets a `data_warnings` entry. **Accepted.**
16. The issuer check covers 12 funds (108 fund-years, all within 0.5 pp). **Accepted.**

## Tax (see docs/TAX_AUDIT.md)
17. Tax comes from the team's tax engine v2 (B52). Where v2 has no state schedule (55 of 204 state x filing-status cells: AL, AR, MA, MI, MS, NJ, PA, UT, and married-separate or head-of-household in 12 more states; for households with someone aged 65+, 40 more cells, where v2's data has no state age-65 allowance (AZ, CT, HI, KY, LA, NY, WV in every filing status; ME, MT, NC, OH, RI, SC in some)) the state part comes from the transition engine's state model, which differs from v2's final state data by typically tens of dollars a year where both exist (docs/TAX_AUDIT.md); each result lists the cells it used (`tax_source`).
18. v2 must be present (external/tax_engine/ via `tools/setup_tax_check.py`, or annual_tax_engine/ at the repo root after the merge). Without it every figure falls back to the transition engine's model: the run still works, says FALLBACK in `tax_source.provider`, and leaves out the 2025 senior deduction.
19. With v2 a full run takes 2 to 4 times as long (about 9 to 13 s instead of 2.3 to 5.3 s per portfolio on this machine); fast mode 0.5 to 1.5 s. A CI is computed once and reused for every PI on the same months (B53).

## Found in other engines (reported, not changed here)
20. The transition gateway's after-switch record keeps the OLD holding's `exposure_class` when it swaps in a new product (example: AGG and VXUS labelled `us_total_mid_small`). Allocation charts therefore show holdings by series; the asset-class view follows the record's labels.

## Added in 0.3.0
21. Cost basis not given (B40): estimated from the price history (price only, no distributions), which slightly overstates the gain; both ends are reported. A holding acquired before Dec 2016 uses the first price in the data, which understates the gain; said in the flag.
22. Same-risk test (B39): 119 months is one decade; the test says what this decade can tell apart, not what is true in every market. Highly correlated portfolios are told apart at small differences; the stock-share equivalent shows whether a difference is large.
23. Trade costs (B42): no market impact (no volume data); front loads and redemption fees are not charged inside an advisory account.
24. Rebalanced vs drift (B41): measured on the full period, every rolling start and the stress months; fast mode does not report it.
24a. The shared rule SR-1 (B55) balances asset classes, not holdings: funds of one class, or several single stocks (all `individual_stock`), can drift against each other without a trade. A simple-format holding without `exposure_class` takes the transition engine's class for its data folder (ETFs and funds: `us_total_mid_small`), flagged. SR-1 runs window by window in the reference loop (not batched), so rolling windows take longer than with the old rules.
25. Testing: any-portfolio sweep: 180 cases of every shape (one holding, cash only, 45 holdings, weights, crypto and late starters, mutual funds, $1 to $50M, every cost-basis form, households 18 to 100, every rebalance rule, fast and full) plus 53 CI-vs-PI pairs, 0 failures; gateway soak on the final code: 12 generated clients, 36 PIs priced by the transition gateway, 36 comparisons with both reports, 0 failures.
26. IRA money is valued with an even withdrawal over the years to the plan-until age (B27). Because tax law has phase-ins, an even split is not always the cheapest split (B49); the engine does not search for the best withdrawal plan (that is the projection engine's job).
27. Swaps (B46) explain the 'better markets' step before fees and tax; fees, switching cost and tax have their own steps.
28. Edge cases (B47): `tools/edge_cases.py`, 42 named cases (odd portfolios, CI records with unknown bases, every household edge, invalid settings, comparisons, the walk-forward hook); each must run or refuse with a reason, never crash, and its JSON and report must build. 42 tests on generated clients (fresh random seed each run, replay with BT_SEED); on the final code: 504 edge-case runs (42 named cases x 12 seeds), 240 any-portfolio cases and 68 CI-vs-PI pairs (60 and 15 on the very last code), and a gateway soak of 18 clients / 54 PIs, all with 0 failures; tax sweep 900 households: federal and NIIT within 1 cent, carry-over exact
