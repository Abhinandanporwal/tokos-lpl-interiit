# Persona schema 0.15.0 (30 Nov 2026, the lead's order)

Changed: `schema/persona.schema.json` and the schema text embedded in `PERSONA_SCHEMA.md` (the optimiser and the transition engine read that copy). The engines' embedded copies are refreshed in the versions listed in `CHANGES_2026-11-30_schemas.md`.

`schema_version` is the enum `0.12.0`, `0.13.0`, `0.14.0`, `0.15.0`. Every earlier record stays valid and unedited.

## New field (OPTIONAL; absent or null = the client did not say)
| Where | Field | Type | Meaning |
|---|---|---|---|
| `household.primary` and `household.spouse` | `sex` | `"female"`, `"male"` or null | the person's sex as the client states it |

## What the engines do with it
Only the synthetic annuity and longevity package reads it (`config/catalogue.json`: `primary_sex_optional`, `spouse_sex_optional`): sex-specific mortality for the planning horizon and for the payout rates of income annuities. **Absent or null = unisex mortality**, the legal basis for employer plans (the team member's decision D2 of 30 Nov 2026), so every existing record and every existing result is unchanged. No engine asks for it, and no rule or test needs it.

## Question to ask the client
"What is your sex?" (optional; leaving it out gives the unisex figures). A reason the client can answer: it is on every insurance and annuity application.

## Test
`test_persona_sex_0150.py`: all records of the persona folder still validate; a record with `sex` set to `female`, `male` or null validates; `"x"` or `1` is refused; a 0.15.0 record without `sex` validates.
