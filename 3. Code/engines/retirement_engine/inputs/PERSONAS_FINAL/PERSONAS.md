# Personas: all 54, how they were made, and every assumption

Written 7 Nov 2026; section 11 (data alignment with the fixed asset and tax data) and the 11 Nov notes in section 5 were added on 11 Nov 2026; on 12 Nov the survey money in the records was converted to 2026 dollars, a plan-until age was added and the schema label became 0.5.0 (section 12). Tables 2 and 3 below were regenerated from the records on 12 Nov. This file collects in one place (1) the 54 personas, (2) the methods used to choose and build them, and (3) every assumption behind them. The persona tables (section 2) are generated from the saved records, so each number in them equals the value in the JSON files, with two exceptions that come from the build cards instead: the tax-regime label in Table 1 and the "real households behind it" column in Table 3. At 15:32 on 7 Nov ten fields were added to the records. Table 3's "Fields unknown" column was updated from the records (38 values); the other tables were not regenerated, because no value they show changed. The coverage numbers come from the survey calculations.

- **Records:** `personas/records/P01.json` to `P54.json` (one full record each), `all_personas.json` (the same 54 in one list). Full per-person detail is in those files; the tables below show the main values.
- **Schema:** version 0.12.0 (bumped from 0.11.0 on 15 Nov 2026, latest: `derived.funded_ratio` and `derived.funded_label` removed, section 15; 0.11.0 was bumped from 0.10.0 on 15 Nov 2026: `life_expectancy_age` removed, section 14; 0.10.0 was bumped from 0.9.0 on 15 Nov 2026: `retirement.horizon_age` removed, section 13; 0.9.0 was bumped from 0.8.0 on 15 Nov 2026, later still: `aotc_years_claimed`; 0.8.0 was bumped from 0.7.0 earlier that day: two disability fields; 0.7.0 was bumped from 0.6.0 earlier that day: tax-engine additions, section 14; 0.6.0 was bumped from 0.5.0 on 12 Nov 2026, later the same day, because the five-level risk label became the direction less / same / more; 0.5.0 was bumped from 0.4.0 on 12 Nov 2026 because the plan-until age became required; 0.4.0 was bumped from 0.3.0 at 16:01 on 7 Nov 2026) in `personas/PERSONA_SCHEMA.md`, with the questions in `personas/PARAMETERS.md`. The version label stayed 0.3.0 while the contents changed three times that morning and again at 15:31 (ten fields added; see section 6 of `PERSONA_SCHEMA.md`), which is why it was bumped; still check the save time. The 54 records were patched to that schema at 15:32, and their `schema_version` was changed to 0.4.0 at 16:01.
- **Companion files:** `personas/records/README.md` (the same method and assumptions in a shorter form, plus the generated branch checklist) and `personas/records/SUMMARY.md` (one line per person).
- **Status:** all 54 pass the JSON Schema. Every persona is synthetic: a real survey household's figures plus labelled assumptions, never a real person.

## 1. Summary

