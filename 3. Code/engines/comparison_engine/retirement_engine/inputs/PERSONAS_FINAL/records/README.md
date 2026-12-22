# Persona set: 54 personas as schema records

**15 Nov 2026 (latest, no version change): `/estate_and_giving/spouse_is_sole_beneficiary` appended to `unknown_fields` in the 34 records with a spouse and `none_designated` by `data_alignment/patch_spouse_sole_beneficiary_15nov.py` (P15, whose beneficiary is a child, corrected by `patch_spouse_sole_beneficiary_fix_15nov.py`); no value changed.** **15 Nov 2026 (earlier) update: schema label 0.12.0**: `derived.funded_ratio` and `derived.funded_label` (null in every record) removed by `data_alignment/patch_remove_funded_15nov.py`; every other leaf unchanged. **15 Nov 2026 (earlier) update: schema label 0.11.0**: `life_expectancy_age` (89 values) and its 89 provenance entries removed from the records by `data_alignment/patch_remove_life_expectancy_15nov.py`; every other leaf unchanged. **15 Nov 2026 (earlier) update: schema label 0.10.0**: `retirement.horizon_age` and its provenance entry removed from every record by `data_alignment/patch_remove_horizon_age_15nov.py`; every other leaf unchanged. **15 Nov 2026 (later still) update: schema label 0.9.0**: `aotc_years_claimed` (0) added to every person and dependant by `data_alignment/patch_aotc_years_15nov.py`; earlier leaves unchanged. **15 Nov 2026 (later) update: schema label 0.8.0**: `disabled_for_state_purposes` (false) and `service_connected_disability_rating` (null) added to every person by `data_alignment/patch_disability_15nov.py`; earlier leaves unchanged. **15 Nov 2026 update: schema label 0.7.0** (`data_alignment/patch_tax_fields_15nov.py`): the records were patched, not rebuilt: `contributions.health_fsa` and `contributions.trump_account` (per person), `wealth.annual_rent_paid`, `tax_inputs.adoption_expenses` and `household.other_state_residence_facts` were added with their documented defaults (0.0, null, empty list), and 79 `unknown_fields` pointers were appended in 37 records; every earlier leaf is unchanged (checked leaf by leaf). The Fields-unknown counts in `PERSONAS.md` Table 3 and `SUMMARY.md` were regenerated. **12 Nov 2026 (later) update: schema label 0.6.0: the five-level risk label became `risk.change_vs_current` (less / same / more risk than the current investment, mapped from the old label by a team assumption; the Risk column of Table A and the checklist below show the new answer); the rest of this note is the 0.5.0 update. 12 Nov 2026 update: schema label 0.5.0; all money values are in 2026 dollars (converted from the extract's 2025 dollars); no record has a plan-until age (removed on 15 Nov 2026); Tables A and B and the Itemizer row below were regenerated from the records (details: `../PERSONAS.md` section 12). The 7 Nov text below is otherwise unchanged and still says 2022 dollars in a few places that are corrected in section 12.** Built 7 Nov 2026 against `PARAMETERS.md` and `PERSONA_SCHEMA.md` (version 0.4.0, bumped from 0.3.0 at 16:01 on 7 Nov; the file contents changed three times that morning and again at 15:31, when ten fields were added, without the version label changing, so check the save time). Files in this folder: `P01.json` to `P54.json` (one record each), `all_personas.json` (the same 54 records in one list), `SUMMARY.md` (one-line view of each person). **P01 to P24 are the first set, unchanged** (regression-tested: identical to the version built before the extension, except that P24's two Social Security provenance notes were corrected because they wrongly said a survey figure had been used; no values changed). **P25 to P54 were added on 7 Nov to raise coverage from 64.7% to 90.3%** (section 2). All 54 pass the JSON Schema embedded in `PERSONA_SCHEMA.md`, and the subset of the section 4 validator rules I coded: withdrawal start not before retirement age, no earnings or contributions or new investment once retired, working people retire after their current age, retired people have a retirement age at or below their current age, separation age not above current age, supported-until age not below the dependant's age, liquidity needs not above wealth, every `unknown_fields` pointer resolves, a provenance entry for each of the seven persona items that remain (income need, withdrawal rate, tax profile, state, other income, risk tolerance, liquidity need), no plan-until age (removed 15 Nov 2026) and reporting ages empty. The rules about Social Security and other-income start ages were not coded. (Written when `personas/schema/persona.schema.json` was still the old 0.1.0 file; it was synced to 0.4.0 later on 7 Nov, and all 54 records now validate against it, guarded by a test.) On 7 Nov at 15:32 all 54 records were patched with the ten fields added to the schema at 15:31 (`PERSONA_SCHEMA.md` section 6): no existing value changed (checked byte for byte against a backup), and 144 unknown pointers were added in 38 records (section 5). At 16:01 the `schema_version` of every record was changed to 0.4.0 (nothing else).

Source: Federal Reserve Survey of Consumer Finances (SCF) 2022 summary extract, households aged 35-80 with $100K-$5M of financial assets (40.6M households; weights checked). Dollars in the downloaded extract are 2025 dollars (this file said 2022 before 12 Nov, which was wrong); on 12 Nov all survey money was converted to 2026 dollars with CPI-U (factor 1.04836; `../PERSONAS.md` section 12). Ages are used as-is from the 2022 cross-section. The survey is public; every persona is a synthetic composite built from a real household's figures plus labelled assumptions, not a real person.

## 1. How the set was chosen

