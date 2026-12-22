# DATA INVENTORY: what we have, what is complete, what is not

Generated 2026-11-11 from the standardised tables in this folder (`prices.csv`, `distributions.csv`, `series.csv`, ...), which contain only rows dated **2016-11-10 or later** (analysis window). Per-product detail for every product: `DATA_INVENTORY_PRODUCTS.csv`. Rebuild: `python -I _build\make_inventory_md.py`.

**Nothing in this file is estimated.** Statuses are rules applied to the rows that exist. 'Synthetic / fill' ideas are listed only as options at the end; none was applied.

## 0. How to read the statuses

- **Window:** 2016-11-10 to the latest data (about 2026-11-06 .. 2026-11-10). A normal US-traded product has about 2,512 trading days in it (the length of the Nasdaq 10-year AGG file, used as the trading calendar).
- **Price status** (best source of the product): `COMPLETE` = starts within 2016-11-14, ends within 5 days of the last market day, at least 99% of the trading days between first and last present, no gap above 7 days (crypto/gold: no gap above 6 days). `COMPLETE (short history)` = same but the product only starts later (inception after the window start; not a data defect). `PARTIAL` = starts late for no known reason, ends early, or has holes. `NONE` = no price rows.
- **Distribution status:** `COMPLETE-LOOKING` = payments exist from the start of the window to mid-2026 with a payment in every year 2017-2025 and no gap above 200 days (this cannot prove no payment is missing; it only finds obvious holes). `CHECK` = one of those tests failed (reason given). `NONE in files` = no distribution rows for the product (may be legitimate: gold, bitcoin, some stocks).
- **Tax split per payment:** `YES` = at least 90% of payment dates carry a printed qualified-income, short-term-gain, long-term-gain or return-of-capital figure (a printed 0 counts, an empty cell does not). `PARTIAL` = some. `NO` = only an amount (or only income), so the tax character of the payment is unknown.
- **SEC annual tax character:** the fund's annual report (N-CSR) tax-character note exists for some fiscal years: it gives yearly fund-level percentages, not per payment.
- **Overall** combines the three for the back-test: READY / PRICES + AMOUNTS only / GAPS.

## 1. Summary

Products with any price or distribution row: **776**.

