# SPEC: annuity, Roth and retirement-plan moves, missing data, one-time rule, tax-engine handover

Written 14 Nov 2026 (after the user's answers of that day and advisor reviews 8-10). This is a SPEC FOR THE BUILD, not code: nothing in `src/` was changed by this document. Where it says "build", the build session implements it; each item has an acceptance test. Decisions D74-D78 in `01_DECISIONS.md` record who decided what; items marked **ME (delegated)** were left to my judgement by the user ("you only decide"). The cost and asset data are final and are not changed.

**BUILD STATUS (14 Nov, build session): R1-R10 are built, with tests (142 pass); see `01_DECISIONS.md` D79-D88 and `09_SESSION_LOG.md` items 37-39. Where the build departs from the text below: (a) an anchor-less schedule is charged the highest rate of the contract's OWN schedule, not a flat 7% (equal for every catalogue-drawn schedule); (b) the bands also cover the unknown basis of a taxable lot (Q8); (c) the remainder of a partly exchanged contract is refused as well as the new contract; (d) `surrender_all` after an exchange is `infeasible`, not a silent keep; (e) the 'flip' is a plan flip or a change in the ORDER of the surrender branches, never a verdict on keep against surrender (D68); (f) the 7,7,6,5,4,3,2 shape of section 4 is the NYL Premier P Series line of `CI_SCHEMA.md`, not a fixed-MVA schedule, and past contract year 7 the catalogue's per-year maximum is used, past 10 years with no end date no charge is assumed and the flag says so. All six are put to the user as Q43.**

**UPDATE 14 Nov (later): the user removed partial exchanges (D89), fixed the default exit schedule to the fixed-MVA catalogue per-year maximum (D90), confirmed D82e/f (D93) and asked for the Form 8606 change (D91). Wherever the text below says 'fraction' for an EXCHANGE or quotes the NYL 7,7,6,5,4,3,2 shape, this note wins.**

## 0. In one paragraph
Conversions and retentions are an INPUT: the optimiser names a move set, `prepare` prices it once, `cost` is called for every weight vector. Every move is ONE transaction on the valuation date, partial or full, completed in that action; the engine never plans over several years. The client's own contract terms are CI inputs (they are never public); missing optional terms get a default that leans against the transition, a low/high band and a flag; an illegal null is rejected at intake. The annual tax engine (`tax_engine.zip`) counts no transition income; this engine counts it once.

## 1. The one-time rule (user, 14 Nov): which assets, what is allowed, what is built
Rule: the engine may price a PARTIAL or a FULL withdrawal / sale / conversion / exchange, but each is one action, completed on the valuation date. It never suggests "take 10% a year", "convert $X a year", "wait until the surrender charge expires" or any plan across tax years. (Organisers allow phased plans, Q&A 12; this is a deliberate narrowing, limitation 61.)

| Asset | Partial allowed (one action) | Full allowed | Built today | Gap for the build |
|---|---|---|---|---|
| Taxable account lots (stocks, ETFs, funds) | yes: any lots, any units | yes | yes (MILP, lot selection) | none |
| Pre-tax IRA / plan: distribution to fund tax | yes: the amount the solver needs | yes | yes (D63) | none |
| Pre-tax IRA to Roth IRA: conversion | yes: `amount` or `fraction` | yes | yes (`moves.py`) | none; the optimiser gives the amount |
| Employer plan: rollover (in kind or liquidate-and-roll) | no (whole account) | yes | yes (D67) | none by decision: a partial in-service rollover is plan-specific and we hold no plan rules (limitation 62) |
| RMD still due this year | the exact required amount | n/a | yes (D66) | none |
| Roth IRA: withdrawal | yes, only as last-resort tax funding at 59.5+ | yes | yes (D63) | none |
| Annuity: 1035 exchange into another annuity | yes: `fraction` in (0,1] (180-day rule flagged, not checked) | yes | yes | none |
| Annuity: surrender / withdrawal to reinvest | yes (ONE partial or full withdrawal) | yes | **full surrender only** (limitation 55) | **build partial surrender** (section 5) |
| Annuity: annuitised or income annuity | no | no | refused (Q&A 43) | none |
| Anything over several years | NOT supported | | | report as a limitation; optional informational note only (section 6) |

## 2. "Can I roll over to another annuity for free, without the surrender charge?"
Answer from the code and the data (no new input field):
- A 1035 exchange (or an IRA trustee-to-trustee transfer for a qualified annuity) is TAX-free. It is NOT charge-free: the old insurer still applies its surrender charge to the amount that leaves the contract, and the engine charges it (`moves.py`, rule X05: "a 1035 exchange does not waive it").
- The charge is $0 only in these cases, all driven by fields the CI already has: (a) the schedule has run out (`exit_terms.end_date` passed, or the contract year is past the last `schedule` row; test case I: charge 0); (b) the amount is within the free-withdrawal share (`exit_terms.free_withdrawal_pct`, 10% in all six catalogue products: "10% of prior-anniversary value", `reference/annuity/compare_long.csv`); (c) `exit_terms.kind = none`.
- The data also lists waivers (terminal illness, nursing home and hospital, a USAA footnote that charges do not apply to an RMD above the free amount, W&S "greater of 10% or one year's RMD"). We hold no client facts for them, so they are NOT modelled. The market value adjustment of the old contract is flagged, not costed (no interest-rate data).
- No document we hold says a new insurer pays a "buy-out" of the old charge. We do not assume one. Taking only the free share each year and exchanging the rest later is a multi-year plan, so it is excluded.
- Consequence: the exchange cost is the same for every target product (tested); the choice among targets is guaranteed rate against lock-in (`rank_annuity_targets`), and whether to exchange at all is the optimiser's decision after the back-test.

## 3. Missing data: needed or not, and how it is handled
Test: an item is COMPULSORY only if it changes a one-off number (a charge, a tax or a penalty). Value-side items change what a contract is worth, which is the back-test's job, not a transition cost.

| Missing item | Compulsory for the cost? | Handling in the engine | Exact input field(s) |
|---|---|---|---|
| The client's own contract: surrender schedule, dates, free-withdrawal share | **Yes** | Always an input; never taken from the catalogue (annuity.py). Incomplete terms follow section 4 | `holding.exit_terms.{kind, anchor_date, end_date, schedule[from_year, rate], free_withdrawal_pct, market_value_adjustment}`, `holding.market_value` |
| Investment in contract (basis) | **Yes** (decides the tax of a surrender) | Null: base 70% of value (existing default), band 100% / 70% / 0% (section 4), flag | `account_facts.annuity.investment_in_contract` |
| Annuitised or accumulating | **Yes** (Q&A 43) | Null: NOT surrenderable, NOT exchangeable; flag `needs_input` | `account_facts.annuity.annuitised` |
| Qualified or non-qualified | **Yes** (tax treatment) | From the account type; never guessed | `account_type` (`annuity_qualified` / `annuity_nonqualified`) |
| Client date of birth and state | **Yes** (10% penalty under 59.5, state tax, eligibility of targets) | Persona | `persona.household.primary.date_of_birth`, `household.state` |
| Retirement account facts for rollover and Roth conversion | **Yes** | Existing defaults and flags | `account_facts.retirement.{prior_year_end_balance, after_tax_basis, separation_date, rmd_taken_this_year}`, `ci.aggregates.prior_year_end_traditional_balance`, persona income and filing status |
| Bonus recapture (insurer takes back a purchase bonus on early surrender) | Yes in principle, but the amount is not in the CI (boolean only) | Flag only: `unpriced:bonus recapture may apply` on any surrender or exchange | `account_facts.annuity.bonus_recapture` |
| Rider value / guaranteed payout (what is lost if the contract is broken) | No (value side; the tax engine's own docs call it "an economic benefit lost", not a tax) | Flag only: `unpriced:forfeited guarantee` on any surrender or exchange of a contract with a rider | `account_facts.annuity.income_rider_value`, `guaranteed_payout_rate` |
| Market value adjustment of the old contract | No (no interest-rate data; can add or subtract) | Flag only (exists) | `exit_terms.market_value_adjustment` |
| Prior-anniversary value | No | Current value used for the free-withdrawal share, flagged (exists) | none |
| Jumbo premium threshold | No | Base rate always; jumbo shown as information (exists) | none |
| Renewal rates after the guarantee period | No (value side) | Not used; the post-transition record carries `guarantee_period_years`, `crediting_rate` and the new schedule so the back-test can assume a renewal, labelled | `new contract: guarantee_period_years`, `crediting_rate` |
| Payout rates by age and sex | No (we never annuitise; Q&A 43) | Out of scope | none |
| Indexed / RILA terms | No (left out of the CI by decision, 12 Nov) | Out of scope | none |
| Older contract vintages | No | Covered by the client-contract rule (terms are inputs) | `exit_terms` |
| New York Life Clear Income schedule | No (not an exchange target; if a client holds it, the CI carries its terms) | none | `exit_terms` |
| Prices of the funds inside variable annuities | No for cost (back-test only) | Proxy at the back-test, labelled | `performance_source` |
| Variable annuity as an exchange TARGET | No | Targets are the six fixed MVA annuities only (D69) | none |
| Issue date | No (the engine uses `exit_terms.anchor_date`; test H: null changes nothing) | none | none |

If a field the cost needs is absent for a real client, the answer is to collect it, not to fetch public data: a contract's own terms are private. In the hackathon the CI generator draws them from the catalogue's schedules (labelled synthetic) and that is disclosed.

## 4. Unknown (null) values: policy and defaults (**ME, delegated**)
Rule 1. An ILLEGAL null (the CI fails `ci.schema.json` or `rules.check`) is REJECTED at intake: `prepare` returns `status: "infeasible"` with the reasons. Today `prepare` calls neither validator (checked: no reference in `src/`); build it. Rule 2. A LEGAL null (the schema allows null) is never a silent zero: it gets a default that leans AGAINST the transition, a favours/base/against band, and a flag. The run reports whether keep / exchange / surrender flips across the band.

Q36 evidence (`results/q36_unknown_paths/`): every null below is legal under the schema; the engine behaved as follows.

| Field null or incomplete | Measured today | Required behaviour | Band (favours / base / against) |
|---|---|---|---|
| `exit_terms.anchor_date` null, or `schedule` empty, with `kind = surrender_charge` | charge silently **$0**, flag only (`exit_terms_incomplete: charge not costed`); exchange cost 4,500 -> 0 and surrender branch 12,796 -> 9,815: it LEANS FOR the transition | base = against = the highest rate in our annuity data for the contract year (verified 14 Nov: the highest rate in all 1,068 fixed-MVA schedules is 7%, in every one of the six products; 7% in year 1 when the year is unknown; the NYL 7-year schedule 7,7,6,5,4,3,2 when the anchor is known and the schedule is not); flag `assumed:` | 0% / 7%-schedule / 7%-schedule |
| `exit_terms.free_withdrawal_pct` null | 0% applied, flagged (leans against), correct | keep; add the band | 10% (the standard in all six products) / 0% / 0% |
| `investment_in_contract` null (non-qualified) | 70% of value, flagged, correct | keep 70% as base; add the band. Measured on one surrender (value 100,000, charge 4,500): total one-off cost 4,530 (basis = value) / 12,796 (70%) / 26,448 (30%) / 36,687 (basis 0); tax plus penalty alone 16 / 8,281 / 21,932 / 32,171 | basis = 100% of value / 70% / 0% (whole value taxable) |
| `investment_in_contract` null (qualified) | irrelevant for tax (wrapper) | no band | none |
| `annuitised` null | treated as accumulating: **surrendered and exchanged** (violates Q&A 43) | not surrenderable, not exchangeable, kept out of the base, flag `needs_input:annuitised unknown`; `Config(annuitised_unknown_as="accumulating")` runs the disclosed alternative | n/a |
| `market_value_adjustment` true or null | flagged on BOTH the exchange and the surrender branch (verified, case F) | nothing to build | not costed |
| `bonus_recapture` true | no effect, no flag (silent) | flag `unpriced:bonus recapture` | not costed |
| `issue_date` null | no effect | none needed | none |
| `exit_terms.kind = none` | no charge (a stated fact) | keep | none |

Also required: the generator (`tests/gen.py`) draws these fields as null with a small probability, so the batch exercises the unknown paths (Q36 follow-up).

## 5. Partial surrender of an annuity (one action) - build spec **SUPERSEDED 14 Nov by D100: the user removed partial surrender; a fraction strictly between 0 and 1 is refused.**
Today a surrender is all-or-nothing per contract (`annuity='surrender_all'`, a set of contracts or `{hid: bool}`). Build `{hid: fraction}` with `fraction` in (0, 1]; `True` = 1.0. Amount `a = fraction * V` (V = current contract value).
- Charge: `rate(contract year) * max(0, a - free_withdrawal_pct * V)`. The free share applies to the amount taken (prior-anniversary value is not in the record: current value, flagged).
- Non-qualified tax. `fraction = 1` keeps the EXISTING full-surrender rule: taxable = received - investment_in_contract, so the charge reduces the gain (baseline: 100,000 value, 70,000 basis, 4,500 charge: taxable 25,500, penalty 2,550 under 59.5). `fraction < 1` is INCOME FIRST on the amount received, as the tax engine's `annuity.py` does for a withdrawal: taxable = `min(a - charge, max(0, V - investment_in_contract))`; the contract's basis is untouched until the income is exhausted. NOT pro rata (the 1035 exchange carries basis pro rata; a withdrawal does not). 10% additional tax on the taxable part under 59.5. **Known jump:** just below `fraction = 1` the taxable amount is 30,000 on the baseline, at `fraction = 1` it is 25,500: the difference is the charge (4,500), because a partial withdrawal leaves the basis inside the remaining contract while a full surrender uses it all. Do not smooth it; document it in the output flag.
- Qualified annuity: treated as a transfer to a rollover IRA, as in the full surrender (untaxed); the weights stage invests the cash there.
- The remainder stays: value `(1 - fraction) * V`, basis reduced only after the income is exhausted, same schedule.
- Acceptance tests: `fraction = 1` equals the current full-surrender result to the cent; the charge, income-first tax and penalty hand-computed for one partial case (for example `fraction = 0.5` on the baseline: amount 50,000, free share 10,000, charge 5% x 40,000 = 2,000, received 48,000, taxable min(48,000, 30,000) = 30,000); the jump above asserted, not hidden; `fraction -> 0` costs about nothing; conservation holds; the post-transition record validates and carries the remainder; a branch with `fraction > 0` on an annuitised contract is refused.

## 6. Not built, by decision: multi-year plans
Not supported and not suggested: phased withdrawals, annual conversions, waiting for a schedule to step down. OPTIONAL, informational only, not required: report `next_step_down_date` and the charge then, so the user can see what waiting would change; the engine would not optimise over it. Limitation 61 states the rule.

## 7. Moves and branches (what is priced when)
| Decision | Priced in | How often | Chosen by |
|---|---|---|---|
| 1035 exchange | `prepare` move | once per move set | optimiser (target from `rank_annuity_targets`) |
| Rollover (in kind / liquidate-and-roll) | `prepare` move | once per move set | optimiser |
| Roth conversion (amount) | `prepare` move | once per move set | optimiser |
| RMD still due | `prepare`, automatic | once | nobody (baseline) |
| Annuity surrender (full or partial) | `cost(annuity=...)` branch | every call | optimiser compares branches after the back-test |
"Priced once" means once per move set: each move set needs its own `prepare`, and each branch its own `cost` per weight vector (limitation 46). Surrender stays a branch BY DECISION (D68): its tax stacks with the weights-stage gains. Cost alone cannot choose a move (keeping costs nothing); the optimiser compares projected after-tax results after the back-test, with `moves_cost` deducted up front and `value_incl_kept_annuities` for comparing branches.
**Exchange then surrender of the same contract (Q39, ME delegated): REFUSE.** Tested 14 Nov: after an exchange the new contract is surrenderable and `surrender_all` charged both (exchange charge $4,500 in moves, then a new surrender in the weights stage; grand total $16,828). One contract, one action: contracts created by a move in this `prepare` are not surrenderable in the same `cost` call; reason in `infeasible_reason`.

## 8. Tax engine: handover and ownership (user, 14 Nov)
Decisions (user): the annual tax engine counts NO transition-year move income; this engine counts it, once (resolves Q37). The tax engine of record is the one in `tax_engine.zip`; the optimiser's own M4 is tentative (resolves Q40 in that direction). What `tax_engine` does (read 14 Nov; its docs mark older files as historical, its 14 Nov release note is authoritative): `persona + CI snapshot + explicit events + caller attestations -> lot ledger -> provisional, bounded annual FEDERAL diagnostic`; state, local and health are not calculated; the result is always `provisional`; FIFO only (no specific-lot selection); events `sale, purchase, distribution, ira_distribution, roth_distribution, annuity_withdrawal, annuity_surrender, annuity_exchange (whole contract only), annuity_payment`; null is never zero; household income must be declared to EXCLUDE what the events produce.
Therefore:
1. **One-off tax stays ours** (marginal against the persona's baseline, federal + state + NIIT; needed inside the MILP and for speed). It is cross-checked against the tax engine's event path on shared cases once both are stable: expected differences are non-FIFO lot choices and state tax (theirs is federal only).
2. **Double counting guard.** The post-transition record handed to the annual engine must not write the transition's own distributions into `retirement.distributions_taken_this_year` (the annual engine turns any positive value into an unresolved-distribution issue and withholds complete subtotals). Today `postrecord.py:126` and `rmd.py:132-133` write them. Required: leave `distributions_taken_this_year` at its input value; carry the transition's income in a separate `transition_events` output, for audit and cross-check, never for annual tax. Vocabulary (the tax engine's input events): `sale`, `annuity_withdrawal`, `annuity_surrender`, `annuity_exchange`, and ONE `ira_distribution` per owner per year carrying `distributions` (the RMD plus any pre-tax distribution that funds tax) AND `conversions` (the Roth conversion amount), with `year_end_value` and `basis`. `roth_conversion` is an OUTPUT record of its ledger, not an input event, and a second `ira_distribution` for the same owner and year raises `duplicate_aggregate`; the integrator must merge the three amounts into one event. A Roth conversion is recorded in `roth.conversions` as history (the tax engine does not treat historic conversion amounts as current income); an exchange sets `earlier_1035_exchange_date` and carries `investment_in_contract` (its `annuity_exchange` rule: no income, basis carries over).
3. **RMD ownership.** The tax on the RMD is the annual engine's (D66); the cash used to fund transition tax is ours. They share one CI field, so the handover must separate them: `rmd_taken_this_year` is updated, and the RMD is also listed in `transition_events` as an `ira_distribution` so the integrator can emit it. If the tax-engine owner's persona income streams already contain the RMD, it is counted twice (limitation 52). OPEN with the tax-engine owner: who emits the RMD event (Q30a).
4. **Handover checks still open** (not verified, the engine cannot run here without its data bundle): its code (`engine.py`, `__main__.py`) and its CI010 release note name persona schema 0.5.0 and nothing in the extract mentions 0.6.0, while we use 0.6.0 (`/persona_schema_version` is a required path of its CI check); its exact wealth reconciliation must accept our record (we set `tolerance` = the transition cost, Q25); one path per account (its handoff item 4: Roth and retirement income can be counted twice if both the snapshot and the events are used).

## 9. Build list for the engine session (each with its test)
| # | Change | Test |
|---|---|---|
| R1 | Intake validation in `prepare`: `rules.check` + `ci.schema.json`; illegal CI -> `infeasible` with reasons | an illegal CI (test M: unknown key) is rejected; all legal nulls pass |
| R2 | Incomplete exit terms (kind `surrender_charge` with a null anchor date or an empty schedule) -> against case, not $0. Any other incomplete form (for example `exit_terms` missing keys the schema does not allow) stays as today: flagged `exit_terms_incomplete`, and R1 rejects it if it is illegal | cases C, D: the exchange charge and the surrender charge are non-zero and flagged |
| R3 | `annuitised` null -> not surrenderable / exchangeable | case G: not offered, flagged; the config switch runs the alternative |
| R4 | Bands on moves cost and on surrender branches (section 4) + flip flag | one case per unknown; flip reported |
| R5 | Flags: bonus recapture and forfeited rider value on any surrender or exchange (the MVA flag already exists on both) | case L, and a contract with `income_rider_value` or `guaranteed_payout_rate` set |
| R6 | Partial surrender (section 5) | section 5 acceptance tests |
| R7 | Refuse exchange + surrender of the same contract (Q39) | the Q39 case returns `infeasible` with the reason |
| R8 | Handover rules (section 8.2-8.3) + `transition_events` output: ONE `ira_distribution` per owner (RMD + funding distribution as `distributions`, Roth conversion as `conversions`), with the RMD and the funding distribution kept as separately labelled amounts inside it because their tax has different owners (the RMD's is the annual engine's, the funding distribution's is ours), plus `sale` / `annuity_*` events | record no longer changes `distributions_taken_this_year`; one merged `ira_distribution` per owner; events listed |
| R9 | Generator draws nulls (Q36) | batch includes null contract fields |
| R10 | Stale docs: README "Not yet" line, limitations 26, 27, 34-36 | text matches the code |

## 10. What this spec does NOT claim
It was not run against the tax engine (its data bundle is not extracted here; only its code and docs were read). The defaults of section 4 (7% unknown-schedule, 100% / 70% / 0% basis band, 10% favourable free share) are my labelled assumptions, not LPL figures, and stay in the band report. Nothing here changes the frozen cost, asset or tax data.


## 11. Addendum, 15 Nov (artifact session; for the build session)
**R11 (D109): an annuity holding with `exit_terms.kind == "none"` is an unknown schedule, not a stated none.** Where: `costs.CostBook.exit_rate` returns `(0.0, None)` for kind none; the holding's product type is not visible there, so the change belongs where the caller knows it (`model.py` where an annuity's exit is built, `moves.py` for an exchange of the old contract, `engine.rank_annuity_targets`). Required behaviour: for a deferred annuity (`product_type` in the annuity types, in scope, not annuitised) with kind none, treat the terms as incomplete exactly as for `surrender_charge` with a null anchor and an empty schedule: base = against = 7% (the highest catalogue rate; `unknown_exit_rate`), favours 0%, flags `assumed:` and `band:exit terms incomplete...` (reword the first to say the CI records `none`, which the schema cannot tell from unknown). The free share keeps its own default (0% base / 10% favours). Other product types with kind none stay $0. Do not change `intake.py`: `none` with an empty schedule stays legal. Tests: a generated variable annuity with kind none prices a charge in base and against, $0 in favours, with both flags; a fund with kind none is unchanged; an exchange of such a contract charges the same default; `GEN_NULLS=0` and the earlier batch differ only on contracts of this kind; the bands run (`bands=True`) widens by the default. Record the before/after on the 7 of 16 generated variable annuities (seeds 5000-5199).
**D110: no MVA band.** Nothing to build; M23 stays missing, the flag stays.

## 12. Build status of section 11 (build session, 15 Nov, appended; the rows above are the artifact session's and are unchanged)
**R11 is BUILT as D121** (`CostBook.exit_rate(..., deferred_annuity=True)`; model.py surrender, moves.py exchange, engine.rank_annuity_targets; tests `test_final_schema.VariableAnnuityRecordedAsNone`, `test_unknowns`). **Not run:** the spec's before / after on the 7 of 16 generated variable annuities of seeds 5000-5199 (the generated sweeps wait for free memory). **D110 (no MVA band)** needs nothing built; the flag stays.
