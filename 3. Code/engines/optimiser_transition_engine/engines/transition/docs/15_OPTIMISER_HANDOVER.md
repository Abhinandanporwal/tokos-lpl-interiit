# Handover to the portfolio-optimisation team: how to call the transition-cost engine

Written 16 Nov 2026. Every statement here is backed by a test (`tests/gateway_cases.py`, 104 cases, `tests/test_gateway.py`) or a stated limit. If this file and `src/transition/gateway.py` ever disagree, the code is right and this file is a bug.

## 1. What the engine does for you

You send **a client's current portfolio (CI)** and **one or more proposed portfolios (PI weights)**. For each proposal the engine returns the **cheapest immediate way to switch**, in dollars today: the tax the sales cause, the spreads and fixed trade charges, annuity surrender charges, account fees and the tax of any move you decided on (a Roth conversion, a rollover, an annuity exchange or purchase). It also returns the plan (which lots to sell, what to buy in which account), every assumption it had to make, and an independent re-computation of its own arithmetic.

The engine **prices**; you **choose**. It never picks a move, an annuity branch or a portfolio for you, because keeping something costs nothing and cost alone would always say "do nothing" (decision D68). Moves are inputs; each distinct set of moves is a different client state.

```
optimiser  --(CI, weights, [persona], [moves], [options])-->  transition engine
optimiser  <--(cost, plan, warnings, verification, post-transition record)--  transition engine
```

## 2. Three ways to call it

| How | Call | Use it when |
|---|---|---|
| Python | `from transition.gateway import price, describe` ; `answer = price(request)` | the optimiser is Python and runs on the same machine (add `src/` to `sys.path`) |
| Loop process | `python tools/price.py --serve` : one JSON request per input line, one JSON answer per output line | you want a long-lived engine process with its cache, from any language |
| HTTP | `python dashboard/server.py` then `POST /api/price`, `POST /api/describe`, `GET /api/price/contract` | a separate service; the server runs the engine in a supervised child process (a solver crash or out-of-memory kills the child, not the server, and the answer says so) |
| One file | `python tools/price.py request.json [--summary] [-o answer.json]` | scripting and manual checks; exit code 0 all priced, 1 some, 2 none, 3 engine failure |

All four use the same function, so they give the same answer. `price` and `describe` **never raise**: every failure is an answer with `status` and an error code.

## 3. The request

```json
{
  "request_id": "any text, echoed back",
  "ci":      { ...CI-schema record, final schema... },            // REQUIRED
  "tax_profile": {"state": "NM", "filing_status": "single", "age": 58, "earned_income": 140000},   // the household: a tax_profile, OR "persona": {record}, OR neither (looked up by ci.persona_id)
  "pi":      { "weights": {"VTI": 0.6, "AGG": 0.4} },             // ONE proposal   (or "pis": [ {...}, {...} ] for many; not both)
  "moves":   [ {"type": "roth_conversion", "account_id": "A2", "fraction": 0.25} ],   // optional, decided by you
  "annuity": "keep",                                              // optional: "keep" | "surrender_all" | ["holding ids"] | {"H12": true}
  "options": { "mode": "exact", "bands": false, "record": false, "verify": true, "detail": "full" }
}
```

### 3.1 The CI and the persona
* The CI must follow the **final CI schema** (`reference/ci/schema/ci.schema.json`: accounts carry `plan_fee`, holdings carry `tax_flags.qof`, annuities carry the income and indexed terms). Intake validates it against the schema **and** the business rules (`rules.check`) and refuses an illegal record with every problem listed. An illegal null is refused; a *legal* null (an unknown basis, an unknown acquisition date, exit terms not given) is accepted, replaced by a labelled default that leans against the transition, shown as a `band:` / `assumed:` flag and priced in the favours / base / against bands. **Unknown is never zero.**
* A CI written for the **earlier schema** (the older generator output) is refused with the code `ci_legacy_schema`. To accept it anyway send `"options": {"upgrade_legacy_ci": true}`: every missing required field becomes a legal null and a `legacy_ci_upgraded` warning says so. Prefer resending the CI in the final schema.
* **Any client.** The engine is not tied to any client list: any CI, in any of the 51 states of the tax data, with any household. The tax household (state, filing status, age, income) comes from, in this order:
  1. a **`tax_profile`**, the simplest: `{"state": "NM", "filing_status": "married_joint", "age": 58, "earned_income": 140000, "spouse": {"age": 55, "earned_income": 60000}}`. Required: `state` (any state of the tax data), `filing_status` (single, married_joint, married_separate, head_of_household, qualifying_surviving_spouse), `age` or `date_of_birth`, `earned_income` (0 is a value; missing is refused, never assumed). Optional: `spouse` (required for married_joint), `dependents`, `social_security` {annual_benefit, claim_age}, `other_income` [{type, annual_amount}], `itemized_deduction`, `cash_available_for_taxes`, `required_withdrawal_age`. A bad field is refused as `tax_profile_invalid` with every problem listed;
  2. a **`persona`** record (any persona id; a record of the reference schema 0.12.0 (since 17 Nov 2026; D135) is validated against it, an older one is accepted if it has the fields the tax reads);
  3. nothing: the CI's `persona_id` is looked up among the reference personas (warning `persona_from_reference`); an id that is not there is refused (`persona_unknown`) because the household is never guessed.
