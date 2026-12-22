# Event contract, Deliveries A, B and C

**SYNTHETIC / internal.** Local TEAM-V1 shape used by `annual_tax/transactions.py` until Person 3 publishes canonical types. Not a public input schema; adds no CI field. Interface version string: `team1-v1.2`.

Entry point: `process_events(opening_state, events, run_context, rule_provider=None) -> EventBatchResult`. Pure and deterministic; inputs deep-copied and never mutated. **Malformed input is refused atomically** (nothing posted; result carries only the refusal and the unchanged opening lots). **An unsupported event is fail-soft**: missing rules, a distribution in an IRA/other non-taxable account, or a return-of-capital component gives that event an `unsupported` record (amount `null`) and an `unsupported` issue, and the rest of the batch runs.

**Why a batch was rejected.** The first issue says `Batch rejected; nothing was posted and the opening lots are unchanged. Reason [code] at <path>: event #<n> (event_id=..., event_type=...): <what is wrong>`. `path` points to the exact place (e.g. `events/1/gross_proceeds`). An oversell also gives the units asked, the units held and the lot ids.

## Asset data V2 mapping

The ledger never reads the asset files; the adapter builds events from them. Our default mapping (ASSUMPTIONS T1-28), exercised on real rows by `tests/test_team1_asset_data_mapping.py` (test-only mapper): per fund payment (`data/ASSET_DATA_V2/other_tables/fund_tax_character/fund_payment_character.csv`, amounts = per-share x units held): `qualified_per_share` to `qualified_dividend`; total x `ordinary_fraction` minus the qualified part to `ordinary_dividend`; total x `long_term_gain_fraction` to `capital_gain_distribution`; the `return_of_capital_fraction` part is dropped (written off). Empty fractions (character unknown: 53% of fund payments) and single stocks: the whole payment as `ordinary_dividend`. Splits: V2 split events are not applied (prices are already split-adjusted).

## Inputs

**opening_state** = `{"lots": [Lot, ...]}`. **Unknown fields are refused** (`unknown_field`).

| Lot field | Meaning | CI 0.1.0 name |
|---|---|---|
| `lot_id`, `account_id` | identity | `lot_id`, `account_id` |
| `owner_id` | owner | `owner` |
| `asset_id` | holding/asset | `holding_id` |
| `units` | remaining units, > 0 | `units` |
| `basis` | adjusted basis of the units held; `null` = unknown | `basis_total`; `basis_status: unknown` becomes `null` |
| `acquisition_date` | ISO date | `acquisition_date` |
| `how_acquired` | `purchase`, `reinvested_dividends`, or anything else; missing becomes `unknown`, never `purchase`. Only the first two are purchases (gift/inheritance/unknown: term `unsupported`, never a wash-sale replacement) | `how_acquired` |
| `holding_start` (optional) | tacked holding start from an earlier wash sale | none |

Numbers are int, str or Decimal and finite. **Floats and bools are refused**: Person 3's adapter must parse JSON with `parse_float=Decimal` (or pass strings).

