# Persona schema 0.14.0 (22 Nov 2026, round M-071)

Changed: `schema/persona.schema.json`, the schema text embedded in `PERSONA_SCHEMA.md` (the optimiser reads that copy), `PARAMETERS.md` (one row), and their copies in `PERSONAS_FINAL` (with its `MANIFEST.csv`) and in the engines' `reference/` and `inputs/` folders. **No persona record was edited.** The 0.13.0 files are in `INTEGRATED_ENGINE_2026-11-17/_backup_schema_0.13.0_final/`.

`schema_version` is the enum `0.12.0`, `0.13.0`, `0.14.0`. Every earlier record stays valid and unedited.

## New field (OPTIONAL; absent or null = the client did not say)
| Where | Field | Type | Meaning |
|---|---|---|---|
| `retirement.other_income[]` | `covered_by_social_security` | boolean, or null | for a pension of `sponsor_type` `federal` or `state_local_government`: was that employment covered by Social Security (Social Security tax paid on the wages)? **false = the service earned no Social Security credit**, the condition of the Vermont government-pension exemption and of the Minnesota public-pension subtraction. true or null: those two rules are not applied. |

Why a client can answer it: it is printed on the pension statement ("not covered by Social Security", the Windfall Elimination Provision / Government Pension Offset letters). It is not a number nobody knows.

## What the engines do with it
The retirement engine, the transition engine and the back-test read the flag. When ANY government pension of the household is flagged `false` and still paying, the Vermont and Minnesota rules are switched on for the household's government pensions (the engines' retirement layers do not split a household's government pensions by owner; the effect is an overstatement of the exclusion when only one of several qualifies). No current client carries the field, so as shipped it moves nobody; the wiring is proved on synthetic personas (`tests/test_v10_*` and the transition and retirement tests of round M-071).

## What did NOT need a new field
* **Rhode Island Social Security by person**: the persona already carries each person's benefit (`social_security.annual_benefit_at_claim_age` after conversion, claim age, birth date); the engines now use the real shares instead of an equal split.
* **Utah tax-exempt interest and senior deduction**: the persona already carries `tax_inputs.tax_exempt_interest`; the senior deduction is computed by the federal calculation.
* **The CI schema is unchanged** (no field was needed).

## Offered, not done
A generation rule for the field (for example the published share of state and local government workers outside Social Security) is the user's decision; the persona generation is parked.
