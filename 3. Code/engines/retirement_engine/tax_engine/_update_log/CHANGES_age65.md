# Change log v3: age-65 / blindness allowances in the state calculator (18 Nov 2026)

Base: this working copy after the 17 Nov state-data load (`CHANGES.md`, `CHANGES_v2.md`). Nothing is committed or pushed. No data figure was added or edited: every number comes from a row of
`TAX_DATA_FINAL/tax/ENGINE/current_values.csv` (recommended, not evidence-only, not superseded). Backups of every edited file: `_update_log/backup_before_age65/`.
Principle (user, 18 Nov): the engine covers what the data supports for ANY client, not what our 100 personas need.

## Why it was missed before
The 17 Nov load measured coverage with one probe (a standard deduction and one personal exemption at $75,000, no ages), so it could only see age-independent gaps. Today's probe
(`pipeline/state_coverage_probe.py`: 51 states x single / married joint x ages 45, 64, 66, 78, through the projection team's adapter) shows the age effect.

## Result (state tax resolves, of 51 jurisdictions; single and married joint give the same counts)
| age (tax year 2027) | before | after |
|---|---|---|
| 45 | 43 | 43 |
| 64 (65 in the tax year), 66, 78 | 21 | **28** |
Newly resolved at 65 and over: **CA, CO, IA, MD, ME, MN, ND**. Nothing that resolved before stopped resolving. (The projection team measured 12 of 51 at 78 on the tax_person2 branch; our copy already had 21 from the 17 Nov load.)
Files: `reports/STATE_COVERAGE_before.csv`, `reports/STATE_COVERAGE_after_age65.csv`.

## What changed
1. `tools/apply_final_state_data.py` (`additions()` rewritten): recognises every spelling of the age/blindness figure the data uses (8 deduction names, 13 exemption names, 2 credit names; the earlier version knew 4); fills only the
   statuses a record lacks (an existing figure is never overwritten; a partial per-status map, as Minnesota and Nebraska had, no longer counts as "already done"); keeps the exemption KIND (a credit in the data goes only into a record whose exemptions are a credit, an
   amount only into one whose exemptions are an amount); reads a per-box schedule (Maine) only when it has at least two box counts and one constant step; compares a separate blindness amount only with the same status, same kind, same tax year (another year is another law);
   an income test on the same allowance blocks it; the old guards stay (recommended rows, tiers 1-6, newest year only, nothing older than 2024, conditions that depend on the filer, no borrowing between statuses).
2. `annual_tax/state_tax/resident.py`: a jurisdiction that starts from federal taxable income, whose record flags its deduction as already inside that starting point and states no age/blindness allowance of its own (Colorado, Iowa, North Dakota), no longer refuses the claim:
   the federal additional standard deduction for age 65 or blindness is already inside the starting figure. Same reasoning the engine already used for the standard deduction. Disclosed in each result as the assumption `age65_or_blind_allowance_inside_the_starting_point`
   (it holds only if the starting income was computed with those additions; the pipeline's is).
3. Dataset `state_income_tax_2026.json`: 5 additions filled (below) plus notes that travel with each result (year, tier, row ids; "not 2026 law" where no 2026 figure exists).
4. `tests/test_age65_allowances.py`: 13 tests with hand-worked arithmetic; 5 of them fail on the old engine (the 4 filled states and the starting-point states), 8 document refusals that must be kept.

## Existing test updated on purpose
`tests/test_state_edge_cases_arithmetic.py::ExemptionCountTest::test_age65_or_blind_is_a_named_gap_where_no_parameter_exists` froze the old picture (exactly which states grant, which refuse). It now expects: CA, MD, ME, MN, NJ among the grantors
(California's is a credit, so the taxable income does not move and the credits rise by the amount); CO, IA, ND in a new `inside` set (provisional, same taxable income, the assumption disclosed); every other state as before. The count identity gained `- len(inside)`.
Backup of the original test: `_update_log/backup_before_age65/test_state_edge_cases_arithmetic.py`. Without this change the suite had 9 failing subtests (CA x2, CO/IA/ND x2 each, the grantor list); with it, none.

## Test results
Engine suite, default (fast path off): 1,288 tests (1,275 before + 13 new). First run after the change: 9 failures, all this one test (above). After the test update: see the last line of this file (final run). Targeted: `test_age65_allowances`, `test_state_edge_cases_arithmetic`,
`test_final_state_data_load`, `test_state_golden_2026`, `test_state_resident_2026`, `test_fast_path_equivalence` all OK, also with `ANNUAL_TAX_FAST=1`. `tools/apply_final_state_data.py --check`, `reconcile_current_values.py --check`, `apply_base_rules.py --check`: exit 0.

## Ledger: the 22 states that refused at 65+ (ids are TAX_DATA_FINAL source ids)
| State | Outcome | What the data holds and why |
|---|---|---|
| CA | FILLED, credit 149 per box, all statuses | senior_exemption_credit_amount (L-B0142-V00408) = blind_exemption_credit_amount (V00407) = 149, tax year 2024, tier 3. Credit, so it reduces the tax, not the base. |
| MD | FILLED, 1,000 per box, all statuses | additional_exemption_age65_or_blind (L-B0164-V00010), tier 3, undated page: "claimed by taxpayer and by spouse each, if 65 or older or blind". |
| ME | FILLED, single 2,050, head of household 2,050, married joint 1,650 | per-box step read from the printed 2026 schedule, tier 1 (L-B0057-V00111/112 unmarried, V00095..V00098 married: 1,650 / 3,300 / 3,300 / 6,600). Married separate refused (printed footnote: depends on the spouse); qualifying surviving spouse has no 2026 row. |
| MN | FILLED, single 2,000, married joint 1,600, surviving spouse 1,600, married separate 1,550 (head of household 2,000 was already there) | tier 1 2026 (L-B0069-V00105, V00103, V00104; the rows say "aged or blind"); married separate is tier 3, 2025 (V00092) and equals the same year's blindness row. |
| CO, IA, ND | FILLED by rule (code item 2) | start from federal taxable income; the record flags the deduction as already inside it. |
| AZ | needs new modelling | age 65 = 2,100 (L-B0454-V00007, 2025) but blind = 1,500 (V00008): the engine's single count cannot tell them apart; and the amount is an income exemption while the record's exemptions are a credit. Needs separate age and blind counts. |
| MT | needs new modelling | age-65 subtraction 5,660 per taxpayer (L-B0062-V00049, 2025); no blindness amount in the data, so a single count would also give it to a blind filer. Needs an age-only count. |
| NM | needs new modelling | 9 amounts by income band per status (L-B0077-V00086..V00130, 2025, tier 3): not a per-box figure. |
| OH | needs new modelling | senior credit 50 (L-B0002-V00016) with a MAGI limit of 100,000 (V00017); the record's exemptions are an amount. |
| SC | needs new modelling | age-65 deduction 15,000 per taxpayer (L-B0084-V00008, 2025) "reduced by" the retirement deductions claimed: depends on facts the caller must supply. |
| WV | needs new modelling | senior citizen deduction up to 8,000 (L-B0200-V00106, 2024) with income conditions. |
| KY | needs new modelling | credit 40 per person (L-B0161-V00004, undated) but the record's exemption side is "none", with no credit side to hold it. |
| GA | data stale | additional_standard_deduction_age65_or_blind 1,300 is tax year 2023 (L-B0154-V00159), older than the 2024 limit; GA's 4,000 senior exemption (L-B0225-V00029) has an income limit. |
| NE | data stale | single / married joint figures are tax year 2018 (L-B0343-V00342/344); married separate and head of household figures exist from the earlier load. |
| LA | needs a sourced statement | only a retirement-income exclusion (L-B0614, L-B0162, L-B0054, up to 12,324) is in the data, no age allowance row: not an age/blind allowance, and absence is not proof of "none". |
| NY | needs a sourced statement | only property-tax senior exemptions (L-B0250), no income-tax row. |
| CT, HI, NC, RI | needs a sourced statement | no age-65 row at all in the data. The engine refuses "unknown"; we do not turn absence into "no allowance". |

## The 8 states that refuse under 65 (unchanged; nothing implemented)
| State | Reason from the engine | What it would need |
|---|---|---|
| AL, AR, MA, MS, NJ, PA | `state_builds_its_own_tax_base_no_federal_starting_figure:own_tax_base` | The ST-13 rows give only a pointer: additions "not applicable (own base)", subtractions "modification list in the evidence rows" (tier 4, 11 for some cells). The base is not defined by the data in a machine-readable way (PA: classes of income; NJ: gross-income categories; MA: classes with different rates; AL/AR/MS: their own deduction lists). Needs either those lists as facts, or the caller supplying the state's own taxable base. |
| MI | `standard_deduction_amount_unavailable` | only birth-year tier deductions ("Tier 2", "Tier 3 up to") of tax years 2020-2022, tier 3, conditional on retirement and birth year (ST-02 standard_deduction rows "Tier 2" / "Tier 3 (up to)", ST-05 tier3_* rows): stale and conditional. Michigan has the personal exemption 5,800 (2025) in the record. |
| UT | `standard_deduction_amount_unavailable` | Utah has no deduction: it gives a "taxpayer tax credit" = 6% of (federal deduction + exemptions) reduced by 1.3% of income over a base (rows: credit rate 2024, phase-out 2024/2025, base amounts by status 2025, tier 3, dependent exemption 2,111 (2025)). The pieces are in the data but of mixed years and tier 3, and the calculator has no credit-worksheet model. Needs new modelling plus a decision on which year's rows. |
These refusals were already documented in `tests/test_state_resident_2026.py` (NO_2026_STANDARD_DEDUCTION); they are kept.

## Observations outside this task (not changed)
- CA's record has no personal exemption credit (only the dependent credit), so a CA result carries the gap `jurisdiction_grants_no_personal_exemption`; the data may hold the 149 personal credit: not checked.
- Louisiana, Kentucky, Ohio, South Carolina, West Virginia, Montana publish retirement or senior subtractions and credits that the calculator can only take as caller-supplied additions/subtractions.

## Not verified
Tax-law correctness beyond the data rows (for example whether Colorado's federal taxable income in the caller's hands really includes the aged/blind additional deduction; the federal engine's `derive_standing_deductions` does include it). All filled figures except Maine's and Minnesota's 2026 rows are tier 3; California's is tax year 2024, Maryland's undated, Minnesota married separate 2025.

FINAL RUN (18 Nov, default, fast path off): Ran 1288 tests, OK (expected failures=3).

## ADDENDUM 18 Nov (user: "take the data whatever is latest, but flag it from year X")
The loader's own cutoff (nothing older than 2024) is removed: it contradicted the data package's convention "2026 where an official 2026 document exists, otherwise the latest earlier year, flagged". An older figure is now applied and flagged
(the dataset note says "tax year X ... not 2026 law; the year travels with the result", and the loader's decision file says so). Newly filled: Georgia 1,300 for every status (tax year 2023, tier 3, L-B0154-V00159) and Nebraska 1,600 single / 1,300 married joint
(tax year 2018, tier 3, L-B0343-V00342 / V00344). State tax at 65 and over now resolves for 30 of 51 jurisdictions (probe `reports/STATE_COVERAGE_after_stale_relax.csv`; 28 before this addendum, 21 originally).
Also: the loader now writes the dataset when only notes change, and removes the obsolete "not applied ... more than two years older" notes; it is idempotent (a second --apply changes nothing, --check returns 0).
Tests: `tests/test_stale_year_allowances.py` (6 tests; Georgia 64.87 per box = 1,300 x 4.99%; Nebraska 72.80 per box single = 1,600 x 4.55%, 59.15 per box married joint = 1,300 x 4.55%); two old refusal tests for GA and NE replaced; the state survey test lists GA and NE as granting.
Caution recorded: Nebraska conforms to the FEDERAL additional standard deduction, and the 2026 federal amounts (2,050 unmarried / 1,650 married, which the engine already holds for Maine) are higher than Nebraska's 2018 figures, so this understates a Nebraska filer's allowance. Flagged, not hidden.
Backups: `_update_log/backup_before_stale_relax/`.
