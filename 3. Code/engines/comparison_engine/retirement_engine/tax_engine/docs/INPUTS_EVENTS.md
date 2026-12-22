> Historical baseline: nested CI 0.1.0 integration and federal aggregate paths are now implemented. Consult [RELEASE_CI010.md](RELEASE_CI010.md), [NEW_CI_INPUTS.md](NEW_CI_INPUTS.md) and [current team TODO](../TO_DO.md) for current coverage. Statements below about missing account/owner/lot/unit fields and about permissive additional properties refer to the legacy flat CI only; the nested contract carries accounts, owners, lots and units, and rejects undeclared properties outright.

# Input and event contract coverage

Authoritative schemas are read directly from `Persona/PERSONA_SCHEMA.md` (0.9.0) and `CI_PI/ci/schema/ci.schema.json` (0.1.0), with conditional meanings from `Persona/PARAMETERS.md`. The intake API accepts precisely the two documents as separate arguments; no transaction envelope, caller realization fields or proposed-investment schema is introduced.

The supplied `Persona` folder has three Markdown documents (`PERSONA_SCHEMA.md`, `PARAMETERS.md`, `PERSONAS.md`) and now also the 54 JSON records `records/P01.json`–`P54.json` that `PERSONAS.md` describes, the JSON Schema copy, its tests and the data-alignment scripts. The supplied `CI_PI` folder has a schema and its guide, with illustrative field values, but no complete portfolio record and no PI schema, so no supplied CI is paired with any persona record. This implementation does not reconstruct the absent CI records, supply defaults, or call the illustrative schema snippets actual clients.

`inputs.validate` validates the actual fenced JSON schemas using Draft 2020-12 and date-format checks. It checks finite numbers; household filing-status conditions; exact USD wealth matching and holding sums; unique holding IDs; valuation/acquisition date consistency; CI conditional detail objects/fields described in section 2.3; age/horizon/checkpoint/retirement contribution consistency; workplace-plan permissions; dependent support ages; spouse-owned income relationships; home-use interval ordering; and required persona-item provenance. Error messages identify paths and constraints without echoing personal values. The CI schema permits undeclared properties syntactically, but their meaning is undefined; intake reports these as `unsupported` rather than silently accepting sale, owner or lot extensions.

`unknown_fields` pointers are validated against the record. Listed zero/default values remain unknown. Explicit nullable meanings are preserved: no spouse or MFS facts outside their conditional scope is not applicable, null retirement state means same as current state, an empty checkpoint list and null optional client inflation rate are intentionally unset. Other nulls remain `null_conditional_or_unknown` until the calculation's conditional requirements resolve them. The engine never globally translates null into zero. Nullable fields irrelevant to a requested calculation do not globally block unrelated components.

The schema requires liquidity needs to fit liquid assets for non-stress personas but never defines an executable liquid-assets measure or account-access fields. A nonempty needs list therefore reports `undefined_liquid_assets_base`; CI market value, reserve and cash for taxes are not silently combined into an invented liquidity pool. Annual stream start/end ages and Social Security claim-age facts do not establish partial-year payment timing. Annual tax modules must report that timing gap where material rather than manufacture prorated receipts.

## Representable portfolio handling

`realizations.determine` preserves the holding ID, account type, product type, market value, cost basis, acquisition date and supplied conditional facts. It returns `snapshot_value_minus_basis` as an explicitly unrealized snapshot diagnostic only. It never counts market-value changes as taxable income and does not impose liquidation. Supplied `is_synthetic` flags are surfaced as assumptions; no basis or dates are imputed by this engine.

CI groups a holding by `account_type`, not by account identifier or owner. There is no account table, account ID, owner/share, lot ID or units. Those relationships cannot be recovered from repeated account types, holding names or tickers. Internal absent links are null and explicitly identified as unavailable, rather than added external inputs.

## Exact unsupported event paths

| Path | Missing contract facts |
|---|---|
| Tax-lot sale / basis / holding period | Sale event, date, proceeds, units, tax-lot identity, selected lots and adjusted-basis ledger. A single acquisition date does not prove a lot was sold. |
| FIFO / specific identification / average basis | Lot identity and quantities, account, election/instruction, eligibility data. |
| Wash sale | Purchase/sale event stream, replacement quantities and dates, identical-security mapping, account and spouse/owner links. |
| Retirement distribution / IRA pro rata | Actual distribution/conversion amount/date, account identity/owner, aggregate year-end IRA balances, nondeductible basis history and rollover classification. `prior_year_end_balance` is not the year-end pro-rata denominator. |
| RMD | Account/owner aggregation, owner birth facts per account, applicable plan type and any spouse-beneficiary age relationship. `rmd_taken_this_year` is reported but not interpreted as all taxable distributions. |
| Roth ordering / conversion | Actual event amount/date, contribution basis, conversion-year ledger, first Roth funding year and owner. |
| Annuity withdrawals / 1035 | Actual withdrawal/payment/exchange event amount/date, contract identity and investment history, annuity starting date, expected return and exchange details. `guaranteed_payout_rate` is not actual annual income; `is_1035_eligible` does not establish a completed qualifying exchange. |
| Home/business sale | `life_events.type/year/amount` do not identify proceeds versus gain, closing date, expenses or business basis. |
| Proposed investment / caller realization | No PI, transaction or caller-supplied realization schema is present. |

Because the snapshot cannot establish whether annual taxable events occurred, event totals and generated carryovers are null, never zero. Supplied carryovers are preserved separately without being relabeled as generated results. Persona `retirement.withdrawal_rate`, spending, disposable income, wealth and savings are not actual taxable withdrawals or taxable income. Fees and surrender schedules are deferred to the separate cost layer; they are never automatically deducted or treated as an additional taxable event.

Tests in `tests/test_inputs_events.py` use schema enum/minimum/date examples and intentionally incomplete structural fragments. They do not invent full households or transaction records. Positive numerical sale, wash-sale, IRA/Roth pro-rata or interacting-transaction tests cannot be verified from the supplied contracts and are recorded as unsupported test cases rather than reported as passing tax calculations.