**Step 1, P01-P24 (similarity method).** Eight tax-relevant traits per client: age band cut at tax-law lines (<50, 50-59, 60-64, 65-72, 73+); household type (couple / single / single parent = head of household); work status (employee / self-employed / not working); wealth tier ($100-300K, $300K-1M, $1M-5M); home (rent / own outright / mortgage); dependants; rental property; defined-benefit pension. The first four count double. Each persona type must be backed by at least 3 real households. Greedy selection adds the type that most raises the average similarity of all clients to their nearest persona (22 picks), plus two forced groups the data would not pick alone: single parents (4.4% of clients) and retired aged 60-64. Each persona is the real household nearest the centre of its type (age, income, wealth, home value).

**Step 2, P25-P54 (extension to 90%).** Target: 90% of the in-scope households have a persona with the same age band, household type, work status and wealth tier (the "4 structural traits"). 120 such cells occur in the data; 83 have at least 3 survey households and carry 97.7% of the frame. The 24 existing personas sit in 22 cells and cover 64.7%. I kept them and added the largest uncovered cells, biggest first, until the target was met: **30 cells, 54 personas, 90.35% overall, and 90.11% to 90.61% in each of the survey's five imputations** (that spread is imputation uncertainty only, the one variation the summary extract lets me measure; it is not full sampling error, which I did not compute). Starting from scratch with this one goal would have needed 52 personas, so keeping the first 24 costs 2. For each new cell the other four traits (home, dependants, rental, pension) are the most informative real combination with at least 3 households (same similarity gain as step 1; no dependants for ages 65+ unless the household is a single parent). For 9 new personas no such combination has 3 households, so the household was drawn from the whole cell and keeps its own traits (P33, P39, P44, P47, P48, P49, P51, P52, P53). P37 and P38 also use the whole cell, for a different reason: the earnings rule below left their combination with fewer than 3 households.

**Rules applied to the new personas only.** (a) States: the remaining regime quota (no income tax / flat / progressive low / progressive high / capital-gains only) toward population shares for 54 personas, using the least-used, most populous state in the regime; 44 distinct states appear and 10 repeat (IL, FL, PA, MA, NJ, NY, OH, CA, TN, TX). (b) Risk: totals of 9 conservative (16.7% of 54) and 2 moderately aggressive (3.7%), against 16.4% and 2.9% in the in-scope survey; the 5 + 1 new ones go to the cells with the highest survey shares. (c) Retirement age: the earlier rule floored a retiree's retirement age at 55, which would put an early retiree's retirement after their current age; for retirees under 65 it is now age minus 2 (identical to before for ages 57 and up). (d) Working people aged 67 or more claim Social Security at min(70, age) instead of at 67. (e) Retirees under 62 have the Social Security amount unknown (their survey retirement income cannot be Social Security yet). (f) A working persona needs positive survey earnings: households with zero or negative earned income were left out of the pools of working personas (this changed the pools of P37, P38 and P43, one household each). (g) Liquidity: none for every third persona, as before. The planned-move, legacy and inheritance overlays stay on their original personas; the new ones get only a local jurisdiction where the state has one in the tax team's file.

## 2. Coverage (shares of the 40.6M in-scope households)

"Covered" means some persona has the same value on the traits counted. The age and wealth range of the frame is my choice (the PS gives none); it is 30.9% of all 131.3M US households in the survey.

| Traits that must match | First 24 | All 54 |
|---|---|---|
| Age band + household type | 94.1% | 98.7% |
| Age band + household type + wealth tier | 83.6% | 96.0% |
| Age band + household type + work status (tax-law traits, no wealth) | 78.5% | 94.3% |
| **Age band + household + work + wealth tier (the 4 structural traits)** | **64.7%** | **90.3%** |
| At least 3 of those 4 | 95.9% | 99.8% |
| The 4 structural traits + home status | 46.0% | 62.1% |
| All 8 traits | 18.7% | 25.2% |

**The 90% is the 4-structural-trait figure.** Matching on all 8 traits is 25.2%, because the fine traits split the frame into hundreds of small types; no list of 54 could reach 90% there.

**Where the 54 are weaker (4-trait match within each group):**

| Group | Share of frame | Covered |
|---|---|---|
| Employees / retirees / self-employed | 55.7% / 30.4% / 13.9% | 95.4% / 88.7% / 73.8% |
| Couples / singles / single parents | 73.8% / 21.7% / 4.4% | 96.1% / 77.9% / 54.9% |
| Age <50 / 50-59 / 60-64 / 65-72 / 73+ | 27.3% / 25.0% / 13.2% / 19.3% / 15.1% | 94.1% / 95.9% / 79.8% / 87.9% / 86.9% |
| Wealth $100-300K / $300K-1M / $1M-5M | 38.4% / 38.8% / 22.8% | 91.1% / 91.6% / 87.0% |

The 9.7% not covered is spread thin: the largest missing group is 0.44% of the frame (65-72 self-employed couples with $100-300K). Coverage is a similarity measure on traits I chose, not a test that outcomes would be the same; the survey's sampling error from its weights and sample size was not computed.

## 3. Personas
P01-P24 are the first set; P25-P54 are the extension. Tables A and B and the checklist are generated from the same cards as the records.

