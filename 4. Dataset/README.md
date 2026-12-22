# Data pack: Advisor Investment Transition solution (LPL Financial problem statement)

Version of **3 December 2026**. This is the dataset deliverable: the tax, cost, asset, client and reference data that the solution reads, with the sources, assumptions and limits of each part.

**Read first:** `SOURCES_AND_LICENCES.md` (where every part comes from and what may be redistributed), then `ASSUMPTIONS_AND_METHODOLOGY.md` (how it was built and what it cannot support). Every file of this pack is listed with its SHA-256 in `MANIFEST.csv`.

## Synthetic data statement
All clients, personas, portfolios, annuity contracts and annuity and longevity reference tables in `persona_data/` and `synthetic_data/` are **synthetic**. No real person, account, address, tax identifier or contract appears in them. The money amounts of the clients are taken from one household of the public Federal Reserve Survey of Consumer Finances 2022 (see `synthetic_data/client_sets/*/README.md`); everything the survey does not hold is a labelled assumption or a seeded random draw. The states are an assignment, not a location. Everything else (tax, cost, asset, reference data) is collected from public sources and is **not** synthetic; where a value is a proxy, an assumption or an estimate, the row or the table says so.

## Licences and use
**No formal legal review of any source has been done.** Each provider's terms, as read on 3 Dec 2026, are in `SOURCES_AND_LICENCES.md`, section 7. Open sources (U.S. government works and public-domain data) are cited; data from providers whose terms limit copying, redistribution or automated access is included only so that the basis of the results can be checked, is **not cleared for redistribution**, and is provided for evaluation of this submission only. Part of the market data was collected by scripts as well as by manual downloads; section 7 says which.

## Tax year
Tax calculations use **one fixed present-law set**: tax year 2026 where an official 2026 document exists, otherwise the latest earlier year, flagged per row (`tax_year`, `is_fallback_year`). No future law change is predicted and no tax history is used. Costs are today's costs.

## What is in the pack
| Folder | Content | Origin |
|---|---|---|
| `tax_data/` | Tax data (federal, 50 states and DC, local, estate, health, retirement, capital gain, annuity): `tax_data/tax/ENGINE/current_values.csv`, **34,409 rows** (31,887 recommended), with the register of every source document and record, the state base rules, the decision log and the change notes | public official documents; see SOURCES_AND_LICENCES.md |
| `cost_data/` | Transaction, advisory-fee and product-cost data: 113 sourced observations (each with an exact quote), a rule table of 36 cost rules, a cost table of 775 products, a register of 55 sources | primary documents; some saved documents are not redistributed |
| `asset_data/` | Asset data catalogue and limits: 775 products with price history (window from 10 Nov 2016), the register of 738 source files, column schemas, SEC-derived tables, fund tax-character tables, and the market tables | see SOURCES_AND_LICENCES.md |
| `reference_data/inflation_path/` | One deterministic inflation path, 74 projection years, with the method and a script that re-checks every input | Social Security Trustees assumption + BLS CPI-W |
| `reference_data/state_fund_tax/` | State treatment of municipal-bond interest and the US-government-obligation share of bond funds (tax year 2025 documents) | fund-issuer documents (not redistributed) |
| `schemas/ci_schema_0.1.2/` | The current-investment (CI) record schema 0.1.2, rules, tests, proxy register | own work |
| `schemas/persona_schema_0.15.0/` | Persona schema 0.15.0 (adds an optional `sex` per person; the 54 persona records are 0.12.0 records and stay valid) | own work |
| `persona_data/` | 54 synthetic persona records (types of client), the parameter list (what is asked of a client), the persona method and coverage | SYNTHETIC |
| `synthetic_data/client_sets/` | Four sets of individual synthetic clients, each a persona + a current-investment record: CLIENTS_100_2026-11-16 (100), CLIENTS_FRESH_2026-11-27 (100), CLIENTS_FRESH2_2026-11-27 (200), CLIENTS_FRESH3_2026-11-28 (200) | SYNTHETIC |
| `synthetic_data/annuity_test_cis/` | 771 generated test portfolios holding annuities of every type | SYNTHETIC |
| `synthetic_data/annuity_synth_v2.1/` | Annuity and longevity reference tables and the generator that makes them (mortality, income-annuity payout rates, variable-annuity charges, guaranteed-withdrawal riders, indexed-annuity terms, missing contract terms) | SYNTHETIC; anchors named in ASSUMPTIONS_AND_LOGIC.md |
| `MANIFEST.csv` | Path, size and SHA-256 of every other file |  |

## Market tables
**Included in this zip:** the third-party market tables (prices, distributions, splits, series) in `asset_data/01_...` to `asset_data/12_...` and the copies in `asset_data/other_tables/`. **They are NOT cleared for redistribution** (see `SOURCES_AND_LICENCES.md`, section 3); they are provided for evaluation of this submission only.

