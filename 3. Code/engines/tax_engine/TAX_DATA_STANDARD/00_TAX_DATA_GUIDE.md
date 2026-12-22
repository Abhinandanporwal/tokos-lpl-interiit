# TAX DATA STANDARD: guide to the tax data (built 2026-11-11 23:29)

This file explains everything in `TAX_DATA_STANDARD` (the folder and the zip): what the tax data is, where it came from, how it is organised, how far to trust it, what is still missing and which constraints and assumptions apply. Every number below is generated from the built tables by `_build/make_guide.py`; the checks that the tables are faithful to their sources are in `verification/VERIFICATION_REPORT.md`.

## 0. The short version (honest)

- **34,550 tax facts** in one common format (one fact per row), from two sources side by side: **30,923 from the loop** (documents downloaded from official sites, each with a verbatim quote and a file hash) and **3,627 from the tax team's own files** (not verified by the loop).
- Only the **latest year** of each fact is in the main tables: the **2026** value, and where no 2026 value was found, the **latest earlier year** (flagged `is_fallback = 1`). Older years of the same fact are not in the main tables; they are in `archive/` (all 101,951 loop records, all years).
- Of the 34,550 facts: 5,835 are 2026, 11,506 are 2025, 14,323 are older than 2025 and 2,886 are rules without a year. Fallback rows (older than 2026): **25,829**. Many of the older rows are Census county data (2024) and reference tables whose newest edition is older; they are not all gaps.
- The data is **enough to build and run a tax engine on fixed present-law rules with stated assumptions. It is not complete**: see section 6 (what is missing) and section 7 (assumptions). The weakest areas are state retirement-income, Social Security and residency rules (mostly 2025 fallbacks), local income taxes (nothing for AL, CO, KY, PA), 529/ABLE/HSA state rules (partial) and the fact that most 2026 state values come from the tax team and are not yet verified.
- Four batches (Medicare B0757, local income tax B0758, 529/ABLE B0759 and B0760) were extracted by scripts in an assistant session and reviewed by the same session: call them **manually extracted, self-reviewed**.
- Evidence documents (about 4 GB of downloaded PDFs/pages) are **not** in the zip; every loop fact has its source URL, file path and SHA-256 in `evidence/evidence_loop.csv` so the document can be found again.

## 1. What is in the folder / zip

```
TAX_DATA_STANDARD/
  00_TAX_DATA_GUIDE.md        this file
  tables/                     the standard tables (CSV, UTF-8, header row)
  evidence/                   proof for every loop fact (quote, URL, hash) and the tax team's source list
  coverage/                   state x topic and federal topic coverage, and the list of cells without a 2026 value
  reference/                  topics, filing-status and unit vocabularies, parameter catalogue
  logs/                       every dropped row, unit anomalies, what happened to each tax-team file
  schemas/                    column descriptions (JSON)
  docs/                       decisions, limitations and assumptions; links for missing data; how-to-run notes
  verification/               independent checks of this build
  archive/                    everything else: all loop records (all years), the tax team's complete original folder, teammates' cost data, loop logs and rules, 529/ABLE candidate sentences, earlier scripts
  _build/                     the scripts that built this folder (python, standard library only)
  MANIFEST.csv                every file with size and SHA-256
```

## 2. The tables

All fact tables share the same columns (`schemas/facts.schema.json` describes each one).

| table | rows | from loop | from tax team | what it holds |
|---|---|---|---|---|
| `tables/federal_facts.csv` | 4,360 | 3,826 | 534 | federal parameters, rate tables and short rules (income tax, capital gains, AMT, credits, estate, retirement limits, Medicare, Social Security ...) |
| `tables/state_facts.csv` | 12,919 | 9,983 | 2,936 | state parameters per state (brackets, allowances, investment and retirement treatment, estate, property, residency, 529/ABLE ...) |
| `tables/local_facts.csv` | 1,911 | 1,830 | 81 | local taxes: county / city / school-district income taxes (IN, OH, MI Detroit, IA surtaxes, MD, NY, OR ...) |
| `tables/local_property_census_acs.csv` | 6,280 | 6,280 | 0 | Census (ACS) county median home value and real-estate taxes paid (newest year held) |
| `tables/rmd_tables.csv` | 5,536 | 5,507 | 29 | required-minimum-distribution tables (uniform lifetime, joint life, single life), newest edition |
| `tables/rules_text.csv` | 3,544 | 3,497 | 47 | rules written as text (rule_text, definitions, negative findings, calendar events, long text values), all domains |
| `tables/federal_2027_announced.csv` | 317 | 306 | 11 | federal amounts already published for 2027 (kept out of the main tables because 2026 is the fixed target year) |

