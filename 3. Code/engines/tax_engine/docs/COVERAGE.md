> Historical baseline: nested CI 0.1.0 integration and federal aggregate paths are now implemented. Consult [RELEASE_CI010.md](RELEASE_CI010.md) and [current team TODO](../TO_DO.md) for current coverage. Statements below about missing account/owner/lot fields refer to the legacy flat CI only.

# Executable rule and jurisdiction coverage

The supplied topic coverage CSVs describe data presence. They do not establish that this engine implements a tax. See [federal implementation details](FEDERAL.md), [state/health details](STATE_HEALTH.md), [input/event boundary](INPUTS_EVENTS.md) and the [limitations register](LIMITATIONS.md).

| Component | Implemented scope | Supplied policy/schema record linkage |
|---|---|---|
| Input validation | Persona 0.9.0, nested CI 0.1.0, declared conditional and arithmetic checks, explicit unknown/extra-field handling | [Persona contract](../Persona/PERSONA_SCHEMA.md), [questions](../Persona/PARAMETERS.md), [CI contract](../CI_PI/ci/schema/CI_SCHEMA.md) |
| Holdings/events | Snapshot preservation, totals and acquisition/basis facts; no inferred realizations | CI sections 2.1–2.3; no supplied event/PI schema |
| Federal represented income | Typed/source-linked ledger, supported streams and supplied taxable fractions, overlap and deductibility gates | Persona person/other_income_item/tax_inputs; rules in [federal_facts](../TAX_DATA_STANDARD/tables/federal_facts.csv) and [rules_text](../TAX_DATA_STANDARD/tables/rules_text.csv) |
| Federal numeric building blocks | Five filing-status ordinary schedules; standard-deduction parameters and restricted represented-income diagnostic; preferential stacking; internal loss netting with unresolved carryover mechanics | `ordinary_brackets.*`, `standard_deduction*`, QDCG B0438 worksheet; CAP-01 B0025 loss rules. Exact records in runtime traces and component docs |
| Federal annual liability | Unsupported: annual events, eligible deductions/credits, AMT, NIIT, QBI and payroll/SE dependencies unresolved | Precise fields and unsupported-rule issues emitted; no missing tax is set to zero |
| State residence finding | Conditional explicit zero for AK, FL, NV, NH, SD, TN, TX, WY; team-dependent findings provisional | Exact IDs in jurisdictions.NO_INCOME_TAX and [state/health guide](STATE_HEALTH.md) |
| State numerical building blocks | Ordinary schedule arithmetic where homogeneous complete supplied brackets validate; no annual positive-tax result | `T-brackets-*` `bracket_lower`/`bracket_upper`/`bracket_rate` in [state_facts](../TAX_DATA_STANDARD/tables/state_facts.csv) |
| WA | General-income-tax finding only; capital-gains excise unsupported | L-B0091-V00002; no inferred special-tax zero |
| Local | Conditional Texas no-income-tax finding; other local annual calculations unsupported | L-B0087-V00003 explicitly covers state and local income tax |
| Medicare | Conditional 2026 monthly Part B/Part D IRMAA table lookup, exact boundaries; source-defined prior-MAGI dependency | B0757 rows; L-B0136-V00158/V00159, L-B0137-V00351/V00352 and other timing/MAGI records in health.py |
| ACA/annual Medicare | Unsupported reconciliation/premium totals; enrollment and exact missing inputs identified | ACA L-B0137-V00301, L-B0433-V00030, L-B0135-V00800; supplied health schema lacks monthly facts |

[Jurisdiction coverage JSON](../outputs/jurisdiction_coverage.json) lists all 50 states and DC individually, including validated numerical schedule availability by filing status, actual source years, fact IDs and verification labels. An available internal schedule does not imply annual state coverage. [Cited records JSON](../outputs/cited_rule_records.json) links exact rule IDs to source/evidence records. Runtime traces add dynamically selected parameters and tax-team source records. [Policy audit](../outputs/policy_audit.json) lists units, conflicts and inventory counts; no unresolved conflict is resolved by taking an arbitrary first value.

Selection rules are explicit per module. Federal aliases require same-year agreement, so conflicting candidates return a policy gap. State numerical helpers keep homogeneous tax-team schedules and report their status; they never splice loop and team bounds. IRMAA uses the homogeneous supplied 2026 B0757 table and rejects overlapping bands. The fixed snapshot excludes federal_2027_announced.csv and does not change with scenario year.
