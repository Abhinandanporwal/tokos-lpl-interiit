# INTERFACES: inputs and outputs (draft v0, 13 Nov 2026)

> **STATUS NOTE, 14 Nov 2026.** The implemented PI input is `{"weights": {ticker: w,...}, "cash_weight": optional}` (placement free); a CI-schema record is also accepted and read as proportions by ticker. **PI form B with account targets is NOT implemented.** The implemented output is the dict returned by `transition_cost`: `status`, `total_one_off_cost`, `cost_pct_of_base`, `net_value_after_costs`, `dollars_by_product`, `by_category`, `ledger`, `plan` (sells per lot, buys per account/product, annuity exits, funding), `post_positions`, `checks`, `carried_forward`, `out_of_base`, `flags`, `bands`, `band_min_cost` (regret per scenario), `plan_flips_across_band`, `seconds`. Not yet in the output: the post-transition CI-schema record, `versions` (hashes), `run_rate_lines`, `search` (optimality gap). The tax-engine contract in section 3 is unchanged and still to be handed over.

No grader-defined schema exists (Q&A 5); this is ours. JSON is canonical, CSV views are flat exports. All fields always present; unknown is `null` and listed in `unknown_fields`, never zero.

## 1. Inputs
| Input | Form | Notes |
|---|---|---|
| CI | CI-schema 0.1.0 record (`reference/ci/schema/ci.schema.json`) | Must pass `rules.check`. Lots carry basis and acquisition dates; annuity block and `exit_terms` carry contract terms. |
| PI (form A) | CI-schema record; each holding's `market_value` is read as a target **proportion** | Account placement honoured. |
| PI (form B) | `{ "pi_id", "placement": "fixed" \| "free", "targets": [ {account_type or account_id, owner, product_ref, weight} ], "cash_weight" }` | Weights sum to 1. `placement:"free"` lets the engine choose accounts (D11). |
| Persona | persona 0.6.0 record (`reference/personas`) | Baseline income, filing status, state, age, liquidity, `cash_available_for_taxes`. |
| Config | JSON: tolerance, cost scenario (`favours|base|against|all`), program (`SAM|MWP`), search limits, seed | Every default documented in `02_ASSUMPTIONS.md`. |

PI amount: the engine scales targets to the **post-cost** value; a PI in dollars equal to the CI total is not infeasible, it is rescaled (and the rescale is reported).

## 2. Output: `transition_result.json`
```
{
  "result_id", "ci_id", "pi_id", "persona_id", "valuation_date", "tax_year",
  "versions": { "engine", "cost_tables_sha256", "tax_params_sha256", "seed" },
  "status": "optimal" | "feasible_with_gap" | "infeasible",
  "infeasible_reason": null,
  "plan": [ { "action_id", "type", "target_ids", "amount", "destination", "tax_funding_source", "lot_method", "lineage" } ],
  "ledger": [ { "line_id", "category": "trade_charge|spread|surrender|account_fee|tax_federal|tax_state|niit|early_withdrawal_penalty|other",
                "holding_or_account_id", "amount_usd", "rule_id", "basis", "scenario", "flag": null } ],
  "totals": { "total_one_off_cost": {"favours","base","against"}, "by_category": {...},
              "cost_pct_of_ci_value":..., "net_value_after_costs":... },
  "carried_forward": { "embedded_gain_short_term", "embedded_gain_long_term", "deferred_tax_note" },
  "run_rate_lines": [ { "item", "annual_usd_start", "annual_usd_stop", "rule_id" } ],
  "flags": [ "unsourced_cost: P05", "basis_unknown: L3", "range: pension amount unknown",... ],
  "search": { "candidates_priced", "best_cost", "lower_bound", "optimality_gap", "plan_flips_across_band": true|false },
  "post_transition_record": {... CI-schema record... },
  "assumptions_used": [ "A-12", "A-31",... ]
}
```
Flat CSV views: `ledger.csv`, `plan.csv`, `totals.csv` (one row per case for batch runs).

## 3. Tax engine contract (to hand to the tax-engine owner)
What the tax engine is understood to do: *portfolio + persona in, annual tax (and recurring costs) out; no one-off events.* This engine needs from it:
1. **Annual tax of the CI and of the post-transition record**, same persona, same tax year, so the downstream stage can compare ongoing tax.
2. **The baseline stack** it computes for the persona: ordinary taxable income, preferential income, MAGI, state taxable income, and total federal/state tax, so the one-off marginal tax here uses the same baseline.
3. A **sample input and output file** (one persona, one portfolio) to lock the field names.
4. Whether recurring **advisory and account fees** are inside its annual cost output (if yes, this engine reports only the one-off items; if no, the run-rate lines above feed the projection stage).