### Table A. Table 1 (always asked) values
| # | Segment (age band / household / wealth) | Age | Filing | State (regime) | Employment | Household earned income $K | Retire age | Wealth $K | Need $K (pre-tax) | Risk vs current | Liquidity need (#14) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | <50 / couple / 300K-1M | 40 | married joint | IL (flat) | employee | 159 | 67 | 489 | 120 | same | none |
| 2 | 65-72 / couple / 100-300K | 70 | married joint | NC (flat) | retired | 0 | 65 | 129 | 78 | same | $10K medical |
| 3 | 50-59 / couple / 100-300K | 52 | married joint | FL (no income tax) | employee | 125 | 65 | 123 | 94 | same | $10K education |
| 4 | 73+ / single / 300K-1M | 78 | single | OR (progressive, high) | retired | 0 | 65 | 560 | 44 | less | none |
| 5 | <50 / couple / 100-300K | 46 | married joint | PA (flat) | employee | 131 | 67 | 169 | 99 | same | $14K home repair |
| 6 | 60-64 / couple / 1M-5M | 63 | married joint | MA (progressive, high) | employee | 475 | 65 | 1,672 | 356 | same | $134K home repair |
| 7 | 50-59 / couple / 300K-1M | 54 | married joint | NJ (progressive, high) | employee | 170 | 62 | 595 | 128 | same | none |
| 8 | 50-59 / single / 100-300K | 57 | single | MD (progressive, low) | employee | 39 | 65 | 146 | 29 | same | $12K home repair |
| 9 | 73+ / couple / 300K-1M | 76 | married joint | AZ (flat) | retired | 0 | 65 | 601 | 85 | less | $48K medical |
| 10 | 65-72 / couple / 1M-5M | 67 | married joint | WI (progressive, high) | self-employed | 248 | 70 | 3,605 | 186 | same | none |
| 11 | <50 / couple / 300K-1M | 41 | married joint | NY (progressive, high) | employee | 304 | 67 | 477 | 227 | same | $38K home repair |
| 12 | 65-72 / single / 300K-1M | 70 | single | MN (progressive, high) | retired | 0 | 65 | 933 | 34 | same | $75K medical |
| 13 | 50-59 / couple / 1M-5M | 53 | married joint | OH (flat) | employee | 434 | 59 | 2,160 | 326 | same | none |
| 14 | 73+ / couple / 100-300K | 75 | married joint | SC (progressive, low) | retired | 0 | 65 | 212 | 63 | same | $17K medical |
| 15 | 73+ / couple / 1M-5M | 73 | married joint | NH (no income tax) | retired | 0 | 65 | 2,473 | 187 | less | $198K medical |
| 16 | <50 / couple / 100-300K | 40 | married joint | CA (progressive, high) | employee | 168 | 67 | 162 | 126 | same | none |
| 17 | <50 / single / 100-300K | 37 | single | VA (progressive, low) | employee | 93 | 67 | 187 | 70 | same | $15K home purchase |
| 18 | 65-72 / couple / 300K-1M | 70 | married joint | MI (flat) | retired | 0 | 65 | 588 | 84 | same | $47K medical |
| 19 | 60-64 / couple / 100-300K | 61 | married joint | GA (flat) | employee | 62 | 62 | 106 | 46 | same | none |
| 20 | 50-59 / couple / 300K-1M | 59 | married joint | TN (no income tax) | self-employed | 323 | 70 | 485 | 242 | same | $39K home repair |
| 21 | <50 / couple / 1M-5M | 41 | married joint | WA (capital-gains tax only) | employee | 357 | 67 | 1,477 | 267 | same | $118K home repair |
| 22 | 65-72 / couple / 1M-5M | 68 | married joint | NV (no income tax) | retired | 0 | 65 | 1,889 | 99 | same | none |
| 23 | <50 / parent / 100-300K | 41 | head of household | TX (no income tax) | employee | 192 | 67 | 137 | 145 | more | $11K home repair |
| 24 | 60-64 / couple / 300K-1M | 61 | married joint | MO (progressive, low) | retired | 0 | 59 | 538 | 94 | less | $43K home repair |
| 25 | 73+ / single / 100-300K | 80 | single | IN (flat) | retired | 0 | 65 | 204 | 92 | less | none |
| 26 | 60-64 / couple / 300K-1M | 64 | married joint | CO (flat) | employee | 334 | 65 | 636 | 252 | same | $51K home repair |
| 27 | 65-72 / single / 100-300K | 71 | single | LA (flat) | retired | 0 | 65 | 148 | 35 | same | $12K medical |
| 28 | 50-59 / single / 300K-1M | 52 | single | HI (progressive, high) | employee | 100 | 65 | 351 | 74 | same | none |
| 29 | 50-59 / couple / 100-300K | 58 | married joint | KY (flat) | self-employed | 111 | 70 | 109 | 84 | same | $9K home repair |
| 30 | 65-72 / couple / 300K-1M | 71 | married joint | ME (progressive, high) | employee | 20 | 73 | 434 | 15 | same | $35K medical |
| 31 | 65-72 / couple / 100-300K | 66 | married joint | UT (flat) | employee | 123 | 68 | 116 | 92 | same | none |
| 32 | 50-59 / couple / 1M-5M | 56 | married joint | DC (progressive, high) | self-employed | 177 | 70 | 1,634 | 133 | same | $131K education |
| 33 | 60-64 / single / 100-300K | 62 | single | SD (no income tax) | employee | 10 | 65 | 169 | 8 | same | $14K home repair |
| 34 | <50 / couple / 100-300K | 42 | married joint | IA (flat) | self-employed | 62 | 70 | 234 | 46 | same | none |
| 35 | <50 / couple / 300K-1M | 45 | married joint | VT (progressive, high) | self-employed | 337 | 70 | 414 | 253 | same | $33K education |
| 36 | 73+ / single / 1M-5M | 74 | single | AK (no income tax) | retired | 0 | 65 | 3,113 | 323 | less | $249K medical |
| 37 | 65-72 / couple / 300K-1M | 69 | married joint | AL (progressive, low) | self-employed | 60 | 72 | 636 | 45 | same | none |
| 38 | 73+ / couple / 1M-5M | 74 | married joint | MS (flat) | self-employed | 204 | 77 | 2,540 | 153 | same | $203K medical |
| 39 | 50-59 / parent / 100-300K | 51 | head of household | CA (progressive, high) | employee | 92 | 65 | 146 | 69 | same | $12K home repair |
| 40 | 65-72 / single / 300K-1M | 65 | single | WY (no income tax) | employee | 86 | 67 | 745 | 64 | less | none |
| 41 | 60-64 / couple / 1M-5M | 62 | married joint | OK (progressive, low) | retired | 0 | 60 | 2,673 | 150 | less | $214K home repair |
| 42 | <50 / couple / 1M-5M | 41 | married joint | ID (flat) | self-employed | 671 | 70 | 1,603 | 503 | same | $128K home repair |
| 43 | 60-64 / couple / 1M-5M | 62 | married joint | NY (progressive, high) | self-employed | 187 | 70 | 3,285 | 140 | same | none |
| 44 | 50-59 / couple / 300K-1M | 57 | married joint | TX (no income tax) | retired | 0 | 55 | 492 | 79 | same | $39K home repair |
| 45 | <50 / single / 300K-1M | 35 | single | CT (progressive, low) | employee | 285 | 67 | 730 | 214 | same | $58K home repair |
| 46 | 50-59 / couple / 100-300K | 55 | married joint | PA (flat) | retired | 0 | 53 | 188 | 190 | same | none |
| 47 | 60-64 / single / 100-300K | 60 | single | NJ (progressive, high) | retired | 0 | 58 | 160 | 64 | same | $13K home repair |
| 48 | 50-59 / single / 1M-5M | 56 | single | FL (no income tax) | employee | 136 | 65 | 1,532 | 103 | same | $123K home repair |
| 49 | 65-72 / single / 100-300K | 69 | single | AR (progressive, low) | self-employed | 155 | 72 | 130 | 116 | same | none |
| 50 | 65-72 / single / 300K-1M | 69 | single | IL (flat) | self-employed | 10 | 72 | 479 | 8 | more | $38K medical |
| 51 | 65-72 / single / 100-300K | 68 | single | MA (progressive, high) | employee | 9 | 70 | 190 | 7 | less | $15K medical |
| 52 | 50-59 / parent / 300K-1M | 55 | head of household | TN (no income tax) | employee | 115 | 65 | 617 | 87 | same | none |
| 53 | 50-59 / couple / 1M-5M | 56 | married joint | KS (progressive, low) | retired | 0 | 54 | 2,358 | 485 | same | $189K home repair |
| 54 | 73+ / couple / 300K-1M | 78 | married joint | OH (flat) | self-employed | 445 | 81 | 570 | 334 | same | $46K medical |

