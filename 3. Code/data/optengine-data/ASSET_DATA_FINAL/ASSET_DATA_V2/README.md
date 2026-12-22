# ASSET DATA - final release of 2026-11-13

Read `LIMITATIONS_AND_CONSTRAINTS.md` before using any table. `README_V2.md` is the full history of every correction and fill; `FILL_REGISTER.csv` has one row per correction or fill.

## What is here
| folder / file | content |
|---|---|
| `01_...` to `12_...` | the tables, one folder per asset class: `prices.csv` (2,134,663 rows in all), `distributions.csv` (30,696), `splits.csv` (212), `series.csv` (148,165), `series_annual.csv` (70), `facts.csv` (395) |
| `other_tables/` | tables that do not fit the six shapes; `other_tables/fund_tax_character/` holds the tax character of fund payments |
| `sec_annual_filings/` | figures read from SEC annual reports |
| `schemas/` | one JSON schema per table shape (column meanings) |
| `PRODUCT_CATALOGUE.csv` | one row per product, computed from the tables as they are now: 775 products with prices, 8 of them flagged `excluded_product` |
| `products.csv`, `table_row_counts.csv` | per source file: rows and date range; rows per table (computed now) |
| `FILL_REGISTER.csv`, `CHANGES/` | what was changed after the freeze, with before / after evidence |
| `pending_fills/` | our own check reports and download logs behind the fills (the downloaded documents themselves are not included) |
| `_build_v2/` | the scripts that made and proved the changes |
| `frozen_state_documents_2026-11-11/` | documents written for the frozen data of 11 Nov; not regenerated (read its note first) |
| `RELEASE_MANIFEST.csv` | every file of this release with size and SHA-256 |

## How to read a table
- An EMPTY cell means not known, never zero.
- Every row carries `source_file` and `source_row`. The same product can have rows from several sources: choose ONE source per product, never add sources together.
- `data_status` empty = exactly as collected (except the `qualified_income` cell of a distribution row, which has its own `qualified_income_status`); otherwise the label says what was done (list with counts in the limitations file, section 12); `fill_id` points to the register.
- `qualified_income` is filled per payment where known; read it with `qualified_income_status` and `qualified_income_basis`.
- Prices are split-adjusted. `splits.csv` records split events; do not apply them again.
- Fund prices and distributions already contain the fund's expense ratio (`NOTE_expense_ratio_do_not_double_count.md`).
- The product USDN is not in this release. The frozen folders (not part of this release) still contain it.

## Not for publication
The source licences do not allow redistribution of several inputs (see the limitations file, section 9). This archive is for the team's own work.

## Proofs run on the working folder on 2026-11-13 (all PASS)
`prove_v2_changes.py` (only registered differences from the frozen tables), `prove_qualified_column.py`, `prove_payment_character.py`, `prove_muni_fix.py`, `prove_fund_tax_update.py`, `prove_proxy_step.py`. Paths inside the scripts and reports are relative to the working folder; in text files of this release the absolute project path was replaced by `<PROJECT_ROOT>`.