* **The CI on its own must be legal** (schema and its own rules). Whether the CI and the household AGREE (same id, the CI's wealth equal to the persona's, owners that exist) is reported as the warning `ci_persona_inconsistent` (and `persona_id_differs`), never a refusal: any CI can be priced for any household. The household is aged on the CI's valuation date.

### 3.2 The proposal
Either form is accepted, in `pi` or inside `pis`:
* **Weights**: `{"weights": {ticker: number}, "cash_weight": optional}`. The numbers are **proportions**: they may add to 1, to 100 (percent) or to dollars; the engine scales to 1 and reports `weights_rescaled` with the sum it received. A sum of 0.6 is probably a forgotten cash weight: send it as `cash_weight`. Tickers are matched ignoring case (warning `ticker_case_folded`; `options.case_fold=false` makes them exact) and trimmed. Duplicates add. Zero weights are ignored. A negative, non-numeric, boolean, NaN, infinite or all-zero weight is refused (`pi_invalid`). A ticker that is **not in the cost table** (775 products + `CASH`) is refused (`pi_unknown_product`, the names listed): the universe is closed, a missing product is never guessed. A product that IS in the table but cannot be held in LPL's program or a retirement account (6 of them: crypto and price series such as `BTC`, `GOLD_PRICE`) is refused as `infeasible` with the product named; `describe` lists the tradable tickers (769 + `CASH`) and the not-tradable ones separately.
* **A portfolio record** in the CI schema (`{"accounts": [...]}`): read by `src/transition/pireader.py` as proportions by ticker over the accounts the engine may trade. Annuity holdings are not weights (they are moves) and are reported; if the record's tradable value differs from the client's by more than 1% the answer says `pi_not_faithful`. **V17 (1 Dec 2026): account placement.** The engine still prices the HOUSEHOLD mix and chooses where the trades happen, so a record that moves money between accounts (VTI into the taxable account, bonds into the IRA) used to price as no trade at $0 and `trusted`. The gateway now compares, account by account, the record's mix with the mix the priced plan leaves (`pireader.placement_gap`): if more than max($100, 1% of the base) would still have to change hands inside the accounts, the answer carries `pi_placement_differs`, `results[].trusted = false`, `pi_record_fidelity.priced_faithfully = false` and `placement_gap_usd` / `placement_gap_by_account` (also `summary.placement_gap_usd`). Option `placement_check` (default true) switches the comparison off. The cost of such a record is NOT priced at its own placement (no per-account targets in the solver yet): a caller should price it at the larger of this cost and its own estimate. **V18 (1 Dec 2026): held-away employer plans.** A record (or `plan_weights`) that swaps funds inside an employer plan whose scope is `held_away` was refused (`pi_invalid`: the engine does not trade it), so an advisor proposal that re-advises a 401(k) held elsewhere could not be priced at all. Option `held_away_plans` (default `client_executes`) now prices that swap in-plan exactly like a kept in-scope plan (untaxed; exit terms, half-spread and the trade-charge proxy), marks the account `executed_by: "client"` in `in_plan.accounts`, lists it in `results[].held_away_plans_client_executes` and warns `held_away_plan_client_executes`. `refuse` gives the V17 answer. Other held-away accounts (IRAs, taxable, bank) are still never traded. A record's weights no longer warn `weights_rescaled` (they are its dollars by construction).
* **V22 (1 Dec 2026, TRIAL, D171 / D172): following the record's accounts.** With `options.config.placement = 'follow_record'` a portfolio record's account choices are followed: every account is traded to the record's own mix of it (within the same per-product allowance, now per account), `pi_reached` and the verifier's check V7 are judged per account, and the cost is the cost of THAT placement (a taxable sale it needs is taxed). When the record cannot be followed (money would have to move between accounts by more than max($100, 1% of the base), or it holds money in an account the engine does not adjust, or an account the engine adjusts or creates holds money on one side only, whatever the amount: for example the account that receives an RMD, Q60) the result is `status: infeasible`, error code `infeasible`, with the reason; the engine does not place it elsewhere. A required withdrawal (RMD) that the record does not show is placed first (D174): the same dollars are moved inside a copy of the record's figures and the cash is invested in the source account's proposed mix (new account) or in the receiving taxable account's own mix, said in `pi_rmd_cash_placed`. Without the setting, or with a weight vector, the answer is V20's. Example: `examples/request_follow_record.json`. A trusted result does NOT mean the whole proposal is carried out: each account and product may miss by the allowance (in the trial on 13 proposals, two trusted results made 59% and 76% of the account-level changes, Q60). Not tried: annuity surrenders, wash-sale lots; of the accounts created by moves, only the RMD case is handled.
* A proposal may carry its own `moves` and `annuity` (otherwise the request's apply).
* **Funds inside an employer plan the client keeps** (401(k), 403(b), 457(b): no rollover, e.g. the client still works there): `"plan_weights": {plan account id: {ticker: number}}`, next to `weights` or on its own (D134). Each plan is rebalanced **inside itself**: its money never leaves it, nothing is taxed, and the cost is the sale's own exit charge (from the CI) + half the spread per leg + a per-trade charge (the plan's own charge is not in our data, so LPL's per-trade charge stands in, leaning against the transition). The plan's fund menu is not in our data either (missing item M36): every product bought is flagged `assumed:` on the menu. With `plan_weights` and no `weights`, the weight base keeps what it holds. A **portfolio record** that changes the funds of a kept plan is read the same way (no need for `plan_weights`). The answer adds `summary.in_plan_cost` (included in `grand_total_cost`, `cost_by_category` and the values), `summary.in_plan` (per plan: before / after value, cost, sold, bought, holdings after) and `result.in_plan` (every trade, its ledger lines and flags); warning `in_plan_priced`. With `options.record`, `post_transition_record` holds each swapped plan's NEW funds at their values after the cost (total_value and wealth_reconciliation include the cost), so it can go back in as the next CI: priced again with the same proposal the plan costs $0. A plan you do not name is kept as it is (warning `plans_kept_unchanged`). **A client whose money is all in a kept 401(k)** now prices: `weights` alone is refused (`infeasible`, the weight base is empty) and `plan_weights` is the whole answer (`summary.in_plan_value`, `grand_cost_fraction_of_plans`). Refused: a product outside the cost table (`pi_unknown_product`), an account that is not a kept plan or a plan rolled over by a move (`pi_invalid`: its money follows `weights`), a sale of a holding that is locked (`infeasible`).

### 3.3 What the weights are over: the weight base (call `describe` first)
The weights are shares of **the money in the accounts the engine may trade**, not of the whole portfolio. These stay where they are and are **outside the base**: an employer plan (unless you name a `rollover` move), a held-away account, a bank account the CI marks not transferable (unless a `cash_transfer` move names it), and every **kept** annuity contract. `describe({"ci": ci})` returns `weight_base` (accounts and dollars), `in_plan_accounts` (kept employer plans and their funds: rebalance them with `plan_weights`), `out_of_base` (each with the reason), `surrenderable_annuities`, `blocked_annuities`, `move_candidates` and `tradable_tickers`. If you weight the whole portfolio the answer is a cost for rebalancing only part of it. `summary.base_value` is the dollar base that was priced; `value_incl_kept_annuities` puts kept annuities back for comparisons across branches.

### 3.4 Moves (decided by you, priced once)
`roth_conversion` (`account_id`, `fraction` or `amount`), `rollover` (`account_id`), `annuity_exchange` (`holding_id`, `product`, `guarantee_years`), `annuity_purchase` (`from_account_id`, `amount`, `product`, `guarantee_years`), `cash_transfer` (`from_account_id`, `to_account_id`, `amount`/`fraction`, optional `open_account`). A move the client cannot legally make is refused with the reason (`move_refused`, details listed). Their cost (`summary.moves_cost`) is the same for every proposal under the same moves: **add it once per move set, never once per proposal**; `summary.weights_cost` is the proposal's own part. `grand_total_cost = weights_cost + moves_cost`.

### 3.5 Options
| Option | Default | Meaning |
|---|---|---|
| `mode` | `exact` | `exact` (the MILP with fixed trade charges, about 0.5 s a proposal), `fast` (relaxed, then re-priced exactly: always the exact price of the plan it found, sometimes a few dollars dearer; about 0.18 s), `max_accuracy` (every extra layer: seconds to a minute; for the proposal you have decided on) |
| `bands` | false | also price the favours / against scenarios of every unknown: `summary.band` |
| `record` | false | include `result.post_transition_record`, a legal CI of the client after the transition |
| `verify` | true | run the independent verification on every priced result (`verification`, `trusted`) |
| `detail` | `full` | `summary` leaves out the full `result` (a small payload for a loop) |
| `upgrade_legacy_ci` | false | see 3.1 |
| `case_fold` | true | ticker matching |
| `min_completion` | none | V22 (TRIAL, D174): above 0 and at most 1, for a portfolio RECORD. If the plan makes less than this share of the change the record asks for, the result is untrusted with `pi_partly_carried_out`. No trade is added and no cost changes. The answer then holds `pi_completion` {asked_usd, made_usd, share, minimum, met, largest_not_made} and `summary.completion_share` (share null = nothing asked, met). The adjusted accounts are pooled by product, each workplace plan stands alone, changes under $1 are ignored; a change that only moves a product between accounts is left to the placement check. The chain's pipeline (local V16) sends 0.9. |
| `max_seconds` | none | wall-clock budget of a batch: proposals not started in time answer `deadline` |
| `config` | none | `scenario` (favours/base/against), `use_outside_cash_for_tax`, `annuitised_unknown_as`, `time_budget`, `time_limit`, `time_budget_auto`, `auto_ban`, `presolve`, `rescue_fixed_point`, `rescale_above_usd`, `pi_tolerance_usd`, `pi_tolerance_weight`, `unknown_basis_ratio`, `min_trade`, and from V22 (TRIAL) `placement` (`household`, the default, or `follow_record`; see the portfolio record above). Anything else is refused: the solver's internals are not for the caller. |

## 4. The answer

```json
{ "api_version": "1.0", "request_id": "...", "status": "ok | partial | error", "error": null | {"code", "message", "details"},
  "client": {...}, "n_proposals": 3, "n_priced": 3, "prepared_from_cache": true,
  "results": [ { "index": 0, "label": "...", "status": "ok | infeasible | refused | solver_timeout | check_failed | skipped | error",
                 "error": null | {...}, "warnings": [...], "input_weights": {...}, "summary": {...}, "verification": {"ok", "n_ok", "n_total", "failed": [...titles], "failed_rows": [{"id", "rows": [{"what", "expected", "reported", "diff"}]}] (D-037), ...}, "trusted": true, "result": {...full engine result...} } ],
  "warnings": [...], "versions": {"api", "engine", "data": {hashes}}, "seconds": 1.2 }
```
`status` is `ok` when every proposal priced, `partial` when some did, `error` when none did (or the request itself was refused: then `results` is empty and `error` says why). **Use a number only if `results[i].trusted` is true** (status ok, the engine's own checks true, and the independent verification agrees).

`summary` (all dollars unless noted): `grand_total_cost`, `weights_cost`, `moves_cost`, `grand_cost_fraction_of_base` (a fraction: 0.012 = 1.2%), `weights_cost_fraction_of_base`, `base_value` (the dollars the weights were applied to IN THIS BRANCH: on a surrender branch the contract's proceeds are in it), `time_limited` (a solve was stopped by its wall-clock budget: the plan is the best found and can differ by about a dollar between runs under different load), `net_value_after_costs`, `kept_annuity_value`, `value_incl_kept_annuities`, `tax_total`, `cost_by_category` (adds up to the grand total, moves included), `non_tax_cost_by_product` (which products' trades and exits cost what), `sold_total`, `bought_total`, `dollars_by_product` (the portfolio after), `n_flags`, `annuity_branch`, `value_given_up` (V12, D169: a list of values lost by exiting a contract, for example a forfeited income rider, each {holding_id, what, value, low, high, annual_income, source, label}; a synthetic estimate REPORTED beside the cost and never added to it; `[]` when the synthetic annuity package is not configured), and with `bands` a `band` {min, max, plan_flips_across_band}. A **negative** grand total is a tax saving from selling losses; it is not free money.

`result` is the engine's full output: `ledger` (every cost line with its rule id and basis), `plan` (`sells` per lot, `buys` per account/product, `funding` of the tax, `annuity_exit`), `post_positions`, `flags` (every assumption, each prefixed `assumed:`, `band:`, `range:`, `unpriced:`, `needs_input:`, `info:`), `checks`, `carried_forward` (embedded gains left behind), `moves`, `transition_events` (an audit view in the tax engine's vocabulary), `post_transition_record` (with `record`).

### 4.1 Error codes: what to do
| Code | Meaning | What the optimiser should do |
|---|---|---|
| `bad_request` | wrong type, unknown option or key, bad value | fix the call; the message names the item |
| `ci_missing`, `ci_invalid` | no CI, or an illegal one (every problem listed in `details`) | the CI generator has a defect; fix the record |
| `ci_legacy_schema` | earlier-schema CI | send the final schema, or set `upgrade_legacy_ci` knowingly |
| `persona_missing`, `persona_unknown`, `persona_invalid`, `tax_profile_invalid` | no household can be determined, or the one sent is not usable | send a `tax_profile` (section 3.1) or a persona record |
| `pi_missing`, `pi_invalid` | no proposal, or an unusable one | fix the proposal; the message names the product or weight |
| `pi_unknown_product` | a ticker outside the cost table (`unknown_products` lists them) | drop it or substitute: the engine cannot price a product it has no cost data for |
| `move_refused` | a move is illegal for this client (reason in `details`) | drop or change the move |
| `infeasible` | the proposal cannot be reached under the rules (for example the tax cannot be paid, a premium cannot be funded) | treat as "not available for this client"; the reason is in words |
| `solver_timeout` | no plan found in time: **not** a proof of impossibility | retry with a larger `config.time_budget`, or `max_accuracy`; never treat as infeasible |
| `check_failed` | a plan was found but an engine check failed | do not use the number; report it (this should not happen: it is a bug) |
| `deadline` | `max_seconds` ran out before this proposal | resend |
| `internal_error` | an unexpected exception (`where` and `trace_id` given), or in the HTTP server the engine process died / did not answer | report it with the request; this is not a verdict on the proposal |

### 4.2 Warning codes
`weights_rescaled`, `persona_schema_other`, `persona_id_differs`, `ci_persona_inconsistent`, `ticker_case_folded`, `pi_keys_ignored`, `pi_annuities_not_weights`, `pi_not_faithful`, `pi_placement_differs`, `plan_menu_unverified`, `persona_from_reference`, `legacy_ci_upgraded`, `own_moves`, `request_keys_ignored`, `verification_failed`, `non_finite_values_nulled`, `in_plan_priced`, `held_away_plan_client_executes` (V18), `pi_partly_carried_out` (V22, untrusted), `pi_rmd_cash_placed` (V22, information: an assumption was made), `plans_kept_unchanged`, `empty_weight_base` (describe). A warning never changes a number silently: it says what was read differently from what was sent.

## 5. The loop between the two engines
* **Many proposals, one client**: send `pis` (up to 500). The client is parsed and its moves priced once (`prepared_from_cache`); the cache holds the last 6 distinct (CI, persona, moves, settings) and is keyed by a hash of their content, so a changed lot is a different client.
* **Feeding the answer back**: `options.record=true` returns `result.post_transition_record`, a legal CI. Priced against the same proposal it costs (nearly) nothing: in 28 of 30 seeded clients exactly $0.00; in the others a plan that used the whole PI tolerance band sits a dollar outside the next call's slightly smaller band (the band is `max(0.02% of the base, $100)` per product and the base shrinks by the transition's cost) and fixing it pays trade charges (limitation 105). It is a property of the tolerance, not a miss.
* **Annuity branches** are yours to compare: `annuity: "keep"` (default, the contract stays out of the base) against `"surrender_all"` or named contracts; `summary.value_incl_kept_annuities` is comparable across branches.
* **Determinism**: the same request gives the same answer (tested), apart from a time limit that is hit (`info:the MILP time limit/budget was reached...`: the plan is the best found, not proven optimal). `versions.data` hashes identify the data the answer used.
* **Speed** (160 random generated proposals, this machine): mean 1.07 s, slowest 12.5 s in `exact` mode (with `config.auto_ban=false`: 0.32 s mean, 6.5 s slowest); `fast` about 0.25 s; one `bands=true` call about 2.1 s. Verification adds about 0.01 s. `exact` got about twice as slow on 15 Nov (D130, the ban search now tries every charged cell) in exchange for $8 on 2 of 299 fresh clients: use `fast` or `cost_many` to screen a grid and `exact` for what you keep; `auto_ban=false` restores the old speed. A solve needs memory (HiGHS can fail with `bad_alloc` on a machine with about 2 GB free); run the HTTP server's worker or `tools/price.py --serve` as a separate process so an out-of-memory loses one process, and size workers to the machine.

