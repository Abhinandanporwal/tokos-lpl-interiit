# optimiser_transition_engine_V22: what changed against V21 (1 Dec 2026)

**All clients and proposals used here are SYNTHETIC. Human review is pending. A full test has not been run; the team will run it.**

Only the transition engine (`engines/transition/`) changed. **The optimiser is V21's, unchanged.** The changes were first made and tried on a copy of V20; V21 did not change the transition engine, so they were applied to V21 unchanged.

**One topic: should the trade plan follow the accounts a proposal chooses, and does it carry out what the proposal asks?** All new behaviour is OPT-IN; the default is unchanged (with no new setting the answer equalled V20's on the clients checked). **Used by `end_to_end_pipeline_V16`, which needs this version.** `comparison_engine_V31` is unchanged and keeps its own copy of the V21 transition engine.

## The new settings

| Setting | What the engine does |
|---|---|
| `options.config.placement = "household"` (default) | As before: matches household totals and may choose the accounts itself |
| `options.config.placement = "follow_record"` | Makes each account reach the proposal's **mix (shares)**, not the same dollars, because costs are known only after the plan. If that is not possible it returns `infeasible` with the account and amounts named |
| `options.min_completion` (above 0, at most 1; default none) | For a portfolio record: if the plan makes less than this share of the asked change, `trusted: false` with `pi_partly_carried_out`. **Adds no trade, changes no cost.** The answer holds `pi_completion` and `summary.completion_share` |
| Under `follow_record`: a required withdrawal (RMD) the proposal does not show | The withdrawn dollars are moved inside a copy of the record's figures: a new cash account gets the source account's proposed mix; an existing taxable account keeps its own mix. Warning `pi_rmd_cash_placed`. Not chosen for tax |

Rules of `follow_record`:
- Money cannot move between accounts. A proposal whose account values differ from the accounts the engine works with (after its own moves) by more than `max($100, 1% of the adjustable money)` is refused. The 1% limit is reused from V17. An account with money on one side only is also refused.
- Each investment in each account may miss by `max($100, 0.02% of the adjustable money)`. The amount is the earlier one; it now applies per account.
- A weights-only proposal names no accounts, so the setting does nothing for it.

The completion measure pools the engine-adjusted accounts by investment, takes each workplace plan alone, ignores changes under $1 and counts only trades in the asked direction. **A move of one investment between accounts is not counted** (the account check covers it above 1%). These design choices can be vetoed (`docs/01_DECISIONS.md`, D172, D175).

## Files changed (all in `engines/transition/`)

| Group | Files |
|---|---|
| Code (`src/transition/`) | `model.py`, `pireader.py`, `solve.py`, `evaluate.py`, `verify.py`, `gateway.py` |
| Tests | `test_placement_follow.py` (new, 6), `test_follow_through.py` (new, 15), `gateway_cases.py` (OPT-22 to OPT-28), `test_gateway.py` |
| Example | `examples/request_follow_record.json` (new) |
| Records | `README.md`; `docs/` 01 (D171 to D177), 02, 07 (Q59 to Q61), 09, 10, 15 |

## What the first trial showed (on the copy built on V20, before `min_completion` and the RMD rule)

CL050. "Account gap" is V17's measure: how far, in dollars, the holdings after the plan are from the proposal, account by account.

| Proposal | Default | `follow_record` |
|---|---|---|
| A. Hand-made swap of $20,000 each way between a traditional and a Roth IRA | No trades, $0, untrusted, gap $40,000 | 4 trades, $76.97, trusted, gap $199.96 |
| B. A proposal selected for CL050 in an earlier test run, re-priced | 12 trades, $187.46, untrusted, gap $49,373; 82.4% of account-level changes carried out | 12 trades, $187.44, trusted, gap $500.79; 99.7% carried out |
| C. Hand-made move of $20,000 from one IRA to another | No trades, untrusted, gap $34,988 | Refused: `account ACC02 would have to hold $185633.31 and has $205633.31 (difference $20000.00, limit $3467.35); money cannot move between accounts` |

- With the setting off, the answers matched V20 in all three.
- **Following the accounts can cost real tax.** In one gateway case with a taxable account (OPT-22) the plan sells about $39,900 in each of two accounts and is trusted: federal capital gains tax $299.25 (checked by hand: 5% of $39,900 is a $1,995 gain, at 15%), spread $15.91, trade charges $18. With the default there are no trades and the result is untrusted.
- On the 13 proposals of that run with a large account gap: 11 trusted (default: none), CL007 priced but untrusted, CL054 refused because of the withdrawal account (the RMD rule above now handles it). Two trusted ones made only 59% and 76% of the account-level changes, which is why `min_completion` was added. Cost on the 11 trusted: $320.25 more in total.
- A bug found and fixed: the first version broke the default (a new loop reused the variable name `shares`, which `solve()` already uses).
- Test files, one at a time, on that copy: 544 pass, 11 skipped, no failing file (the V20 base: 538 and 11), `test_cost_many.py` not run. **This was before the second round; it is not a result for V22.**

With `min_completion` 0.9 and the RMD rule (still on the V20 copy): CL081 58.7% and CL020 76.0% untrusted; CL050 99.7%, CL003 91.3% and CL054 99.7% (priced, with the withdrawal warning) trusted.

## Checks on V22 (laptop only: Windows, Python 3.13.9; test data with CI_FINAL 0.1.2)
- Transition: `test_follow_through` 15, `test_placement_follow` 6, `test_gateway` 17, `test_verify` 8, `test_dashboard_cases` 10: all pass. Gateway cases 138 of 138 (V21: 131 of 131).
- Optimiser: `test_schema_version` 4 of 4, `test_interim_quote` 4 of 4, `test_transition_tax` 13 of 13.
- With `end_to_end_pipeline_V16` and `comparison_engine_V31`: see `end_to_end_pipeline_V16/WHAT_CHANGED_V16.md`. Those runs were made before the files got their V22 name; afterwards only names changed, and stage A of two of the clients, run again, gave the same results.
- The settings the pipeline sends, given to V21's gateway: refused (`unknown options ['min_completion']`). To V22's code: priced.
- **Not run:** the full transition suite and the other optimiser test files (the transition folder's rules ask for the full suite). Nothing was run on Param for this version. No independent review.

## Open
Q59 to Q61 in `docs/07_OPEN_QUESTIONS.md`: whether `follow_record` should become the default; the skipped trades are flagged, not made; the completion measure's blind spot above; the withdrawal is not tax-chosen, and from its code the optimiser does not take it; whether 90% is right; the 1% account rule on small portfolios (CL007 stays without a usable proposal). Not tried with `follow_record`: annuity surrenders, wash-sale lots, accounts created by moves other than a required withdrawal.