| group | products | price COMPLETE | price COMPLETE (short history) | price PARTIAL | distributions complete-looking | distributions CHECK | no distribution rows | tax split YES | tax split PARTIAL | tax split NO |
|---|---|---|---|---|---|---|---|---|---|---|
| PDF universe (46 tickers) | 46 | 40 | 4 | 2 | 31 | 8 | 7 | 17 | 10 | 12 |
| 137 ETFs (teammates' list) | 137 | 133 | 4 | 0 | 118 | 6 | 13 | 6 | 39 | 79 |
| 69 mutual funds | 69 | 60 | 9 | 0 | 31 | 36 | 2 | 3 | 29 | 35 |
| 16 REIT stocks | 16 | 15 | 1 | 0 | 11 | 5 | 0 | 0 | 0 | 16 |
| 515 equities | 515 | 461 | 54 | 0 | 10 | 4 | 501 | 0 | 0 | 14 |
| everything else | 24 | 17 | 5 | 2 | 5 | 3 | 16 | 1 | 0 | 7 |

A product can sit in several groups, so rows overlap.

**Source quirks to know about:** the iShares NAV files (and the loop NAV files copied from them) contain calendar-day NAV dates including weekends (e.g. IJH: 3,238 dates, 666 of them Saturdays/Sundays) while the Nasdaq-style closes have trading days only (2,510); the two are different series. Where a product has several sources the table uses the one that covers most trading days; all sources are listed in `products.csv`. Prices of different sources agree to the cent on shared days (checked on 36 product/source pairs).

## 2. The 46-ticker universe of the asset-class PDF: product by product

Sorted by asset-class folder. `P` = price status, `D` = distribution status, `Tax` = per-payment tax split, `SEC` = annual tax-character fiscal years available.

| ticker | class folder | P | price first..last (days) | D | distribution events first..last | Tax | SEC | overall / notes |
|---|---|---|---|---|---|---|---|---|
| AOK | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-09 (2515) | COMPLETE-LOOKING | 120 events 2016-12-02..2026-11-03 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 3 dates that are not trading days of the Nasdaq calendar |
| AOM | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-09 (2515) | COMPLETE-LOOKING | 40 events 2016-12-28..2026-10-02 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 3 dates that are not trading days of the Nasdaq calendar |
| AOR | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-09 (2515) | COMPLETE-LOOKING | 40 events 2016-12-28..2026-10-02 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 3 dates that are not trading days of the Nasdaq calendar |
| EFA | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-09 (2512) | CHECK | 21 events 2016-12-21..2026-06-15 | YES |  | **GAPS (see notes)** - last payment 2026-06-15; 2 sources |
| FNCMX | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-09 (2512) | CHECK | 10 events 2016-12-27..2025-12-26 | NO (amount only / no components) |  | **GAPS (see notes)** - last payment 2025-12-26; largest gap 368 days |
| FXAIX | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 41 events 2016-12-16..2026-10-02 | NO (amount only / no components) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** |
| IJH | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-06 (3238) | COMPLETE-LOOKING | 40 events 2016-12-21..2026-09-15 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 727 dates that are not trading days of the Nasdaq calendar; 2 sources |
| ITOT | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-06 (2513) | COMPLETE-LOOKING | 41 events 2016-12-21..2026-09-15 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar; 2 sources |
| IVV | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-06 (2513) | COMPLETE-LOOKING | 41 events 2016-12-21..2026-09-15 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar; 2 sources |
| IWM | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-06 (2513) | COMPLETE-LOOKING | 40 events 2016-12-22..2026-09-15 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar; 3 sources |
| QQQ | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 41 events 2016-12-16..2026-09-21 | PARTIAL (21 of 41 payments) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 2 sources |
| QQQM | 02 ETFs & mutual funds | COMPLETE (short history) | 2020-10-13..2026-11-05 (1524) | CHECK | 24 events 2020-12-21..2026-09-21 | PARTIAL (17 of 24 payments) |  | **GAPS (see notes)** - starts 2020-10-13 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days; first payment 2020-12-21; no payment in 2017,2018,2019; 3 sources |
| SPY | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 40 events 2016-12-16..2026-09-18 | PARTIAL (6 of 40 payments) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 3 sources |
| VBIAX | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 40 events 2016-12-23..2026-09-28 | NO (amount only / no components) | 12 fiscal years + Vanguard ST/LT | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing (annual SEC tax character available)** - 3 sources |
| VFIAX | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 40 events 2016-12-21..2026-09-28 | NO (amount only / no components) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 2 sources |
| VGT | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 40 events 2016-12-14..2026-09-23 | NO (amount only / no components) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 2 sources |
| VOO | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 40 events 2016-12-22..2026-09-28 | NO (amount only / no components) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 2 sources |
| VTI | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 40 events 2016-12-20..2026-09-28 | NO (amount only / no components) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 3 sources |
| VWO | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-09 (2512) | COMPLETE-LOOKING | 39 events 2016-12-20..2026-09-18 | NO (amount only / no components) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 3 sources |
| VXUS | 02 ETFs & mutual funds | COMPLETE | 2016-11-10..2026-11-09 (2512) | COMPLETE-LOOKING | 40 events 2016-12-20..2026-09-18 | NO (amount only / no components) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 3 sources |
| AGG | 03 Bonds / nominal Treasuries | COMPLETE | 2016-11-10..2026-11-09 (2514) | COMPLETE-LOOKING | 120 events 2016-12-01..2026-11-02 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar |
| BND | 03 Bonds / nominal Treasuries | COMPLETE | 2016-11-10..2026-11-09 (2512) | COMPLETE-LOOKING | 120 events 2016-12-01..2026-11-02 | NO (amount only / no components) | 12 fiscal years + Vanguard ST/LT | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing (annual SEC tax character available)** - 4 sources |
| HYG | 03 Bonds / nominal Treasuries | COMPLETE | 2016-11-10..2026-11-09 (2514) | COMPLETE-LOOKING | 120 events 2016-12-01..2026-11-02 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar |
| IEF | 03 Bonds / nominal Treasuries | COMPLETE | 2016-11-10..2026-11-09 (2514) | COMPLETE-LOOKING | 120 events 2016-12-01..2026-11-02 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar; 2 sources |
| LQD | 03 Bonds / nominal Treasuries | COMPLETE | 2016-11-10..2026-11-09 (2514) | COMPLETE-LOOKING | 120 events 2016-12-01..2026-11-02 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar; 2 sources |
| MUB | 03 Bonds / nominal Treasuries | COMPLETE | 2016-11-10..2026-11-09 (2514) | COMPLETE-LOOKING | 120 events 2016-12-01..2026-11-02 | PARTIAL (60 of 120 payments) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar; 2 sources |
| SHY | 03 Bonds / nominal Treasuries | COMPLETE | 2016-11-10..2026-11-09 (2514) | COMPLETE-LOOKING | 120 events 2016-12-01..2026-11-02 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar; 2 sources |
| TLT | 03 Bonds / nominal Treasuries | COMPLETE | 2016-11-10..2026-11-09 (2514) | COMPLETE-LOOKING | 120 events 2016-12-01..2026-11-02 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar; 2 sources |
| SCHP | 04 TIPS | COMPLETE | 2016-11-10..2026-11-09 (2512) | CHECK | 97 events 2016-12-01..2026-11-02 | PARTIAL (66 of 97 payments) |  | **GAPS (see notes)** - largest gap 257 days; 3 sources |
| TIP | 04 TIPS | COMPLETE | 2016-11-10..2026-11-09 (2514) | COMPLETE-LOOKING | 120 events 2016-12-01..2026-11-02 | PARTIAL (58 of 120 payments) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar; 2 sources |
| BIL | 05 Cash & T-bills | COMPLETE | 2016-11-10..2026-11-09 (2512) | COMPLETE-LOOKING | 120 events 2016-12-01..2026-11-02 | PARTIAL (17 of 120 payments) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** |
| SGOV | 05 Cash & T-bills | COMPLETE (short history) | 2020-05-26..2026-11-09 (1626) | CHECK | 77 events 2020-07-01..2026-11-02 | YES |  | **GAPS (see notes)** - starts 2020-05-26 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar; first payment 2020-07-01; no payment in 2017,2018,2019; 2 sources |
| SPAXX | 05 Cash & T-bills | COMPLETE | 2016-11-10..2026-11-05 (2510) | NONE in files | 0 events .. | n/a | 12 fiscal years | **PRICES ready; no distribution rows (check if the product pays any)** |
| VMFXX | 05 Cash & T-bills | COMPLETE | 2016-11-10..2026-11-05 (2510) | CHECK | 63 events 2017-07-31..2024-04-30 | NO (amount only / no components) | 14 fiscal years + Vanguard ST/LT | **GAPS (see notes)** - first payment 2017-07-31; last payment 2024-04-30; no payment in 2021,2025; 2 sources |
| DBC | 06 Gold & commodities | COMPLETE | 2016-11-10..2026-11-09 (2512) | CHECK | 6 events 2018-12-24..2025-12-22 | PARTIAL (2 of 6 payments) |  | **GAPS (see notes)** - first payment 2018-12-24; last payment 2025-12-22; no payment in 2017,2020,2021; 2 sources |
| GLD | 06 Gold & commodities | COMPLETE | 2016-11-10..2026-11-09 (2512) | NONE in files | 0 events .. | n/a |  | **PRICES ready; no distribution rows (check if the product pays any)** |
| IAU | 06 Gold & commodities | COMPLETE | 2016-11-10..2026-11-09 (2514) | NONE in files | 0 events .. | n/a |  | **PRICES ready; no distribution rows (check if the product pays any)** - 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar |
| PDBC | 06 Gold & commodities | COMPLETE | 2016-11-10..2026-11-09 (2512) | CHECK | 11 events 2016-12-16..2025-12-22 | PARTIAL (2 of 11 payments) |  | **GAPS (see notes)** - last payment 2025-12-22; largest gap 371 days; 3 sources |
| BTC | 07 Bitcoin & Ethereum | PARTIAL | 2019-03-08..2026-11-06 (2726) | NONE in files | 0 events .. | n/a |  | **GAPS (see notes)** - starts 2019-03-08; largest gap 46 days |
| ETH | 07 Bitcoin & Ethereum | PARTIAL | 2019-03-08..2026-11-06 (2726) | NONE in files | 0 events .. | n/a |  | **GAPS (see notes)** - starts 2019-03-08; largest gap 46 days |
| FBTC | 07 Bitcoin & Ethereum | COMPLETE (short history) | 2024-01-11..2026-11-09 (710) | NONE in files | 0 events .. | n/a |  | **PRICES ready; no distribution rows (check if the product pays any)** - starts 2024-01-11 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| IBIT | 07 Bitcoin & Ethereum | COMPLETE (short history) | 2024-01-05..2026-11-09 (716) | NONE in files | 0 events .. | n/a |  | **PRICES ready; no distribution rows (check if the product pays any)** - starts 2024-01-05 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar |
| IYR | 08 Real estate (listed REIT / fund) | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 40 events 2016-12-21..2026-09-15 | YES |  | **READY (price + distributions + tax split)** |
| RWR | 08 Real estate (listed REIT / fund) | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 40 events 2016-12-16..2026-09-21 | NO (amount only / no components) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 3 sources |
| VNQ | 08 Real estate (listed REIT / fund) | COMPLETE | 2016-11-10..2026-11-10 (2513) | COMPLETE-LOOKING | 40 events 2016-12-22..2026-09-23 | YES |  | **READY (price + distributions + tax split)** - 100.0% of trading days between first and last; largest gap 4 days; 1 dates that are not trading days of the Nasdaq calendar; 3 sources |
| XLRE | 08 Real estate (listed REIT / fund) | COMPLETE | 2016-11-10..2026-11-05 (2510) | COMPLETE-LOOKING | 40 events 2016-12-16..2026-09-21 | PARTIAL (6 of 40 payments) |  | **PRICES + DISTRIBUTION AMOUNTS ready; per-payment tax split missing** - 3 sources |

Index / non-fund series of the PDF universe are in section 4.

## 3. Everything that is NOT complete (all products)

### 3a. Price PARTIAL or NONE (4 products)

| product | groups | price first..last | note |
|---|---|---|---|
| BTC | PDF46 | 2019-03-08..2026-11-06 | starts 2019-03-08; largest gap 46 days |
| ETH | PDF46 | 2019-03-08..2026-11-06 | starts 2019-03-08; largest gap 46 days |
| GOLD_PRICE |  | 2016-11-10..2026-11-03 | ends 2026-11-03 |
| USDT |  | 2019-03-08..2026-11-06 | starts 2019-03-08; largest gap 210 days |

### 3b. Price COMPLETE (short history) - product starts after 2016-11-10 (75 products)

| product | groups | price first..last | note |
|---|---|---|---|
| ABNB | EQ515 | 2020-12-10..2026-11-06 | starts 2020-12-10 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| ALAB | EQ515 | 2024-03-20..2026-11-06 | starts 2024-03-20 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| AMCR | EQ515 | 2019-06-11..2026-11-06 | starts 2019-06-11 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| APP | EQ515 | 2021-04-15..2026-11-06 | starts 2021-04-15 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| ARM | EQ515 | 2023-09-14..2026-11-06 | starts 2023-09-14 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| BAR |  | 2017-08-31..2026-11-06 | starts 2017-08-31 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| BE | EQ515 | 2018-07-25..2026-11-06 | starts 2018-07-25 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| BKLC | ETF137 | 2020-04-09..2026-11-05 | starts 2020-04-09 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| BKR | EQ515 | 2017-07-05..2026-11-06 | starts 2017-07-05 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| BTCUSDT |  | 2019-03-08..2026-11-06 | starts 2019-03-08 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); largest gap 1 days |
| CARR | EQ515 | 2020-03-19..2026-11-06 | starts 2020-03-19 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| CEG | EQ515 | 2022-01-19..2026-11-06 | starts 2022-01-19 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| COHR | EQ515 | 2022-09-08..2026-11-06 | starts 2022-09-08 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| COIN | EQ515 | 2021-04-14..2026-11-06 | starts 2021-04-14 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| CRWD | EQ515 | 2019-06-12..2026-11-06 | starts 2019-06-12 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| CRWV | EQ515 | 2025-03-28..2026-11-06 | starts 2025-03-28 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| CVNA | EQ515 | 2017-04-28..2026-11-06 | starts 2017-04-28 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| DASH | EQ515 | 2020-12-09..2026-11-06 | starts 2020-12-09 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| DD | EQ515 | 2017-09-01..2026-11-06 | starts 2017-09-01 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| DDOG | EQ515 | 2019-09-19..2026-11-06 | starts 2019-09-19 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| DELL | EQ515 | 2018-12-20..2026-11-06 | starts 2018-12-20 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| DOW | EQ515 | 2019-03-20..2026-11-06 | starts 2019-03-20 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| ETHUSDT |  | 2019-03-08..2026-11-06 | starts 2019-03-08 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); largest gap 1 days |
| EVRG | EQ515 | 2018-06-05..2026-11-06 | starts 2018-06-05 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| EXE | EQ515 | 2021-02-10..2026-11-06 | starts 2021-02-10 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FBTC | PDF46 | 2024-01-11..2026-11-09 | starts 2024-01-11 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FDXF | EQ515 | 2026-05-27..2026-11-06 | starts 2026-05-27 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FECGX | MF69 | 2019-07-16..2026-11-05 | starts 2019-07-16 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FER | EQ515 | 2023-07-25..2026-11-06 | starts 2023-07-25 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FERG | EQ515 | 2019-05-16..2026-11-06 | starts 2019-05-16 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FIMVX | MF69 | 2019-07-16..2026-11-05 | starts 2019-07-16 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FISVX | MF69 | 2019-07-16..2026-11-05 | starts 2019-07-16 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FMDGX | MF69 | 2019-07-16..2026-11-05 | starts 2019-07-16 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FNBGX | MF69 | 2017-10-10..2026-11-05 | starts 2017-10-10 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FOXA | EQ515 | 2019-02-28..2026-11-06 | starts 2019-02-28 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| FUAMX | MF69 | 2017-10-10..2026-11-05 | starts 2017-10-10 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| GEHC | EQ515 | 2022-12-15..2026-11-06 | starts 2022-12-15 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| GEV | EQ515 | 2024-03-27..2026-11-06 | starts 2024-03-27 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| GLDM |  | 2018-06-26..2026-11-06 | starts 2018-06-26 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| HLT | EQ515 | 2017-01-04..2026-11-06 | starts 2017-01-04 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| HONA | EQ515 | 2026-06-15..2026-11-06 | starts 2026-06-15 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| HOOD | EQ515 | 2021-07-29..2026-11-06 | starts 2021-07-29 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| IBIT | PDF46 | 2024-01-05..2026-11-09 | starts 2024-01-05 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar |
| INVH | EQ515 | 2017-02-01..2026-11-06 | starts 2017-02-01 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| IR | EQ515 | 2017-05-12..2026-11-06 | starts 2017-05-12 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| IVV_2 |  | 2024-03-14..2026-11-06 | starts 2024-03-14 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days; 1 dates that are not trading days of the Nasdaq calendar |
| KDP | EQ515 | 2018-07-10..2026-11-06 | starts 2018-07-10 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| LIN | EQ515 | 2023-03-02..2026-11-06 | starts 2023-03-02 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| MRNA | EQ515 | 2018-12-07..2026-11-06 | starts 2018-12-07 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| OKTA | EQ515 | 2017-04-07..2026-11-06 | starts 2017-04-07 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| OTIS | EQ515 | 2020-03-19..2026-11-06 | starts 2020-03-19 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| PDD | EQ515 | 2018-07-26..2026-11-06 | starts 2018-07-26 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| PLTR | EQ515 | 2020-09-30..2026-11-06 | starts 2020-09-30 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| Q | EQ515 | 2025-10-27..2026-11-06 | starts 2025-10-27 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| QNDX | ETF137 | 2026-06-24..2026-11-05 | starts 2026-06-24 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| QQQM | ETF137+PDF46 | 2020-10-13..2026-11-05 | starts 2020-10-13 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| RDDT | EQ515 | 2024-03-21..2026-11-06 | starts 2024-03-21 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| RKLB | EQ515 | 2020-11-16..2026-11-06 | starts 2020-11-16 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| SGOV | PDF46 | 2020-05-26..2026-11-09 | starts 2020-05-26 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading days of the Nasdaq calendar |
| SKYD | EQ515 | 2025-08-07..2026-11-06 | starts 2025-08-07 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| SNDK | EQ515 | 2025-02-13..2026-11-06 | starts 2025-02-13 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| SOLV | EQ515 | 2024-03-26..2026-11-06 | starts 2024-03-26 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| SPCX | EQ515 | 2026-06-12..2026-11-06 | starts 2026-06-12 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| SW | EQ515 | 2024-07-08..2026-11-06 | starts 2024-07-08 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| SWAGX | MF69 | 2017-02-23..2026-11-05 | starts 2017-02-23 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| SWLVX | MF69 | 2017-12-20..2026-11-05 | starts 2017-12-20 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| SWMCX | MF69 | 2017-12-20..2026-11-05 | starts 2017-12-20 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| TRI | EQ515 | 2023-06-23..2026-11-06 | starts 2023-06-23 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| UBER | EQ515 | 2019-05-10..2026-11-06 | starts 2019-05-10 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| VICI | EQ515+REIT16 | 2017-10-18..2026-11-06 | starts 2017-10-18 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| VLTO | EQ515 | 2023-09-27..2026-11-06 | starts 2023-09-27 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| VRT | EQ515 | 2018-07-30..2026-11-06 | starts 2018-07-30 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| VTRS | EQ515 | 2020-11-12..2026-11-06 | starts 2020-11-12 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |
| VYLR | EQ515 | 2026-10-01..2026-11-06 | starts 2026-10-01 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 3 days |
| XLC | ETF137 | 2018-06-19..2026-11-05 | starts 2018-06-19 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days |