| Item | Value |
|---|---|
| Personas | 54 (P01-P24 first set; P25-P54 added to reach 90% coverage) |
| Source of households | Federal Reserve Survey of Consumer Finances (SCF) 2022, public summary extract |
| Frame ("realistic cases") | Households aged 35-80 with $100K-$5M of financial assets: 40.6M households, 30.9% of all 131.3M US households in the survey. The age and wealth range is our choice; the PS gives none |
| Coverage | **90.3%** of the frame have a persona with the same age band, household type, work status and wealth tier (90.1%-90.6% in each of the survey's five imputations). First 24 alone: 64.72% |
| Stricter coverage | 25.2% match on all 8 traits; the 90% applies to the four-trait match only (section 4) |
| Mix | 35 couples, 16 singles, 3 single parents; 24 employees, 13 self-employed, 17 retired |
| States | 44 distinct states across 54 personas (some repeat) |

## 2. The 54 personas

**How to read the tables.** P = primary person, S = spouse. Money is in $K (thousands of US dollars), 2026 dollars (survey figures converted on 12 Nov from the extract's 2025 dollars; section 12). "Group" is the persona's actual traits. "Set" 1 = first 24, 2 = added to reach 90%. Social Security amounts marked † are listed in the record's `unknown_fields`: for retirees with a pension the figure is the survey's Social Security + pension income combined and must not be added to the pension; for retirees under 62 the 0 stands for unknown. Earned income is split 65/35 between spouses when both work (the survey gives only the household total). Every persona has withdrawal start age = the primary's retirement age, withdrawal rate 4.0%, US citizen, lived in the state the whole year, no plan-until age (removed 15 Nov 2026), no reporting ages set, tax year 2026, valuation date 7 Nov 2026.

### Table 1. Who they are
| ID | Group (age band / household / work / wealth) | Age P / S | Employment P / S | Filing | State (tax regime) | Dependants (ages) | Home | Set |
|---|---|---|---|---|---|---|---|---|
| P01 | <50 / couple / employee / 300K-1M | 40 / 38 | employee / employee | married joint | IL (flat) | none | owns, mortgage | 1 |
| P02 | 65-72 / couple / retired / 100-300K | 70 / 68 | retired / retired | married joint | NC (flat) | none | owns, no mortgage | 1 |
| P03 | 50-59 / couple / employee / 100-300K | 52 / 50 | employee / employee | married joint | FL (no income tax) | 22 | owns, mortgage | 1 |
| P04 | 73+ / single / retired / 300K-1M | 78 | retired | single | OR (progressive, high) | none | owns, no mortgage | 1 |
| P05 | <50 / couple / employee / 100-300K | 46 / 44 | employee / employee | married joint | PA (flat) | 12 | owns, mortgage | 1 |
| P06 | 60-64 / couple / employee / 1M-5M | 63 / 61 | employee / employee | married joint | MA (progressive, high) | none | owns, mortgage | 1 |
| P07 | 50-59 / couple / employee / 300K-1M | 54 / 52 | employee / employee | married joint | NJ (progressive, high) | 22, 19, 16 | owns, mortgage | 1 |
| P08 | 50-59 / single / employee / 100-300K | 57 | employee | single | MD (progressive, low) | none | owns, mortgage | 1 |
| P09 | 73+ / couple / retired / 300K-1M | 76 / 74 | retired / retired | married joint | AZ (flat) | none | owns, no mortgage | 1 |
| P10 | 65-72 / couple / self-employed / 1M-5M | 67 / 65 | self-employed / employee | married joint | WI (progressive, high) | none | owns, mortgage | 1 |
| P11 | <50 / couple / employee / 300K-1M | 41 / 39 | employee / employee | married joint | NY (progressive, high) | 4, 7, 10, 13 | owns, mortgage | 1 |
| P12 | 65-72 / single / retired / 300K-1M | 70 | retired | single | MN (progressive, high) | none | owns, no mortgage | 1 |
| P13 | 50-59 / couple / employee / 1M-5M | 53 / 51 | employee / employee | married joint | OH (flat) | 22 | owns, mortgage | 1 |
| P14 | 73+ / couple / retired / 100-300K | 75 / 73 | retired / retired | married joint | SC (progressive, low) | none | owns, no mortgage | 1 |
| P15 | 73+ / couple / retired / 1M-5M | 73 / 71 | retired / retired | married joint | NH (no income tax) | none | owns, no mortgage | 1 |
| P16 | <50 / couple / employee / 100-300K | 40 / 38 | employee / employee | married joint | CA (progressive, high) | 4 | owns, mortgage | 1 |
| P17 | <50 / single / employee / 100-300K | 37 | employee | single | VA (progressive, low) | none | rents | 1 |
| P18 | 65-72 / couple / retired / 300K-1M | 70 / 68 | retired / retired | married joint | MI (flat) | none | owns, no mortgage | 1 |
| P19 | 60-64 / couple / employee / 100-300K | 61 / 59 | employee / employee | married joint | GA (flat) | none | owns, mortgage | 1 |
| P20 | 50-59 / couple / self-employed / 300K-1M | 59 / 57 | self-employed / employee | married joint | TN (no income tax) | none | owns, mortgage | 1 |
| P21 | <50 / couple / employee / 1M-5M | 41 / 39 | employee / employee | married joint | WA (capital-gains tax only) | 4 | owns, mortgage | 1 |
| P22 | 65-72 / couple / retired / 1M-5M | 68 / 66 | retired / retired | married joint | NV (no income tax) | none | owns, no mortgage | 1 |
| P23 | <50 / single parent / employee / 100-300K | 41 | employee | head of household | TX (no income tax) | 4, 7 | owns, mortgage | 1 |
| P24 | 60-64 / couple / retired / 300K-1M | 61 / 59 | retired / retired | married joint | MO (progressive, low) | none | owns, no mortgage | 1 |
| P25 | 73+ / single / retired / 100-300K | 80 | retired | single | IN (flat) | none | owns, no mortgage | 2 |
| P26 | 60-64 / couple / employee / 300K-1M | 64 / 62 | employee / employee | married joint | CO (flat) | none | owns, mortgage | 2 |
| P27 | 65-72 / single / retired / 100-300K | 71 | retired | single | LA (flat) | none | owns, no mortgage | 2 |
| P28 | 50-59 / single / employee / 300K-1M | 52 | employee | single | HI (progressive, high) | none | owns, mortgage | 2 |
| P29 | 50-59 / couple / self-employed / 100-300K | 58 / 56 | self-employed / employee | married joint | KY (flat) | none | owns, mortgage | 2 |
| P30 | 65-72 / couple / employee / 300K-1M | 71 / 69 | employee / employee | married joint | ME (progressive, high) | none | owns, no mortgage | 2 |
| P31 | 65-72 / couple / employee / 100-300K | 66 / 64 | employee / employee | married joint | UT (flat) | none | owns, mortgage | 2 |
| P32 | 50-59 / couple / self-employed / 1M-5M | 56 / 54 | self-employed / employee | married joint | DC (progressive, high) | 21, 19 | owns, mortgage | 2 |
| P33 | 60-64 / single / employee / 100-300K | 62 | employee | single | SD (no income tax) | none | owns, mortgage | 2 |
| P34 | <50 / couple / self-employed / 100-300K | 42 / 40 | self-employed / employee | married joint | IA (flat) | none | owns, mortgage | 2 |
| P35 | <50 / couple / self-employed / 300K-1M | 45 / 43 | self-employed / employee | married joint | VT (progressive, high) | 12, 15 | owns, mortgage | 2 |
| P36 | 73+ / single / retired / 1M-5M | 74 | retired | single | AK (no income tax) | none | owns, no mortgage | 2 |
| P37 | 65-72 / couple / self-employed / 300K-1M | 69 / 67 | self-employed / employee | married joint | AL (progressive, low) | none | owns, no mortgage | 2 |
| P38 | 73+ / couple / self-employed / 1M-5M | 74 / 72 | self-employed / employee | married joint | MS (flat) | none | owns, no mortgage | 2 |
| P39 | 50-59 / single parent / employee / 100-300K | 51 | employee | head of household | CA (progressive, high) | 12 | owns, no mortgage | 2 |
| P40 | 65-72 / single / employee / 300K-1M | 65 | employee | single | WY (no income tax) | none | owns, no mortgage | 2 |
| P41 | 60-64 / couple / retired / 1M-5M | 62 / 60 | retired / retired | married joint | OK (progressive, low) | none | owns, no mortgage | 2 |
| P42 | <50 / couple / self-employed / 1M-5M | 41 / 39 | self-employed / employee | married joint | ID (flat) | 4, 7, 10 | owns, mortgage | 2 |
| P43 | 60-64 / couple / self-employed / 1M-5M | 62 / 60 | self-employed / employee | married joint | NY (progressive, high) | none | owns, no mortgage | 2 |
| P44 | 50-59 / couple / retired / 300K-1M | 57 / 55 | retired / retired | married joint | TX (no income tax) | none | owns, no mortgage | 2 |
| P45 | <50 / single / employee / 300K-1M | 35 | employee | single | CT (progressive, low) | none | owns, mortgage | 2 |
| P46 | 50-59 / couple / retired / 100-300K | 55 / 53 | retired / retired | married joint | PA (flat) | 22, 19 | owns, mortgage | 2 |
| P47 | 60-64 / single / retired / 100-300K | 60 | retired | single | NJ (progressive, high) | none | owns, mortgage | 2 |
| P48 | 50-59 / single / employee / 1M-5M | 56 | employee | single | FL (no income tax) | none | owns, mortgage | 2 |
| P49 | 65-72 / single / self-employed / 100-300K | 69 | self-employed | single | AR (progressive, low) | none | owns, mortgage | 2 |
| P50 | 65-72 / single / self-employed / 300K-1M | 69 | self-employed | single | IL (flat) | none | rents | 2 |
| P51 | 65-72 / single / employee / 100-300K | 68 | employee | single | MA (progressive, high) | none | owns, mortgage | 2 |
| P52 | 50-59 / single parent / employee / 300K-1M | 55 | employee | head of household | TN (no income tax) | 22 | owns, mortgage | 2 |
| P53 | 50-59 / couple / retired / 1M-5M | 56 / 54 | retired / retired | married joint | KS (progressive, low) | none | owns, mortgage | 2 |
| P54 | 73+ / couple / self-employed / 300K-1M | 78 / 76 | self-employed / employee | married joint | OH (flat) | none | owns, mortgage | 2 |

### Table 2. Money
| ID | Investable wealth $K | Earned income $K P / S | Retirement age P / S | Income need $K (pre-tax) | Social Security $K at claim age P / S | Other income streams | Home value / mortgage $K | Other debts $K | Deduction |
|---|---|---|---|---|---|---|---|---|---|
| P01 | 489 | 103 / 56 | 67 / 65 | 120 | 36 @67 / 20 @67 | none | 725 / 277 | 69 | standard |
| P02 | 129 | 0 / 0 | 65 / 65 | 78 | 56† @65 / 37† @65 | pension | 459 / 0 | 26 | standard |
| P03 | 123 | 81 / 44 | 65 / 63 | 94 | 28 @67 / 15 @67 | none | 321 / 226 | 46 | standard |
| P04 | 560 | 0 | 65 | 44 | 52 @65 | none | 666 / 0 | 0 | standard |
| P05 | 169 | 85 / 46 | 67 / 65 | 99 | 30 @67 / 16 @67 | none | 436 / 204 | 4 | standard |
| P06 | 1,672 | 308 / 167 | 65 / 63 | 356 | 50 @67 / 50 @67 | pension | 918 / 170 | 19 | standard |
| P07 | 595 | 110 / 60 | 62 / 60 | 128 | 39 @67 / 21 @67 | pension | 378 / 38 | 103 | standard |
| P08 | 146 | 39 | 65 | 29 | 14 @67 | none | 82 / 35 | 9 | standard |
| P09 | 601 | 0 / 0 | 65 / 65 | 85 | 60† @65 / 40† @65 | pension | 1,033 / 0 | 0 | standard |
| P10 | 3,605 | 161 / 87 | 70 / 68 | 186 | 50 @67 / 30 @67 | rental | 5,128 / 28 | 0 | itemized |
| P11 | 477 | 197 / 107 | 67 / 65 | 227 | 50 @67 / 37 @67 | none | 717 / 339 | 6 | standard |
| P12 | 933 | 0 | 65 | 34 | 27 @65 | none | 527 / 0 | 0 | standard |
| P13 | 2,160 | 282 / 152 | 59 / 57 | 326 | 50 @67 / 50 @67 | none | 1,836 / 350 | 0 | itemized |
| P14 | 212 | 0 / 0 | 65 / 65 | 63 | 45† @65 / 29† @65 | pension | 207 / 0 | 0 | standard |
| P15 | 2,473 | 0 / 0 | 65 / 65 | 187 | 72† @65 / 48† @65 | pension | 659 / 0 | 0 | standard |
| P16 | 162 | 109 / 59 | 67 / 65 | 126 | 38 @67 / 21 @67 | pension | 459 / 112 | 17 | standard |
| P17 | 187 | 93 | 67 | 70 | 33 @67 | none | - | 0 | standard |
| P18 | 588 | 0 / 0 | 65 / 65 | 84 | 53† @65 / 36† @65 | pension | 402 / 0 | 0 | standard |
| P19 | 106 | 40 / 22 | 62 / 60 | 46 | 14 @67 / 8 @67 | pension | 402 / 103 | 51 | standard |
| P20 | 485 | 210 / 113 | 70 / 68 | 242 | 50 @67 / 40 @67 | none | 1,033 / 597 | 0 | itemized |
| P21 | 1,477 | 232 / 125 | 67 / 65 | 267 | 50 @67 / 44 @67 | none | 1,004 / 830 | 0 | itemized |
| P22 | 1,889 | 0 / 0 | 65 / 65 | 99 | 67† @65 / 44† @65 | pension | 430 / 0 | 0 | standard |
| P23 | 137 | 192 | 67 | 145 | 50 @67 | none | 562 / 448 | 86 | standard |
| P24 | 538 | 0 / 0 | 59 / 57 | 94 | 0† @67 / 0† @62 | pension | 12 / 0 | 1 | standard |
| P25 | 204 | 0 | 65 | 92 | 106† @65 | pension | 328 / 0 | 0 | standard |
| P26 | 636 | 217 / 117 | 65 / 63 | 252 | 50 @67 / 41 @67 | pension, rental | 573 / 319 | 0 | standard |
| P27 | 148 | 0 | 65 | 35 | 29† @65 | pension | 230 / 0 | 41 | standard |
| P28 | 351 | 100 | 65 | 74 | 35 @67 | none | 344 / 113 | 2 | standard |
| P29 | 109 | 72 / 39 | 70 / 68 | 84 | 25 @67 / 14 @67 | none | 2,065 / 564 | 0 | itemized |
| P30 | 434 | 13 / 7 | 73 / 71 | 15 | 5 @70 / 2 @69 | pension | 276 / 0 | 19 | standard |
| P31 | 116 | 80 / 43 | 68 / 66 | 92 | 28 @67 / 15 @67 | none | 269 / 37 | 0 | standard |
| P32 | 1,634 | 115 / 62 | 70 / 68 | 133 | 40 @67 / 22 @67 | none | 287 / 114 | 171 | standard |
| P33 | 169 | 10 | 65 | 8 | 4 @67 | pension, rental | 745 / 60 | 38 | standard |
| P34 | 234 | 40 / 22 | 70 / 68 | 46 | 14 @67 / 8 @67 | none | 114 / 47 | 2 | standard |
| P35 | 414 | 219 / 118 | 70 / 68 | 253 | 50 @67 / 41 @67 | none | 573 / 321 | 374 | standard |
| P36 | 3,113 | 0 | 65 | 323 | 161 @65 | none | 803 / 0 | 0 | standard |
| P37 | 636 | 39 / 21 | 72 / 70 | 45 | 14 @69 / 7 @67 | pension, rental | 700 / 0 | 2 | standard |
| P38 | 2,540 | 133 / 71 | 77 / 75 | 153 | 47 @70 / 25 @70 | rental | 918 / 0 | 0 | standard |
| P39 | 146 | 92 | 65 | 69 | 32 @67 | pension | 1,033 / 0 | 31 | standard |
| P40 | 745 | 86 | 67 | 64 | 30 @67 | none | 287 / 0 | 4 | standard |
| P41 | 2,673 | 0 / 0 | 60 / 58 | 150 | 49† @62 / 32† @62 | pension | 573 / 0 | 0 | standard |
| P42 | 1,603 | 436 / 235 | 70 / 68 | 503 | 50 @67 / 50 @67 | none | 1,721 / 1,147 | 257 | itemized |
| P43 | 3,285 | 122 / 65 | 70 / 68 | 140 | 43 @67 / 23 @67 | rental | 2,639 / 0 | 0 | standard |
| P44 | 492 | 0 / 0 | 55 / 53 | 79 | 0† @67 / 0† @62 | pension | 644 / 0 | 0 | standard |
| P45 | 730 | 285 | 67 | 214 | 50 @67 | none | 409 / 452 | 0 | itemized |
| P46 | 188 | 0 / 0 | 53 / 51 | 190 | 0† @67 / 0† @62 | none | 630 / 264 | 3 | standard |
| P47 | 160 | 0 | 58 | 64 | 0† @67 | none | 367 / 230 | 0 | standard |
| P48 | 1,532 | 136 | 65 | 103 | 48 @67 | none | 302 / 70 | 0 | standard |
| P49 | 130 | 155 | 72 | 116 | 50 @69 | none | 287 / 151 | 108 | standard |
| P50 | 479 | 10 | 72 | 8 | 4 @69 | none | - | 0 | standard |
| P51 | 190 | 9 | 70 | 7 | 3 @68 | none | 212 / 108 | 5 | standard |
| P52 | 617 | 115 | 65 | 87 | 40 @67 | none | 373 / 240 | 47 | standard |
| P53 | 2,358 | 0 / 0 | 54 / 52 | 485 | 0† @67 / 0† @62 | none | 1,121 / 689 | 328 | itemized |
| P54 | 570 | 289 / 156 | 81 / 79 | 334 | 50 @70 / 50 @70 | rental | 1,457 / 470 | 6 | itemized |

### Table 3. Risk, liquidity and extras (the life expectancy column was removed on 15 Nov 2026)
| ID | Risk direction vs the current investment (largest tolerable loss) | Liquidity need | Local tax | Planned move / legacy / inheritance | Fields unknown | Real households behind it |
|---|---|---|---|---|---|---|
| P01 | same (0.20) | none | - | - | 33 | 6 |
| P02 | same (0.20) | $10K medical in 3 yr | - | - | 22 | 7 |
| P03 | same (0.20) | $10K education in 2 yr | - | - | 34 | 13 |
| P04 | less (0.10) | none | US-OR-MULTNOMAH | - | 9 | 8 |
| P05 | same (0.20) | $14K home repair in 1 yr | US-PA-PHILADELPHIA | - | 40 | 32 |
| P06 | same (0.20) | $134K home repair in 1 yr | - | retire to FL in 2028 (move) | 43 | 4 |
| P07 | same (0.20) | none | - | - | 47 | 13 |
| P08 | same (0.20) | $12K home repair in 1 yr | - | - | 23 | 3 |
| P09 | less (0.10) | $48K medical in 3 yr | - | - | 23 | 10 |
| P10 | same (0.20) | none | - | - | 42 | 11 |
| P11 | same (0.20) | $38K home repair in 1 yr | US-NY-NYC | - | 42 | 49 |
| P12 | same (0.20) | $75K medical in 3 yr | - | - | 8 | 9 |
| P13 | same (0.20) | none | - | - | 40 | 22 |
| P14 | same (0.20) | $17K medical in 3 yr | - | - | 23 | 8 |
| P15 | less (0.10) | $198K medical in 3 yr | - | legacy goal $500K, charity $10K/yr, QCD interest, will and trust | 23 | 8 |
| P16 | same (0.20) | none | - | - | 43 | 30 |
| P17 | same (0.20) | $15K home purchase in 2 yr | - | expects inheritance $100K in 2036 | 17 | 10 |
| P18 | same (0.20) | $47K medical in 3 yr | - | - | 22 | 9 |
| P19 | same (0.20) | none | - | - | 38 | 4 |
| P20 | same (0.20) | $39K home repair in 1 yr | - | - | 38 | 4 |
| P21 | same (0.20) | $118K home repair in 1 yr | - | - | 36 | 23 |
| P22 | same (0.20) | none | - | - | 21 | 11 |
| P23 | more (0.30) | $11K home repair in 1 yr | - | - | 24 | 5 |
| P24 | less (0.10) | $43K home repair in 1 yr | - | - | 22 | 3 |
| P25 | less (0.10) | none | - | - | 17 | 3 |
| P26 | same (0.20) | $51K home repair in 1 yr | - | - | 48 | 4 |
| P27 | same (0.20) | $12K medical in 3 yr | - | - | 16 | 4 |
| P28 | same (0.20) | none | - | - | 21 | 7 |
| P29 | same (0.20) | $9K home repair in 1 yr | - | - | 41 | 3 |
| P30 | same (0.20) | $35K medical in 3 yr | - | - | 38 | 3 |
| P31 | same (0.20) | none | - | - | 36 | 3 |
| P32 | same (0.20) | $131K education in 2 yr | - | - | 42 | 8 |
| P33 | same (0.20) | $14K home repair in 1 yr | - | - | 27 | 11 (whole cell) |
| P34 | same (0.20) | none | - | - | 41 | 3 |
| P35 | same (0.20) | $33K education in 2 yr | - | - | 42 | 11 |
| P36 | less (0.10) | $249K medical in 3 yr | - | - | 9 | 4 |
| P37 | same (0.20) | none | - | - | 50 | 20 (whole cell) |
| P38 | same (0.20) | $203K medical in 3 yr | - | - | 41 | 22 (whole cell) |
| P39 | same (0.20) | $12K home repair in 1 yr | - | - | 28 | 8 (whole cell) |
| P40 | less (0.10) | none | - | - | 21 | 3 |
| P41 | less (0.10) | $214K home repair in 1 yr | - | - | 20 | 7 |
| P42 | same (0.20) | $128K home repair in 1 yr | - | - | 43 | 11 |
| P43 | same (0.20) | none | US-NY-NYC | - | 41 | 7 |
| P44 | same (0.20) | $39K home repair in 1 yr | - | - | 20 | 11 (whole cell) |
| P45 | same (0.20) | $58K home repair in 1 yr | - | - | 19 | 4 |
| P46 | same (0.20) | none | US-PA-PHILADELPHIA | - | 21 | 3 |
| P47 | same (0.20) | $13K home repair in 1 yr | - | - | 10 | 8 (whole cell) |
| P48 | same (0.20) | $123K home repair in 1 yr | - | - | 20 | 9 (whole cell) |
| P49 | same (0.20) | none | - | - | 26 | 7 (whole cell) |
| P50 | more (0.30) | $38K medical in 3 yr | - | - | 23 | 4 |
| P51 | less (0.10) | $15K medical in 3 yr | - | - | 20 | 7 (whole cell) |
| P52 | same (0.20) | none | - | - | 23 | 7 (whole cell) |
| P53 | same (0.20) | $189K home repair in 1 yr | - | - | 17 | 12 (whole cell) |
| P54 | same (0.20) | $46K medical in 3 yr | - | - | 49 | 3 |

### Table 4. Branches covered
| Branch | Personas |
|---|---|
| Married joint (spouse record) | P01, P02, P03, P05, P06, P07, P09, P10, P11, P13, P14, P15, P16, P18, P19, P20, P21, P22, P24, P26, P29, P30, P31, P32, P34, P35, P37, P38, P41, P42, P43, P44, P46, P53, P54 |
| Single | P04, P08, P12, P17, P25, P27, P28, P33, P36, P40, P45, P47, P48, P49, P50, P51 |
| Head of household (single parent) | P23, P39, P52 |
| Employee (primary) | P01, P03, P05, P06, P07, P08, P11, P13, P16, P17, P19, P21, P23, P26, P28, P30, P31, P33, P39, P40, P45, P48, P51, P52 |
| Self-employed (primary) | P10, P20, P29, P32, P34, P35, P37, P38, P42, P43, P49, P50, P54 |
| Retired (primary) | P02, P04, P09, P12, P14, P15, P18, P22, P24, P25, P27, P36, P41, P44, P46, P47, P53 |
| Retired and under 65 | P24, P41, P44, P46, P47, P53 |
| Still working at 65 or older | P10, P30, P31, P37, P38, P40, P49, P50, P51, P54 |
| Age under 50 | P01, P05, P11, P16, P17, P21, P23, P34, P35, P42, P45 |
| Age 50-59 | P03, P07, P08, P13, P20, P28, P29, P32, P39, P44, P46, P48, P52, P53 |
| Age 60-64 | P06, P19, P24, P26, P33, P41, P43, P47 |
| Age 65-72 | P02, P10, P12, P18, P22, P27, P30, P31, P37, P40, P49, P50, P51 |
| Age 73 and over | P04, P09, P14, P15, P25, P36, P38, P54 |
| Wealth $100-300K | P02, P03, P05, P08, P14, P16, P17, P19, P23, P25, P27, P29, P31, P33, P34, P39, P46, P47, P49, P51 |
| Wealth $300K-1M | P01, P04, P07, P09, P11, P12, P18, P20, P24, P26, P28, P30, P35, P37, P40, P44, P45, P50, P52, P54 |
| Wealth $1M-5M | P06, P10, P13, P15, P21, P22, P32, P36, P38, P41, P42, P43, P48, P53 |
| Dependants | P03, P05, P07, P11, P13, P16, P21, P23, P32, P35, P39, P42, P46, P52 |
| Child under 13 (dependent-care expense unknown) | P05, P11, P16, P21, P23, P35, P39, P42 |
| Pension stream | P02, P06, P07, P09, P14, P15, P16, P18, P19, P22, P24, P25, P26, P27, P30, P33, P37, P39, P41, P44 |
| Rental stream | P10, P26, P33, P37, P38, P43, P54 |
| Renter | P17, P50 |
| Owns outright | P02, P04, P09, P12, P14, P15, P18, P22, P24, P25, P27, P30, P36, P37, P38, P39, P40, P41, P43, P44 |
| Mortgage | P01, P03, P05, P06, P07, P08, P10, P11, P13, P16, P19, P20, P21, P23, P26, P28, P29, P31, P32, P33, P34, P35, P42, P45, P46, P47, P48, P49, P51, P52, P53, P54 |
| Itemizes | P06, P10, P11, P13, P20, P21, P29, P42, P43, P45, P53, P54 |
| Retires before 60 | P13 |
| Planned move / legacy / expected inheritance | P06, P15, P17 |
| Local income tax named | P04, P05, P11, P43, P46 |
| Risk direction: less than the current investment | P04, P09, P15, P24, P25, P36, P40, P41, P51 |
| Risk direction: more than the current investment | P23, P50 |
| Not covered (cannot be read from the survey) | married filing separately, surviving spouse, unmarried partner, part-time, unemployed, military, blind, disabled |

## 3. Methods

### 3.1 Data and frame
- **Survey:** SCF 2022 summary extract (`SCFP2022.csv`, 22,975 rows = 4,595 households x 5 imputations; the weight column sums to 131.3M households). Variables used: AGE, MARRIED, KIDS, OCCAT1, FIN, INCOME, WAGEINC, BUSSEFARMINC, SSRETINC, HOUSECL, HOUSES, MRTHEL, DBPLANT, ORESRE, DCPLANCJ, NOFINRISK, YESFINRISK, INSTALL, CCBAL, ODEBT, plus the household and imputation identifiers.
- **Frame:** age 35-80 and financial assets (FIN) of $100K-$5M.
- **Survey limits:** no state variable; MARRIED lumps married with living-with-partner; SSRETINC is Social Security plus pension and retirement income combined; some public values are masked or top-coded (several households share identical top values).
- **Other inputs:** the tax team's `state_tax_profiles.csv` (tax regime, estate and inheritance tax flags; mostly "verified_secondary") and `local_income_taxes.csv`; Census Bureau 2024 state population estimates (for state weights); the IRS 2026 standard deduction release.

### 3.2 History: the first cut and why it was replaced
The first cut used 5 life stages x couple/single x 3 wealth tiers, one real household per cell: 17 personas for about 81% and 22 for about 92%. That 92% was a loose, cell-level figure. Re-measured with tax-law age bands (<50, 50-59, 60-64, 65-72, 73+), the same 22 reach 83.5% on age band + household + wealth tier and 59.8% once work status is added. Its cells also did not separate single parents from other singles, or self-employed households from employees. The set was rebuilt in two steps.

### 3.3 Step 1: the first 24 (P01-P24), similarity selection
1. **Eight tax-relevant traits per household:** age band (cut at tax-law ages), household type (couple / single / single parent), work status (employee / self-employed / not working), wealth tier ($100-300K, $300K-1M, $1M-5M), home (rent / own outright / mortgage), dependants, rental property, defined-benefit pension.
2. **Similarity** between a client and a persona = the weighted share of the 8 traits that match. The first four traits count 2, the other four 1. The weights are a judgement, not data.
3. **Each persona type must be backed by at least 3 real survey households.**
4. **Greedy selection:** repeatedly add the type that most raises the average similarity of all clients to their nearest persona. 22 picks, then two groups forced in because they open tax branches nothing else opens: single parents (4.4% of clients; P23) and retired aged 60-64 (P24).
5. **Weight sensitivity:** with equal weights the method picks a different set (13 of 24 shared). Scored with equal weights, the final set gets 83.9% average similarity against 84.6% for the set optimised for equal weights, and 64.7% against 60.2% on the four structural traits. Which personas are picked depends on the weights; the coverage scores barely do.

### 3.4 Step 2: extension to 90% (P25-P54)
- **Target:** 90% of the frame has a persona on the four "structural" traits (age band, household type, work status, wealth tier). 120 such cells occur in the data; 83 have at least 3 survey households and carry 97.7% of the frame. The first 24 occupy 22 cells and cover 64.72%.
- **Method:** keep P01-P24 and add the largest uncovered cells, biggest first, until the target is met. 30 cells were added (Table 5). Coverage is 90.35% overall and 90.11%-90.61% in each of the five imputations (that spread is imputation uncertainty only, the one variation the summary extract lets us measure; full sampling error was not computed).
- **Why keep the first 24:** starting from scratch with this single goal would have needed 52 personas, so keeping the 24 already reviewed costs 2.
- **Other four traits for each new cell:** the combination of home, dependants, rental and pension with at least 3 households that adds the most similarity (the step 1 rule); no dependants at ages 65+ unless the household is a single parent. For 9 new personas no combination has 3 households, so the household is drawn from the whole cell and keeps its own traits (P33, P39, P44, P47, P48, P49, P51, P52, P53). P37 and P38 also use the whole cell, because the earnings rule below left their combination with fewer than 3 households.

### Table 5. The 30 added cells, in the order they were added
| ID | Cell added (age band / household / work / wealth) | Share of frame | Survey households in cell | Cumulative coverage | Fine traits taken from |
|---|---|---|---|---|---|
| P25 | 73+ / single / retired / 100-300K | 1.98% | 18 | 66.70% | a combination backed by 3+ households |
| P26 | 60-64 / couple / employee / 300K-1M | 1.93% | 31 | 68.62% | a combination backed by 3+ households |
| P27 | 65-72 / single / retired / 100-300K | 1.45% | 15 | 70.08% | a combination backed by 3+ households |
| P28 | 50-59 / single / employee / 300K-1M | 1.39% | 19 | 71.47% | a combination backed by 3+ households |
| P29 | 50-59 / couple / self-employed / 100-300K | 1.17% | 23 | 72.64% | a combination backed by 3+ households |
| P30 | 65-72 / couple / employee / 300K-1M | 1.07% | 15 | 73.71% | a combination backed by 3+ households |
| P31 | 65-72 / couple / employee / 100-300K | 1.04% | 16 | 74.75% | a combination backed by 3+ households |
| P32 | 50-59 / couple / self-employed / 1M-5M | 0.96% | 56 | 75.71% | a combination backed by 3+ households |
| P33 | 60-64 / single / employee / 100-300K | 0.95% | 11 | 76.66% | whole cell |
| P34 | <50 / couple / self-employed / 100-300K | 0.88% | 20 | 77.54% | a combination backed by 3+ households |
| P35 | <50 / couple / self-employed / 300K-1M | 0.88% | 27 | 78.41% | a combination backed by 3+ households |
| P36 | 73+ / single / retired / 1M-5M | 0.82% | 16 | 79.24% | a combination backed by 3+ households |
| P37 | 65-72 / couple / self-employed / 300K-1M | 0.79% | 21 | 80.03% | whole cell |
| P38 | 73+ / couple / self-employed / 1M-5M | 0.78% | 25 | 80.80% | whole cell |
| P39 | 50-59 / single parent / employee / 100-300K | 0.76% | 8 | 81.56% | whole cell |
| P40 | 65-72 / single / employee / 300K-1M | 0.74% | 12 | 82.31% | a combination backed by 3+ households |
| P41 | 60-64 / couple / retired / 1M-5M | 0.73% | 20 | 83.03% | a combination backed by 3+ households |
| P42 | <50 / couple / self-employed / 1M-5M | 0.68% | 39 | 83.71% | a combination backed by 3+ households |
| P43 | 60-64 / couple / self-employed / 1M-5M | 0.67% | 39 | 84.39% | a combination backed by 3+ households |
| P44 | 50-59 / couple / retired / 300K-1M | 0.64% | 11 | 85.03% | whole cell |
| P45 | <50 / single / employee / 300K-1M | 0.60% | 13 | 85.62% | a combination backed by 3+ households |
| P46 | 50-59 / couple / retired / 100-300K | 0.58% | 8 | 86.21% | a combination backed by 3+ households |
| P47 | 60-64 / single / retired / 100-300K | 0.57% | 8 | 86.78% | whole cell |
| P48 | 50-59 / single / employee / 1M-5M | 0.57% | 9 | 87.35% | whole cell |
| P49 | 65-72 / single / self-employed / 100-300K | 0.55% | 7 | 87.90% | whole cell |
| P50 | 65-72 / single / self-employed / 300K-1M | 0.53% | 8 | 88.43% | a combination backed by 3+ households |
| P51 | 65-72 / single / employee / 100-300K | 0.52% | 7 | 88.95% | whole cell |
| P52 | 50-59 / single parent / employee / 300K-1M | 0.48% | 7 | 89.42% | whole cell |
| P53 | 50-59 / couple / retired / 1M-5M | 0.46% | 12 | 89.89% | whole cell |
| P54 | 73+ / couple / self-employed / 300K-1M | 0.46% | 11 | 90.35% | a combination backed by 3+ households |

### 3.5 Choosing the real household behind each persona
Each persona is a real survey household: the weighted medoid of its type, meaning the household with the smallest weighted sum of distances to the other households of the type. Distance is Euclidean on four standardised measures: age, log income (income floored at $1,000), log financial assets, and log home value (renters count as 0; value floored at $20,000). Only the first survey imputation is used when it holds at least 3 households of the type, otherwise all five. For working personas (step 2 only), households with zero or negative earned income are left out of the pool, which changed the pools of P37, P38 and P43, one household each. The number of real households behind each persona is the last column of Table 3.

### 3.6 From household to record
The record is built from the household's survey figures and the rules in section 5. Every field of the schema is present in every record. A field that was not asked holds its documented default or null, and a value that is null or only a placeholder is listed in the record's `unknown_fields` and never treated as zero. Each record also carries provenance entries (source type and confidence) for the PS's persona items: income need, withdrawal rate, tax profile, state, other income, risk (old label; now the direction and the loss limit) and liquidity need, plus wealth, earnings, employment, date of birth, filing status, Social Security, spouse, dependants, retirement age and the defaults. Inflation is not a persona field (7 Nov change in the parameters file); each record points to the backend assumptions through a note on `/retirement/income_need`.

### 3.7 States
The survey has no state, so states are assigned by tax regime. Regimes in proportion to 2024 population for 54 personas:

| Tax regime | Personas | Population-share target for 54 |
|---|---|---|
| no income tax | 11 | 10.9 |
| flat | 18 | 17.7 |
| progressive, low | 9 | 8.9 |
| progressive, high | 15 | 15.3 |
| capital-gains tax only | 1 | 1.3 |

P01-P24 got their states first (Washington forced in as the only capital-gains-only state). P25-P54 were assigned afterwards: each takes the regime with the largest remaining shortfall against the target and, within it, the least-used and most populous state. 44 distinct states appear; IL, FL, PA, MA, NJ, NY, OH, CA, TN and TX repeat. The regime and the estate and inheritance tax flags come from the tax team's file.

### 3.8 Risk tolerance (the old five-level label) and its 12 Nov mapping
**12 Nov:** the five-level label was replaced in `PARAMETERS.md` by a direction relative to the current investment (less, the same or more risk than the CI) plus a required largest tolerable loss. The personas' direction is mapped from the old label: conservative to `less` (9 personas), moderate to `same` (43), moderately aggressive to `more` (2). **This mapping is a team assumption, low confidence:** the survey asked about absolute willingness to take risk, not about change from current holdings, so no survey share exists for the new answer. It is meant to be revisited once the CIs exist. The 54 records were patched to schema 0.6.0 the same day (section 12.8). The text below describes how the old label was assigned.

Targets match the in-scope survey: about 16.4% unwilling to take any risk (NOFINRISK) and about 2.9% willing to take above-average risk (YESFINRISK). For 54 personas that is 9 conservative (P04, P09, P15, P24, P25, P36, P40, P41, P51) and 2 moderately aggressive (P23, P50); the rest are moderate. Conservative goes to the personas whose cell (age band x household x work) has the highest survey share of the first answer, moderately aggressive to the highest share of the second. The survey cannot separate "moderately conservative" or "aggressive", so those levels are not used. The earlier 22-persona first cut used a 38% conservative share; the handoff records that as the figure for all households aged 35-80, not for this frame.

### 3.9 Overlays (synthetic facts added to open tax branches)
Added to P01-P24 only, except local jurisdictions: P06 moves from MA to FL in 2028, when they retire (planned move); P15 has an essential legacy goal of $500K, $10K a year of charity, QCD interest, a will and a trust; P17 expects a $100K inheritance in 2036. Local jurisdictions come from the tax team's local-tax file (NY, OR and PA only): P04 US-OR-MULTNOMAH; P05 US-PA-PHILADELPHIA; P11 US-NY-NYC; P43 US-NY-NYC; P46 US-PA-PHILADELPHIA. All are labelled synthetic.

### 3.10 Validation
1. **Schema:** each record is checked against the JSON Schema (draft 2020-12) embedded in `PERSONA_SCHEMA.md` with Python `jsonschema`. All 54 pass. Bad test records (inflation added back, missing life expectancy, missing new-investment field, bad enum, negative amount, head of household with a spouse, itemized deduction with no total) are rejected, and every record has the same field shape.
2. **Section 4 rules coded:** withdrawal start not before retirement age; no earnings, contributions or new investment once retired; working people retire after their current age; retired people have a retirement age at or below their current age; separation age not above current age; supported-until age not below the dependant's age; liquidity needs not above wealth; every `unknown_fields` pointer resolves; provenance for each of the seven persona items; no plan-until age (removed 15 Nov 2026) and reporting ages empty. Not coded: the Social Security and other-income start-age consistency rules.
3. **Regression:** after P25-P54 were added, P01-P24 were compared with the saved earlier build: identical except two Social Security provenance notes on P24, which wrongly said a survey figure was used (no values changed).
4. **Not checked** against the old `personas/schema/persona.schema.json` (version 0.1.0). (Written before that file was synced; it was synced to 0.4.0 later on 7 Nov and a test now validates all 54 records against it.)
5. **Update of 7 Nov, 15:32 (ten new fields):** the records were patched by script, not rebuilt. Removing the new fields and the added `unknown_fields` pointers from each record gives the earlier file byte for byte (compared with a backup). All 54 pass the schema as saved at 15:31. Fifteen bad test records are rejected (each new field missing, wrong types, an extra key in `plan_features`, a client inflation rate above 1 or given as text, a negative after-tax contribution, a home period without an end, a bad date) and four legal edge values are accepted. The new rules in `PERSONA_SCHEMA.md` section 4 (plan features, after-tax contributions, home-sale fields, client inflation rate) were checked on all 54. These checks ran in a throwaway script that is not saved in the project.

### 3.11 How coverage was measured
A client is covered when some persona has the same value on every trait counted (or on at least k of them where stated). Shares use the survey weights over the frame. The four-trait figure was also computed separately for each of the five survey imputations.

## 4. Coverage results

| Traits that must match | First 24 | All 54 |
|---|---|---|
| Age band + household type | 94.1% | 98.7% |
| Age band + household type + wealth tier | 83.6% | 96.0% |
| Age band + household type + work status (tax-law traits, no wealth) | 78.5% | 94.3% |
| **Age band + household + work + wealth tier (the four structural traits)** | **64.7%** | **90.3%** |
| At least 3 of those 4 | 95.9% | 99.8% |
| The four structural traits + home status | 46.0% | 62.1% |
| All 8 traits | 18.7% | 25.2% |

**Groups still below 90% (four-trait match within each group):**

| Group | Share of frame | Covered |
|---|---|---|
| Employees / retirees / self-employed | 55.7% / 30.4% / 13.9% | 95.4% / 88.7% / 73.8% |
| Couples / singles / single parents | 73.8% / 21.7% / 4.4% | 96.1% / 77.9% / 54.9% |
| Age <50 / 50-59 / 60-64 / 65-72 / 73+ | 27.3% / 25.0% / 13.2% / 19.3% / 15.1% | 94.1% / 95.9% / 79.8% / 87.9% / 86.9% |
| Wealth $100-300K / $300K-1M / $1M-5M | 38.4% / 38.8% / 22.8% | 91.1% / 91.6% / 87.0% |

The 9.7% not covered is spread thin: the largest missing group is 0.44% of the frame (65-72 self-employed couples with $100-300K). Coverage is a similarity measure on traits we chose, not a test that outcomes would be the same.

## 5. Assumptions and rules

Source types use the schema's list (`research_benchmark`, `public_proxy`, `derived`, `team_assumption`, `synthetic`) where one applies; "documented default" means the default written in `PARAMETERS.md`. "Placeholder" means a value needed to fill a required field that no one has decided; it is flagged in the record.

| #   | Topic                                                                            | Rule or value                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | Source type                   | Confidence                                                                                  |
| --- | -------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------- | ------------------------------------------------------------------------------------------- |
| 1   | Survey base                                                                      | Age, household type, work status, wealth, income, home value, mortgage, children flag, pension flag, rental flag and defined-contribution coverage come from the SCF 2022 household nearest its type's centre                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | public_proxy                  | medium (2022 survey, in the extract's 2025 dollars and converted on 12 Nov; some top-coded) |
| 2   | Dollars and ages                                                                 | **Corrected 12 Nov.** The extract file is in 2025 dollars (checked, section 12), not 2022 dollars as this row said before. Survey money was converted to 2026 dollars with CPI-U (factor 1.04836, section 12) and is treated as today's dollars; 2022 survey ages are used as 2026 ages                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | team_assumption               | low                                                                                         |
| 3   | Frame                                                                            | Age 35-80, financial assets $100K-$5M                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | team_assumption               | low (our choice; the PS gives no range)                                                     |
| 4   | Couple                                                                           | Couple = married joint, because the survey lumps married and partnered households                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | derived                       | low for the partner share                                                                   |
| 5   | Single parent                                                                    | Unmarried with children in the household = head of household                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | derived                       | medium                                                                                      |
| 6   | Work status                                                                      | Survey occupation class: employee, self-employed, not working (shown as retired). Part-time and unemployed cannot be derived                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | derived                       | medium                                                                                      |
| 7   | Date of birth                                                                    | 2026 minus survey age, 15 March (made up to match the age)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | synthetic                     | low                                                                                         |
| 8   | Spouse                                                                           | Primary's age minus 2; employee when the household works, retired when the primary is retired; a working spouse retires in the same calendar year as the primary (or the year after the current age if later); a retired spouse has retirement age 65 if aged 65+, else age - 2                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | synthetic                     | low                                                                                         |
| 9   | Earnings                                                                         | Wages plus business and farm income, household total; split 65/35 between spouses when both work; 0 when retired; working personas in step 2 need positive earnings                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 | public_proxy / synthetic      | medium (total) / low (split)                                                                |
| 10  | Retirement age                                                                   | Working: under 50 retire at 67, aged 50-64 at 65, aged 65+ at age + 2; self-employed at 70 or later (age + 3 from age 68). Retired: aged 65+ at 65, younger at age - 2. Overrides in P01-P24 for tax variety: P13 at 59, P07 at 62, P19 at 62. Rule for retirees under 65 was floored at 55 in the first build; the floor is now 18, which gives identical results for ages 57 and up                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | team_assumption               | low                                                                                         |
| 11  | Withdrawals                                                                      | Start age = primary's retirement age; rate 4.0% for every persona (first-year share of investable wealth); not decided                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | team_assumption               | low (placeholder)                                                                           |
| 12  | Income need                                                                      | Pre-tax basis. Workers: 75% of household earned income. Retirees: 85% of the household's survey income. The rule gives very small needs for four low-earning workers (P30, P33, P50, P51: $7K-$15K a year, 2026 dollars)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | team_assumption               | low (placeholder)                                                                           |
| 13  | Social Security, workers                                                         | 35% of each person's own earned income, capped at $50K per person, claim age 67 (min(70, age) for workers aged 67+)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 | team_assumption               | low (weak for workers aged 65+: P10, P30, P31, P37, P38, P40, P49, P50, P51, P54)           |
| 14  | Social Security, retirees                                                        | Survey Social Security + pension income, split 60/40 between spouses, claim age = retirement age but at least 62 (when the amount is unknown, the primary's claim age is a placeholder 67 and the spouse's is retirement age but at least 62, as in Table 2 for P24, P44, P46, P47 and P53). For retirees with a pension the amount is also listed as unknown and the pension stream must not be added on top. For retirees under 62 the amount is unknown (0). It is not confirmed whether the survey variable includes withdrawals from retirement accounts; if so it overlaps with the portfolio's own withdrawals                                                                                                                                                                                                                                                                                                                                                                               | public_proxy                  | low                                                                                         |
| 15  | Other income streams                                                             | A defined-benefit pension flag gives a pension stream and a rental-property flag gives a rental stream, each with amount 0 listed as unknown; sponsor type, taxable share and the like unknown                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | public_proxy                  | low                                                                                         |
| 16  | Investable wealth                                                                | Survey financial assets, rounded to $1K                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | public_proxy                  | medium                                                                                      |
| 17  | Home and debts                                                                   | Home value and mortgage from the survey; renters have 0; equity = value - mortgage; property tax, mortgage rate and payoff year unknown; other debts = installment loans + credit-card balances + other debts when above $1,000, rate unknown                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | public_proxy                  | medium (amounts)                                                                            |
| 18  | Dependants                                                                       | Survey child count (up to 4 used); ages by a rule from the primary's age (under 45: 4, 7, 10, 13; 45-51: 12, 15, 17, 10; 52-55: 22, 19, 16, 13; older: 21, 19, 17, 15); supported until age 22; support cost unknown; claimed as tax dependants; lived with the client 12 months; full-time student if aged 19-23; the survey gives only the number of children                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | synthetic                     | low                                                                                         |
| 19  | Deduction                                                                        | 2026 standard deduction $16,100 single, $32,200 joint, $24,150 head of household (IRS release; loop-verified 11 Nov) plus the 65+ addition of $1,650 each, or $2,050 if unmarried (loop-verified). **Itemized estimate, rebuilt 12 Nov** = 4% of mortgage + the smaller of the 2026 SALT cap and (1% of home value + estimated state income tax); the persona itemizes if that exceeds the standard deduction. The 2026 SALT cap is $40,400 less 30% of earned income above $505,000, not below $10,000 (loop, GOV records). Estimated state income tax = the state's marginal rate at (earnings - standard deduction), surtax brackets included, x 0.5 x (earnings - standard deduction); the rates are the tax team's 2026 state brackets (not verified by us). Itemized components rest on these placeholder rates; no charity or medical amounts. Before 12 Nov the rule used the state's top rate and a $40,000 cap; the rebuild moved P06, P11 and P43 from itemized to standard (section 12) | team_assumption               | low                                                                                         |
| 20  | State                                                                            | Assigned by tax regime in proportion to 2024 population (section 3.7); the survey has no state. Regimes and flags come from the tax team's data                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | synthetic                     | low-medium (data not independently verified)                                                |
| 21  | Risk tolerance                                                                   | Section 3.8: the old label's quota was matched to survey shares and assigned to cells with the highest shares (not this household's own answer); **12 Nov:** it is mapped to the new direction (less / same / more) by a team assumption. The records' provenance entry was moved to `/risk/change_vs_current` (team_assumption, low) with the old label named in its note                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | public_proxy / synthetic      | medium (shares) / low (assignment)                                                          |
| 22  | Largest tolerable loss                                                           | Mapped from the old five-level label (conservative 0.10, moderately conservative 0.15, moderate 0.20, moderately aggressive 0.30, aggressive 0.40) because no other source exists; from 12 Nov it is a required question of its own (`PARAMETERS.md` Table 1 #13a), so these are placeholders for the client's answer; listed as unknown                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | team_assumption               | low (placeholder)                                                                           |
| 23  | Liquidity needs                                                                  | One need per persona except every third (P01, P04, P07 and so on, none): 8% of wealth, rounded to $1K; purpose education if a dependant is 15 or older, else medical if the primary is 65+, else home repair if they own a home, else home purchase; years from now 2, 3, 1, 2 respectively                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | team_assumption               | low (placeholder)                                                                           |
| 24  | Life expectancy | **Removed 15 Nov 2026 (schema 0.11.0).** There is no per-person life expectancy any more: a client may not know it, and all 89 values were one public life-table default, not client answers. The text of 7 to 12 Nov in the sections below is history; see section 14 |
| 25  | Health and Medicare                                                              | Enrolled in Medicare from 65; before 65 employer coverage for employees and ACA marketplace otherwise; HSA eligibility and long-term-care insurance false                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | team_assumption               | low                                                                                         |
| 26  | Contributions and new investment                                                 | The six lines asked of everyone still working (traditional and Roth 401(k), traditional and Roth IRA, taxable savings, employer match) and, since 7 Nov, the SIMPLE IRA line are 0 and listed as unknown; the SEP or solo 401(k) line is listed for the 13 self-employed persons only; HSA, education 529 and non-deductible IRA are 0 and not listed. The amount of income handed to us to invest each year is null (asked, not answered) and listed as unknown; basis `fixed_dollars` is the documented default. Retirees: 0                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | documented default            | basis medium; amounts unknown                                                               |
| 27  | Other defaults                                                                   | Investment experience "intermediate" (listed as unknown); objectives and exclusions empty; guaranteed-income preference "none"; spending pattern constant; real income growth 0; health costs 0 (listed as unknown); emergency reserve, cash for taxes and other assets 0; lock-up limit none; survivor spending fraction and essential share null; US citizen, full-year state resident, valid taxpayer number; yes/no flags false except dependent care (a child under 13 and still working), expected inheritance (P17) and planned state move (P06); estate and giving fields at their defaults except P15 and P17; transition preferences at their defaults                                                                                                                                                                                                                                                                                                                                    | team_assumption               | low                                                                                         |
| 28  | Overlays                                                                         | Section 3.9 (P06 move, P15 legacy, P17 inheritance, local jurisdictions)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | synthetic                     | low                                                                                         |
| 29  | Plan-until age and reporting ages | **Removed 15 Nov 2026 (schema 0.10.0).** There is no plan-until age: the client would not know it, and the engine reports the probability that the money lasts to chosen ages. Reporting ages (`retirement.checkpoint_ages`) stay empty in every persona. The text of 12 Nov in section 12.5 is history; see section 13 |
| 30  | Backend assumptions                                                              | Inflation, expected returns and volatility, longevity method, advisory fee schedule and transaction costs are not persona fields; they are set in the run's assumptions                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | documented in `PARAMETERS.md` | n/a                                                                                         |
| 31  | Tax year and valuation date                                                      | 2026 and 7 Nov 2026. **11 Nov:** 2026 is now the one fixed present-law set for back-tests and projections ([User]); each tax parameter is its 2026 value, else the latest earlier year (`TAX_DATA_STANDARD`). The valuation date stays 7 Nov 2026 (the run date is set when the engine runs)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | team_assumption               | medium                                                                                      |
| 32  | Workplace plan features (added 7 Nov)                                            | `plan_features` (plan allows after-tax contributions; plan accepts incoming rollovers) is false for a person not covered by a workplace plan. For the 19 covered persons (all primaries: P01, P05, P06, P07, P08, P11, P13, P16, P17, P21, P23, P26, P28, P31, P39, P40, P45, P48, P52) both are null and listed as unknown, because the survey cannot say what an employer's plan allows. Their after-tax 401(k) contribution is 0 and also listed as unknown, since the question that gates it has no answer                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | documented default            | n/a (unknown)                                                                               |
| 33  | SIMPLE IRA contribution (trigger widened 7 Nov)                                  | 0 for everyone, now listed as unknown for the 61 persons still working (the same people whose other contribution lines are listed). Before 7 Nov it was not listed even for the self-employed                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | documented default            | n/a (unknown)                                                                               |
| 34  | Local taxes (added 7 Nov)                                                        | The trigger list is AL, CO, DE, IN, IA, KY, MD, MI, MO, NY, OH, OR, PA. `local_jurisdiction` is listed as unknown for 10 records: the 8 already listed (P08, P13, P18, P24, P25, P29, P37, P54) plus P26 (CO) and P34 (IA). The five placeholder localities (P04, P05, P11, P43, P46) are unchanged. `school_district` is null and listed as unknown for P05, P13, P34, P46 and P54 (PA, OH, IA). `work_locality` is null and listed as unknown for the 19 working persons in P05, P08, P11, P13, P26, P29, P34, P37, P43 and P54, assuming they work in their home state (no persona has other-state income); the placeholder residence localities were not copied into it. **11 Nov:** local rate data exists for every named locality (NYC in both sources, Multnomah County and Philadelphia only in the tax team's file) but none for AL, CO and KY, where P37, P26 and P29 have no locality (section 11, Table C)                                                                             | documented default            | n/a (unknown)                                                                               |
| 35  | Home sale (added 7 Nov)                                                          | No persona plans to sell the home, so purchase date, cost basis, main-home periods and last exclusion used are null or empty and not listed as unknown                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | documented default            | n/a                                                                                         |
| 36  | Long-term-care insurance (trigger changed 7 Nov from age 50 and over to any age) | The answer is unchanged for every person: no policy, premium 0, not listed as unknown. The under-50 persons now get the same treatment the 50-and-over persons already had; it is an assumption, not data                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | team_assumption               | low                                                                                         |
| 37  | Client's own inflation rate (added 7 Nov)                                        | Null in every persona (no client scenario requested) and not listed as unknown. The baseline inflation stays a backend assumption (row 30)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | documented default            | n/a                                                                                         |

## 6. Fields left unknown rather than zero
Each record lists 8 to 50 fields in `unknown_fields` (8 to 49 before the 34 couples gained the sole-beneficiary pointer on 15 Nov, latest; 8 to 47 before the update of 15 Nov, which added 79 pointers in 37 records; 8 to 43 before the update of 7 Nov, 15:32, which added 144 pointers in 38 records). The common ones: business entity type and QBI eligibility (all self-employed); rental income amount; amount, sponsor type and tax treatment of each defined-benefit pension; Social Security for retirees with a pension and for retirees under 62; Social Security benefit at full retirement age (every person in a couple); Medicare income lookbacks (age 63+); required distribution taken this year (73+); property tax, mortgage rate and payoff year; MAGI estimate for retirees under 65 on the ACA marketplace; contributions by account (since 7 Nov including the SIMPLE IRA line) and the new-investment amount for everyone still working; health costs; dependants' support cost; investment experience; largest tolerable loss. Added on 7 Nov: workplace-plan features and after-tax 401(k) contributions (the 19 covered persons); school district (P05, P13, P34, P46, P54); work locality (19 working persons in P05, P08, P11, P13, P26, P29, P34, P37, P43, P54); and local jurisdiction for P26 and P34 (see rows 32 to 34 in section 5).

## 7. Not covered by this set
- Cases the survey cannot show: married filing separately, surviving spouse, unmarried partner, nonresident or dual-status, military, blind, disabled, foreign income, business sale, equity compensation, part-time or unemployed. These belong to a later boundary tier.
- The 9.7% of the frame with no persona on all four structural traits, and the groups in section 4 below 90%.
- Cases the 7 Nov parameters added but no persona shows: a client who plans to sell their home (the home-sale fields are empty in all 54), a client who gives their own inflation rate, a client who contributes to a SIMPLE IRA or makes after-tax 401(k) contributions, and a workplace plan whose features are known (all unknown or zero here). They belong to the boundary tier.
- **Local income taxes in AL, CO and KY** (P37, P26 and P29): no local-tax data exists in the fixed tax data (11 Nov); these three have no locality in the record.

## 8. Caveats
- **Thin pools:** 18 personas come from only 3-4 survey households (P06, P08, P19, P20, P24, P25, P26, P27, P29, P30, P31, P34, P36, P40, P45, P46, P50, P54). 23 of the 30 new ones come from fewer than 10 households. P24 has a $12K home; P10 has $3.6M of wealth and a $5.1M home (2026 dollars).
- **Self-employed** are 13 of 54 personas (24%) against 13.9% of the frame, because the self-employed cells are many and individually small. That helps coverage; it says nothing about frequency.
- **Low earners:** P30, P33, P50 and P51 have very low survey earnings; the survey cannot say whether they are part-time.
- **Masked values:** several earned incomes of about $435K-$475K and above (2026 dollars) look like the survey's masked top values.
- **Not adopted:** the income-need and withdrawal-rate upgrade and separating married from partnered households with the full survey file. (Converting the survey dollars to 2026 was listed here until 12 Nov; it was done then, section 12.)
- **Placeholders carry real weight:** income need, withdrawal rate, Social Security, spouse split, state, liquidity and overlays are not data. Changing any means rebuilding the records.
- **`flags.dependent_care`** is true for personas with a child under 13 while the dependent-care expense is unknown.
- **Synthetic years:** P17's inheritance year (2036) and P06's move year (2028).
- **Coverage is similarity, not outcomes**, and the survey's full sampling error was not computed.

## 9. Reproducibility
The selection, card-building, record-building, table-rendering and validation scripts, and the extracted schema and life-table files, were kept in the working session's scratch folder and are **not saved in the project**. The survey file is in `personas/data/raw/scf2022/`. The records and this file are the saved outputs.

## 10. Change log (7 Nov 2026)
1. First 24 records built against the parameters file of 02:47.
2. 04:04: the file removed inflation from the persona, added per-person life expectancy and added a contribution basis; records rebuilt.
3. 04:25: the contribution basis was replaced by a per-person new-investment-from-income field (basis and amount); records rebuilt.
4. At the user's request, P25-P54 were added to reach 90% coverage on the four structural traits; P24's two Social Security provenance notes were corrected.
5. This file was written from the saved records.
6. 15:31: the schema and parameters changed after the tax-database review and the client-inflation request: ten fields added (school district; the two plan features; work locality; after-tax 401(k) contribution; four home-sale fields; the client's own inflation rate). Same version label, 0.3.0.
7. 15:32: the 54 records were patched to that schema by script (not rebuilt from the survey). No existing value changed; 144 `unknown_fields` pointers were added in 38 records; `all_personas.json` was rebuilt from the 54 files. Rows 26 and 32 to 37 of section 5, sections 3.10, 6 and 7, and the header of this file were edited by hand; Table 3's "Fields unknown" column (38 of 54 values) was updated by script from the records after checking every old value against the backup. `records/README.md` and `records/SUMMARY.md` (its header and its "Unknown fields" counts) were updated the same way.
8. 16:01: the version label was bumped from 0.3.0 to 0.4.0 at the user's request (the ten new fields are required, so 0.3.0 records no longer validate). The `schema_version` of the 54 records and of `all_personas.json` was changed to match, and nothing else in them (each record differs from before in exactly one line). The overlays for the new branches were not added: they belong to the boundary tier (section 7).
9. 11 Nov 2026 (data alignment): section 11 added; rows 19, 31 and 34 of section 5 amended; the provenance text of `/tax_inputs/deduction_method` was patched in the 54 records and `all_personas.json` (216 strings; no value changed, schema label unchanged at 0.4.0). `personas/data_alignment/` holds the script, CSV and summary tables, and the patch script.

## 11. Data alignment (11 Nov 2026)

*Written on 11 Nov, in the dollars of that day. The three open points in 11.5 were answered on 12 Nov and done (section 12); the figures below that quote dollar amounts (for example P06's earnings of $453,000) are the 11 Nov values, 4.8% lower than the converted ones.*

The asset data (`ASSET_DATA_STANDARD/`, frozen) and the tax data (`TAX_DATA_STANDARD/`, built 11 Nov) are now fixed. At the user's request the 54 records and the assumptions above were compared with them. The matching changes to the parameter set are in `PARAMETERS.md` ("Data alignment (11 Nov 2026)"). The script, the persona-by-topic CSV and the summary tables are in `personas/data_alignment/`; the tables below are generated by that script from the records and from `TAX_DATA_STANDARD/coverage/`.

### 11.1 What changed in the records
Only the text of one provenance entry, `/tax_inputs/deduction_method` (its `source` and `note`), in all 54 records and in `all_personas.json`. No value changed, no field was added or removed, the schema label stays 0.4.0, and the 20 schema tests pass. The old files were backed up outside the project first; a script (`patch_provenance_11nov.py`, saved in `personas/data_alignment/`) compared the old and new files leaf by leaf and found exactly 216 changed strings (2 per record, 54 records in 55 files). The new text says the 2026 standard deduction and the 65+ additions are loop-verified (before, they were tax-team figures), and states the 2026 SALT rule.

### 11.2 Checks that found nothing to change
1. **Deduction choice reproduced.** The rule of row 19 reproduces the saved choice for all 54 personas (12 itemize). With the 2026 cap of $40,400 instead of $40,000 no persona changes. With the 2026 phase-down (30% of modified AGI above $505,000, floor $10,000, earned income taken as MAGI), only P42 (earnings $640,000) is affected: its cap falls to $10,000 and it still itemizes. P06, P13 and P54 (earnings $414,000 to $453,000) are below the threshold. Retirees' other income is not modelled in the rule, so their MAGI is not tested.
2. **State rate in the estimate.** The rule uses the state's top rate x 0.5 x (earnings - standard deduction), with the tax team's top rate. I recomputed it with the loop's newest top bracket rate wherever it differs from the tax team's (AR 5.9% from 2021, CA 12.3%, ME 7.15%, MS 4.4% from 2025, OH 3.125% from 2025, OK 4.75% from 2025) and with Massachusetts' 5% marginal rate (see item 3). Only **P06 (MA, earnings $453,000)** changes, from itemized to standard. The cause is the placeholder rule, not a difference between the sources: Massachusetts' 9% top rate (5% plus the 4% surtax) applies only above $1,083,150 of taxable income (the loop's 2025 threshold; the tax team's file also shows 5% below it and 9% above), so at P06's income the state tax is overstated. P06 was not switched, because that changes a stored value (waiting on the user, 11.5). P20 (TN) and P43 (NY) are within $1,500 of the standard deduction, so they are the next most sensitive to any change in the placeholder rates.
3. **Tax regime of each state.** The regime that decided the state assignment (none, flat, progressive, capital gains only) is the tax team's. Of the 44 persona states, 35 have a top income-tax rate in both sources: 28 agree exactly and 7 differ. For four of the seven the loop's figure is an older year (AR 2021, MS 2025, OH 2025, OK 2025). For MA the tax team's 9% is the top rate including the 4% surtax above $1,083,150; the loop's table shows 5% and the surtax separately (an earlier pass of mine picked the loop's 5.85% optional-election rate by mistake; it is not a top rate and is not used). For CA (13.3% tax team, 12.3% in the loop's bracket table) and ME (9.15% and 7.15%) both are 2026 and the cause was not investigated. Eight states have no loop rate (AK, FL, NV, SD, TN, TX, WA, WY). New Hampshire (P15): the loop holds only a tax on interest and dividends (3% for periods ending on or after 31 Dec 2024; 4% and 5% earlier), the tax team says no individual income tax in 2026; the data does not settle whether the interest-and-dividend tax applies in 2026. None of this was resolved here.
4. **Estate and inheritance flags.** The tax team's flags were not changed. For 42 of the 54 personas (counted per persona; states repeat) the 2026 estate or inheritance value is only in the tax team's file (Table A); the loop found nothing for CO, KS, LA, MI, MS, ND, NM, OH, SC and UT, and those states are treated as having none (unconfirmed).

### 11.3 Data behind the personas

#### Table A. State topics at the 54 personas' states (persona x topic cells)

A cell is the persona's state and a topic. `2026` = some 2026 value is held (from either source); `fallback` = only an older year is held; `none` = nothing held. `2026 from loop` = the loop (verified) holds a 2026 value; `2026 only from tax team` = only the tax team's (unverified) file does.

`none` does not always mean a gap: a state that has no such tax (for example no special investor surtax) also shows `none`, and the data cannot tell the two apart. For LOC-01 only the personas in the 13 trigger states of PARAMETERS.md Table 8 are counted (other states are assumed to have no local income tax).

| Topic | 2026 | of which 2026 from loop | of which 2026 only from tax team | fallback | none |
|---|---|---|---|---|---|
| ST-01 Individual income tax rate schedules (all filing statuses) | 54 | 27 | 27 | 0 | 0 |
| ST-02 Deductions, exemptions and credits that depend on income or age | 48 | 21 | 27 | 4 | 2 |
| ST-03 Capital gains, dividends and interest | 16 | 7 | 9 | 37 | 1 |
| ST-04 Municipal bond and U.S. obligation interest | 54 | 6 | 48 | 0 | 0 |
| ST-05 Pension, IRA/401(k), annuity, Roth conversion and early-distribution t | 25 | 8 | 17 | 29 | 0 |
| ST-06 Social Security benefit taxation by state | 21 | 4 | 17 | 31 | 2 |
| ST-07 Estate, inheritance, gift and succession taxes | 54 | 12 | 42 | 0 | 0 |
| ST-08 Property tax and real-estate transaction taxes | 37 | 33 | 4 | 17 | 0 |
| ST-09 Residency, domicile, part-year and cross-state rules | 19 | 10 | 9 | 35 | 0 |
| ST-10 Surtaxes and special taxes that hit investors | 7 | 7 | 0 | 39 | 8 |
| ST-11 State rules for 529, ABLE, HSA and annuity/insurance products | 11 | 11 | 0 | 34 | 9 |
| LOC-01 Local individual income taxes (resident and non-resident) | 8 | 2 | 6 | 4 | 3 |

#### Table B. Persona x topic cells with no data at all

| Topic | Personas (state) |
|---|---|
| ST-02 | P22 (NV), P40 (WY) |
| ST-03 | P19 (GA) |
| ST-06 | P08 (MD), P21 (WA) |
| ST-10 | P02 (NC), P05 (PA), P13 (OH), P19 (GA), P37 (AL), P46 (PA), P53 (KS), P54 (OH) |
| ST-11 | P08 (MD), P15 (NH), P20 (TN), P21 (WA), P22 (NV), P27 (LA), P33 (SD), P36 (AK), P52 (TN) |
| LOC-01 | P26 (CO), P29 (KY), P37 (AL) |

#### Table C. Local income-tax data for the personas that name a locality, and for personas in trigger states without one

| Persona | State | `local_jurisdiction` | Rows found (source, year: count) |
|---|---|---|---|
| P04 | OR | US-OR-MULTNOMAH | tax_team 2026: 18 |
| P05 | PA | US-PA-PHILADELPHIA | tax_team 2026: 24 |
| P11 | NY | US-NY-NYC | loop 2025: 70; tax_team 2025: 48 |
| P43 | NY | US-NY-NYC | loop 2025: 70; tax_team 2025: 48 |
| P46 | PA | US-PA-PHILADELPHIA | tax_team 2026: 24 |

| Trigger state | Personas there without a `local_jurisdiction` | LOC-01 rows held for the state (both tables) |
|---|---|---|
| AL | P37 | none |
| CO | P26 | none |
| DE | - | loop 2 |
| IN | P25 | loop 184, tax_team 9 |
| IA | P34 | loop 696 |
| KY | P29 | none |
| MD | P08 | loop 6, tax_team 46 |
| MI | P18 | loop 42 |
| MO | P24 | loop 2 |
| NY | - | loop 73, tax_team 48 |
| OH | P13, P54 | loop 813, tax_team 214 |
| OR | - | loop 4, tax_team 34 |
| PA | - | tax_team 24 |

### 11.4 What the data does and does not give the personas
- **State income tax** has a 2026 value for every persona state, but for 27 of the 54 personas (counted per persona) only from the tax team's unverified file.
- **State rules for capital gains and interest (ST-03), pensions and retirement accounts (ST-05), Social Security (ST-06) and residency (ST-09)** are mostly 2025 or older (fallback) at the personas' states; the retirees among the personas (17) depend on ST-05 and ST-06 most.
- **Local taxes:** every named locality (P04, P05, P11, P43, P46) has rate data. P26 (CO), P29 (KY) and P37 (AL) are in states on the local-tax trigger list with no local data at all.
- **529, ABLE and HSA state rules:** no persona uses them (no HSA, 529, ABLE or education expense in any record), so the gaps in ST-11 do not affect these personas today.
- **Asset data:** the records hold no holdings (current and proposed investments are not built), so the asset data changes no persona value. It limits which holdings a persona's portfolio can contain once they are built: see "Data alignment" in `PARAMETERS.md`, section B.

### 11.5 Open on 11 Nov (answered and done on 12 Nov, see section 12)
- ~~Whether the client-given plan-until age should replace the NCHS life-expectancy default (row 24) and the null plan-until age (row 29).~~ Resolved 15 Nov 2026: there is no plan-until age (section 13).
- Whether the 2022 survey dollars are converted to 2026 dollars with the CPI series (listed under Caveats as not adopted; it would change every money field, so the records would be rebuilt, not patched).
- Whether P06 (MA) is switched from itemized to standard (11.2, item 2). That edits stored values (the deduction method and the itemized components), so it was not done.
- The valuation date stays 7 Nov 2026.
- No mapping of the records to the root file `format for personas for tax engine.json` was made; it is a different input format.

## 12. Dollar conversion, plan-until age and deduction rebuild (12 Nov 2026, schema 0.5.0)

At the user's direction (answers of 11-12 Nov): (1) every persona carries a plan-until age; (2) the survey money is converted to 2026 dollars with the CPI series; (3) the placeholder deduction rule uses the state's rate at the household's income, not its top rate.

### 12.1 Finding: the survey extract is in 2025 dollars, not 2022 dollars
Until 12 Nov this document, the records' provenance and the README all said "2022 dollars, not inflated". That was wrong. The Federal Reserve's SCF page states that the Summary Extract's dollar variables are "inflation-adjusted to 2025 dollars" (page read 12 Nov). It checks out against the file: its weighted median net worth is $210,887 and its weighted median income $76,890, against the published 2022 medians of $192,900 and $70,300, ratios of 1.093 and 1.094 (CPI-U for 2025 over 2022 is 1.100). So the conversion starts from 2025 dollars. Starting from 2022 would have overstated every amount by about 10%.

### 12.2 The conversion factor
CPI-U, all items, not seasonally adjusted, from `ASSET_DATA_STANDARD/12_Cross_cutting_inflation_and_reference/series.csv` (byte-identical in `ASSET_DATA_V2`, SHA-256 compared on 13 Nov 2026, so the conversion stands; the two copies, `CPIAUCNS` and `CUUR0000SA0`, agree on all 119 months). Factor = October 2026 (337.511) / the 2025 average (321.943, the mean of 11 months because October 2025 is missing from the series) = **1.04836**. Approximations: the Fed adjusts with CPI-U-RS, not CPI-U, and "2025 dollars" is read as the 2025 annual average; "today's dollars" is the latest month. Each converted amount is rounded to $1K.

### 12.3 What was scaled, re-derived or left alone
| Group | Fields | Treatment |
|---|---|---|
| Scaled by the factor, rounded to $1K | investable wealth, home value, mortgage balance, other debts, earned income of each person, income need, Social Security of retirees (the survey's combined figure, and the spouse's 40%) | survey figures |
| Re-derived with the same rules | home equity (value less mortgage, not below 0), Social Security of workers (35% of own earned income, capped at $50,000), liquidity needs (8% of wealth), itemized components and the deduction method | rule-derived |
| Not scaled | tax-law amounts, the $50,000 Social Security cap, ages, years, rates and shares, the overlays (P15's $500K legacy goal and $10K charity, P17's $100K inheritance) | fixed by rule or synthetic |
| Unchanged | the frame ($100K to $5M) and the wealth-tier labels in `coverage_cell` and Table 1's "Group" column: they are the survey cell's labels, in the extract's dollars. No persona's wealth crosses a tier boundary after conversion, and the coverage figures (section 4) are unchanged | not recomputed |

### 12.4 Deduction rebuild
With the converted amounts, the state's marginal rate at (earnings - standard deduction) from the tax team's 2026 brackets (surtax brackets included) and the 2026 SALT cap with its phase-down, 9 personas itemize (P10, P13, P20, P21, P29, P42, P45, P53, P54); before it was 12. **P06 (MA), P11 and P43 (NY) move from itemized to standard**, because the top rates the old rule used (MA 9%, NY 10.9%) apply only far above their incomes (MA above $1,083,150; the marginal rates at their incomes are 5% for P06 and 5.4% to 5.9% for the NY couples). Nobody moves from standard to itemized. P42's cap is the $10,000 floor (earnings $671,000) and it still itemizes. The stored itemized components were recomputed for the nine; the three standard personas now hold null.

### 12.5 Plan-until age
`retirement.horizon_age` = the later of the household's life-expectancy ages, in the primary person's age: for singles their own, for the 35 couples the spouse's life expectancy plus the two-year age gap (the spouse dies later in time in all 35). Range 80.6 to 89.8. Synthetic, low confidence, a provenance entry on each record. It is above every retirement age, withdrawal start age and Social Security claim age in the records (spouse ages converted to the primary's age); checked for all 54. **Correction:** the first version of this patch compared the spouse's life expectancy with the primary's without the age gap, which understated the plan-until age of all 35 couples by about two years; the same day it was fixed. Half of people outlive their life expectancy, so this is an easy value to replace with a later age.

### 12.6 What changed, and how it was checked
- Records: 550 changed value leaves in the 54 records (money fields, `horizon_age`, the deduction method and components, `schema_version`), plus provenance text. A leaf-by-leaf comparison with the backup found no other change; `unknown_fields` are identical; every changed path is in the expected set. `all_personas.json` equals the 54 records.
- Schema 0.5.0: `PERSONA_SCHEMA.md` (header, JSON Schema block, rules, change log), `persona.schema.json`, and the tests (20; one test rewritten so that a null or missing plan-until age fails). All pass, including the two guards that tie the JSON file to the Markdown block and validate all 54 records.
- Documents: Tables 2 and 3 here, `records/SUMMARY.md` and `records/README.md` (Tables A and B, the Itemizer row) were regenerated from the records. Every regenerated cell was first reproduced from the old records and matched the old text (zero differences) before the new values were written. One pre-existing inconsistency was replaced on the way: 21 entries of README Table B's "Social Security / pension" column carried a $50K-style figure from an older household-level rule and did not match the records (for example P01 said $50K, the record held $34K + $19K); they now show the sum of the two persons' amounts.
- Scripts and CSV: `personas/data_alignment/` (`patch_dollars_and_horizon_12nov.py`, `regen_doc_tables_12nov.py`). The backups of the files before the patch are only in the session's scratch folder.

### 12.7 Not changed
Valuation date (7 Nov 2026); the withdrawal rate (4%); the Social Security cap; the overlays; the unknown-field lists; the persona selection and coverage; the 2022 survey ages used as 2026 ages. No mapping to `format for personas for tax engine.json` was made.

### 12.8 Risk question changed in the parameters (12 Nov, later)
`PARAMETERS.md` (now 0.6.0) replaces the five-level risk label with a direction relative to the current investment (less, the same, more) and makes the largest tolerable loss a required question. This file's Tables 3 and 4 and section 3.8 show the new direction, mapped from the old label (9 less, 43 same, 2 more) by a team assumption. **The persona schema (`PERSONA_SCHEMA.md`, `persona.schema.json`), its tests and the 54 records were then patched to 0.6.0 at the user's request** with `data_alignment/patch_risk_direction_12nov.py`: `schema_version` 0.6.0, `risk.tolerance` replaced by `risk.change_vs_current` (54 records), the provenance entry moved to the new pointer (team_assumption, low), `unknown_fields` identical, the placeholder `max_tolerable_loss` values kept. A leaf-by-leaf comparison with the backup found no other change; the 20 schema tests pass (they validate all 54 records). `records/README.md` (Table A, checklist, assumption rows) and `records/SUMMARY.md` were updated. The older script `regen_doc_tables_12nov.py` still holds the five-level label and must not be rerun. The backup is only in the session's scratch folder.


## 13. Alignment with the final asset and cost data (13 Nov 2026)
At the user's request the persona files were read against the final `ASSET_DATA_V2` and the new `COSTS_V2`. **No record, schema field or test was changed; schema and records stay on 0.6.0.** The dollar conversion of section 12 stands because the CPI file is byte-identical in `ASSET_DATA_V2`. The wording of `PARAMETERS.md` (backend assumptions for the advisory fee and transaction costs, data-alignment rows for costs and priced holdings) was brought up to date; see its change note of 13 Nov. None of the 54 personas holds employer stock (flags checked 13 Nov), so the 'cannot move in kind' employer-plan cost case is not exercised. The proposed side's advisory fee is a backend decision in `COSTS_V2`, not a persona value. Tax-data rows were not touched (`TAX_GAPS/`).


## 14. Update of 15 Nov 2026 (schema 0.7.0: tax-engine additions)
Schema 0.6.0 -> 0.7.0 (the user approved the six additions on 15 Nov, later). Six additions that rows of the tax engine table test and the client had not been asked (`PARAMETERS.md`, change note and "Data alignment (15 Nov 2026)"; the rows behind each are in `data_alignment/tax_engine_parameter_map_15nov.csv`): `contributions.health_fsa` and `contributions.trump_account` (per person), `wealth.annual_rent_paid`, `tax_inputs.adoption_expenses`, `household.other_state_residence_facts`, and the value `railroad` of the pension sponsor type. The CI schema carries the annuity income terms and the qualified-opportunity-fund flag (they are account and holding facts, not persona facts).
- **Records:** the 54 records were patched by script (`data_alignment/patch_tax_fields_15nov.py`), not rebuilt, with a backup outside the project. Leaf-by-leaf check: every old leaf is identical; only the five new paths and `schema_version` were added or changed; the 79 new `unknown_fields` pointers were appended after the old ones. `all_personas.json` carries the same 54 records.
- **Values (defaults, not survey data):** health FSA 0.0 and Trump account 0.0 for every person; rent null; adoption expenses 0.0; other-state residence facts an empty list; no pension carries the `railroad` type. A value that was not asked holds its default.
- **Listed as unknown (asked and not given):** `health_fsa` for the 61 persons still working whose other contributions are already listed unknown (37 primaries and 24 spouses); `trump_account` for the 9 households with a child under 18 (9 primaries and 7 spouses); `annual_rent_paid` for the two renters, P17 and P50. Not listed: the fields of cases no persona shows (a second home, an adoption, a railroad pension).
- **Tables regenerated:** the "Fields unknown" column of Table 3 above and the "Unknown fields" column of `records/SUMMARY.md` (37 persons changed; checked first against the backup records: no earlier mismatch).
- **Cases the new fields open but no persona shows:** a renter with a state renters' credit (P17 and P50 are renters but have no rent amount), a client with a second home in a statutory-residency state, an adoption, a Trump account contribution, a railroad pension.

**Later on 15 Nov: schema 0.8.0.** At the user's instruction (add what has tax implications if we hold the data) two required person fields were added: `disabled_for_state_purposes` (boolean, the state's own definition; 57 recommended engine rows) and `service_connected_disability_rating` (percent or null; 26 rows). All 54 records were patched by script (`data_alignment/patch_disability_15nov.py`): false and null for everyone (no persona carries either fact), `unknown_fields` unchanged, every old leaf identical (checked leaf by leaf). The fields are [Me, recommended; not confirmed]. Tests: 25.

**Later still on 15 Nov: schema 0.9.0.** At the user's instruction ("add it") one required field, `aotc_years_claimed` (0 to 4), was added to each person and each dependant: the tax years in which the American Opportunity Credit was already claimed for that student. All 54 records were patched by script (`data_alignment/patch_aotc_years_15nov.py`): 0 for everyone (89 persons, 25 dependants), `unknown_fields` unchanged, every old leaf identical. Tests: 27. The four-year limit is in the engine table as two statute rows (batch B0929); the exact field is [Me, recommended; not confirmed].

## 13. Plan-until age removed (15 Nov 2026, schema 0.10.0)

At the user's instruction the question that asked the client the age until which the money must last is removed (the client would not know it; it is illogical). The engine instead reports the probability that the money lasts to ages such as 60, 70, 80, 90 and 100 (Monte Carlo or other price simulation); lasting is a consequence of the withdrawal rate the client chooses, not a goal. Those reporting ages belong to the engine and are not stored in the records or set as defaults.

- Records: `retirement.horizon_age` and its provenance entry (synthetic, low confidence) were removed from the 54 records by `data_alignment/patch_remove_horizon_age_15nov.py` (backup outside the project). Before deleting, the script proved the value was derived: it equalled the primary's age plus the longer years-left of the household's `life_expectancy_age` values in all 54 records (tolerance 0.3 year). Every other leaf is identical (provenance compared as an ordered list), `unknown_fields` are identical, `all_personas.json` equals the 54 records.
- Schema 0.10.0: `persona.schema.json`, `PERSONA_SCHEMA.md` and the tests (27; the plan-until test now checks that a record carrying `horizon_age` is rejected) by `data_alignment/patch_remove_horizon_schema_15nov.py`; documents by `data_alignment/patch_remove_horizon_docs_15nov.py`.
- The plan-until age column was removed from the per-persona tables here and in `records/SUMMARY.md`. `data_alignment/regen_doc_tables_12nov.py` would add it back and is historical.
- `life_expectancy_age` was unchanged in 0.10.0 and removed in 0.11.0 (section 14). `retirement.checkpoint_ages` stays (empty everywhere); that it is the place for the probability reporting ages was my reading and the user confirmed keeping it as it is.

## 14. Life expectancy removed (15 Nov 2026, schema 0.11.0)

At the user's instruction the per-person life expectancy (`household.primary.life_expectancy_age`, `household.spouse.life_expectancy_age`) is removed as well: a client may not know it. The 12 Nov and earlier text about it (row 24, the NCHS life table, the 7 Nov build notes, section 12.5) is history.

- Records: the 89 values (54 primaries, 35 spouses) and their 89 provenance entries were removed by `data_alignment/patch_remove_life_expectancy_15nov.py` (backup outside the project). All 89 entries recorded one public default (NCHS United States Life Tables 2024, research benchmark, medium confidence), so no client-given value was lost. Every other leaf, `unknown_fields` and `flags` are identical (provenance compared as an ordered list); `all_personas.json` equals the 54 records.
- Schema 0.11.0, tests (29, two new: a person carrying the field is rejected, and `flags.short_life_expectancy` stays valid) and documents by `data_alignment/patch_remove_life_expectancy_schema_15nov.py` and `patch_remove_life_expectancy_docs_15nov.py`. The Life expectancy column was removed from Table 3 here and from `records/SUMMARY.md`; the validator rule 'life expectancy above current age' was dropped.
- Unchanged: `flags.short_life_expectancy` (disabled or terminally ill; a different question), `retirement.checkpoint_ages` (the user confirmed keeping it), the survivor spending fraction. With no life expectancy the persona holds no input for when a first death happens; that is open for the engine loop. The `derived.funded_ratio` was open here and was removed in 0.12.0 (section 15). The timing of a first spouse's death stays open for the engine loop (the user: leave it).

## 15. Funded ratio and funded label removed (15 Nov 2026, schema 0.12.0)

At the user's instruction the derived fields `derived.funded_ratio` (a number: guaranteed income plus sustainable withdrawals divided by the retirement income need) and `derived.funded_label` (underfunded, on target or well funded) are removed. The engine's output is the probability that the money lasts to chosen ages; the ratio needed an end age for its need side, and that age was removed in 0.10.0.

- Records: both fields were null in all 54 records (asserted before deleting), so no value was lost; every other leaf, `unknown_fields` and the provenance are identical. Script `data_alignment/patch_remove_funded_15nov.py` (backup outside the project); `all_personas.json` equals the 54 records.
- Schema 0.12.0, `PERSONA_SCHEMA.md` (the two derived rows removed) and the tests (30; one new: a record carrying either field is rejected).
- Unchanged: the other derived fields, `retirement.checkpoint_ages` and the survivor spending fraction (0.11.0 had already removed `life_expectancy_age`). The timing of a first spouse's death is left for the engine loop (the user).

## 16. Sole-beneficiary input of the Joint and Last Survivor Table (15 Nov 2026, schema 0.12.0, no version change)

The user asked for one field for the sole-beneficiary condition of the Joint and Last Survivor Table (Table II of Publication 590-B; Table 3 of 26 CFR 1.401(a)(9)-9). The persona already had `estate_and_giving.spouse_is_sole_beneficiary` (boolean, default false in all 54 records); I had missed it. The user chose to reuse it.

- Schema: the field has a description now (the spouse is the sole beneficiary of the household's retirement accounts; with the two dates of birth it is the input for choosing the table; a flagged false is not a client answer). No field added; no value changed.
- Records: the pointer was appended to `unknown_fields` in the 34 records with a spouse and `none_designated` (the default false is not an answer); the 19 records without a spouse and P15 (a child is named, so false is a fact) are untouched. `data_alignment/patch_spouse_sole_beneficiary_15nov.py`; the 'Fields unknown' column above and in `records/SUMMARY.md` went up by one for those 34.
- Limit: one household-level yes/no; it does not say whose accounts, so it cannot describe each spouse's own accounts separately. What the engine does when the fact is unknown is for the engine loop.
