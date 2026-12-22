# Open questions

| # | For | Question | Default until answered |
|---|---|---|---|
| BQ1 | Optimiser team | Will you fit your PIs on data up to Oct 2024 only, so the 24-month holdout really is out-of-sample? For walk-forward, `build_pi(train_end)` must use data up to train_end only | Holdout reported in full mode, labelled |
| BQ2 | Optimiser team | Closed for the back-test: "same risk" is now a resampling test with no tolerance (B39). If the optimiser keeps its own rule, it should use the same test so both stages agree | B39 |
| BQ3 | User | Veto any ME decision in `DECISIONS.md` (B11 to B37) | As written |
| BQ6 | User | Closed: the PI fee is fixed at 1.00% (17 Nov) | 1.00% |
| BQ7 | User / tax and transition teams | The tax check found three state gaps in the transition engine's state rules (SC starting point, VT unsupported, IL exemption phase-out) and the missing senior deduction (changes event tax for ~44% of 65+ households, up to ~$2,400 a year). Fix them in the transition engine, or switch the back-test's state tax to `tax_person2` where it can compute? | 20 Nov: tax now comes from v2 (B52), which has the senior deduction and v2's state data; the transition engine's state rules matter only where v2 has no schedule (55 of 204 cells, listed per run). Still open for the transition engine's own day-0 tax |
| BQ9 | User | For a client still working, should the IRA's withdrawals be stacked on today's wages (now) or on retirement income only (wages dropped from the withdrawal-start age)? | Today's income, disclosed |
| BQ8 | Transition engine | The after-switch record keeps the old `exposure_class` on a swapped holding | Allocation shown by holding |

Closed: BQ4 (next steps: all built, HTML last), BQ5 (average rule, B27).

Closed 17 Nov 2026 (user review): BQ7 (state tax used as the transition engine computes it), BQ9 (IRA withdrawals on today's income: accepted). BQ1 stays open: the user will check with the optimiser team.

18 Nov 2026: the CI is compared as it is (B45). BQ1 (optimiser fits up to Oct 2024) remains with the optimiser team. Combining the dashboards and merging into main wait for the user.