## How to read the data
- An **empty cell means "not known", never zero**. A refused or missing value must be shown as missing.
- Every tax row carries its tier (source quality), tax year and a flag for fallback years; coverage is judged per row. Read `tax_data/CONTEXT_AND_LIMITATIONS.md` and `tax_data/tax/ENGINE/ENGINE_README.md`.
- Asset tables carry `source_file` and `source_row` on every row, and a `data_status` label whenever a value was corrected, proxied or filled; the label glossary is in `asset_data/LIMITATIONS_AND_CONSTRAINTS.md`, section 12. `source_file` is a provenance label: the downloaded source documents themselves are not part of this pack.
- Fund prices and distributions already contain the fund's expense ratio: do not deduct it again (`asset_data/NOTE_expense_ratio_do_not_double_count.md`).
- Percent in the cost tables means percent (0.40 = 0.40%).
- Validate a persona or client record against the schema in `schemas/` (`jsonschema` package). The 54 persona records: 54 of 54 validate against schema 0.12.0 and 54 of 54 against schema 0.15.0 (checked when this pack was built).

## What was changed from the final packages, and what this pack is not
- Data files (CSV, JSON, Python) are identical to the final packages they came from, with three kinds of change, all made mechanically when the pack was built: (1) `asset_data/sources.csv` lost four columns that held paths of the collector's working folders and free-text notes, and `cost_data/source_register.csv` lost an internal reference in its licence column; (2) the earlier package and folder names (the former `..._FINAL`, `..._STANDARD`, `..._COMPILED` and `..._V2` names) were replaced everywhere, in text, tables and code, by the folder names of this pack (`asset_data`, `tax_data`, `cost_data`, `persona_data`, `ci_schema`); (3) the collection-round labels and working-folder names that appeared inside table cells, registers, documents and file names were replaced, in every file and every file name, by neutral labels (for example `collected_...`, `scripted_round1`, `scripted_round2`, `shared_...`, `data_archive`, `collection_scripts`), and the wording "the project lead" was replaced by "the project lead" inside data cells as well as documents (this changes text in notes and decision columns of the tax, cost and asset tables, never a number or an exact quote of a source); a check confirmed that line counts, CSV row and column counts and JSON structure did not change in any file. The tax table `tax_data/tax/ENGINE/current_values.csv` had the SHA-256 `9ce8ec5ff1a10d7f9084c61615f84053336cd370a8c8e4c71c0c0d1607954962` (the value recorded for the 28 Nov 2026 table) before step (2) and has `cf2d097121f8b738a4175cb0b05da93147ccc322f95a5b1011cb973d788b7fd4` now; only provenance text inside its cells differs.
- Beyond the replacements above, prose documents (`.md`) were edited: wording was made neutral, statements that the data is "team only" were replaced by a pointer to `SOURCES_AND_LICENCES.md`, and version notes were added where a document still quotes the counts of an earlier table. The two documents that embed a JSON schema (`PERSONA_SCHEMA.md`, `CI_SCHEMA.md`) received only the name replacement, and their tests still pass. The neutral labels are the same in every table, register and file name, so tables and registers still join.
- **This is a documented dataset, not the folder layout the engines read at run time.** The engines read a data root with their own folder layout and the asset prices; this pack uses its own folder names. The market tables are included (see above). The files inside are the files the engines read, except for the replacements described above (names and wording only).

## Integrity
`MANIFEST.csv` lists the SHA-256 of every file. Verify with, for example, `python -c "import csv,hashlib; [print(r['path']) for r in csv.DictReader(open('MANIFEST.csv')) if hashlib.sha256(open(r['path'],'rb').read()).hexdigest()!=r['sha256']]"` run from the pack's root; it prints nothing when every file matches.

## AI-assisted work (disclosure)
AI assistants were used in building this data: for extracting values and exact quotes from saved official documents into the tax table, for writing and testing the scripts that build and check the tables, for generating the synthetic clients with the documented generator, and for drafting the documentation, including the provider licence table, whose terms pages were fetched and summarised with AI assistance on 3 Dec 2026 (the quoted words are the pages' own; pages that could not be read are marked as not verified). The project rule is that every financial figure comes from a cited public source, a deterministic script or a labelled assumption, never directly from an AI model; the one exception in the history is stated openly: the calibration anchors of the synthetic annuity package were first set from memory and were checked against the published sources named in its documentation on 30 Nov 2026. Tax and cost records keep the exact quote and the document hash so that a person can check them. The checks that were run (schema validation of every record, row-count and hash checks, quote-in-saved-file checks, an independent audit of the November 2026 tax records) are described in the limitations files. (The solution's own AI/ML guardrails are described in the Technical Report, not in this pack.)

## Not advice
Nothing in this pack is tax, legal or investment advice. Historical data is evidence of past behaviour, not a guarantee of future results.
