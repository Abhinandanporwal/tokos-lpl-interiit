# 20 Nov 2026: Social Security rows in the final tax table

Rows added: 28 (ids E034314 to E034341). Rows superseded (recommended 0, is_latest_in_family 0, superseded_by text): 27. Everything else is byte for byte the table of 15 Nov 2026.

MANIFEST.csv keeps its 18 rows: the row of tax/ENGINE/current_values.csv has the new size and sha256; this note is NOT listed in it (the tax engine's test_supplied_package_manifests pins 18 rows).

Source of every new row: an official page read on 20 Nov 2026 (the exact URL and the sha256 of the saved file are in each row's evidence_ref), or, for Missouri, existing tier-1 row E005358. Research workers (Haiku) read the pages first; each quote was then checked by me against the saved text.

## What the rows say

- ND: social_security_exempt_from_state_tax (tier 3, tax year 2025), row E034314
- NE: social_security_exempt_from_state_tax (tier 3, tax year 2025), row E034315
- WV: social_security_exempt_from_state_tax (tier 4, tax year 2026), row E034316
- MO: social_security_exempt_from_state_tax (tier 5, tax year 2026), row E034317
- WA: no_state_individual_income_tax (tier 1, tax year 2026), row E034318
- MT: social_security_taxed_as_federal (tier 3, tax year 2025), row E034319
- NM: social_security_exempt_if_federal_agi_at_or_below_limit (tier 3, tax year 2025), row E034320
- CO: social_security_exempt_if_all_filers_at_or_above_age (tier 3, tax year 2025), row E034321
- CT: social_security_conditional_not_modelled (tier 3, tax year 2024), row E034322
- MN: social_security_conditional_not_modelled (tier 2, tax year 2026), row E034323

## Still not in the data (the engine subtracts nothing and says so)

- UT, RI, VT: no official page could be read from this machine (the sites refused automated access); the 2018 Vermont rows are NOT current and were not promoted.

## Superseded rows

E005016, E005017, E005018, E005019, E005359, E005360, E005361, E005362, E005363, E005870, E005871, E005872, E005873, E005882, E005883, E005884, E006058, E006059, E006060, E006061, E006062, E009925, E009926, E009927, E009928, E009929, E009930

## New codes of the param social_security_treatment (read by retirement_engine_V6 and backtest_engine_V3, the tax engine does not read them)

- social_security_taxed_as_federal: no state subtraction (Montana).
- social_security_exempt_if_federal_agi_at_or_below_limit: all or nothing against the rows with param social_security_exemption_agi_at_or_below (New Mexico).
- social_security_exempt_if_all_filers_at_or_above_age: full subtraction when every filer is at or above the age of param social_security_exemption_minimum_age; otherwise flagged (Colorado).
- social_security_conditional_not_modelled: the rule depends on a worksheet or a phase-out that is not modelled; nothing subtracted and flagged (Connecticut, Minnesota).