### 3c. Distributions to check (56 products)

| product | groups | events first..last | note |
|---|---|---|---|
| BKLC | ETF137 | 25: 2020-07-01..2026-07-01 | first payment 2020-07-01; no payment in 2017,2018,2019 |
| DBC | PDF46 | 6: 2018-12-24..2025-12-22 | first payment 2018-12-24; last payment 2025-12-22; no payment in 2017,2020,2021; 2 sources |
| DOC | EQ515+REIT16 | 52: 2017-02-13..2026-10-19 | first payment 2017-02-13 |
| EEM |  | 21: 2016-12-21..2026-06-15 | last payment 2026-06-15 |
| EFA | PDF46 | 21: 2016-12-21..2026-06-15 | last payment 2026-06-15; 2 sources |
| FBGRX | MF69 | 18: 2016-12-09..2026-09-11 | largest gap 364 days |
| FBIFX | MF69 | 20: 2016-12-28..2026-05-08 | last payment 2026-05-08; largest gap 236 days |
| FCPVX | MF69 | 22: 2016-12-02..2026-09-11 | largest gap 280 days |
| FECGX | MF69 | 14: 2019-12-20..2026-08-14 | first payment 2019-12-20; no payment in 2017,2018; 2 sources |
| FIMVX | MF69 | 15: 2019-12-20..2026-08-14 | first payment 2019-12-20; no payment in 2017,2018; 2 sources |
| FIPDX | MF69 | 19: 2016-12-23..2026-10-02 | largest gap 368 days |
| FIPFX | MF69 | 20: 2016-12-28..2026-05-08 | last payment 2026-05-08; largest gap 236 days |
| FISVX | MF69 | 15: 2019-12-20..2026-08-14 | first payment 2019-12-20; no payment in 2017,2018; 2 sources |
| FLCOX | MF69 | 19: 2016-12-23..2025-12-19 | last payment 2025-12-19 |
| FMDGX | MF69 | 14: 2019-12-20..2025-12-19 | first payment 2019-12-20; last payment 2025-12-19; no payment in 2017,2018; 2 sources |
| FNBGX | MF69 | 111: 2017-10-31..2026-09-30 | first payment 2017-10-31; 2 sources |
| FNCMX | PDF46 | 10: 2016-12-27..2025-12-26 | last payment 2025-12-26; largest gap 368 days |
| FPADX | MF69 | 10: 2016-12-09..2025-12-12 | last payment 2025-12-12; largest gap 378 days |
| FRESX | MF69 | 34: 2016-12-16..2026-09-04 | largest gap 266 days |
| FSENX | MF69 | 20: 2016-12-16..2026-04-10 | last payment 2026-04-10; largest gap 370 days |
| FSMDX | MF69 | 20: 2016-12-16..2025-12-19 | last payment 2025-12-19 |
| FSMVX | MF69 | 16: 2016-12-09..2026-03-13 | last payment 2026-03-13; largest gap 371 days |
| FSPGX | MF69 | 19: 2016-12-23..2026-06-26 | last payment 2026-06-26; largest gap 364 days |
| FSPHX | MF69 | 15: 2016-12-16..2026-04-10 | last payment 2026-04-10; no payment in 2023 |
| FSPTX | MF69 | 17: 2016-12-02..2026-04-10 | last payment 2026-04-10; largest gap 609 days |
| FSSNX | MF69 | 18: 2016-12-16..2026-06-26 | last payment 2026-06-26; largest gap 371 days |
| FSTGX | MF69 | 8: 2016-12-02..2025-12-17 | last payment 2025-12-17; no payment in 2018,2019,2022 |
| FTIHX | MF69 | 12: 2016-12-16..2025-12-12 | last payment 2025-12-12; largest gap 364 days |
| FUAMX | MF69 | 10: 2016-12-02..2025-12-17 | last payment 2025-12-17; no payment in 2017,2019,2023 |
| IVV_2 |  | 32: 2024-04-02..2026-11-03 | first payment 2024-04-02; no payment in 2017,2018,2019,2020,2021,2022,2023 |
| MAA | EQ515+REIT16 | 40: 2017-01-11..2026-10-15 | first payment 2017-01-11 |
| NNN | REIT16 | 40: 2017-01-27..2026-10-30 | first payment 2017-01-27; 2 sources |
| NOBL | ETF137 | 35: 2017-03-22..2026-09-23 | first payment 2017-03-22; no payment in 2022 |
| PDBC | PDF46 | 11: 2016-12-16..2025-12-22 | last payment 2025-12-22; largest gap 371 days; 3 sources |
| PRDSX | MF69 | 10: 2016-12-14..2025-12-15 | last payment 2025-12-15; largest gap 367 days |
| QNDX | ETF137 | 1: 2026-09-21..2026-09-21 | first payment 2026-09-21; no payment in 2017,2018,2019,2020,2021,2022,2023,2024,2025 |
| QQQM | ETF137+PDF46 | 24: 2020-12-21..2026-09-21 | first payment 2020-12-21; no payment in 2017,2018,2019; 3 sources |
| RPMGX | MF69 | 10: 2016-12-14..2025-12-11 | last payment 2025-12-11; largest gap 367 days |
| SCHP | PDF46 | 97: 2016-12-01..2026-11-02 | largest gap 257 days; 3 sources |
| SFENX | MF69 | 12: 2016-12-19..2025-12-19 | last payment 2025-12-19; largest gap 371 days |
| SGOV | PDF46 | 77: 2020-07-01..2026-11-02 | first payment 2020-07-01; no payment in 2017,2018,2019; 2 sources |
| SWAGX | MF69 | 118: 2017-02-28..2026-10-30 | first payment 2017-02-28; 2 sources |
| SWISX | MF69 | 10: 2016-12-19..2025-12-19 | last payment 2025-12-19; largest gap 371 days |
| SWLVX | MF69 | 9: 2018-12-21..2025-12-12 | first payment 2018-12-21; last payment 2025-12-12; no payment in 2017 |
| SWMCX | MF69 | 9: 2018-12-21..2025-12-12 | first payment 2018-12-21; last payment 2025-12-12; no payment in 2017 |
| SWPPX | MF69 | 11: 2016-12-19..2025-12-12 | last payment 2025-12-12; largest gap 371 days |
| SWSSX | MF69 | 10: 2016-12-19..2025-12-12 | last payment 2025-12-12; largest gap 371 days |
| VEMAX | MF69 | 38: 2016-12-19..2026-06-18 | last payment 2026-06-18; 2 sources |
| VICI | EQ515+REIT16 | 35: 2018-03-28..2026-09-17 | first payment 2018-03-28; no payment in 2017 |
| VIOO | ETF137 | 10: 2016-12-22..2025-12-22 | last payment 2025-12-22; largest gap 372 days |
| VMFXX | MF69+PDF46 | 63: 2017-07-31..2024-04-30 | first payment 2017-07-31; last payment 2024-04-30; no payment in 2021,2025; 2 sources |
| VNQI |  | 18: 2016-12-20..2025-12-19 | last payment 2025-12-19; largest gap 369 days |
| VTAPX | MF69 | 33: 2016-12-13..2026-10-01 | largest gap 374 days; 2 sources |
| VTHRX | MF69 | 10: 2016-12-28..2025-12-23 | last payment 2025-12-23; largest gap 369 days; 2 sources |
| WELL | EQ515+REIT16 | 39: 2017-02-03..2026-08-12 | first payment 2017-02-03 |
| XLC | ETF137 | 33: 2018-09-21..2026-09-21 | first payment 2018-09-21; no payment in 2017 |

