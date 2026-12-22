# Persona schema 0.13.0 (19 Nov 2026)

Changed: `schema/persona.schema.json`, the schema text embedded in `PERSONA_SCHEMA.md` (the optimiser reads that copy), and their copies in `PERSONAS_FINAL` and the transition engine's `reference/`. No persona record was edited. The 0.12.0 files are in `INTEGRATED_ENGINE_2026-11-17/_backup_schema_0.12.0/` and `_backup_schema_0.13.0_step1/`.

Every new field is OPTIONAL: absent or null means "the client did not say". A 0.12.0 record stays valid and unedited. `schema_version` is the enum `0.12.0`, `0.13.0`.

## New fields
| Where | Field | Type | Meaning |
|---|---|---|---|
| `household.<person>.earned_income` | `annual_net_profit` | number (negative = a loss), or null | self-employed only: net profit after business expenses (Schedule C line 31; the SE-taxable share of a partnership or S-corporation). Replaces `annual_gross` as the income taxed |
| `household.<person>.earned_income` | `se_health_insurance_premiums` | number >= 0, or null | self-employed only: premiums for the year that qualify for the self-employed health insurance deduction |
| `household.<person>` | `qbi_w2_wages` | number >= 0, or null | W-2 wages the business paid (wage limit of the QBI deduction above the income threshold) |
| `household.<person>` | `qbi_unadjusted_basis` | number >= 0, or null | unadjusted basis of the business's qualified property (property limit of the QBI deduction) |
| `household.<person>` | `qbi_specified_service` | boolean, or null | the business is a specified service trade or business (health, law, accounting, consulting, finance, performing arts...) |
| `household.<person>` | `real_estate_professional` | boolean, or null | qualifies as a real estate professional: rentals they materially participate in are then not passive |
| `retirement.other_income[]` | `net_annual_amount` | number (negative = a loss), or null | rental / business / royalty stream: taxable amount after expenses and depreciation (Schedule E line). Replaces `annual_amount` |
| `retirement.other_income[]` | `active_participation` | boolean, or null | rental: the owner actively participates (approves tenants, sets rents, arranges repairs): a loss may use the special allowance |

Already in the schema and now READ by the engines: `contributions.sep_or_solo_401k` (the SEP / solo 401(k) deduction), `tax_inputs.suspended_passive_losses`, `other_income[].material_participation`, `other_income[].personal_use_days`, `earned_income.self_employed`, `qbi_eligible`.

## Questions to ask the client
1. Self-employed: net profit (or loss) for the year after business expenses; premiums paid for your own health insurance; whether the business is eligible for the qualified business income deduction, whether it is a service business, the wages it paid and the cost of its property; the amount put into a SEP or solo 401(k).
2. Rental: for each property the income (or loss) you report after expenses and depreciation; whether you actively participate; days of personal use; whether you are a real estate professional; losses carried over from earlier years.

## What a record without the answer gets
Self-employed without net profit: the gross is taken as the profit (upper bound). Without `qbi_eligible`: no QBI deduction. Rental or business stream without a net amount: the amount is taken as net. Rental loss without `active_participation`: no special allowance. Rental loss with personal-use days: flagged, the vacation-home limit is not applied (it is not in our data). Each result row carries `income_basis` (`complete` or `upper bound` with the reasons).

## What the engines do (transition engine, the Day-0 truth)
Self-employment tax, its half deduction, the SEP / solo 401(k) deduction (capped by the annual additions limit and the profit), the self-employed health insurance deduction, the 20% QBI deduction below the 2026 threshold, Additional Medicare Tax (0.9% over 200,000 / 250,000 / 125,000), business losses with the excess business loss limit, and the passive-activity rules (a pool of passive income and losses, the special allowance of 25,000 reduced by half of income over 100,000, the married-separate figures, suspended losses, real estate professionals). All figures are copied from our final tax data (`reference/tax_params_2026_selfemp.csv`, with the row ids). NOT built because the final data does not hold the rule: the QBI wage / property percentages above the threshold (the three fields above are ready), the vacation-home limit, the at-risk rules, the SEP percentage-of-earnings limit. See L-030 in `INTEGRATED_ENGINE_2026-11-17/LIMITATIONS.md`.
