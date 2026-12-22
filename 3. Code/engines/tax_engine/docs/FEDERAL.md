# Federal implementation and precise scope

For the updated CI schema and later supported caller deduction aggregates, see [FEDERAL_EXTENSIONS.md](FEDERAL_EXTENSIONS.md). Its additions supersede the earlier itemized-total/IRA-HSA gates described below; raw expense deductions and full annual liabilities remain unresolved.

`annual_tax/federal.py` is fresh Python. It reads only the normalized supplied tables and existing Persona fields. Its numeric helpers are internal calculation interfaces, not a new client-event schema. Decimal arithmetic has no intermediate rounding; core presentation uses cents and half-up rounding.

## Executable support and source records

| Area | Executed behavior | Supplied source |
|---|---|---|
| Filing status | Map the five Persona filing enums to the data vocabulary | Persona/PERSONA_SCHEMA.md; TAX_DATA_STANDARD/reference/filing_status_vocabulary.csv |
| Ordinary marginal schedules | Validate seven 2026 rates, six thresholds and explicitly unbounded final band; integrate each marginal band for all five filing statuses | tables/federal_facts.csv `ordinary_brackets.rate`, `ordinary_brackets.up_to_taxable_income`; e.g. `T-parameters-4..1.0-ordinary_brackets.rate`, `T-parameters-4..1.1-ordinary_brackets.up_to_taxable_income` for single |
| Standard deduction parameters | Resolve 2026 equivalents with conflicts rejected, preserving all equal duplicates | `standard_deduction` plus status aliases; loop `L-B0403` single, `...00003` MFJ, `...00005` MFS, `...00007` HOH; QSS 2026 team row `T-parameters-22-standard_deduction` |
| Blind increment | Add per-condition amount when explicitly known; age-related senior cases remain blocked below | `additional_standard_deduction_aged_or_blind`; `L-B0403/4/6/8` |
| Preferential stacking | Internal QDCG stacking and conditional represented-income calculation, using 2026 dollar thresholds and explicitly labelled 2025 worksheet/rate fallback | `L-B0391/18` single thresholds; status-specific equivalent threshold rows; `L-B0438`–`` instructions; rate rows `V00015/V00028/V00031`; `L-B0025` trigger |
| Capital netting | Internal signed short-/long-term arithmetic; ordinary loss limited to supplied status parameter. Next-year carryovers remain `None` | `L-B0025`, ``, ``–``, ``–`` |
| Income ledger | Annual-gross earned-income fields and active annual interest/dividend streams; pensions/annuities only with explicit supplied taxable_fraction; tax-exempt interest kept separate; above-the-line caller aggregate subtracted once | Persona/PERSONA_SCHEMA.md `$defs/person`, `$defs/other_income_item`, `tax_inputs`; no contribution is silently deducted again |
| Unknown/default handling | Unknown pointers invalidate relevant calculations even when stored value is zero/false; lifelong end_age null differs from unknown end_age | Persona schema conventions and unknown_fields |
| Duplicate receipt paths | Withhold numeric aggregate on ordinary/qualified dividend overlap, tax-exempt-interest aggregate/stream overlap, and positive earned income plus part_time stream overlap | Persona stream and tax_inputs fields; qualified dividends are a subset: `L-B0029` |

The ordinary 2026 schedule rows are tax-team material, carrying `OFFICIAL` or other supplied labels. The data guide says these were not independently checked by the loop. The trace retains that status and the result records a provisional assumption; the implementation does not upgrade their verification.

Parameter aliases are explicit lists, never substring guesses. Only equivalent records for the same filing status and unit are compared. Prefer 2026; otherwise latest earlier numeric year (not future-year law). Differing same-year values stop the affected operation. Units/flagged anomalies are rejected. Equal duplicates remain individually traceable. Undated rules are not silently relabelled 2026 law.

## Annual result versus represented-stream diagnostic

The supplied CI contract has no current-year sale/distribution/event fields and no assertion that there were no transactions. Therefore this implementation never certifies complete annual gross income, AGI, taxable income or federal tax from a holdings snapshot. Those annual fields remain `None`, with actionable issues. No current capital gain is inferred from market value minus basis.