### 3d. Funds / ETFs / REITs with NO distribution rows (21; excluding the 515 stock list)

BTC, ETH, FBTC, FCOM, FDIS, FENY, FHLC, FIDU, FMAT, FNCL, FREL, FSTA, FTEC, FUTY, GLD, IAU, IBIT, ONEQ, SMH, SPAXX, SWVXX

The 515 listed stocks (`original_equities.zip`) were delivered as prices only; stock dividends exist only where a Yahoo dividend file was supplied (22 files, mostly REIT stocks).

### 3e. PDF-universe products with distributions but WITHOUT a per-payment tax split (22)

| product | split status | SEC annual tax character | note |
|---|---|---|---|
| BIL | PARTIAL (17 of 120 payments) | none | B0020__T-BIL__BIL_distributions.csv |
| BND | NO (amount only / no components) | 12 fiscal years + Vanguard ST/LT (FY2015-19) | bnd_dividend.csv |
| DBC | PARTIAL (2 of 6 payments) | none | DBC.csv |
| FNCMX | NO (amount only / no components) | none | FNCMX.csv |
| FXAIX | NO (amount only / no components) | none | FXAIX.csv |
| MUB | PARTIAL (60 of 120 payments) | none | B0017__T-MUB__mub_distributions.csv |
| PDBC | PARTIAL (2 of 11 payments) | none | PDBC.csv |
| QQQ | PARTIAL (21 of 41 payments) | none | Invesco_Combined_Dividends_Distributions.xlsx |
| QQQM | PARTIAL (17 of 24 payments) | none | Invesco_Combined_Dividends_Distributions.xlsx |
| RWR | NO (amount only / no components) | none | B0027__T-RWR__RWR_distribution.csv |
| SCHP | PARTIAL (66 of 97 payments) | none | SCHP_distributions.csv |
| SPY | PARTIAL (6 of 40 payments) | none | B0050__T-SPY__SPY_distribution.csv |
| TIP | PARTIAL (58 of 120 payments) | none | B0017__T-TIP__tip_distributions.csv |
| VBIAX | NO (amount only / no components) | 12 fiscal years + Vanguard ST/LT (FY2015-19) | Vanguard_Digrin_Distributions_24_Funds.zip |
| VFIAX | NO (amount only / no components) | none | Vanguard_Digrin_Distributions_24_Funds.zip |
| VGT | NO (amount only / no components) | none | Vanguard_ETF_Dividends_Distributions_Combined.xlsx |
| VMFXX | NO (amount only / no components) | 14 fiscal years + Vanguard ST/LT (FY2015-19) | Vanguard_Digrin_Distributions_24_Funds.zip |
| VOO | NO (amount only / no components) | none | Vanguard_ETF_Dividends_Distributions_Combined.xlsx |
| VTI | NO (amount only / no components) | none | Vanguard_ETF_Dividends_Distributions_Combined.xlsx |
| VWO | NO (amount only / no components) | none | vwo_dividend.csv |
| VXUS | NO (amount only / no components) | none | vxus_dividend.csv |
| XLRE | PARTIAL (6 of 40 payments) | none | spdr_ETFs_dividends.csv |