## 6. Fixed rules the engine follows (so you do not have to guess)
One action per transaction, completed on the valuation date; no multi-year phasing (D74). Today's costs only; an expense ratio is never deducted; half the full spread per leg, both legs pay. The 2026 federal tax, NIIT, state tax and the 1-year long-term test are computed here for the transition (the annual tax engine counts none of the move income, D75). A sale of a loss lot is never combined with a rebuy of the same product. Tax is paid from the portfolio, not from outside cash (unless `use_outside_cash_for_tax`); a Roth is used last and only from age 59.5. A deferred annuity is only ever kept or surrendered whole (no partial surrender); an annuitised contract is never assumed surrenderable. All client data is synthetic.

## 7. How the engine is tested (and what that does not prove)
| Layer | What | Where |
|---|---|---|
| Interface | 97 hand-built calls: every shape of client, proposal, option, move and loop, each with the outcome stated in advance, plus generic contract checks (strict JSON, fixed envelope, documented code, reason in words, no trace) | `tests/gateway_cases.py`, `python tools/run_gateway_cases.py`, the dashboard's Test tab |
| Scenario catalogue | 379 hand-built and seeded cases of the pricing itself (lots, 54 personas, accounts, moves, annuities, costs, structure, stress, refusals), each re-computed by the independent verifier and audited against other feasible plans | `tests/catalogue.py`, `python tools/run_catalogue.py` |
| Generator soak | the optimiser team's own generator through `price`, proposals as portfolio records, every priced answer trusted, repeatable, and the round trip | `python tools/gateway_soak.py` |
| Miss hunt | fresh seeded clients; the default answer against alternative plans and against maximum accuracy | `python tools/hunt_misses.py` |
| Unit suite | every module | `python -m unittest discover -s tests` |