Frozen shared file: `reference/tax_params_2026.csv` (fact IDs, value, unit, year, fallback flag, source). Both engines read the same file.


> **STATUS NOTE 2, 14 Nov 2026 (later): the two-call API and moves are implemented.**
> ```python
> prep = prepare(ci, persona, moves=[...], cfg=Config)          # once: parses the CI, prices the moves, builds the moved state
> res  = cost(prep, {"weights": {"VTI": 0.6, "AGG": 0.4}}, record=True, product_meta={...})   # many times
> ```
> `moves` items: `{"type": "annuity_exchange", "holding_id", "product": "GUARDIAN_FTA"|..., "guarantee_years", "fraction": 1.0}`; `{"type": "rollover", "account_id"}`; `{"type": "roth_conversion", "account_id", "amount"}`; `{"type": "keep",...}` (retention is the default). Catalogue keys: `FIDELITY_FDRA, GUARDIAN_FTA, MASSMUTUAL_SV, NYL_STMVA4, USAA_PDA, WS_SMARTSELECT`. A refused move returns `status: "infeasible"`, `infeasible_reason`, `move_errors[]`.
> New result keys: `moves_cost`, `grand_total_cost`, `moves` {applied, ledger, nontax_cost, tax, new_contracts, flags}, `post_transition_record` (with `record=True`). `total_one_off_cost` is the weights stage ONLY. The optimiser must add `moves_cost` once per move set, not per weight vector.


## ROUND 7 API (14 Nov)
```
prep = prepare(ci, persona, moves=[...], cfg=Config)          # RMD taken, moves priced ONCE
res  = cost(prep, {"weights": {...}}, annuity="keep"|"surrender_all"|{hid: bool}|[hids], record=False)       # any number of products
brs  = annuity_branches(prep, pi)                                  # every subset of surrenders, each fully priced (no choice made)
rank = rank_annuity_targets(prep, holding_id)                      # eligible catalogue products, best first
surrenderable_annuities(prep)                                      # hids with a priced exit
```
Moves: `annuity_exchange`, `rollover` (in kind or liquidate-and-roll), `roth_conversion`. New result keys: `annuity_branch`, `kept_annuity_value`, `value_incl_kept_annuities`, `plan.pretax_distribution`, `plan.tax_residual`, `plan.funding.accounts`, `moves.applied[type=rmd]`. New checks: `no_loss_sale_with_rebuy`, `tax_funded_by_the_portfolio`. FAST mode: `Config(milp=False)`.

