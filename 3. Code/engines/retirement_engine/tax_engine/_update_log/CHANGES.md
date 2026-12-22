# Change log: tax engine updated to load our TAX_DATA_FINAL (17 Nov 2026)

Base: branch `tax_person2` b897b4f (engine 0.3.0). Nothing was committed or pushed. This folder is a working copy
(`INTEGRATION_2026-11-17/tax_engine/annual_tax_engine/`); the original is recoverable with
`git archive origin/tax_person2 annual_tax_engine`.

## What the request was
Make the engine account for every tax fact in our final `TAX_DATA_FINAL`, leaving no data out.

## Result in numbers
| | Before | After |
|---|---|---|
| State cells that resolve (42 taxing states x 5 filing statuses, one probe: standard deduction, one personal exemption, $75,000) | 110 of 210 | **149 of 210** |
| married-separate / head of household / surviving spouse (of 42) | 11 / 11 / 8 | **24 / 25 / 20** |
| single / married-joint (of 42) | 40 / 40 | 40 / 40 (Michigan and Utah still refuse) |
| States resolving all five statuses | 8 | **19** |
| Whole test suite | 1,212 tests: 1,187 pass, 2 fail, 16 error, 4 skip | **1,247 tests: all pass, 0 fail, 0 error, 0 skip** (3 expected failures by design) |

The 18 tests that failed before were unrelated to state tax, and were fixed later the same day (17 Nov, second pass):
13 needed the cost and asset data, which is now provisioned locally (`annual_tax/COSTS_V2` from our COSTS_FINAL, and
`ASSET_DATA_V2` from our ASSET_DATA_FINAL; both are local-only and must never be zipped or pushed), and 5 were the
git-push tests, which called `shutil.rmtree(onexc=...)`, an option that exists only from Python 3.12 (this machine and
the engine's stated minimum are 3.11); the test now uses `onerror` on 3.11. The 1,212 -> 1,247 rise is the cost tests
that used to error in their set-up and now run, plus 11 new state-data tests.
See `tests_before.json`, `tests_after_final.json`, `tests_after_provisioning.json` (the new baseline).

## What was changed
1. **`TAX_DATA_FINAL/` replaced by our final package.** 7 files differ (`current_values.csv` 19,498 -> 34,313 rows,
   `source_register_records.csv`, `MANIFEST.csv`, three docs, `reconciliation.csv`). The state, local and federal
   rows are identical to what the engine already had; the 14,815 extra rows are the RMD tables (topic RET-02),
   which the engine reads from `TAX_DATA_STANDARD/tables/rmd_tables.csv`, not from this file. Replaced files are in
   `replaced_TAX_DATA_FINAL/`. `apply_base_rules.py --check` and `reconcile_current_values.py --check` pass.
2. **New tool `tools/apply_final_state_data.py`** (report, `--apply`, `--check`; idempotent) loads state facts the
   old tools refused to. Guards: recommended rows only; tiers 1-6 only (tiers 7-9 are the tax team's unverified
   numbers); a figure that depends on who the filer is is not applied; a standard deduction already inside the
   starting point is not needed; per-box schedules need the zero-box amount and one constant step; a rate schedule
   must be one document and year, complete, contiguous, start at zero, end open, match the state's declared structure
   and top rate. Applied cells carry a note naming their tax year and source into every result.
3. **Code: per-status age/blindness addition** (`annual_tax/state_tax/rules.py`, `resident.py`): new optional
   `standard_deduction.age65_or_blind_by_status`. Missouri and Nebraska publish different per-box steps by filing
   status, which the single scalar could not hold. A status with no figure refuses the claim by name
   (`age65_or_blind_allowance_unavailable_for_filing_status`); it never borrows another status's figure.
4. **Dataset `state_income_tax_2026.json`**: 65 allowance cells filled (34 standard deduction, 31 personal
   exemption), 40 rate schedules added, 6 replaced by official 2026 ones, and the age/blindness addition added for
   12 jurisdictions. Every change with its before value, after value and tax year: `applied_cells.csv` (123 rows).
5. **Documented corrections**: 28 band differences against the older project tables (ND, VT, WV single and joint
   replaced by the official 2026 schedule) are recorded in `table_reconciliation_exceptions.json`.
6. **Docs**: `docs/STATE_TAX.md` coverage table and update paragraph.

## Found while doing it: stale existing values
The package holds official 2026 schedules that differ from what the engine already carried: **West Virginia**
(2.22-4.82% in the engine, 2.11-4.58% official), **North Dakota** (zero band to 48,475 in the engine, 49,575
official) and **Vermont** (thresholds 49,400 / 119,700 / 249,700 in the engine, 50,750 / 122,850 / 256,300).
Those were wrong for 2026 and are now replaced. Federal: only 13 of the 116 federal 2026 parameters share a name
with a package row; 12 agree, 1 differs because the package's value is from 2021. The other 103 cannot be compared
by name without a crosswalk.

## What was NOT applied, and why (so "nothing left out" can be checked)
- `allowance_decisions.csv`: 28 cells the package has no row for (absent), 13 conditional (Michigan and Utah standard
  deduction, North Carolina married-separate, Ohio exemption, a Nebraska surviving-spouse figure with no zero-box
  amount, DC and others), 9 not needed (Colorado, Iowa, North Dakota standard deductions are inside federal taxable
  income; Iowa's 2022 figures would deduct the federal allowance twice).
- `schedule_decisions.csv`: 14 rejected (Idaho 2024 table has a different top rate from Idaho's 2026 rate; Nebraska
  surviving-spouse 2024 table; New Jersey incomplete; Ohio 3-band table contradicts Ohio's flat 2.75%), and
  12 not replaced (California, Maine, Massachusetts, Ohio: the package holds one band, the engine a schedule that
  folds in a surtax; a person must decide).
- `addition_decisions.csv`: age/blindness additions not applied for Georgia (2023 figure), Maine (conditional on
  both age and blindness) and Massachusetts (a separate blindness amount differs).
- Fills from an older tax year than 2025 (each says so in its result): Maryland exemption (undated), Maine qss
  exemption 2024, North Carolina qss standard deduction 2024, Oklahoma qss standard deduction 2023, Virginia head of
  household standard deduction 2024, West Virginia exemption 2024, Oregon addition 2024, Virginia addition 2024.
  These follow the package's convention (latest year, flagged); a stricter reading would hold them back.
- Not computed at all by the engine, whatever the data holds (see `data_inventory.csv`): state credits and
  surtaxes, retirement-income and Social Security exclusions, capital-gains treatment, local income tax, estate
  and gift, health premiums, annuity and the long tail of topics. That is new modelling, not a data load.

## Still true
Frozen 2026 thresholds. No inflation indexing was added. The engine reports provisional results and never turns a
refusal into a zero.

## Decisions that need a person
1. Whether to keep the older-year fills listed above or hold the oldest back.
2. The 12 schedules in `schedule_decisions.csv` marked `differs_not_replaced`.
3. Michigan and Utah need new input facts (birth year; Utah credit worksheet), which changes the public facts record.
4. Whether to model the remaining topics (credits, exclusions, local tax); each needs rules, not just values.