Also in `tables/`: `law_index.csv` (5,510 laws and rules of the tax team's database, with citation and the team's verification status) and `law_text_verbatim.csv` (65 verbatim statute passages).
Total fact rows in the six main tables: **34,550** (plus 317 in the 2027 table).

## 3. Conventions (read before using the numbers)

1. **Latest year only.** For each (source, jurisdiction, topic, parameter, filing status) the newest year at or before 2026 is kept, with every row of that year (so a bracket schedule keeps all its brackets). Rows without a year (rules) are kept. Verification check `i_latest_year_rule` confirms there is never more than one year per such key.
2. **Fallbacks are flagged.** `is_fallback = 1` means the year is below 2026 because no 2026 value was found. `cell_newest_year` is the newest year held for the same jurisdiction, topic and parameter; `older_than_cell_newest = 1` marks a row older than that (for example one filing status that only has an older value): 792 rows. `older_than_topic_newest` is only informational (13,857 rows): different parameters of a topic come from different documents.
3. **Two sources side by side, nothing merged or ranked.** The same fact can appear once with `source = loop` and once with `source = tax_team`. The engine (or you) chooses. Loop rows are verified by the loop's tools (quote copied from the document, value present in the quote); tax-team rows keep the team's own label in `verification`.
4. **Filing status** uses one vocabulary: single, mfj, mfs, hoh, qss, estate, trust, all, not_applicable, other (`reference/filing_status_vocabulary.csv`). The old code `n/a` is written `not_applicable` because pandas reads `n/a` as missing.
5. **Units.** `value_raw` is the value exactly as printed; `value_std` and `unit_std` are standardised (`reference/unit_vocabulary.csv`). **Rates are fractions** (4.75% -> 0.0475). The `unit` field of the loop is not trusted for rates (e.g. `0.9 percent` carries unit pct with a value below 1; `4.75%` sometimes carries unit rate), so the printed text decides. 22 rows could not be standardised safely: `value_std` is empty and `unit_flag` says why (`logs/UNIT_ANOMALIES.csv`).
6. **Years.** `tax_year` is the year the document itself names, or `undated` for a rule that carries no year. An Ohio table 'as of 3/7/2025' is recorded as 2025 (a judgement: the table names a date, not a tax year).
7. **Topics.** `topic_id` is the topic of the loop's taxonomy (`reference/topics.csv`, 57 topics). The loop's verify phase stored its records under the code `VER`; those were mapped to a topic by parameter name (see `topic_mapping`). Tax-team facts are mapped by table (state tables) or by key words (their parameter file): `topic_mapping` says which, and the keyword mapping is approximate.
8. **Parameter names drift** between years, documents and sources (the same Medicare premium appears under six names). `reference/param_catalog.csv` lists every parameter with counts and years. There is no master alias table: matching the same fact across sources is the engine's or the next person's job.
9. **Jurisdiction**: `FED`, a 2-letter state code (DC included) or `ST:Locality` (e.g. `OH:Akron`).
10. **Read CSVs as text first** (`dtype=str, keep_default_na=False`) and convert the columns you need.

## 4. Where the data comes from and how far to trust it

| layer | what it is | trust |
|---|---|---|
| Loop, worker batches | Official government documents downloaded with the loop's downloader (live pages or Internet Archive copies of official pages, checked by hash); each fact has a verbatim quote and the document's SHA-256; a script rejects any quote that is not in the saved text. Orchestrator spot-checks were done on samples; records found wrong were withdrawn. | Highest, but not error-free: in sampled batches 8-12.5% of records were withdrawn on review, so unsampled records can still be wrong. |
| Loop, manual batches B0757-B0760 | Medicare 2026, local income tax (Indiana, Ohio, Detroit) and 529/ABLE state rules. Same tools and gates, but extracted by scripts in an assistant session and reviewed by that same session. Facts in the main tables from these batches: B0757: 150, B0758: 907, B0759: 36, B0760: 25. | Same evidence as above; the review is not independent. |
| Tax team files | Their parameters file and nine state tables, converted without changing values (their label is kept: OFFICIAL, SECONDARY, SOURCE_VERIFIED, STATUTORY, verified_primary, verified_secondary, derived_secondary, unverified). | Not verified by the loop. Verification is deferred (user, 11 Nov 2026). |
| Kept but not converted | The other 520 files of the tax team's folder (other generations, scenarios, engines, handoff) are in `archive/tax_team_original_TAX_data/`; `logs/CONVERSION_LOG_taxteam_files.csv` lists each with the reason. | As delivered. |