## ROUND 8 API (14 Nov, build items R1-R10)
- **Intake (R1).** `prepare` rejects an illegal CI: `prep.error = {status: "infeasible", infeasible_reason, intake_errors: [...], flags}`; `cost` returns the same dict. `Config(validate_intake=True)` is the default.
- **New Config fields.** `validate_intake`, `annuitised_unknown_as` (`"not_movable"` | `"accumulating"`), `free_withdrawal_favours` (0.10), `basis_favours` (1.0), `basis_against` (0.0).
- **`cost(prep, pi, annuity=...)`** now takes `"keep"`, `"surrender_all"`, an iterable of hids, or `{hid: True | False}`: True or 1 = the whole contract, False or 0 = keep. A fraction strictly between 0 and 1 (a partial surrender, R6) is refused with the reason since D100; any other value is `infeasible`. A contract the moves already acted on is refused (R7): `blocked_annuities(prep)` -> `{hid: reason}`; `surrenderable_annuities(prep)` excludes it.
- **New/changed result keys.** `annuity_branch.fractions`; `out_of_base` lists the remainder of a partly surrendered contract; `kept_annuity_value` counts it. With `bands=True`: `bands` (the base plan priced in each scenario's own state), `band_min_cost` (re-solved; `regret_usd`), `plan_flips_across_band`, `band_grand_cost` {scenario: {moves_cost, weights_cost, grand_total_cost} | {error}}, `band_grand_range` {min, max, width}, `band_drivers` (the `band:` flags), `moves.cost_by_scenario`. `annuity_branches(prep, pi, bands=True)` adds to every branch `extra_cost_vs_keep_by_scenario`, `extra_cost_band_width`, `rank_by_scenario`, `rank_flips_across_band`.
- **`transition_events`** (always present on an ok result): `{status: "unverified_handover_draft", purpose, interface, year, events: [...], audit: {event_id: {...}}, flags}`. Event dicts use only the tax engine ledger's keys; `audit[event_id]` has `emittable`, `proxies`, labelled `components_of_distributions` (RMD and tax-funding distribution, with who owns the tax), `roth_conversions`, lot allocations of sales. Audit and cross-check only; never emit next to the snapshot of an annual run.
- **Flag prefixes.** `band:` (an unknown with a band, with the three values), `needs_input:` (annuitised unknown), `unpriced:` (bonus recapture, forfeited guarantee), `assumed:` / `range:` as before.
- **Record.** `distributions_taken_this_year` is never changed; `rmd_taken_this_year` is.

## ROUND 9 API (14 Nov)
- **Config.** New: `roth_last_price` (10.0: in effect the D63 order, the Roth pays only where nothing else may; 0.5 lets it pay earlier, cheaper, Q47), `tax_audit` (None; a provider object with `.audit(events, persona, post_record, ours)`, audit only, D92), `time_budget` (6.0 s of MILP time per call since D112; was 12.0), `stage2_reuse_pattern` (True), `full_band_pass` (True since 15 Nov, D101). An annuity exchange takes no `fraction` other than 1 (refused with the reason, D89).
- **Result keys.** `plan.pretax_taxable` (the taxable share of the distribution that paid tax, Form 8606), `plan.polished`, `plan.funding_source_closed` ("roth", "ira" or None: the account closed to settle a fixed-point tax that would not converge), `plan.polish_error`, `plan.solver_stats` (`milp_calls`, seconds and calls per stage, `time_limit_hits`, `presolve_retries`, `budget_limited_solves`, `pattern_hits`, `pattern_misses`), `plan.n_binaries`; `checks.tax_withheld_excess_usd`; `moves.applied[roth_conversion].pro_rata_ratio`; `transition_events.audit[ira_distribution].pro_rata_ratio`.
- **Flags.** `info:the plan withholds $X more than the tax due...` when the over-withholding exceeds a cent; `info:the plan could not be LP-polished...`.
- **Tools.** `tools/run_case.py` (your own CI, persona, PI, moves from JSON; prints the answer), `tools/setup_generator.py`, `tools/debug_generated.py SEED PI`, `tools/oracle_random_plans.py`, `tools/strategy_eval.py`, `tools/find_crash.py`; tests: `tests/gen.py`, `tests/run_generated.py`, `tests/profile_speed.py`.

## ROUND 10 API (15 Nov)
- **New move `cash_transfer`** (D105): `{"type": "cash_transfer", "from_account_id": <bank savings account>, "to_account_id": <taxable brokerage account, same owner>, "amount": usd | "fraction": 0-1}`. Exactly one of amount / fraction. Free and untaxed; the cash joins the weight base as a CASH holding. Refused with the reason: not a bank deposit account, not a taxable brokerage, out of scope, different owners, a CD, not sellable, amount above the balance. `result.moves.applied` carries `{"type": "cash_transfer", from_account_id, to_account_id, amount}`.
- **Dashboard** (D106): `python dashboard/build.py` builds `results/dashboard/`; `python dashboard/server.py` serves http://127.0.0.1:8765. API: `GET /api/meta`, `/api/rows`, `/api/row?id=`, `POST /api/reprice {id, annuity, mode, moves, bands}`.

## ROUND 11 API (15 Nov)
- **`cost_many(prep, pis, shortlist=20, bands=False, record=False, annuity=None, product_meta=None, workers=None)`** -> `(results, stats)`: many weight vectors for ONE client; FAST for the grid, EXACT for the `shortlist` cheapest by FAST cost (or the indices you pass); `workers=N` spreads the PIs over N processes (import-safe caller script on Windows). Each result has `phase` ('fast'|'exact'); an exact one also has `fast_grand_total_cost`. `stats` = n, n_exact, seconds_fast, seconds_exact (workers).
- **`result["roth_order"]`** (D115): None, or `{"returned": "strict", "strict": {grand_total_cost, tax_paid_from, pretax_distribution}, "roth_earlier": {status, grand_total_cost, tax_paid_from, pretax_distribution}, "ledger_difference", "note"}`. `Config(report_roth_order=False)` turns it off.
- **`cash_transfer` with `"open_account": true`** (D117) opens the taxable account named in `to_account_id`; `moves.applied[...]["opened_account"]` says so.
- **`Config.progress`** (D112): `fn(stage, t=..., **info)` called at: prepare.start, intake, moves, state, attach_pi, fundable, hold_shortcut, stage1.start / narrow / full_band, stage2.start / candidate, pick, solved, evaluated, record, bands, result. No-op by default.
- **State tax** (D116): `reference/state/state_income_tax_2026.json` + `statetax.py`; `Baseline` has `dependents` and `n65`; `TaxParams.team_state` (True) switches the old model back.
- **Defaults changed**: `time_budget` 6 s (was 12), `time_limit` 4 s (was 8).
- **Dashboard** (D106, D112): `GET /api/live/last`, `POST /api/live/start {n_pi, mode, audit, bands, grid, seed?, version?}`, `GET /api/live/events?id=&since=`; `python tools/soak.py N WORKERS START` (isolated subprocess per client); `python tools/latency_bench.py CLIENTS PIS SHORTLIST SEED0 WORKERS`.

## ROUND 12 API (15 Nov)
- **New move `annuity_purchase`** (D113): `{"type": "annuity_purchase", "from_account_id": <taxable brokerage account>, "amount": usd, "product": <catalogue key or name>, "guarantee_years": int}`. Costs $0 and no tax by itself; the premium is raised by sales in the weights stage. `moves.applied[...]` = `{type, from_account_id, to, years, premium, holding_id}`; `result["moves"]["purchases"]` lists them; `result["kept_annuity_value"]` includes the new contract. `surrenderable_annuities` never lists the new contract; `annuity="surrender_all"` is refused while one exists (name the contracts instead). Wealth: `net_value_after_costs + kept_annuity_value + grand_total_cost + tax_withheld_excess_usd` = the client's value before.
- **`Problem.acct_outflow`** (account index -> dollars), `Problem.outflow_total`, `build_state(..., purchases)`: the fixed outflow the solver, the evaluator and the PI tolerance use.
- **`Config.merge_search`** (True, D118); stats `merge_search_tried` / `merge_search_improved`; stage event `merge_search`.

## ROUND 13 API (15 Nov, final data bundles)
- **`transition.verify.verify(prep, weights, result, annuity=None, baselines=False)`** -> `{ok, n_ok, n_total, seconds, checks:[{id, title, formula, ok, tolerance, rows:[{what, formula, expected, reported, diff, ok}], inputs, note, independent}]}` (D123).
- **`transition.engine.cost_max_accuracy(prep, pi, **cost_kwargs)`** and **`transition.model.max_accuracy(**kw)`** (D119); new `Config` fields `merge_search` (True), `relinearize`, `blind_pass`, `auto_ban`, `deep_search` (all False), `deep_cells`, `deep_time`; `solve(..., ban_sell, ban_buy)` research hook; stage events `merge_search`, `deep_search`, `relinearize`, `stage1.blind`.
- **`transition.legacy_ci.upgrade_ci(ci)`**: earlier-schema CI -> final-schema CI with legal nulls (TEST data only; intake does not call it).
- **PI weights** that are negative, not a number or not finite are REFUSED (`status: infeasible`, the product named); empty or all-zero is refused.
- **Dashboard API**: `GET /api/health`, `/api/catalogue` (cases + the registered list), `/api/catalogue/case?id=`; `POST /api/live/start` also takes `case_id`, `max_accuracy`, `deep_compare`. Live events: `client`, `proposal`, `result` (with `story`, `ledger`, `flags_full`, `solver`), `audit` stages `expectations`, `verify`, `checks`, `oracle`, `fast`, `repeat`, `deep`. Server flags `--host`, `--allow-remote`, env `TRANSITION_HOST` / `TRANSITION_PORT`.
- **Tools**: `tools/run_catalogue.py`, `tools/selfcheck.py`, `tools/compare_tax_bundle.py`, `tools/compare_state_bundle.py`, `tools/build_state_params.py`.

## ROUND 14 API (16 Nov): THE OPTIMISER'S ENTRY POINT. The full contract is `docs/15_OPTIMISER_HANDOVER.md`; this file's earlier sections describe the engine underneath.
- `transition.gateway.price(request)` / `describe(request)` -> dict, never raises. `clear_cache`, `CODES`, `API_VERSION` ("1.0"). Request keys: `ci`, `persona`, `pi` | `pis`, `moves`, `annuity`, `options`, `request_id`, `api_version`. Options: `mode` exact | fast | max_accuracy, `bands`, `record`, `verify`, `detail`, `upgrade_legacy_ci`, `case_fold`, `max_seconds`, `config` (a whitelist).
- Loop process: `python tools/price.py --serve` (one JSON request per line, one answer per line). File: `python tools/price.py request.json [--summary]`. HTTP: `POST /api/price`, `POST /api/describe`, `GET /api/price/contract`, `GET /api/gateway/cases`, the examples under `/examples/`.
- `transition.pireader.weights_from_record(prep, ci, pi_record)` is the one reader of a portfolio record. Examples: `examples/request_minimal.json`, `request_full.json`, `response_minimal.json` (regenerate with `tools/make_examples.py`).
- The STATUS NOTE at the top of this file (form B not implemented) still holds; the 'PI form A / B' table in section 1 is superseded by the contract in docs/15.