## 4. Rates, indices, CPI, factors and other series (`series.csv`, `series_annual.csv`)

Status rule: `COMPLETE` = starts within one observation step of 2016-11-10 and the latest point is recent for its frequency (daily within 12 days, monthly within 100 days). Frequency is read from the spacing of dates (pattern seen, not stated by the source).

| source file | series | rows | first..last | seen frequency | status | note / example ids |
|---|---|---|---|---|---|---|
| `ff_3factors_daily.csv` | 4 | 9,936 | 2016-11-10..2026-09-30 | daily/business-day | PARTIAL | ends 2026-09-30 |
| `ff_3factors_monthly.csv` | 4 | 476 | 2016-11-30..2026-09-30 | monthly | COMPLETE | ff_3factors_monthly:hml, ff_3factors_monthly:mkt_rf, ff_3factors_monthly:rf, ff_3factors_m |
| `ff_5factors_2x3_daily.csv` | 6 | 14,904 | 2016-11-10..2026-09-30 | daily/business-day | PARTIAL | ends 2026-09-30 |
| `ff_5factors_2x3_monthly.csv` | 6 | 714 | 2016-11-30..2026-09-30 | monthly | COMPLETE | ff_5factors_2x3_monthly:cma, ff_5factors_2x3_monthly:hml, ff_5factors_2x3_monthly:mkt_rf,  |
| `ff_momentum_daily.csv` | 1 | 2,484 | 2016-11-10..2026-09-30 | daily/business-day | PARTIAL | ends 2026-09-30 |
| `ff_momentum_monthly.csv` | 1 | 119 | 2016-11-30..2026-09-30 | monthly | COMPLETE | ff_momentum_monthly:mom |
| `B0046__X-SP500__SP500.csv` | 1 | 2,606 | 2016-11-10..2026-11-05 | daily/business-day | COMPLETE | SP500 |
| `B0051__X-NDX__NASDAQ100.csv` | 1 | 2,606 | 2016-11-10..2026-11-06 | daily/business-day | COMPLETE | NASDAQ100 |
| `B0051__X-NDX__NASDAQXNDX.csv` | 1 | 2,607 | 2016-11-10..2026-11-06 | daily/business-day | COMPLETE | NASDAQXNDX |
| `B0145__X-SP500-R1__SP500_price.csv` | 1 | 2,606 | 2016-11-10..2026-11-05 | daily/business-day | COMPLETE | SP500 |
| `B0147__X-SHILLER-R1__shiller_cpi.csv` | 1 | 83 | 2016-11-01..2023-09-01 | monthly | PARTIAL | ends 2023-09-01 |
| `B0147__X-SHILLER-R1__shiller_sp_comp_dividend.csv` | 1 | 83 | 2016-11-01..2023-09-01 | monthly | PARTIAL | ends 2023-09-01 |
| `B0147__X-SHILLER-R1__shiller_sp_comp_earnings.csv` | 1 | 83 | 2016-11-01..2023-09-01 | monthly | PARTIAL | ends 2023-09-01 |
| `B0147__X-SHILLER-R1__shiller_sp_comp_price.csv` | 1 | 83 | 2016-11-01..2023-09-01 | monthly | PARTIAL | ends 2023-09-01 |
| `treasury_par_yield_curve.csv` | 14 | 30,927 | 2016-11-10..2026-11-06 | daily/business-day | COMPLETE | treasury_par_yield_curve:par_10yr_pct, treasury_par_yield_curve:par_1_5mo_pct, treasury_pa |
| `breakeven_inflation.csv` | 2 | 4,994 | 2016-11-10..2026-11-06 | daily/business-day | COMPLETE | breakeven_inflation:T10YIE_pct, breakeven_inflation:T5YIE_pct |
| `treasury_real_yield_curve.csv` | 5 | 12,485 | 2016-11-10..2026-11-06 | daily/business-day | COMPLETE | treasury_real_yield_curve:real_10yr_pct, treasury_real_yield_curve:real_20yr_pct, treasury |
| `fred_cpi_u_nsa.csv` | 1 | 119 | 2016-11-01..2026-09-01 | monthly | COMPLETE | fred_cpi_u_nsa:CPIAUCNS |
| `fred_real_yields_breakevens.csv` | 6 | 14,972 | 2016-11-10..2026-11-05 | daily/business-day | COMPLETE | fred_real_yields_breakevens:DFII10, fred_real_yields_breakevens:DFII30, fred_real_yields_b |
| `B0042__T-VMFXX__VMFXX_yield7.csv` | 1 | 1 | 2026-11-06..2026-11-06 | daily/business-day | PARTIAL | starts 2026-11-06 |
| `B0077__X-FDIC__fdic_national_rates.csv` | 40 | 10,596 | 2016-11-14..2026-10-19 | weekly | COMPLETE | 1 month CD <100M | National Rate, 1 month CD <100M | National Rate Cap, 1 month CD >=100M  |
| `treasury_bill_rates.csv` | 14 | 26,896 | 2016-11-10..2026-11-06 | daily/business-day | COMPLETE | treasury_bill_rates:bill_13wk_bank_discount_pct, treasury_bill_rates:bill_13wk_coupon_equi |
| `B0020__T-GLD__GLD_premium_discount.csv` | 1 | 473 | 2025-01-01..2026-11-06 | daily/business-day | PARTIAL | starts 2025-01-01 |
| `GLD_premium_discount.csv` | 1 | 473 | 2025-01-01..2026-11-06 | daily/business-day | PARTIAL | starts 2025-01-01 |
| `CPIAPPNS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPIAPPNS |
| `CPIAUCNS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPIAUCNS |
| `CPIAUCSL.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPIAUCSL |
| `CPIEDUNS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPIEDUNS |
| `CPIENGNS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPIENGNS |
| `CPIFABNS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPIFABNS |
| `CPIHOSNS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPIHOSNS |
| `CPILFENS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPILFENS |
| `CPILFESL.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPILFESL |
| `CPIMEDNS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPIMEDNS |
| `CPIOGSNS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPIOGSNS |
| `CPIRECNS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPIRECNS |
| `CPITRNNS.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CPITRNNS |
| `CUUR0000SAH1.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CUUR0000SAH1 |
| `CUUR0000SAM2.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CUUR0000SAM2 |
| `CUUR0000SETA.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CUUR0000SETA |
| `CWSR0000SA0.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CWSR0000SA0 |
| `CWUR0000SA0.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CWUR0000SA0 |
| `SUUR0000SA0.csv` | 1 | 120 | 2016-11-01..2026-10-01 | monthly | COMPLETE | SUUR0000SA0 |
| `B0067__V-CPI__bls_reference_points.csv` | 6 | 18 | 2025-09-01..2026-09-01 | annual-ish | PARTIAL | starts 2025-09-01 |
| `B0104__V-CPI-R1__cpi_fred_series.csv` | 19 | 2,280 | 2016-11-01..2026-10-01 | monthly | COMPLETE | CUSR0000SA0, CUSR0000SA0L1E, CUUR0000SA0, CUUR0000SA0E |
| `cpi_category_history.csv` | 12 | 1,428 | 2016-11-01..2026-09-01 | monthly | COMPLETE | CUUR0000SA0E, CUUR0000SAA, CUUR0000SAE, CUUR0000SAF |
| `chained_cpi_monthly.csv` | 1 | 119 | 2016-11-01..2026-09-01 | monthly | COMPLETE | SUUR0000SA0 |
| `core_cpi_monthly.csv` | 2 | 238 | 2016-11-01..2026-09-01 | monthly | COMPLETE | CUSR0000SA0L1E, CUUR0000SA0L1E |
| `cpi_u_monthly.csv` | 2 | 238 | 2016-11-01..2026-09-01 | monthly | COMPLETE | CUSR0000SA0, CUUR0000SA0 |
| `cpi_w_monthly.csv` | 2 | 238 | 2016-11-01..2026-09-01 | monthly | COMPLETE | CWSR0000SA0, CWUR0000SA0 |

