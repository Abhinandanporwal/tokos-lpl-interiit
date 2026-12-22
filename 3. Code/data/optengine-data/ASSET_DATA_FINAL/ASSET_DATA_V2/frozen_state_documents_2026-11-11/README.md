# ASSET_DATA_STANDARD: all asset data in one common CSV format

Built 2026-11-11 from `ASSET_DATA_COMPILED` (read only; nothing in it, in the loops' folders, `TAX data\` or `Costs\` was touched). Rebuild: `python -I _build\run.py --execute`, check: `python -I _build\verify.py`. Scripts: `_build\`.

**What data exists, what is complete and what is not: `DATA_INVENTORY_COMPLETE_vs_INCOMPLETE.md` (per-product CSV: `DATA_INVENTORY_PRODUCTS.csv`). Decisions, limitations, supported-input tiers and draft proposal wording: `DATA_DECISIONS_AND_LIMITATIONS.md`. Freeze: `FINAL_MANIFEST.csv`.**

## What this is
Every price/NAV, distribution, split, rate/index/CPI series and fact of the compiled folder, written into a few tables with the SAME columns, UTF-8, header row, ISO dates (YYYY-MM-DD), one decimal point, no thousands commas, no `$`. Each table is split by asset-class domain folder (same 11 domains as the PDF) only so files stay a manageable size; the columns are identical everywhere, so concatenate all `prices.csv` (or any other table) to get one table.

| table | what a row is | rows (all domain folders) |
|---|---|---|
| `prices.csv` | one price/NAV observation of one product from one source | 2,130,230 |
| `distributions.csv` | one distribution row of one product from one source (components in separate columns) | 14,981 |
| `splits.csv` | one split event | 2 |
| `series.csv` | one observation of a rate / index / CPI / factor series | 148,165 |
| `series_annual.csv` | one annual value (e.g. Damodaran returns) | 70 |
| `facts.csv` | one fact with its verbatim quote (annuity terms, SEC facts) | 395 |
| `sec_annual_filings\*.csv` | the SEC-script tables (annual tax character, per-share highlights, Vanguard ST/LT split) copied once, ticker column renamed product_id | see files |
| `other_tables\...` | everything that is not one of the tables above (diagnostics, derived/comparison tables, fund metadata, teammates' calculated inflation tables, annuity page extracts, Bill/Note workbook, Shiller sheets...), CSV with BOM removed and ISO dates only where every value parsed | 68 source files |

Columns of each table: `schemas\<table>.schema.json` (JSON Schema, with the meaning of every column). Catalogue of what exists: `products.csv` (table, product/series id, source file, rows, first/last date). Where every source file went and why: `CONVERSION_LOG.csv` and `sources.csv` (MANIFEST columns incl. tier, source_class, redistribution, licence_url, quality note + conversion route/status).

## Rules that were followed (and what they mean for you)
1. **No source was merged, ranked or chosen.** The same product from two sources appears as separate rows with different `source_file`. Choosing ONE series per product (e.g. loop NAV vs teammates' Nasdaq close vs Yahoo-format) is still your decision.
2. **Numbers keep their printed text.** Only `$`, thousands commas and whitespace were removed (counts per file in `CONVERSION_LOG.csv`, column clean_counts). No rounding, no percent or unit conversion, nothing estimated, interpolated or filled. Workbook cells that Excel stores as numbers were written with Python `repr` (shortest exact decimal); the verifier compared them as decimals.
3. **Missing stays missing.** `N/A`, `--`, dashes, `na`, blanks become an empty cell, never 0. A text cell in a numeric column (e.g. a dash character) became empty and is counted (non_numeric_cell_to_empty). A real `0` printed by the source stays `0`.
4. **Distributions are wide.** Components sit in their own columns as the source gives them (`income`, `qualified_income`, `short_term_capital_gain`, `long_term_capital_gain`, `return_of_capital`, `other`, `capital_gain_unsplit`). Sources that print one amount per row by TYPE (Vanguard workbook, Fidelity workbook, old loop files) were mapped into the matching component column; sources that print only one single amount (Yahoo-format, Digrin, iShares, manual files) fill `total_per_share` and say so in `type_as_published`. `total_per_share` is never computed from components. One output row per source row (a date with two source rows stays two rows).
5. **Yahoo-format full-history files** (`Ticker,Date,Open,High,Low,Close,Volume,AdjClose,Dividend,SplitRatio`) give price rows; non-zero `Dividend` values also give distribution rows (ex_date = the row date) and `SplitRatio` other than 0/1 gives split rows. Zeros are not written as distributions or splits.
6. **Only data from 2016-11-10 on is written** (user decision: analysis window). Rows dated before it are not written and are counted per file in `CONVERSION_LOG.csv` (`skipped`): prices/series/splits by their date, distributions by ex-date (record or payable date if there is none), annual series by calendar year (2016 kept whole). `facts`, `sec_annual_filings` and `other_tables` are not cut. Exception (user decision): monthly series whose every date is the 1st of a month (CPI, Shiller, ...) keep the observation of the month that contains the window start, 2016-11-01. To rebuild the full history set `FROM_DATE = ""` in `standardize.py` and run `run.py --execute`. Rows dated after 2026-11-11 are not written either.
7. **Skipped on purpose** (all listed in `CONVERSION_LOG.csv`): per-ticker SEC slices (the combined tables are converted once), raw `icf.xlsx`/`rwr.xlsx`/`USRT.xlsx` (day/month swapped dates; the repaired copies are converted), the `.numbers` GLD file (cannot be read; GLD closes exist in other sources), Digrin forecast/metric columns and screenshots, Invesco/Schwab per-ticker sheets (repeat of the combined sheet; row counts compared in the log), PDFs/HTML/JSON/TXT/DOCX documents (not tabular; they stay in ASSET_DATA_COMPILED). Source columns not carried into the canonical tables (the files stay in ASSET_DATA_COMPILED): Digrin adjusted_price/close_price, the old BND file's distribution_yield_as_published, Fidelity workbook fund_number/source_url/retrieval_date, zeros of the Yahoo-format Dividend/SplitRatio columns, calendar helper columns (year/month) of the CPI tables. The full list is `VERIFICATION_REPORT.csv` (check B).
8. **Domain folders** are only a partition. A ticker is placed by a fixed list (bond, TIPS, cash, gold/commodity, crypto, real-estate tickers) and otherwise by the source's own folder, so a few products can sit in a different folder than you expect; use `products.csv` to find them.
9. `series.frequency` is filled only where the file name or a column says it; `price_field` is the source column name, not an interpretation.
11. **Day/month order of numeric dates (11/05/2026 or 11-05-2026) is decided once per source file, never per cell:** a value with a part above 12 settles it for the whole file (slash and dash variants of a column count together; the VNQ file mixes both), otherwise the order that keeps the date column sorted. A file where this cannot be decided gets its ambiguous dates left unparsed and logged, never guessed (none of the converted files needed this). The order found is in the `note` of `CONVERSION_LOG.csv` (`date_order: ...`). Result: all slash dates are month-first, the Schwab SWAGX and Vanguard VSGAX manual dividend files are day-first.
10. `ex_date` for the iShares file is the row's `As Of` date (the file prints one date per row plus an Ex-Dividends amount). Fidelity's `total_for_ex_date_as_printed` repeats on each row of that ex date; do not sum it.

## Quality and licence
All tier / source-class / redistribution / licence facts are in `sources.csv` (join on `source_file`; for zip members use the part before `::`). Data from iShares, S&P, ICE, Nasdaq, Yahoo, Digrin stays on this laptop (see ASSET_DATA_COMPILED README). Notes carried: B0029 old registrations with empty income column (prefer B0044/B0110), unrepaired raw real-estate workbooks (not converted).

## How it was checked
`verify.py` (separate code from the converter): (A) 200 random rows per output table plus 4 random rows of every source file, re-located in the source by `source_file`+`source_row`; each output number/date is compared with the source column that means that field (so a swapped short/long-term gain or ex/record date would be caught; `mutation_test.py` proves it) and the product id with the source's ticker column or file name; (B) for each converted file every source numeric column must reappear in the output, else it is listed (`VERIFICATION_REPORT.csv`); (C) other tables and SEC tables compared cell by cell in full; (D) the output dates of every (source file, product) must run in one direction, which would expose a wrongly read day/month (found and fixed one such case in a first run: VNQ). Also compared: where two sources hold the same product and date the closes agree (36 product/source pairs, all >99% identical within 1 cent). See `VERIFICATION_SUMMARY.md`.

## Reading it
```python
import pandas as pd, glob
prices = pd.concat(pd.read_csv(f, dtype=str) for f in glob.glob('*/prices.csv'))   # dtype=str keeps the printed text; convert columns you need
```
