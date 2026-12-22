# Verification summary

Run `python -I _build\verify.py`; details in `VERIFICATION_REPORT.csv`.

| check | items | with problems |
|---|---|---|
| A: 200 random rows per output table + 4 random rows of EVERY source file, re-read in the source and compared field by field against the source column that carries that field (plus ticker/product id) | 32 | 0 |
| C: other_tables / sec_annual_filings compared cell by cell | 80 | 0 |
| D (coverage): (source file, product/series) groups checked | 1359 | 0 |
| D: (source file, product) groups whose dates run against the file's direction | 0 | 0 |
| B: source numeric columns not found in the output (each listed; explained below) | 43 | 43 |

Also (scripts in `_build\`): `mutation_test.py` feeds deliberately wrong rows (ST/LT swapped, record/payable swapped, wrong ticker, amount in wrong component, open/high swapped) to the verifier and requires them to be flagged (passed); `product_id_check.py` lists product ids that are not ticker-shaped (the remaining ones are annuity product names, crypto pairs, BRK-B, GOLD_PRICE, IVV_2 as printed in the iShares file); `cross_source_check.py` compares closes of the same product/date across different sources (36 pairs, all identical within 1 cent).


## E: window start (nothing older than 2016-11-10)

- `distributions`: earliest date 2016-11-14; latest 2026-11-03 -> ok
- `prices`: earliest date 2016-11-10; latest 2026-11-10 -> ok
- `series`: earliest date 2016-11-01; latest 2026-11-06 -> ok
- `series_annual`: earliest date 2016; latest  -> ok
- `splits`: earliest date 2024-10-11; latest 2026-04-21 -> ok

## Source columns that are not in the output (B), by reason

- 22 x Yahoo-format Dividend/SplitRatio zeros: by rule zeros are not written as distributions/splits
- 16 x calendar fields (year/month/published_decimals) that the output holds as the date
- 3 x descriptive/id column (fund_number, distribution type '1250', yield text)
- 2 x Digrin adjusted_price/close_price (prices at the ex-date, not distribution data)

Any line starting with 'other:' needs a look (source column not carried and not explained).
