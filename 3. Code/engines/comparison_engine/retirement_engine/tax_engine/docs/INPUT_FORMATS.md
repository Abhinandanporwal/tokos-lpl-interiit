# Inputs and four source-derived samples

`annual_tax` is this project's Python package directory. `python -m annual_tax` runs annual_tax/__main__.py; it is not a third input file. `persona.json` and `ci.json` are arbitrary filenames for two separate supplied-contract JSON objects. Policy data is loaded automatically from TAX_DATA_STANDARD.

| Input | Meaning | Contract |
|---|---|---|
| persona.json | One household: people, filing status/residency, earned and other income, deduction/carryover facts, health, wealth and required profile metadata | Persona 0.9.0, extracted without alteration to examples/input_formats/persona.schema.json |
| ci.json | Current Investment snapshot linked by persona_id: accounts, each with its holdings and their lots | Nested CI 0.1.0, extracted without alteration to examples/input_formats/ci.schema.json |
| scenario-id | Optional CLI output label | No tax effect |

Persona top-level blocks: schema_version, persona_id, label, origin, generation, seed, valuation_date, tax_year, household, retirement, wealth, risk, liquidity, tax_inputs, flags, derived, provenance, profile, estate_and_giving, life_events, transition_preferences, unknown_fields. The current implementation validates the complete supplied contract even though some planning fields do not enter tax calculations. Do not pass only a salary and filing status.

CI is nested: the record carries accounts, each account carries holdings, and each holding carries lots. The root requires schema_version, ci_id, persona_id, persona_schema_version, variant_id, origin, generation, valuation_date, tax_year, dollar_basis, total_value, wealth_reconciliation, value_by_scope, aggregates, accounts, derived, provenance and unknown_fields. An account requires account_id, account_type, tax_bucket, owner, registration, scope, custodian_other_firm, transferable_in_kind, advisory_fee, plan_fee, value, account_facts and holdings; account_facts carries exactly the block its account type calls for (retirement, roth, annuity, bank, hsa, education_or_custodial, inherited_ira or equity_compensation) and null for the rest. A holding requires its product and exposure identification, market_value, units, product_ref, performance_source, costs, exit_terms, income, liquidity, tax_flags and lots.

The 15 November 2026 release added required CI fields **without moving the 0.1.0 version string**: accounts[].plan_fee, holdings[].tax_flags.qof and thirteen annuity income and indexed-terms fields. A record written against the earlier shape still reads as 0.1.0 and then fails on the missing fields; tools/migrate_persona_records.py brings one forward. additionalProperties is false at the root, account and holding levels, so an unexpected key is an error, not an extension. The account and holding format files show all conditional objects; use only applicable ones.

Money inputs are JSON numbers in USD, not thousands, strings or currency-formatted text. Rates are fractions (0.0075 means 0.75%). Dates are YYYY-MM-DD. Persona and CI IDs/dates must link consistently. Holding values must sum to their account value and account values to the CI total, which must reconcile with persona.wealth.investable_wealth through wealth_reconciliation. Unknown is different from zero; use the schema's permitted null/default convention plus unknown_fields. Not-applicable and intentionally unset fields follow their documented conditional meanings.

Four folders in examples/samples contain persona.json, ci.json, result.json, completion_checklist.json and README.md: P01 working Illinois couple; P04 retired Oregon single; P23 Texas single parent; P48 working Florida single. These are completion templates, not schema-valid full client records. The supplied material now carries 54 real persona records at Persona/records/P01.json ... P54.json, but no CI portfolio is paired with any of them, so a sample still has to be completed before it can be run. Exact birth dates, exact financial amounts and holdings are not invented. Rounded $K summary rows are retained only as source text in the checklists. Null placeholders in nonnullable fields intentionally trigger needs_input until completed; unknown_fields here tracks template gaps, not asserted client answers.

To see the complete formats, open examples/input_formats/persona.blank.template.json, ci.blank.template.json, account.blank.template.json, holding.blank.template.json and field_catalog.json. Nulls in these blank files show where values go, not a valid filled record. The extracted .schema.json files specify actual types, enums, required fields and conditions.

Run from the project root:

```powershell
python -m annual_tax --persona examples/samples/P01/persona.json --portfolio examples/samples/P01/ci.json --output outputs/P01_sample.result.json
```

This returns needs_input. After replacing the placeholders with actual facts, run the same command on your completed copies. Full annual tax can still return unsupported where the original schema lacks a transaction, realization or health-enrollment contract. Holdings are not sales, and acquisition dates/basis do not establish that any asset was sold. No proposed-investment, transactions or tax_lots fields may be added silently.

`python tools/generate_input_samples.py` recreates the generated templates and their current validation results. Keep completed client files elsewhere so regeneration cannot overwrite your work.