Nothing here is a proof of optimality: it is a MILP with a search around it, tested hard. The tests state what they do not cover (`docs/08_TEST_PLAN.md`, the dashboard's Limits tab, `docs/04_LIMITATIONS.md`). The engine is **not trained**: it is a solver and a rule set; "more cases" means more tests, and each miss found was fixed in the solver or the rules, not learnt.

## 8. When the optimiser's generator or schema changes
The engine reads `reference/` (costs, assets, annuity catalogue, tax parameters, personas, the CI and persona schemas). A new data bundle replaces those files (`reference/FINAL_BUNDLE_SOURCE.md` shows how the last one was checked); run `tools/selfcheck.py`, the unit suite and `tools/run_catalogue.py` afterwards. A new CI field is refused by intake until the schema in `reference/ci/schema` is updated. Do not edit figures in `reference/` by hand.


## 17 Nov 2026: what changed for the caller (after the update to the latest CI, persona and parameters, and four cluster stress rounds: `INTEGRATION_2026-11-17/transition_engine/TEST_NOTES.md`)
| Topic | What the caller must know |
|---|---|
| Persona | 0.12.0 is the reference schema (D137). A `persona` record of 0.9.0 to 0.11.0 or the generator's 0.6.0 is accepted with the warning `persona_schema_other` if it has every field the engine reads. A `tax_profile` still bypasses the persona. 12,000 clients through the persona path in the stress test: no failure |
| State tax | The tax engine's updated state data and starting points (D135, D136). Equal to the tax engine on 17,012 rows, federal on 6,000 scenarios, to the cent |
| New refusals | `tax_profile_invalid` for a negative `qualified_dividends` amount (D138); `ci_invalid` for two lots of one holding with the same `lot_id` (D143); `move_refused` for a Roth conversion whose amount is NaN (D142). Before, these were priced (and the first two came back `trusted: false`) |
| `config.presolve` | New, optional (true / false). Default is automatic: HiGHS presolve is off below $100 million of portfolio value (D141) |
| **Call it through the supervised worker** | scipy 1.18.1's HiGHS segfaults on about 1 client in 80,000 (limitation 121). `PriceWorker` (`dashboard/worker.py`) or `tools/price.py --serve` restart the process and return a normal "not a verdict" answer; a direct in-process `price()` call dies with the crash |
| `summary.time_limited` | When `true` the cost is the best plan found in the time given: an upper bound, not necessarily the minimum, and a repeat can differ (limitations 113, 114). Seen mostly with 60 or more lots per holding |
| Size | Validated up to $100 million of portfolio value; $1 billion prices with 1.4% failures; $10 billion is mostly refused (limitation 116) |
| Latency | median 0.3 to 0.5 s, p99 14 to 21 s, longest 142 s (limitation 123): size the optimiser's time-out for the worst case, not the median |

## 3.5 Added 17 Nov 2026 (D146 to D153): optional `tax_profile` keys, one answer key, automatic budget
| Item | What it does | Owner and double-count rule |
|---|---|---|
| `tax_profile.mfs_lived_with_spouse` (bool) | married-separate clients only: `true` = lived with the spouse (Social Security base 0 / 0), `false` = lived apart all year (25,000 / 34,000). Not sent: lived together, flagged `assumed:mfs_lived_with_spouse` when the client has Social Security. A persona record carries it as `household.mfs_facts.lived_apart_all_year` | send the SAME value to the tax engine |
| `tax_profile.spouse_is_sole_beneficiary` (bool) | uses the joint-life RMD table when the spouse is more than 10 years younger; not sent = single-life table, flagged | the RMD itself is the annual engine's; here it only fills the baseline |
| `tax_profile.locality` (str) | local income tax of the switch year: `IN:<county>`, a flat Maryland county, `US-NY-NYC`, Yonkers. Ledger category `tax_local` | switch year: this engine; later years: the tax engine (it does not calculate local tax yet, so later years are under-counted, never double counted) |
| `summary.irmaa_info` | extra annual Medicare Part B + D premium the transition income causes in year +2, 2026 bands, people aged 63 or more | `included_in_total: false`: NEVER add it to `grand_total_cost`; the projection owns it |
| `config.time_budget_auto` (default true) | 300 to 599 lots: 12 s MILP budget (8 s per solve); 600 lots or more: 40 s (24 s). A request that sets `time_budget` or `time_limit` itself is not touched. Flag `info:time budget raised ...` | latency of a client with 600+ lots is now 60 to 160 s (limitation 126) |
| `config.rescale_above_usd` (default 1e8), `config.rescue_fixed_point` (default true) | solver repairs (D147, D149); set 0 / false only to compare with the engine of 16 Nov | none |
See `INTEGRATION_2026-11-17/DOUBLE_COUNT_RULES.md` (section "Added 17 Nov 2026").

## 30 Nov 2026 (V13): new `kind` moves (income annuity, QLAC, FIA, RILA)

`moves` gains two kinds of the existing types `annuity_purchase` and `annuity_exchange` (without `kind` the move is the catalogue fixed MVA annuity, unchanged):

| `kind` | Fields | Notes |
|---|---|---|
| `"income"` | `from_account_id` and `amount` (purchase) or `holding_id` (exchange); `option` (`life_only`, `life_with_period_certain`, `joint_and_survivor`, `period_certain`); `certain_years`; `cola` (`"none"`, `"cpi_linked"` or a yearly rate); `defer_years`; `survivor_pct`; `qlac` (true: deferred, inside a pre-tax IRA, premium at most the limit of our tax data) | source: a taxable brokerage account (non-qualified contract) or a traditional / rollover IRA (qualified); a joint option needs a spouse; the contract states `annual_income_amount` = premium x the package payout rate |
| `"indexed"` | same sources; `strategy` (the package's names, e.g. `FIA_CAP_1Y`, `RILA_BUFFER10_1Y`) | terms solved by the package on the valuation date; `return_basis` `synthetic_index_model` |

Needs the synthetic package (else the move is refused with that reason). A post-transition record that carries one of these contracts has `schema_version` `0.1.1`. Answer: `moves.purchases` / `moves.new_contracts` carry the kind, option, income, payout rate. The optimiser does not emit these moves; the pipeline / comparison step does (V5 / V22).