**run_context**: `event_year` and `law_year` are accepted for the shared RunContext but this ledger reads neither (a record's year comes from its own date; statuses do not depend on them, T1-26), `dollar_basis`, `policy_id`; optional `wash_sale_coverage` and `identity_groups` (below). **rule_provider**: any object with `find(**filters) -> rows` having `fact_id`, `tax_year` and, for tables, `param`, `condition`, `value_std` (the real `Policy` qualifies). With no provider: terms, retirement and annuity records are `unsupported` and loss sales are `pending`.

**Ledger events** (`owner_id`, `account_id`, `asset_id`, `effective_date` ISO, `event_id` unique, optional integer `sequence`, optional `provenance`/`note`):

| Event | Extra fields | Effect |
|---|---|---|
| `purchase` | `lot_id` (new), `units`, `gross_amount`, `eligible_cost` (default 0), `tax_bucket` (`taxable` default, or `tax_advantaged`) | Taxable: new lot, basis = gross + eligible cost, `how_acquired = purchase`. `tax_advantaged` (IRA/Roth IRA): no lot; only a wash-sale trigger |
| `sale` | `units`, `gross_proceeds`, `eligible_selling_cost` (default 0) | FIFO. gain = (gross proceeds - selling cost) - allocated basis. **`lot_selection` is refused** |
| `distribution` | `tax_bucket` (`taxable` only), `components` [{`character`, `amount`}], optional `reinvestment` {`lot_id`, `units`, `amount`} | Characterized income (counted once), cash-flow record, and a reinvestment lot (basis = amount reinvested) |

Distribution characters: `ordinary_interest, ordinary_dividend, qualified_dividend, reit_dividend, treasury_interest, capital_gain_distribution` (income; the last is `long_term` by supplied rule), `tax_exempt_interest` (separate fact, inclusion `null`). `return_of_capital` is written off (ASSUMPTIONS T1-6), so it, an unknown character or a non-taxable `tax_bucket` make that distribution an `unsupported` record (fail-soft).  `split` and every other type: `unsupported_event_type` (atomic).

**Account events** (`owner_id`, `account_id`, `effective_date`, `event_id`; no `asset_id`; the year of `effective_date` is the tax year):

| Event | Fields | Result |
|---|---|---|
| `ira_distribution` (one per owner per year) | `distributions`, `conversions`, `year_end_value` (all traditional IRAs, Dec 31, plus outstanding rollovers), `basis`, optional `has_current_year_nondeductible_contribution` | Form 8606 pro rata: records for `ira_distribution` and `roth_conversion` with `pro_rata_ratio`, `nontaxable_amount`, taxable `amount`; `account_states` with `ira_basis_after`. Figures are after removing rollovers, transfers and QCDs |
| `roth_distribution` | `gross_amount`, `taxable_part` (as reported) | One ordinary-income record; not recomputed |
| `annuity_withdrawal` | `amount_received`, `contract_value_before`, `investment_in_contract_before`, `kind` (`withdrawal` or `loan`) | Income-first taxable amount; `account_states.investment_in_contract` |
| `annuity_surrender` | `amount_received`, `investment_in_contract_before` | taxable = max(0, amount - investment) |
| `annuity_exchange` | `to_account_id`, `investment_in_contract_before`, `direct_exchange` (must be true), `partial` (must not be true) | Tax-free; investment carries to the new contract |
| `annuity_payment` | `amount_received`, `annual_payment_at_start`, `age_at_annuity_start` (int), `investment_in_contract_at_start`, `excluded_in_prior_years`, `lives` (1 only) | Exclusion ratio from Table V; `exclusion_ratio`, `expected_return`, `nontaxable_amount`, taxable `amount`; `account_states.excluded_cumulative` |

**Account-event input checks (atomic refusals, from the Delivery C review).** `has_current_year_nondeductible_contribution`, `direct_exchange` and `partial` must be JSON true/false (text or numbers are `invalid_event`); `annuity_withdrawal.amount_received` must not exceed `contract_value_before`; `annuity_payment.excluded_in_prior_years` must not exceed `investment_in_contract_at_start`; `annuity_exchange.to_account_id` must differ from `account_id` (all `invalid_amount` / `invalid_event`, refusing the whole batch).

**One path per account (important for the integrator).** `account_events.py` already emits the caller-reported Roth taxable part and lists retirement distribution counters from the CI snapshot. The events in this ledger (`roth_distribution`, `ira_distribution`, annuity events) do the same job from explicit events. **Use one path per account, never both**, or the same income is counted twice. The same applies to Persona pension/annuity streams for the same payments.

Retirement and annuity records carry `income_inclusion_amount`, `inclusion_status`, `rule_status` (always `complete` when the rules were found; T1-26) and `additional_tax_base` / `additional_tax_status = base_provided_for_tax_calculation` (the 10% additional tax is applied by Person 2).

**Wash-sale inputs in run_context.** `wash_sale_coverage` is optional. If absent, the supplied events are assumed complete (`wash_sale_coverage_basis = assumed_complete`). If present it must be complete: {`asserted_by`, `owner_ids`, `account_ids`, `complete_from`, `complete_through`, `tax_advantaged_purchases_checked`}, else the sale is `pending`. `identity_groups` = {`asset_id`: `group`}; the same `asset_id` is always identical.

## CI mapping, checked on real files

`tests/test_team1_ci_mapping.py` (a test-only loader; the production adapter is Person 3's) maps the real example CIs exactly as the table above says and runs the ledger. Result on the 20 supplied example CI files: **15 are CI 0.1.0 and map cleanly** (taxable-account lots only; `owner` to `owner_id`, `holding_id` to `asset_id`, `basis_total` with `basis_status: known` to `basis`, `unknown` to `null`; `how_acquired` values present are all `purchase`). Selling a whole known lot gives market value minus `basis_total` exactly, and selling an unknown-basis lot returns `needs_input`. In these files every lot `units` and `basis_total` is an integer, so floats do not appear here, but any non-integer JSON number would be refused unless the adapter parses with `parse_float=Decimal`. **5 files are legacy flat CIs with no `accounts`** (`samples/P01`, `P04`, `P23`, `P48`, `synthetic_random_001`): they cannot be loaded by this ledger and need Person 3's adapter or regeneration. Tax-deferred and tax-free accounts carry one `not_applicable` lot each, which is skipped here (their basis is an account fact).

## Rules enforced

- Duplicate `event_id` or `lot_id` refused. A sale draws only from lots of the same owner, account and asset acquired on or before the sale date. Overselling refused. Unknown lot basis returns `needs_input`; nothing is imputed.
- Order is `(effective_date, sequence if given, input position)`. **Same-day events keep their input order** (ASSUMPTIONS T1-25; an event with no `sequence` counts as sequence 0, so it runs before a same-day event whose `sequence` is 1 or more, wherever it is listed; the safest course is all or none); a same-day group with a sale and no distinct `sequence` numbers gets an info issue `same_day_input_order`. Example: two same-day sales: the first listed takes the older lot, so the order decides each sale's gain.
- FIFO ties: if a sale ends inside lots with the same acquisition date, units are taken pro rata to remaining units (T1-4).
- Wash sales run in two passes (pass 2 must allocate identically to pass 1). Known limitation: wash sales are analysed once, on the first pass, so a loss that exists only because of an earlier wash-sale basis adjustment is not checked for its own wash sale (`manual_test/FINDINGS.md`). Window +/-30 days inclusive; replacements are purchases and reinvestments, IRA purchases (loss disallowed, no basis), and the units still held after the sale from a lot bought in the previous 30 days.

## Output: EventBatchResult

| Field | Meaning |
|---|---|
| `status` | `processed`, `invalid`, `needs_input`, `unsupported` |
| `finality` | `final` only when processed with **no pending wash-sale window, no `unsupported` issue and nothing in `unresolved`**; otherwise `provisional`. A gift/inherited/unknown lot sale, or any record whose term or income could not be stated, makes it `provisional`. A rule dated before `law_year` does NOT make anything provisional: the newest supplied record is the law in force (T1-26) |
| `unresolved[]` | record-level items that could not be resolved even though no issue was raised: `holding_term` (sale lot with `term_status = unsupported`) and `income_record` (`inclusion_status` or `term_status` unsupported) |
| `wash_sale_coverage_basis` | `assumed_complete` or `caller_asserted` |
| `realized_sales[]` | units, proceeds, costs, net proceeds, allocated basis, `gain` (raw), `disallowed_loss`, **`adjusted_gain`** (what Person 2 consumes), `wash_sale_status` (`not_applicable_no_loss`, `final_no_wash`, `final_adjusted`, `pending`), `wash_sale_pending_reasons`, `period`, `lot_allocations[]` (lot, units, allocated basis, net proceeds, gain, `wash_sale_links`, `disallowed_loss`, `adjusted_gain`, `holding_start`, `term`, `term_status`, `term_reason`) |
| `characterized_income[]` | ledger and account income records (`period`, `character`, `amount`, `income_inclusion_amount`, `inclusion_status`, ...) |
| `cash_flows[]` | per distribution: gross, cash, reinvested, `basis_effect` (kept separate from income) |
| `account_states[]` | IRA basis after, annuity investment in contract, cumulative excluded |
| `remaining_lots` | lots after the batch. If refused: the opening lots unchanged; `null` if the opening state was unusable |
| `pending_windows[]` | sale, window, reasons |
| `issues[]` | `code`, `path`, `message`, `status` |
| `coverage` | events received/posted; `completeness.status = unknown` because no one asserted that the event list is complete |

**Issue statuses.** `core.Issue` uses `needs_input` and `unsupported`. Added here: `invalid`, `info`, `pending`. **Person 3 should handle these.**

`term_status`: `complete`, `unsupported`, or `not_applicable`.

Refusal codes (atomic): `invalid_number, invalid_date, invalid_quantity, invalid_amount, invalid_sequence, invalid_event, missing_field, unknown_field, duplicate_event_id, duplicate_lot_id, duplicate_aggregate, unknown_holding, insufficient_units, lot_basis_unknown, specific_identification_not_supported, unsupported_event_type, reinvestment_exceeds_distribution, allocation_rounding, internal_allocation_mismatch`.
Fail-soft (`unsupported` record, rest of the batch runs): `character_not_modelled` (return of capital), `unknown_character`, `distribution_outside_taxable_account`, `retirement_rules_unavailable, ira_special_computation_required, annuity_rules_unavailable, annuity_partial_exchange_not_supported, annuity_exchange_not_direct, annuity_joint_life_not_supported, annuity_table_unavailable`.
Info/pending: `same_day_input_order, same_date_lots_prorated, wash_sale_partial_replacement_approximation, wash_sale_loss_not_recoverable_in_tax_advantaged_account, wash_sale_pending` (reasons: `wash_sale_coverage_incomplete, wash_sale_coverage_excludes_sale_owner_or_account, wash_sale_window_not_fully_covered, wash_sale_tax_advantaged_purchases_unchecked, wash_sale_rules_unavailable, wash_sale_replacement_basis_unknown`).