All personas: US citizen (#4), lived in the state the whole year (#5), withdrawals start at retirement age (#11), withdrawal rate 4.0% (#12), basis of need = pre-tax. The earned income in this table is the household total from the survey; in the records it is split 65/35 between spouses when both work (the survey does not split spouses). Inflation is not a persona field (see assumption 17).

### Table B. Gates and the tables they open
| # | Spouse age | Dependants (ages) | Home value / mortgage $K | Other debts #20 | Deduction: est. itemized vs standard $K | Social Security / pension | Rental | Business | Synthetic overlays (Tables 8-9) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 38 | none | 725 / 277 | yes | standard (21 vs 32) | SS est. $56K [placeholder] | no | no | - |
| 2 | 68 | none | 459 / 0 | yes | standard (5 vs 36) | SS+pension $93K combined; has DB pension | no | no | - |
| 3 | 50 | 22 | 321 / 226 | yes | standard (12 vs 32) | SS est. $43K [placeholder] | no | no | - |
| 4 | - | none | 666 / 0 | no | standard (7 vs 18) | SS+pension $52K combined | no | no | local jurisdiction US-OR-MULTNOMAH |
| 5 | 44 | 12 | 436 / 204 | yes | standard (14 vs 32) | SS est. $46K [placeholder] | no | no | local jurisdiction US-PA-PHILADELPHIA |
| 6 | 61 | none | 918 / 170 | yes | standard (27 vs 32) | SS est. $100K [placeholder]; DB plan | no | no | retire to FL in 2028 |
| 7 | 52 | 22, 19, 16 | 378 / 38 | yes | standard (9 vs 32) | SS est. $60K [placeholder]; DB plan | no | no | - |
| 8 | - | none | 82 / 35 | yes | standard (3 vs 16) | SS est. $14K [placeholder] | no | no | - |
| 9 | 74 | none | 1,033 / 0 | no | standard (10 vs 36) | SS+pension $100K combined; has DB pension | no | no | - |
| 10 | 65 | none | 5,128 / 28 | no | itemized (42 vs 36) | SS est. $80K [placeholder] | yes | yes | - |
| 11 | 39 | 4, 7, 10, 13 | 717 / 339 | yes | standard (29 vs 32) | SS est. $87K [placeholder] | no | no | local jurisdiction US-NY-NYC |
| 12 | - | none | 527 / 0 | no | standard (5 vs 18) | SS+pension $27K combined | no | no | - |
| 13 | 51 | 22 | 1,836 / 350 | no | itemized (38 vs 32) | SS est. $100K [placeholder] | no | no | - |
| 14 | 73 | none | 207 / 0 | no | standard (2 vs 36) | SS+pension $74K combined; has DB pension | no | no | - |
| 15 | 71 | none | 659 / 0 | no | standard (7 vs 36) | SS+pension $120K combined; has DB pension | no | no | legacy essential (goal $500K), charity $10K/yr, QCD interest, will+trust |
| 16 | 38 | 4 | 459 / 112 | yes | standard (15 vs 32) | SS est. $59K [placeholder]; DB plan | no | no | - |
| 17 | - | none | rents | no | standard (2 vs 16) | SS est. $33K [placeholder] | no | no | expects inheritance $100K in 2036 |
| 18 | 68 | none | 402 / 0 | no | standard (4 vs 36) | SS+pension $89K combined; has DB pension | no | no | - |
| 19 | 59 | none | 402 / 103 | yes | standard (9 vs 32) | SS est. $22K [placeholder]; DB plan | no | no | - |
| 20 | 57 | none | 1,033 / 597 | no | itemized (34 vs 32) | SS est. $90K [placeholder] | no | yes | - |
| 21 | 39 | 4 | 1,004 / 830 | no | itemized (43 vs 32) | SS est. $94K [placeholder] | no | no | - |
| 22 | 66 | none | 430 / 0 | no | standard (4 vs 36) | SS+pension $111K combined; has DB pension | no | no | - |
| 23 | - | 4, 7 | 562 / 448 | yes | standard (24 vs 24) | SS est. $50K [placeholder] | no | no | - |
| 24 | 59 | none | 12 / 0 | yes | standard (0 vs 32) | SS+pension none yet (unknown) combined; has DB pension | no | no | - |
| 25 | - | none | 328 / 0 | no | standard (3 vs 18) | SS+pension $106K combined; has DB pension | no | no | - |
| 26 | 62 | none | 573 / 319 | no | standard (25 vs 32) | SS est. $91K [placeholder]; DB plan | yes | no | - |
| 27 | - | none | 230 / 0 | yes | standard (2 vs 18) | SS+pension $29K combined; has DB pension | no | no | - |
| 28 | - | none | 344 / 113 | yes | standard (11 vs 16) | SS est. $35K [placeholder] | no | no | - |
| 29 | 56 | none | 2,065 / 564 | no | itemized (45 vs 32) | SS est. $39K [placeholder] | no | yes | - |
| 30 | 69 | none | 276 / 0 | yes | standard (3 vs 36) | SS est. $7K [placeholder]; DB plan | no | no | - |
| 31 | 64 | none | 269 / 37 | no | standard (6 vs 34) | SS est. $43K [placeholder] | no | no | - |
| 32 | 54 | 21, 19 | 287 / 114 | yes | standard (14 vs 32) | SS est. $62K [placeholder] | no | yes | - |
| 33 | - | none | 745 / 60 | yes | standard (10 vs 16) | SS est. $4K [placeholder]; DB plan | yes | no | - |
| 34 | 40 | none | 114 / 47 | yes | standard (4 vs 32) | SS est. $22K [placeholder] | no | yes | - |
| 35 | 43 | 12, 15 | 573 / 321 | yes | standard (32 vs 32) | SS est. $91K [placeholder] | no | yes | - |
| 36 | - | none | 803 / 0 | no | standard (8 vs 18) | SS+pension $161K combined | no | no | - |
| 37 | 67 | none | 700 / 0 | yes | standard (8 vs 36) | SS est. $21K [placeholder]; DB plan | yes | yes | - |
| 38 | 72 | none | 918 / 0 | no | standard (13 vs 36) | SS est. $72K [placeholder] | yes | yes | - |
| 39 | - | 12 | 1,033 / 0 | yes | standard (12 vs 24) | SS est. $32K [placeholder]; DB plan | no | no | - |
| 40 | - | none | 287 / 0 | yes | standard (3 vs 18) | SS est. $30K [placeholder] | no | no | - |
| 41 | 60 | none | 573 / 0 | no | standard (6 vs 32) | SS+pension $81K combined; has DB pension | no | no | - |
| 42 | 39 | 4, 7, 10 | 1,721 / 1,147 | yes | itemized (56 vs 32) | SS est. $100K [placeholder] | no | yes | - |
| 43 | 60 | none | 2,639 / 0 | no | standard (31 vs 32) | SS est. $66K [placeholder] | yes | yes | local jurisdiction US-NY-NYC |
| 44 | 55 | none | 644 / 0 | no | standard (6 vs 32) | SS+pension none yet (unknown) combined; has DB pension | no | no | - |
| 45 | - | none | 409 / 452 | no | itemized (31 vs 16) | SS est. $50K [placeholder] | no | no | - |
| 46 | 53 | 22, 19 | 630 / 264 | yes | standard (17 vs 32) | SS+pension none yet (unknown) combined | no | no | local jurisdiction US-PA-PHILADELPHIA |
| 47 | - | none | 367 / 230 | no | standard (13 vs 16) | SS+pension none yet (unknown) combined | no | no | - |
| 48 | - | none | 302 / 70 | no | standard (6 vs 16) | SS est. $48K [placeholder] | no | no | - |
| 49 | - | none | 287 / 151 | yes | standard (12 vs 18) | SS est. $50K [placeholder] | no | yes | - |
| 50 | - | none | rents | no | standard (0 vs 18) | SS est. $4K [placeholder] | no | yes | - |
| 51 | - | none | 212 / 108 | yes | standard (6 vs 18) | SS est. $3K [placeholder] | no | no | - |
| 52 | - | 22 | 373 / 240 | yes | standard (13 vs 24) | SS est. $40K [placeholder] | no | no | - |
| 53 | 54 | none | 1,121 / 689 | yes | itemized (39 vs 32) | SS+pension none yet (unknown) combined | no | no | - |
| 54 | 76 | none | 1,457 / 470 | yes | itemized (39 vs 36) | SS est. $100K [placeholder] | yes | yes | - |

### Branch checklist
| Branch | Personas |
|---|---|
| Married joint (Table 2 spouse) | 1,2,3,5,6,7,9,10,11,13,14,15,16,18,19,20,21,22,24,26,29,30,31,32,34,35,37,38,41,42,43,44,46,53,54 |
| Single | 4,8,12,17,25,27,28,33,36,40,45,47,48,49,50,51 |
| Head of household | 23,39,52 |
| Married separate / surviving spouse / unmarried partner | NONE (not derivable from the survey: boundary tier) |
| Employee | 1,3,5,6,7,8,11,13,16,17,19,21,23,26,28,30,31,33,39,40,45,48,51,52 |
| Self-employed / business (Table 3 business fields) | 10,20,29,32,34,35,37,38,42,43,49,50,54 |
| Retired | 2,4,9,12,14,15,18,22,24,25,27,36,41,44,46,47,53 |
| Retired and under 65 (ACA/MAGI, 59.5 rules) | 24,41,44,46,47,53 |
| Part-time / unemployed | NONE (not derivable: boundary tier) |
| Age <50 | 1,5,11,16,17,21,23,34,35,42,45 |
| Age 50-59 (catch-up) | 3,7,8,13,20,28,29,32,39,44,46,48,52,53 |
| Age 60-64 | 6,19,24,26,33,41,43,47 |
| Age 65-72 (Medicare) | 2,10,12,18,22,27,30,31,37,40,49,50,51 |
| Age 73+ (required distributions) | 4,9,14,15,25,36,38,54 |
| Retires before 59.5 | 13 |
| Retires at 62 | 7,19 |
| Retires at 65-67 | 1,3,5,6,8,11,16,17,21,23,26,28,33,39,40,45,48,52 |
| Retires at 70+ | 10,20,29,30,32,34,35,37,38,42,43,49,50,51,54 |
| Dependants (Table 5) | 3,5,7,11,13,16,21,23,32,35,39,42,46,52 |
| Full-time student 19-23 | 3,7,13,32,46,52 |
| Child under 13 (dependent care) | 5,11,16,21,23,35,39,42 |
| Rental property | 10,26,33,37,38,43,54 |
| DB pension | 2,6,7,9,14,15,16,18,19,22,24,25,26,27,30,33,37,39,41,44 |
| Renter | 17,50 |
| Owns outright | 2,4,9,12,14,15,18,22,24,25,27,30,36,37,38,39,40,41,43,44 |
| Mortgage | 1,3,5,6,7,8,10,11,13,16,19,20,21,23,26,28,29,31,32,33,34,35,42,45,46,47,48,49,51,52,53,54 |
| Itemizer | 10,13,20,21,29,42,45,53,54 |
| Planned move (Table 8) | 6 |
| Local jurisdiction | 4,5,11,43,46 |
| Legacy / charity / QCD (Table 9) | 15 |
| Expected inheritance | 17 |
| State: no income tax | 3,15,20,22,23,33,36,40,44,48,52 |
| State: flat | 1,2,5,9,13,18,19,25,26,27,29,31,34,38,42,46,50,54 |
| State: progressive low | 8,14,17,24,37,41,45,49,53 |
| State: progressive high | 4,6,7,10,11,12,16,28,30,32,35,39,43,47,51 |
| State: capital-gains tax only (WA) | 21 |
| State with estate tax | 1,4,6,8,11,12,21,28,30,32,35,43,45,50,51 |
| State with inheritance tax | 5,7,8,29,46,47 |
| Wealth 100-300K | 2,3,5,8,14,16,17,19,23,25,27,29,31,33,34,39,46,47,49,51 |
| Wealth 300K-1M | 1,4,7,9,11,12,18,20,24,26,28,30,35,37,40,44,45,50,52,54 |
| Wealth 1M-5M | 6,10,13,15,21,22,32,36,38,41,42,43,48,53 |
| Risk vs current: less | 4,9,15,24,25,36,40,41,51 |
| Risk vs current: same | 1,2,3,5,6,7,8,10,11,12,13,14,16,17,18,19,20,21,22,26,27,28,29,30,31,32,33,34,35,37,38,39,42,43,44,45,46,47,48,49,52,53,54 |
| Risk vs current: more | 23,50 |

## 4. Assumptions, with source type and confidence

| # | Assumption | Source type | Confidence |
|---|---|---|---|
| 1 | Age, household type, work status, wealth, income, home value, mortgage, dependants flag, DB-plan flag, rental flag come from the survey (variables AGE, MARRIED, KIDS, OCCAT1, FIN, INCOME, WAGEINC, BUSSEFARMINC, HOUSES, MRTHEL, DBPLANT, ORESRE, SSRETINC) | SCF 2022 | medium (2022 survey, in 2025 dollars, converted to 2026 on 12 Nov; the public file masks extreme values, so several households share identical top values) |
| 2 | "Couple" = married joint. The extract lumps married and living-with-partner together | SCF limitation | low for the partner share |
| 3 | Single parent = unmarried with children in the household; filed as head of household | Rule | medium |
| 4 | Spouse age = head's age minus 2 | Rule | low |
| 5 | Child ages by a rule from the head's age (the survey has none) | Rule | low |
| 6 | Retirement age: workers under 50 retire at 67, aged 50-64 at 65, older workers at age+2, self-employed at 70 or later; retired aged 65+ retired at 65, younger at age-2. Overrides for variety: persona 13 at 59, 7 and 19 at 62 | Rule | low |
| 7 | Social Security: for retirees the survey's combined "Social Security + pensions" income is used as Social Security (split 60/40 between spouses; for retirees with a defined-benefit pension the benefit is also listed as unknown, and the pension stream must not be added on top); for workers 35% of each person's own earned income capped at $50K per person, claim age 67. Per-person caps raised several working couples' combined estimates against the earlier household-level rule (for example P11 from $50K to $86K) | Rule / placeholder | low |
| 8 | Income need: 75% of earned income (workers), 85% of observed income (retirees). Carried from the old set (upgrade 7 not adopted) | Placeholder | low |
| 9 | Withdrawal rate 4.0% for everyone; basis pre-tax. Carried from the old set (upgrade 7 not adopted) | Placeholder | low |
| 10 | Risk (12 Nov: now the direction `change_vs_current`, mapped from the old label: conservative to less, moderate to same, moderately aggressive to more, a team assumption): 9 conservative and 2 moderately aggressive of 54, matching the in-scope shares measured here (16.4% unwilling to take any risk, 2.9% willing to take above-average risk), assigned to the cells with the highest shares. The old set used 38%, which the handoff records as a figure for all households aged 35-80 | SCF + rule | medium |
| 11 | Liquidity need: 8% of wealth, purpose by age and home status, none for every third persona | Placeholder | low |
| 12 | State: SCF has none, so states are assigned by tax regime (no income tax, flat, progressive low, progressive high, capital-gains-only) in proportion to 2024 population, with Washington forced in among the first 24 and the remaining quota filled by P25-P54 (44 distinct states, 10 repeat). Regimes, estate-tax and inheritance-tax flags come from the tax team's `state_tax_profiles.csv` (mostly "verified_secondary"); local-tax states from their `local_income_taxes.csv` (only NY, OR, PA) | Tax-team data | low-medium, not independently verified by me |
| 13 | Deduction (rebuilt 12 Nov): estimated itemized total = mortgage interest (4% of balance) + the smaller of the 2026 SALT cap ($40,400 less 30% of earned income above $505,000, not below $10,000) and (property tax 1% of home value + estimated state income tax, where the state tax = the state's marginal rate at the household's income x 0.5 x (earned income - standard deduction), rates from the tax team's 2026 brackets); compared with the 2026 standard deduction ($16,100 / $32,200 / $24,150, loop-verified) plus the 65+ addition ($1,650 each, $2,050 if unmarried). Before 12 Nov the rule used the state's top rate and a $40,000 cap (see `../PERSONAS.md` section 12) | Placeholder rates + tax-team state rates | low |
| 14 | Overlays in Tables 8-9 (planned move to FL, local jurisdiction, legacy/charity/QCD, expected inheritance) | Synthetic | low; labelled synthetic |
| 15 | Other debts (gate 20) = installment loans + credit-card balances + other debts above $1,000 | SCF | medium |
| 16 | Contributions (Table 3): the six lines asked of everyone still working (traditional and Roth 401(k), traditional and Roth IRA, taxable savings, employer match) and, since 7 Nov, the SIMPLE IRA line are 0 and listed in `unknown_fields` (0 stands for unknown, not zero); the SEP or solo 401(k) line is listed for the 13 self-employed persons only; HSA, education 529 and non-deductible IRA are 0 and not listed. The new field `new_investment_from_income` (the part of income the client hands us to invest each year) is asked of everyone still working: amount null and listed as unknown, basis `fixed_dollars` (the documented default); for retirees it is `fixed_dollars` and 0 (not asked) | PARAMETERS.md default | basis: medium; amounts: unknown |
| 17 | Inflation is not a persona field (7 Nov change in the parameters file). It, expected returns and volatility, the longevity method and the fee schedule are backend assumptions set in the run. Each record carries one extra provenance entry (on `/retirement/income_need`, the figure inflation converts) that points to them and states that its dollars are survey dollars converted to 2026 dollars and treated as today's dollars. The entry's field pointer is my choice, because no field in the record fits | PARAMETERS.md | n/a |
| 18 | **Removed 15 Nov 2026 (schema 0.11.0): the field no longer exists.** Earlier text: life expectancy (new field, Table 11): current age + expectation of life e(x) at that age from NCHS United States Life Tables, 2024 (NVSR vol. 75 no. 5, 25 Aug 2026), Table 1, total population, rounded to 0.1 year. Combined-sex because sex is not collected; a whole-population period table, not adjusted for wealth or health, so probably low for these clients. Spouse uses the spouse's age | Research benchmark | medium |
| 19 | Placeholders needed to fill required fields: investment experience "intermediate"; largest tolerable loss mapped from the old five-level risk label (0.10 / 0.15 / 0.20 / 0.30 / 0.40); real income growth 0.0; spouse retires in the same year as the primary; dependants supported until age 22; liquidity-need years (education 2, medical 3, home repair 1, home purchase 2); health costs 0 (listed as unknown); guaranteed-income preference "none"; emergency reserve, cash for taxes and other assets 0 | Team assumption | low |
| 20 | Extension rules (section 1): target = 90% on the 4 structural traits; largest uncovered cells first; fine traits by similarity gain; retiree retirement age = age minus 2 under 65; workers 67+ claim at min(70, age); retirees under 62 have Social Security unknown; positive survey earnings required for workers | Rule | low (my design) |
| 21 | Four working personas have very low survey earnings (P30 $20K household, P33 $10K, P50 $10K, P51 $9K, in 2026 dollars), so the placeholder income-need rule (75% of earned income) gives needs of $7K-$15K a year. The survey cannot say whether they are part-time; the records say employee / self-employed. The need rule is the unadopted upgrade 7 | Rule / placeholder | low |
| 22 | Workplace plan features (added 7 Nov): `plan_features` is false for a person not covered by a workplace plan. For the 19 covered persons (all primaries: P01, P05, P06, P07, P08, P11, P13, P16, P17, P21, P23, P26, P28, P31, P39, P40, P45, P48, P52) both features are null and listed as unknown, because the survey cannot say what an employer's plan allows; their after-tax 401(k) contribution is 0 and also listed as unknown | PARAMETERS.md default | n/a (unknown) |
| 23 | SIMPLE IRA contribution (trigger widened 7 Nov to anyone still working): 0 for everyone, now listed as unknown for the 61 persons still working. Before 7 Nov it was not listed even for the self-employed | PARAMETERS.md default | n/a (unknown) |
| 24 | Local taxes (7 Nov): trigger list AL, CO, DE, IN, IA, KY, MD, MI, MO, NY, OH, OR, PA. `local_jurisdiction` is now listed as unknown for 10 records (P08, P13, P18, P24, P25, P29, P37, P54 as before, plus P26 and P34); the five placeholder localities are unchanged. `school_district` is null and listed as unknown for P05, P13, P34, P46, P54. `work_locality` is null and listed as unknown for the 19 working persons in P05, P08, P11, P13, P26, P29, P34, P37, P43, P54, assuming they work in their home state (no persona has other-state income) | PARAMETERS.md default | n/a (unknown) |
| 25 | Home sale (7 Nov): nobody plans to sell the home, so the four home-sale fields are null or empty and not listed as unknown | PARAMETERS.md default | n/a |
| 26 | Long-term-care insurance (trigger changed 7 Nov from age 50 and over to any age): the answer is unchanged for everyone (no policy, premium 0, not listed as unknown); it is an assumption, not data | Team assumption | low |
| 27 | Client's own inflation rate (7 Nov): null in every persona and not listed as unknown; the baseline inflation stays a backend assumption (row 17) | PARAMETERS.md default | n/a |

## 5. Fields left unknown (null) rather than zero

Each record lists 8 to 50 fields in `unknown_fields` (8 to 49 before the 34 couples gained the sole-beneficiary pointer on 15 Nov, latest; 8 to 47 before the update of 15 Nov, which added 79 pointers in 37 records; 8 to 43 before the update of 7 Nov, 15:32; a null or a placeholder listed there means unknown, never zero). Added on 7 Nov, see rows 22 to 24 of section 4: workplace-plan features and after-tax 401(k) contributions, the SIMPLE IRA line, school district, work locality, and local jurisdiction for P26 and P34. The common ones: business entity type and QBI eligibility (all self-employed); rental income amount; amount, sponsor type and tax treatment of the defined-benefit pension (all DB personas); Social Security for retirees with a pension (the survey figure mixes the two) and for retirees under 62; Social Security benefit at full retirement age (every person in a couple, Table 6); Medicare income lookbacks (age 63+); required distribution taken this year (73+); property tax, mortgage rate and payoff year; MAGI estimate for the under-65 retirees on the ACA marketplace; contributions by account and the new-investment-from-income amount for everyone still working; health costs; dependants' support cost; investment experience; largest tolerable loss.

## 6. Not covered by this set (boundary tier, synthetic later)

Married filing separately, surviving spouse, unmarried partner, nonresident or dual-status, military, blind, disabled, foreign income, business sale, equity compensation, part-time or unemployed. These cannot be read from the survey. Also not covered: the 9.7% of in-scope households that match no persona on all 4 structural traits (section 2). Cases added to the parameters on 7 Nov that no persona shows: planning to sell the home, giving an inflation rate of their own, a SIMPLE IRA or after-tax 401(k) contributions, and a workplace plan with known features.

## 7. Caveats

- Thin pools: 18 personas were chosen from only 3-4 survey households (P06, P08, P19, P20, P24, P25, P26, P27, P29, P30, P31, P34, P36, P40, P45, P46, P50, P54). 23 of the 30 new personas come from pools of fewer than 10 households. Persona 24 has a $12K home. Persona 10 has $3.6M of wealth and a $5.1M home (within its wealth tier but far above the median of its tier).
- Self-employed are now 13 of 54 personas (24%) against 13.9% of the frame, because the self-employed cells are many and individually small. That helps coverage and is not a claim about frequency.
- Upgrades 7 (need and withdrawal rate), 8 (CPI to 2026 dollars) and 9 (married vs partner, full SCF file) were not adopted; the old rules carry over, flagged.
- Several earned incomes (about $435K-$475K and above, in 2026 dollars) look like the survey's masked top values.
- The retiree "Social Security plus pension" figure is the survey's combined retirement-income variable (SSRETINC). I did not confirm from the codebook whether it includes withdrawals from retirement accounts; if it does, it overlaps with the portfolio's own withdrawals. A few retirees show very high figures (P25 $101K, P36 $154K).
- For people aged 65 and over who are still working (P10, P30, P31, P37, P38, P40, P49, P50, P51, P54), the Social Security estimate is the same placeholder rule (35% of own earned income, capped at $50K) and is weak.
- `flags.dependent_care` is true for personas with a child under 13 while the dependent-care expense amount is unknown (listed in `unknown_fields`).
- The expected-inheritance year (2036) on P17 and the move year (2028) on P06 are synthetic.
- Employer-match, phased-retirement and the other Table 3 yes/no questions are set to their defaults (false) for everyone still working; none is derived from the survey.
- The PS-example values (age 90, checkpoint ages) are not used anywhere: there is no plan-until age (removed on 15 Nov 2026) and reporting ages are empty in every record.