When the represented Persona income streams themselves are unambiguous, `represented_income_gross` and `represented_income_agi` are available. These are explicitly annualized amounts for streams active at the primary person's valuation-date age, not certified full calendar-year totals or year-by-year projections. No inflation, growth, start-month proration or missing distribution amounts are invented.

For a supported standard-deduction fact pattern, the federal component can show `taxable_represented_income` and `regular_rate_schedule_tax_on_represented_income`. These diagnostic values exclude unresolved annual events, AMT, NIIT, credits and other taxes. They do not populate `federal_total`. In particular, `L-B0438` requires the Tax Table below $100,000. The marginal rate calculation below that threshold is explicitly reported as a diagnostic; the missing Tax Table is never reconstructed from a guessed midpoint rule.

`ordinary_schedule_right_derivative` is narrowly defined: derivative of ordinary marginal-schedule tax with respect to ordinary taxable represented income. It excludes displacement of preferential bands and changing deductions, credits, NIIT and other taxes. Effective annual and all-in marginal rates remain `None`.

## Unsupported or unresolved cases

- Actual taxable Social Security: expected benefit at claim age does not supply actual annual receipts, start-month or lump-sum facts. Do not substitute that estimate for verified current-year receipts.
- Self-employment/payroll: annual gross earned income is not net business profit, Social Security wage base or Medicare wage base. No expense/wage-basis schema is added.
- Traditional IRA/plan/HSA contributions: if positive or unknown, annual gross does not establish whether exclusions are already reflected, nor all deductibility/eligibility facts. No double subtraction or automatic deduction.
- Itemized deductions: an expense total does not establish acquisition-debt eligibility, charitable class/cash/property facts, investment-interest deductions, SALT allocation or every applicable limitation. Caller expenses are not presumed deductible.
- Senior deduction: parameters and phaseout values exist (`L-B0404`–``, `L-B0015/7/10`, `T-parameters-417-senior_age_all`), but this implementation does not certify annual eligibility or a senior-specific MAGI from a valuation-age profile and generic MAGI estimate. Positive senior eligibility blocks the diagnostic deduction instead of silently omitting $6,000. MFS is not granted the deduction; `L-B0666` establishes the joint-return requirement.
- Dependent standard deduction: parameters exist, but eligibility/earned-income definition is not implemented. Unknown dependent status never acts as false.
- Credits: not implemented; zero is never assumed from absent credit/recapture inputs.
- AMT: no complete preference/adjustment facts, ISO exercise facts, private-activity-bond detail or AMT credit carryforward contract. Parameters alone are not an AMT calculator.
- NIIT: generic estimated MAGI is not a verified NIIT-specific MAGI, and properly allocable investment deductions are not separately represented. `L-B0013`–``, ``–`` establish why gross investment income alone is insufficient. NIIT remains `None`.
- QBI: eligibility flag and gross income do not provide complete qualified-business-profit, qualified-REIT-dividend or limitation facts. Not implemented.
- Nonresident/dual status, community-property allocations, foreign rules and separate-return allocation of joint streams: not implemented.
- Carryover application: supplied amounts are retained as unresolved inputs. Internal netting supports the ordinary loss limit, but next-year losses are not guessed without adjusted-taxable-income mechanics. `L-B0025` is a truncated rule; `` expressly indicates a negative-taxable-income dependency.

## Tests and limitations

`tests/test_federal.py` uses supplied parameter values and constructed boundary deltas. Internal Persona fragments are explicitly not complete records and are not delivered as invented supplied personas. Birth date in the fragment is derived from the CI example valuation date and the schema's 18-year minimum. No claims of end-to-end verification against absent individual records are made.

Tests cover all five schedules, every schedule boundary, zero/negative input, missing/conflicting parameters, standard-deduction equivalents and verification trace, both preferential thresholds, opposing-character gain/loss netting, loss limits, unresolved carryovers, zero versus unknown, unknown ancestor pointers, non-income wealth/spending exclusion, incomplete annual totals, business-gross rejection and unknown deduction eligibility. Federal-specific run: 20 tests passed on this implementation before integration.