Idaho insurer premium-tax records are kept on the user's decision (3 facts in the main tables), although entity-level taxes are otherwise excluded.

### How the loop's 101,951 records became the loop facts

| step | records |
|---|---|
| verified records read | 101,951 |
| removed: excluded topic (casualty-loss basis rule) | 1 |
| set aside: year after 2026 (federal 2027 amounts, in `federal_2027_announced.csv`) | 306 |
| not selected: an older year of a fact that has a newer year | 70,721 |
| identical facts merged | 0 |
| **loop facts in the main tables** | **30,923** |

(Check: 101,951 - 1 - 306 - 70,721 - 0 = 30,923; main-table loop facts = 30,923: equal.)

### What was left out on purpose (logs/DROPPED_ROWS.csv)

- Tax team: sales/use-tax and gross-receipts rate rows 3,229 (sales and use tax is excluded by the user), excluded-topic keys 13 (qualified tips / overtime / vehicle-loan interest), empty values 6; `sales_use_tax.csv` is not converted.
- Loop and tax team: no state or local value for a year after 2026 (user decision of 9 Nov 2026); federal 2027 amounts are kept apart.
- Never collected, by exclusion list: casualty and disaster losses, gambling, corporate and entity-level taxes, excise taxes, international rules, tax procedure, occupation-specific rules, fringe benefits, sales and use tax, qualified tips and overtime and vehicle-loan interest, laws enacted after October 2025 (each source's 'law as of' date is recorded instead), parcel-level property tax, payroll-side items.

## 5. What we have

### 5.1 Facts by year and source

| tax_year | loop | tax_team |
|---|---|---|
| 2016 | 293 | 0 |
| 2017 | 208 | 0 |
| 2018 | 839 | 0 |
| 2019 | 176 | 0 |
| 2020 | 434 | 0 |
| 2021 | 2,290 | 0 |
| 2022 | 565 | 0 |
| 2023 | 582 | 0 |
| 2024 | 8,936 | 0 |
| 2025 | 11,423 | 83 |
| 2026 | 2,291 | 3,544 |
| undated | 2,886 | 0 |

### 5.2 Federal topics (43)

30 of 43 federal topics have a 2026 value (loop, tax team or both); 13 rely on an earlier year; 0 have nothing. Fallback / none topics:

| topic | title | status | loop newest | tax team newest |
|---|---|---|---|---|
| FED-07 | Taxation of Social Security benefits (s.86) | fallback_2025 | 2025 |  |
| FED-12 | Passive activity, rental and at-risk rules | fallback_2025 | 2025 |  |
| FED-15 | Filing status, dependents and joint-return rules (structured condition | fallback_2025 | 2025 |  |
| CAP-01 | Gain/loss mechanics | fallback_2025 | 2025 |  |
| CAP-02 | Wash sales, constructive sales, straddles | fallback_2025 | 2025 |  |
| CAP-06 | Asset-class x vehicle tax-treatment matrix | fallback_2025 | 2025 |  |
| CAP-08 | 529, ABLE, Coverdell, HSA, UTMA, Trump account rules | fallback_2025 | 2025 |  |
| RET-03 | Early distributions, Roth rules, rollovers, NUA | fallback_2025 | 2025 |  |
| RET-05 | Defined-benefit and pension-income taxation | fallback_undated | undated |  |
| ANN-01 | Annuity taxation (s.72) | fallback_undated | undated |  |
| ANN-02 | s.1035 exchanges | fallback_undated | undated |  |
| ANN-03 | Life insurance taxation | fallback_2025 | 2025 |  |
| LAW-05 | IRS Statistics of Income calibration tables | fallback_2022 | 2022 |  |

Several fallback federal topics are rule-text topics whose newest statement is tagged 2025 (for example NIIT, passive-activity and filing-status rules); that is the current rule, not necessarily a gap. The IRS statistics tables stop at 2022 (normal publication lag). Full list: `coverage/coverage_federal_topic.csv`.

### 5.3 State topics (50 states plus DC = 51 jurisdictions)

| topic | title | 2026 | fallback (older year) | nothing | both sources | loop only | tax team only |
|---|---|---|---|---|---|---|---|
| ST-01 | Individual income tax rate schedules (all filing status | 51 | 0 | 0 | 51 | 0 | 0 |
| ST-02 | Deductions, exemptions and credits that depend on incom | 46 | 3 | 2 | 44 | 5 | 0 |
| ST-03 | Capital gains, dividends and interest | 13 | 37 | 1 | 11 | 38 | 1 |
| ST-04 | Municipal bond and U.S. obligation interest | 51 | 0 | 0 | 49 | 0 | 2 |
| ST-05 | Pension, IRA/401(k), annuity, Roth conversion and early | 20 | 31 | 0 | 13 | 38 | 0 |
| ST-06 | Social Security benefit taxation by state | 18 | 31 | 2 | 8 | 38 | 3 |
| ST-07 | Estate, inheritance, gift and succession taxes | 51 | 0 | 0 | 41 | 0 | 10 |
| ST-08 | Property tax and real-estate transaction taxes | 35 | 16 | 0 | 4 | 47 | 0 |
| ST-09 | Residency, domicile, part-year and cross-state rules | 12 | 39 | 0 | 5 | 46 | 0 |
| ST-10 | Surtaxes and special taxes that hit investors | 6 | 38 | 7 | 0 | 44 | 0 |
| ST-11 | State rules for 529, ABLE, HSA and annuity/insurance pr | 11 | 32 | 8 | 0 | 43 | 0 |
| ST-12 | Enacted future changes and rate-change history 2016-202 | 14 | 17 | 20 | 0 | 31 | 0 |
| LOC-01 | Local individual income taxes (resident and non-residen | 6 | 4 | 41 | 5 | 4 | 1 |

Counts are per state and topic (a topic counts as 2026 if any parameter of it has a 2026 value), so they are approximate; `coverage/coverage_state_topic.csv` has the state-by-state detail and `coverage/gaps_state_topic_no_2026.csv` lists every cell without a 2026 value. A 'nothing' cell can also mean the state has no such tax (e.g. no state income tax); the data cannot tell the two apart.

### 5.4 Other tables

- **Local income tax (LOC-01)**, state by state (all main tables, including rule text):

| state | localities | years held | sources |
|---|---|---|---|
| DE | 1 | undated | loop |
| IA | 680 | 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025 | loop |
| IN | 93 | 2016, 2026 | loop, tax_team |
| MD | 6 | 2025, 2026 | loop, tax_team |
| MI | 21 | 2023, 2026 | loop |
| MO | 1 | undated | loop |
| NY | 3 | 2025 | loop, tax_team |
| OH | 814 | 2025, 2026 | loop, tax_team |
| OR | 4 | 2021, 2025, 2026, undated | loop, tax_team |
| PA | 3 | 2026 | tax_team |

- **Census county property data**: 6,280 rows (median home value and median real-estate taxes paid, newest year held).
- **RMD tables**: 5,536 rows.
- **529 / ABLE state rules collected in this project**: 95 facts for 18 states (AL, AR, CT, DC, DE, GA, IA, ID, IL, ME, MO, MT, OH, OK, OR, PA, SC, WI); HSA state treatment is not collected (assumption: states follow the federal HSA rules).
- **Tax-law database (tax team)**: 5,510 laws/rules indexed; their own verification labels: VERIFIED_PRIMARY_FIGURES: 2,745, CITATION_UNVERIFIED: 1,404, MISSING_UNCONFIRMED: 1,319, VERIFIED_PRIMARY_TEXT: 29, VERIFIED_SECONDARY: 13. Only a minority are verified primary; treat the rest as a pointer list.

## 6. What is left, what is missing

### 6.1 State-and-topic cells with no value at all

| topic | states with nothing |
|---|---|
| ST-11 State rules for 529, ABLE, HSA and annui | 8: AK, LA, MD, NH, NV, SD, TN, WA |
| ST-12 Enacted future changes and rate-change h | 20: AK, AL, AZ, CT, DE, FL, HI, ME, MI, MN, NM, NV, NY, OH, OR, RI, TX, VT, WV, WY |
| ST-10 Surtaxes and special taxes that hit inve | 7: AL, DE, GA, KS, NC, OH, PA |
| ST-03 Capital gains, dividends and interest | 1: GA |
| ST-06 Social Security benefit taxation by stat | 2: MD, WA |
| ST-02 Deductions, exemptions and credits that  | 2: NV, WY |

Most of these probably mean 'no such tax in that state' (for example no state income tax, no estate tax) and could be recorded as an explicit no-tax statement from an official page; that was not done for all of them. Whoever knows each state's taxes should confirm.

### 6.2 Cells that only have an older year (fallback)

| topic | states on a fallback year |
|---|---|
| ST-02 Deductions, exemptions and credits that  | 3 (list in coverage file) |
| ST-08 Property tax and real-estate transaction | 16 (list in coverage file) |
| ST-09 Residency, domicile, part-year and cross | 39 (list in coverage file) |
| ST-10 Surtaxes and special taxes that hit inve | 38 (list in coverage file) |
| ST-05 Pension, IRA/401(k), annuity, Roth conve | 31 (list in coverage file) |
| ST-06 Social Security benefit taxation by stat | 31 (list in coverage file) |
| ST-11 State rules for 529, ABLE, HSA and annui | 32 (list in coverage file) |
| ST-03 Capital gains, dividends and interest | 37 (list in coverage file) |
| ST-12 Enacted future changes and rate-change h | 17 (list in coverage file) |
| LOC-01 Local individual income taxes (resident  | 4 (list in coverage file) |

These satisfy the rule 'latest, else latest past', but a 2026 value may exist that the loop never found. The biggest groups are retirement income, Social Security taxation, residency, property tax, special taxes and 529/ABLE/HSA.

### 6.3 Known gaps by area

- **Local income taxes**: of the 13 states the tax team listed for local taxes, no local-income-tax fact exists for: **AL, CO, KY** (computed). For AL, CO and KY the only sources found were trade associations or a city site not on the downloader's allowed list; Pennsylvania has only the tax team's rows (the loop reached only a lookup tool). Most such taxes are occupational or head taxes, not income taxes. The state-by-state table is in section 5.4; Michigan's other 20 cities are 2023 values and Detroit is 2026; Ohio is 2025 (table as of 3/7/2025).
- **529 / ABLE / HSA**: partial (section 5.4). No persona in the 54 persona records holds a 529, HSA or ABLE contribution (checked), so the current personas do not use these rules.
- **Medicare**: 2026 Part B premium, deductible and IRMAA tables (Part B and D) are in; the Part D base premium, the 2-year MAGI look-back rule and the life-event reduction rules were not collected for 2026.
- **IRA / 401(k) 2026**: contribution limits, catch-up for ages 60-63, Roth and traditional phase-outs, saver's credit, SIMPLE/SEP limits, QCD limits and the early-withdrawal rule are in. The age-50 catch-up amounts and the Roth catch-up wage threshold for 2026 are not in the loop's records (only in the tax team's files); only ages 101-120 of the 2026 uniform lifetime table were re-extracted (the full table is held for 2025 and by the tax team).
- **Rules logic**: the tax team's own list of gaps (SALT cap phase-down formula, senior deduction phase-out, deduction and credit eligibility tests, NIIT allocation, RMD logic, IRA married-filing-separately endpoints, annuity exclusion ratios and others) is mostly logic, not numbers; the engine has to implement these rules or state them as simplified. See `archive/tax_team_original_TAX_data/fedral taxes/data/Federal_Tax_Numerical_Data_Gaps_2026.csv`.
- **State estate and inheritance tax**: values exist for all 51 jurisdictions in this build (the tax team's table lists every state with a yes/no flag), but several states' values come only from the tax team.
- **Unverified 2026 state values**: most state 2026 values come from the tax team's files and have not been verified by the loop (decision D7: later).

### 6.4 Not worth chasing under the fixed-rules decision

Per-year history 2016-2025, state rate-change history and enacted future changes (topic ST-12) are not needed because back-tests and projections use one fixed set of present rules (user decision, 11 Nov 2026). The history is kept in `archive/`.

## 7. Constraints and assumptions

These must be stated wherever the data is used (draft wording is in `docs/TAX_DATA_DECISIONS_AND_LIMITATIONS.md`).

1. **Fixed present-law rules** for back-tests and projections: one value per fact, 2026 else the latest earlier year. Changes in tax law over the back-test period and future law changes are not modelled.
2. **Fallback years** are used where no 2026 value was found; each row says which year.
3. **Local taxes**: latest value found per state, year stated (section 5.4); no local-income-tax data for AL, CO, KY; the other Michigan cities are 2023 values.
4. **States without a record** for estate/inheritance or other taxes are treated as having none (to be confirmed by the tax team).
5. **HSA**: states are assumed to follow the federal treatment (California and New Jersey are the usual exceptions; not confirmed from official pages).
6. **Tax-team values are not independently verified**; where both sources have a value the engine should prefer the loop's verified value and label the other as the tax team's.
7. **Self-review**: batches B0757-B0760 are manually extracted and self-reviewed.
8. **Idaho** insurer premium-tax records are kept (user decision) although entity-level taxes are excluded elsewhere.
9. **2027 federal amounts** exist in their own table and are not part of the fixed rule set.
10. **Coverage figures are approximate**: judged per topic and state, with topic mappings (tax-team keywords, VER records) that are approximate.
11. **Queue items closed as PARTIAL or NOT_FOUND** after the manual runs no longer appear in the loop's scope tool; requeue them if the loop is ever run again.
12. **Persona states**: the 54 persona records live in 44 different jurisdictions (50 states plus DC = 51 exist), so state data for most states is exercised by the personas.

## 8. Known limitations of this build

- Selection of 'latest' uses (jurisdiction, topic, parameter, filing status). Where a parameter was recorded under a different name in different years, an older value under the old name can remain next to the new one (`older_than_topic_newest` helps to spot it).
- Percent versus fraction: decided from the printed text, not from the loop's unit field; 22 rows are left unstandardised (`logs/UNIT_ANOMALIES.csv`).
- Tax-team lists and dictionaries were exploded into one row per element; the original string is in `source_value_original`. Bracket lower bounds are not derived (only what the source prints).
- Facts that have no 2026 value and no later year are not forward-filled: nothing is estimated or interpolated anywhere in this folder.
- The loop recorded some state tables by topic only; the engine must still decide which parameter to read.

## 9. How to use

```python
import pandas as pd
rd = lambda f: pd.read_csv(f, dtype=str, keep_default_na=False)
fed = rd('tables/federal_facts.csv'); ev = rd('evidence/evidence_loop.csv')
x = fed[(fed.source == 'loop') & (fed.param == 'ira_contribution_limit_traditional_and_roth')]   # 2026 IRA limit
x = x.merge(ev[['vid', 'quote', 'source_url', 'source_sha256']], left_on='evidence_id', right_on='vid')   # proof for each fact
x['value_std'] = pd.to_numeric(x.value_std)
```

To use only the freshest data, filter `is_fallback == '0'`. To see where a fallback was used: `is_fallback == '1'`, joined with `coverage/gaps_state_topic_no_2026.csv`.

## 10. Verification of this build

| check | result |
|---|---|
| `a_fact_ids_unique` | PASS |
| `b_loop_facts_traced_to_verified_records` | PASS |
| `c_loop_evidence` | PASS |
| `d_taxteam_state_table_facts_traced` | PASS |
| `e_taxteam_parameters_traced` | PASS |
| `f_row_conservation_taxteam` | PASS |
| `g_units` | PASS |
| `h_exclusions` | PASS |
| `i_latest_year_rule` | PASS |
| `j_vocab` | PASS |
| `k_archive` | PASS |

Overall: **PASS**. Details and examples: `verification/VERIFICATION_REPORT.md`. The checks trace samples of facts back to their source records (500 loop, 700 tax-team), recount source cells per tax-team table, recompute percent conversions, look for excluded topics, confirm one year per key and no year after 2026 in the main tables, and confirm every loop fact has an evidence row (150/150 sampled quotes re-found in the saved documents).

## 11. Open items

- Verify the tax team's 2026 values (deferred by the user).
- Build the engine's own parameter map (which parameters the engine reads); this decides what 'enough' means.
- Local taxes for AL, CO, KY, PA and other Michigan cities; explicit no-tax statements for states without estate tax; HSA state treatment; remaining 529/ABLE candidates (`archive/529_able_hsa_collection/`).
- An independent review of batches B0757-B0760.

## Appendix: the decisions log

The user's decisions of 7-11 Nov 2026 and the assumption list are in `docs/TAX_DATA_DECISIONS_AND_LIMITATIONS.md` (written during the work; counts in it were hand-counted on 11 Nov, the numbers in THIS file are generated and take precedence).