**Monthly series and the window start:** monthly CPI-type observations are dated the 1st of the month. By decision of 11 Nov the observation of the month that contains the window start (2016-11-01) is kept for such series, so the index level for November 2016 is present; everything earlier is cut. Daily series start 2016-11-10.

Annual series (`series_annual.csv`): `baa_corp_bond` 2016-2025 (10 years); `gold` 2016-2025 (10 years); `real_estate` 2016-2025 (10 years); `sp500_total_return` 2016-2025 (10 years); `tbill_3m` 2016-2025 (10 years); `tbond_10y` 2016-2025 (10 years); `us_small_cap_bottom_decile` 2016-2025 (10 years). Annual values for 2016 cover the whole calendar year, including days before 2016-11-10.

## 5. Facts with verbatim quotes (`facts.csv`): annuities, SEC facts, inception dates

| class folder | product / subject | fields | facts |
|---|---|---|---|
| 02 ETFs & mutual funds | VBIAX | calendar_year_total_return_2011, calendar_year_total_return_2012, calendar_year_total_retu | 15 |
| 03 Bonds / nominal Treasuries | BND | category, class_id, class_name, distribution_schedule, expense_ratio, expense_ratio_as_of, | 19 |
| 03 Bonds / nominal Treasuries | FNBGX | class_commencement_of_sale_of_shares, class_id_ticker_2026, fund_older_than_class, share_c | 4 |
| 03 Bonds / nominal Treasuries | FUAMX | class_commencement_of_sale_of_shares, class_id_ticker_2026, fund_older_than_class, share_c | 4 |
| 04 TIPS | SCHP | distribution_list_coverage_statement, distribution_yield_ttm_pct, inception_date, index_na | 9 |
| 05 Cash & T-bills | SGOV | fund_inception_date | 1 |
| 06 Gold & commodities | GLD | distribution_history_file, distribution_policy, distributions_income, distributions_sale_p | 17 |
| 06 Gold & commodities | IAU | Distribution terms, Fund Inception, Issuer historical Ex-Dividends indicator | 3 |
| 07 Bitcoin & Ethereum | IBIT | Fund Inception, Issuer historical Ex-Dividends indicator | 2 |
| 08 Real estate (listed REIT / fund) | AREIT | NAV_per_Fund_Interest, NAV_valuation_frequency, additional_liquidity_condition, distributi | 15 |
| 08 Real estate (listed REIT / fund) | BREIT | NAV_per_share_Class_I, NAV_valuation_frequency, distribution_policy, liquidity_restriction | 13 |
| 08 Real estate (listed REIT / fund) | SREIT | NAV_per_share_Class_S, NAV_valuation_frequency, distribution_policy, liquidity_restriction | 13 |
| 10 Annuities | Deferred income annuities (Fidelity Insurance Network) | cash_surrender_value, income_depends_on, income_start_window, minimum_investment, qlac_lif | 5 |
| 10 Annuities | Deferred variable annuities with a GLWB | fees, income_benefit_base_growth, insurers, minimum_investment | 4 |
| 10 Annuities | Fidelity Personal Retirement Annuity (variable) | annual_annuity_charge_1m_plus, annual_annuity_charge_under_1m, fund_choice, minimum_invest | 6 |
| 10 Annuities | GENERAL-ANNUITY-GUARANTY-CONTEXT | fixed_annuity_guaranty_coverage_general_reference | 1 |
| 10 Annuities | Immediate fixed income annuities (Fidelity Insurance Network) | access_to_assets, income_depends_on, income_start, minimum_investment | 4 |
| 10 Annuities | Immediate fixed income annuity / Deferred income annuity (Fidelity Ins | deferred_income_cash_value, deferred_income_start, immediate_income_access, immediate_inco | 5 |
| 10 Annuities | Nationwide Personal Income Annuity with Nationwide Retirement Income R | annual_credit_rollup, glwb_rider_fee, issue_ages, issuer, lifetime_withdrawals_start, maxi | 14 |
| 10 Annuities | New York Life Clear Income Advantage Fixed Annuity - FP Series | current_account_value_growth, early_withdrawal, glwb_rider_fee, minimum_investment | 4 |
| 10 Annuities | New York Life Premier Variable Annuity - P Series with Investment Pres | guarantee, ipr_charge, ipr_charge_p2, issuer, maximum_premium, minimum_investment, minimum | 15 |
| 10 Annuities | Pacific Life Retirement Growth and Income Annuity (deferred variable,  | annual_credit, annual_reset, glwb_rider_fee, glwb_rider_fee_maximum, insurance_charge, iss | 13 |
| 10 Annuities | Vanguard annuities (general availability statement) | availability_channel | 1 |
| 12 Cross-cutting (CPI, reference) | FBTC | affiliate_share_issuance_date, benchmark_name, formation_date, shares_began_trading_date | 5 |
| 12 Cross-cutting (CPI, reference) | IBIT | fund_inception_date | 1 |
| 12 Cross-cutting (CPI, reference) | SGOV | fund_inception_date | 1 |
| 12 Cross-cutting (CPI, reference) | SWAGX | inception_date | 1 |
| 12 Cross-cutting (CPI, reference) | VAIPX | calendar_year_total_return_2011, calendar_year_total_return_2012, calendar_year_total_retu | 15 |
| 12 Cross-cutting (CPI, reference) | VBIAX | calendar_year_total_return_2011, calendar_year_total_return_2012, calendar_year_total_retu | 45 |
| 12 Cross-cutting (CPI, reference) | VBIRX | calendar_year_total_return_2011, calendar_year_total_return_2012, calendar_year_total_retu | 15 |
| 12 Cross-cutting (CPI, reference) | VBTLX | calendar_year_total_return_2011, calendar_year_total_return_2012, calendar_year_total_retu | 15 |
| 12 Cross-cutting (CPI, reference) | VFITX | calendar_year_total_return_2011, calendar_year_total_return_2012, calendar_year_total_retu | 15 |
| 12 Cross-cutting (CPI, reference) | VLGSX | calendar_year_total_return_2017, calendar_year_total_return_2018, calendar_year_total_retu | 9 |
| 12 Cross-cutting (CPI, reference) | VMFXX | calendar_year_total_return_2011, calendar_year_total_return_2012, calendar_year_total_retu | 15 |
| 12 Cross-cutting (CPI, reference) | VTAPX | calendar_year_total_return_2012, calendar_year_total_return_2013, calendar_year_total_retu | 14 |
| 12 Cross-cutting (CPI, reference) | VTHRX | calendar_year_total_return_2011, calendar_year_total_return_2012, calendar_year_total_retu | 15 |
| 12 Cross-cutting (CPI, reference) | VUSTX | calendar_year_total_return_2011, calendar_year_total_return_2012, calendar_year_total_retu | 15 |
| 12 Cross-cutting (CPI, reference) | VWAHX | calendar_year_total_return_2011, calendar_year_total_return_2012, calendar_year_total_retu | 15 |
| 12 Cross-cutting (CPI, reference) | VWEHX | calendar_year_total_return_2014, calendar_year_total_return_2015, calendar_year_total_retu | 12 |

Annuity terms: Fidelity deferred fixed rates by state are in `other_tables\10_Annuities\...\rates_all_states.csv` and `compare_long.csv` (tables, not canonical). Vanguard annuity terms: only a general availability statement (no rate/terms table).

## 6. Annual fund tax-character data from SEC reports (`sec_annual_filings\`)

| table | funds covered | meaning |
|---|---|---|
| `tax_character__tax_character.csv` | 34 | fund-level tax character of distributions by fiscal year (Fidelity FY2015/16-2026, Schwab SWAGX FY2016-2026, SWVXX FY2016-2025, Vanguard FY2019/20+) |
| `highlights__highlights_distributions.csv` | 22 | per-share distributions in the Financial Highlights (book basis) |
| `vanguard_st__st_lt_split_DERIVED.csv` | 16 | Vanguard short- vs long-term capital-gain split FY2015-2019 (derived from report footnotes) |
These are yearly fund-level figures, not per payment, and are not cut by the window (fiscal years 2015-2026 are kept whole).

## 7. Known gaps that are not visible as rows (never collected or not available)

From the loop reports and the 11 Nov reviews (`ASSET_DATA_COMPILED\00_INDEX_and_loop_reports\review_2026-11-11\REVIEW_SUMMARY.md`, `LAPTOP_1_NOT_FOUND_REVIEW.csv`, the loops' `NOT_AVAILABLE.md`). These were not re-derived here.

| gap | what exists | way to fill (your decision) |
|---|---|---|
| Money-market 7-day yields (VMFXX, SPAXX, SWVXX) | VMFXX one point (2026-11-06); SPAXX/SWVXX none | collect from issuer pages (needs new collection); or use T-bill rates as a clearly labelled proxy |
| Per-payment tax split for the products in 3e | amount-only; annual SEC tax character for BND, VBIAX, VMFXX, SPAXX; Vanguard ST/LT FY2015-19 | collect the other funds' annual reports with the existing SEC scripts (VFIAX, FXAIX, FNCMX, VXUS, VWO, VOO, VTI, VGT...); or allocate each payment with the fund's annual percentages (an estimate; must be labelled) |
| Qualified-dividend percentage | not collected | collect from fund tax-information pages (new collection) |
| Split history | only VGT, VOO, VTI and splits visible in Yahoo-format files; no systematic scan | scan price series for jumps and confirm from issuer notices; prices from Nasdaq files are as published (split treatment not verified) |
| Total-return series for mutual funds | partial rebuild in `other_tables\12_...\mf_total_return_partial.csv` | computable from the prices and distributions we hold (a calculation, not invented data) |
| S&P 500 / Nasdaq-100 total-return index | S&P 500 price index series (loop), NDX price index; no total-return index | collect (licence limits apply) or rebuild from a total-return fund such as an index ETF (proxy) |
| Shiller long-run data | file ends 2023-09 | newer release to be downloaded |
| Credit spreads (ICE BofA) | about 3 years only | longer history is licensed by FRED/ICE; not collectable freely |
| REIT-stock tax character, non-traded REIT (BREIT/SREIT/AREIT) | facts only | issuer tax reports (new collection) |
| Direct property, IRA / 401k rule tables | not in this data set (out of scope / separate tax folder, not touched) | n/a |
| 50 open LAPTOP_1 items (60 NOT_FOUND, 11 FAILED, 9 MANUAL, 4 PENDING before reconciliation) | see the review CSV; 18 are covered with a tax split, 24 have dates and amounts only | re-run the loop items or collect by hand |

## 8. Options for 'filling' what is missing, by kind

1. **Computable from what we hold (no invention):** total-return index from price + distribution; ex-date price checks; annual SEC percentages shown next to each payment.
2. **Collectable from public sources (new collection):** per-fund annual reports, money-market yields, qualified-dividend percentage, newer Shiller file, split notices.
3. **Only an estimate / proxy (assumption; must be marked synthetic in the data):** per-payment tax split from annual percentages, money-market yield from T-bill rates, a missing price from a related share class. The loop rules forbid silent filling; any such series must carry a flag.

## 9. Files NOT converted (kept as documents in ASSET_DATA_COMPILED)

PDF/HTML/DOCX/TXT/JSON documents, loop reports, per-ticker SEC slices (combined tables converted instead), raw `icf.xlsx`/`rwr.xlsx`/`USRT.xlsx`, the GLD `.numbers` file. Full list with reasons: `CONVERSION_LOG.csv`.
