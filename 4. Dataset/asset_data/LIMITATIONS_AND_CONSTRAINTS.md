# LIMITATIONS AND CONSTRAINTS of the asset data (final state of 13 Nov 2026)

Read this before using any table. Every number below was counted from the tables of this folder on 13 Nov 2026; the release build script (`_build_v2/build_release.py`) stops if a label used in the tables is not explained here. Nothing in the tables is invented: a value is either as collected, a labelled correction, a labelled proxy, or empty.

**Status (13 Nov 2026): FINAL for this release.** No work is open. What is not in the tables is listed in section 13 as closed by project-lead decision or as not available from any credible public source; everything that is in the tables is as collected, a labelled correction, a labelled proxy, or empty. The data change only if the engine finds a defect or the project lead reopens an item. It is NOT true that no gap remains: see section 13.

How to read the labels: an EMPTY cell means "not known", never zero. `data_status` and `fill_id` say what was done to a row (empty = exactly as collected, EXCEPT the `qualified_income` cell of a distribution row, which has its own `qualified_income_status`: an empty `data_status` can sit next to a written qualified value); `FILL_REGISTER.csv` explains each `fill_id`. `README_V2.md` is the full change history.

## 1. Scope and window
1. **Window.** Daily data start on 2016-11-10 (project-lead decision); monthly series dated the 1st keep the observation of 2016-11-01. Nothing earlier is held. Long histories (factors from 1926, CPI from 1913) were declined by the project lead; other market regimes are for the Monte Carlo and stress modules.
2. **Short histories.** 24 funds and other products (four of them crypto series, section 5) start after 2016 (launch dates or source limits; the reason is not recorded in the price files): SWAGX 2017-02-23, BAR 2017-08-31, FNBGX and FUAMX 2017-10-10, VICI 2017-10-18, SWLVX and SWMCX 2017-12-20, XLC 2018-06-19, GLDM 2018-06-26, FECGX FIMVX FISVX FMDGX 2019-07-16, BKLC 2020-04-09, SGOV 2020-05-26, QQQM 2020-10-13, IBIT 2024-01-05, FBTC 2024-01-11, QNDX 2026-06-24, the duplicate listing IVV_2 2024-03-14. 53 stocks also start after 2016. Project-lead decision (12 Nov): a short history is not a data gap; how to back-test such a product is decided in the engine. Any proxy used to lengthen a history must be labelled.
3. **Survivorship.** Every one of the 775 products with prices still trades in October 2026 (no price series ends before 2026-10-01). The 502 stocks are a present-day list: companies that were delisted, merged or acquired during the window are absent. A back-test over the stock universe therefore overstates what an investor could have earned; results on single stocks must be read with this in mind.
4. **Not in the data at all.** Direct or non-traded property, private assets, collectibles, individual bonds (only bond FUNDS and Treasury yield series are held), options, annuity payout rates by age and sex, indexed and RILA annuity terms, terms of contracts bought years ago, prices of the funds inside variable annuities, mortality tables (declined: the client gives the age to which assets must last), money-market 7-day yields.
5. **USDN** (a price series of unknown identity) was removed from this data set on 13 Nov 2026 (project-lead decision). The frozen folders `asset_data` and `asset_data` still contain it and are not part of this release; documents in `frozen_state_documents_2026-11-11/` describe the frozen data and may still name it.
6. **Total-return series are not stored.** They must be computed per product from ONE chosen price source plus its distributions.
7. **Duplicate listing.** IVV_2 is a second listing of IVV (667 price rows, from 2024-03-14 on); it is not a separate product and must not be counted as one (the cost table copies IVV's cells to it).
8. **Several sources per product, none ranked.** The same product can have rows from two or more sources (different `source_file`). Never add rows of different sources together. The choice of source is the engine's; iShares NAV files include weekend dates and should not be used for volatility or drawdown.

## 2. Prices
1. **Split corrections.** 6,923 price rows of five mutual funds (FSPHX, FSPTX, SWLVX, SWMCX, SWPPX) were divided by the split ratio (`split_adjusted`); `adjusted_close` was left as collected.
2. **Replaced closes, single source.** HON: 2,418 closes before the spin-off of 2026-06-29; IBKR: 252 days on which our file repeated one number. Both replaced by Yahoo's close (`replaced_with_yahoo_close`, 2,670 rows); for these rows Yahoo is the only source.
3. **Spin-offs and other corporate actions, NOT resolved; our closes kept (project-lead decision 13 Nov 2026).** Where our close and Yahoo's close differ in level around a spin-off or similar event, nothing was changed except HON and IBKR (item 2). **Corrected figures (13 Nov): 32 stocks, 41 dates, level steps from 0.4% to 42%; the earlier sentence '26 stocks, 1 to 4%' left out seven stocks with steps above 5%** (DD 42%, HWM 30%, ECHO 23%, SKYD 18%, APTV 13%, BIIB 6%, RTX 6%). CRH (excluded product) is not counted. **Where 'ours' comes from:** the stock closes are Nasdaq's own website downloads ('Nasdaq stock website download', the file `download_report_equities1.json`), taken by a team member's script; the project's source rules rank Nasdaq above Yahoo ('Yahoo: verify first'), so on the project lead's rule (13 Nov: 'if ours is more credible, use ours') ours stays. **This is a ranking of sources, not proof that ours is right at each date:** it was proved wrong for HON and IBKR, and for the dates below which of the two series is the right investor-return series was NOT established (that needs each company's own corporate-action filing). **Consequence for a price-only back-test:** a day on which our close shows a jump caused by a spin-off, a reverse split or a similar event is a false loss or gain; the engine must flag any stock/date in this table (for example DD 2019-06-03: ours -16.89%, Yahoo +17.82%, median stock +0.69%; HWM 2020-04-01: ours -17.81%, Yahoo +7.18%). Readings by event: 30 x both series move; 9 x Yahoo's close shows the jump; 2 x OUR close shows the jump. The full list (counted 13 Nov from the check file, after the HON and IBKR replacements):

| stock | date | our level over Yahoo's, before / after the date | our return that day | Yahoo's return that day | median stock that day | reading |
|---|---|---|---|---|---|---|
| APTV | 2017-12-05 | x1.0167 | -0.14% | +1.54% | -0.53% | Yahoo's close shows the jump (ours adjusted, Yahoo not) |
| APTV | 2026-04-01 | x0.8664 | +3.21% | -10.58% | +0.37% | Yahoo's close shows the jump (ours adjusted, Yahoo not) |
| BDX | 2026-02-10 | x1.0180 | +3.43% | +5.30% | +0.37% | both series move (different factors) |
| BIIB | 2017-02-02 | x0.9363 | +0.18% | -6.20% | +0.17% | Yahoo's close shows the jump (ours adjusted, Yahoo not) |
| DD | 2019-06-03 | x1.4175 | -16.89% | +17.82% | +0.69% | both series move (different factors) |
| DD | 2025-11-03 | x0.9861 | +2.97% | +1.54% | -0.45% | both series move (different factors) |
| DHR | 2023-10-02 | x0.9958 | -2.41% | -2.82% | -0.86% | both series move (different factors) |
| DTE | 2021-07-01 | x1.0091 | +0.52% | +1.43% | +0.71% | Yahoo's close shows the jump (ours adjusted, Yahoo not) |
| ECHO | 2019-09-10 | x1.2340 | +5.42% | +4.17% | +0.28% | both series move (different factors) |
| EXC | 2022-02-02 | x0.9954 | +4.38% | +3.91% | +0.84% | both series move (different factors) |
| FDX | 2026-06-01 | x0.9796 | +4.15% | +2.02% | -0.48% | both series move (different factors) |
| FLEX | 2024-01-02 | x0.9653 | -4.01% | -0.53% | -0.20% | OUR close shows the jump (ours not adjusted, Yahoo adjusted) |
| FTV | 2020-10-09 | x1.0227 | -0.26% | +2.01% | +0.36% | both series move (different factors) |
| FTV | 2025-06-30 | x0.9647 | +0.15% | -3.38% | +0.53% | Yahoo's close shows the jump (ours adjusted, Yahoo not) |
| GE | 2019-02-26 | x1.0366 | -1.16% | +2.46% | -0.24% | both series move (different factors) |
| GE | 2023-01-04 | x1.0312 | +2.62% | +5.82% | +1.29% | Yahoo's close shows the jump (ours adjusted, Yahoo not) |
| GE | 2024-04-02 | x1.0041 | -2.89% | -2.49% | -0.81% | both series move (different factors) |
| HPE | 2017-04-03 | x1.0138 | -2.39% | -1.04% | -0.34% | both series move (different factors) |
| HPE | 2017-09-01 | x1.0085 | +1.27% | +2.14% | +0.18% | both series move (different factors) |
| HSIC | 2019-02-08 | x0.9891 | -4.32% | -5.36% | +0.17% | both series move (different factors) |
| HWM | 2020-02-05 | x1.0066 | +1.89% | +2.56% | +1.08% | both series move (different factors) |
| HWM | 2020-04-01 | x1.3040 | -17.81% | +7.18% | -4.94% | both series move (different factors) |
| IBM | 2021-11-04 | x1.0124 | -1.79% | -0.57% | -0.17% | OUR close shows the jump (ours not adjusted, Yahoo adjusted) |
| ILMN | 2024-06-25 | x1.0093 | +1.48% | +2.43% | -0.62% | both series move (different factors) |
| IP | 2021-10-01 | x1.0065 | -0.08% | +0.58% | +0.95% | both series move (different factors) |
| J | 2024-09-30 | x1.0096 | -0.21% | +0.74% | +0.26% | both series move (different factors) |
| J | 2025-05-16 | x1.0066 | +0.62% | +1.29% | +0.94% | both series move (different factors) |
| LEN | 2017-11-09 | x1.0170 | +0.63% | +2.34% | -0.48% | both series move (different factors) |
| LEN | 2025-01-21 | x0.9926 | -2.11% | -2.83% | +1.27% | both series move (different factors) |
| LH | 2023-07-03 | x0.9943 | +1.34% | +0.77% | +0.25% | both series move (different factors) |
| MMM | 2024-04-01 | x1.0266 | +3.26% | +6.01% | -0.61% | both series move (different factors) |
| MRK | 2021-06-03 | x1.0114 | +0.94% | +2.09% | -0.07% | both series move (different factors) |
| PFE | 2020-11-17 | x1.0303 | -1.23% | +1.76% | -0.35% | both series move (different factors) |
| RTX | 2020-04-03 | x0.9422 | -2.10% | -7.76% | -1.86% | Yahoo's close shows the jump (ours adjusted, Yahoo not) |
| SKYD | 2026-10-14 | x0.8198 | -7.11% | -23.84% | -0.14% | Yahoo's close shows the jump (ours adjusted, Yahoo not) |
| SPGI | 2026-07-01 | x1.0371 | +3.85% | +7.70% | +0.50% | both series move (different factors) |
| T | 2022-04-11 | x1.0361 | +3.92% | +7.66% | -0.91% | both series move (different factors) |
| TRI | 2026-05-04 | x1.0157 | -0.15% | +1.42% | -0.65% | Yahoo's close shows the jump (ours adjusted, Yahoo not) |
| TT | 2020-03-02 | x1.0049 | -0.05% | +0.44% | +4.09% | both series move (different factors) |
| WDC | 2025-02-24 | x1.0131 | -6.82% | -5.61% | +0.04% | both series move (different factors) |
| ZBH | 2022-03-01 | x1.0104 | -0.50% | +0.53% | -1.49% | both series move (different factors) |

4. **Excluded products, rows kept.** 13,323 price rows and 189 dividend rows of seven foreign-domiciled companies (AMCR, ASML, CCEP, CRH, FER, STE, SW; user rule: US companies only) and 2,517 price rows of USDT carry `excluded_product`. They are flagged, not deleted: the engine must skip them. Only the stocks whose dividends could not be confirmed were tested for domicile; other foreign companies may remain among the 494 kept stocks (project-lead decision: no further scan).
5. **Mutual funds and money-market funds** are priced at net asset value (money-market funds at 1.0000 every day); they have no exchange volume.

## 3. Distributions
1. **Stock dividends come from Yahoo Finance** (14,281 rows, `collected_yahoo_confirmed`): 390 stocks confirmed against SEC data, 104 pay none, 7 excluded. The last confirmation round is looser: a hit means the amount and the word dividend appear in a filing of that company in that period. Yahoo rounds some amounts to three decimals. Payments that belonged to a former user of the ticker were left out (COR 12, IR 4).
2. **Ex-dates are checked in aggregate only** (on average the price falls by the payment on the stated date); single dates were not verified.
3. **Fund payments taken from Yahoo** (866 rows `collected_yahoo_sec_checked`, each fund checked against per-share figures of SEC annual reports): FCOM FDIS FENY FHLC FIDU FMAT FNCL FREL FSTA FTEC FUTY ONEQ SMH UUP UDN NOBL FSTGX FUAMX FIPDX. Weaker checks: SMH (price fall on the ex-date only); FIPDX 2022-2025 not compared.
4. **Proxy payments.** 8 rows `proxy_sec_year_total_residual`: for seven Fidelity sector ETFs the payment Yahoo misses in the fiscal year to 2022-07-31 was set to the SEC year total minus the Yahoo payments (the amount is real in total, the date is a proxy).
5. **Money-market income** (SPAXX, SWVXX, VMFXX): 140 rows `derived_from_adjusted_close` (computed from two columns we held), 151 rows `proxy_sec_annual_total_tbill_timing` (the fund's real yearly figure from its SEC report, spread over months in proportion to the Treasury-bill rate: the year total is real, the monthly timing is a proxy), 1 row `proxy_tbill_minus_fee`.
6. **Split basis.** 875 distribution rows of 39 funds were divided by a split ratio (`split_adjusted`) so that they match the split-adjusted prices; BKLC's correction rests on its own data only.
7. **ICF and REZ** payments come from the issuer's own table (79 rows `collected_issuer`).
8. **Holes that remain.** DBC has no payment rows for 2017, 2020 and 2021 (not established whether it paid nothing); SCHP has a 257-day hole. Gold and silver trusts (BAR, GLD, GLDM, IAU, PSLV, SGOL, SIVR, SLV) and the bitcoin ETFs (IBIT, FBTC) have no distribution rows: treat them as price-only.

## 4. Tax character of fund payments (who should rely on what)
1. **Year shares** (`other_tables/fund_tax_character/fund_qualified_dividend_share.csv`, 3,003 fund-years of 273 products). Real figures: `published_by_issuer` 558, `published_in_annual_report` 357, `published_in_company_tax_notice` 18. Rules: `rule_interest_income` 374 (bond, Treasury and cash funds: zero qualified), `rule_tax_exempt_interest` 44 (municipal funds), `not_applicable` 220. **Fills and proxies: `nearest_published_year` 1,368 (the same fund's nearest published year: almost half of the table), `assumed_zero_none_printed` 33 (three REITs whose reports never print a qualified amount), `derived_no_designation_printed` 9 (FAGIX), `proxy_sibling_fund` 11 and `proxy_sibling_nearest_year` 11 (FRESX from FSRNX, QNDX from QQQM).** State Street figures are one year (2025) carried to every other year; funds on the same index carry different 2025 shares at different issuers and could not be reconciled. Vanguard: 2023 missing (dead link), 2025 needs a browser, nothing before 2020.
2. **Per-payment character** (`fund_payment_character.csv`, 12,578 fund payments): `known_per_payment` 1,961; `known_by_row_type` 1,407; `known_by_year_logic` 1,755; `known_unverified` 621 (zeros that cannot be told apart from a loader default: a weak statement); `allocation_year_percentage` 192 (a company's yearly split applied to every payment of the year: an allocation, not a fact; where truth is known it is wrong in 3 of 28 company-years, by up to 60 points for PSA 2022); **`unknown` 6,642 (more than half)**, their fraction columns are empty. 902 payments carry an annual flag: a capital gain exists in the fund's year but no source places it on a payment.
3. **The `qualified_income` column** (written 13 Nov 2026, project-lead decision). 7,948 of the 12,578 fund payments carry a value: `per_payment_issuer` 391 cells (the issuer's own per-payment figure), `computed_from_year_share` 3,404 cells (year share times the ordinary part: inherits every fill and proxy of item 1; see `qualified_income_basis` on the row), `zero_by_share` 6,633 cells (a zero share), `as_collected` 72 cells (held before). 4,630 payments (5,410 rows) are `unknown` and EMPTY. `on_another_row_of_this_payment` 255 rows and `not_written_source_total_differs` 61 rows are empty on purpose: the value sits once per source per payment, so for ONE source the sum over the rows of a payment is the payment's amount. The measured error of the computed values is known only where an issuer prints the per-payment figure (within 1% in 333 of 334 payments); elsewhere it is not measured.
4. **Single stocks:** `not_assessed_single_stock` on all 14,470 dividend rows. No table says which stock dividends are qualified; the tax engine must apply its own rule or a labelled assumption.
5. **Year-boundary payments:** 29 REIT payments on a year boundary have no tax year assigned and stay unknown.
6. **Sources that disagree.** 41 payments have two sources that disagree (40 on the payment total, 1 on a component); the first value is used and the row says so in `notes`.
7. **Payments keyed by the record date.** 311 payments carry no ex-date in their source; the record date stands in as the payment date (flagged in `notes`).
8. **Open weighting.** Three fund-years rest on total-only payments whose weighting is open: FREL 2017 (the share is between 0.01 and 0.04), FXAIX 2019 (under one point) and one FCOM fund-year (`weighting_open_fund_years.csv`). Five December payments of Fidelity funds were reduced by the gain printed in the fund's financial highlights: confirmed for ONEQ, approximate for FXAIX.
9. **Preliminary company notices.** The EXR and DLR tax notices are stated by the companies themselves to be preliminary.
10. **A correction found at the last review (13 Nov).** For SPY 2025-12-19 the companion table had read a capital-gain row (total 0) as the payment total and so showed a qualified amount of 0.000000; the issuer's own figure is 1.993368 and both tables now say so (`_build_v2/fix_spy_2025_12_19.py`, backups in `CHANGES/backup_before_spy_fix/`). **The same flaw exists for the five SPY December payments of 2020-2024; they are `unknown` and stay EMPTY.** Other payments where two sources print different totals (BND 3, VNQ 3, VBIAX 2, VTHRX 1) are among the 41 of item 6. A scan of all other per-payment issuer figures against the Box 1b printed in their own source text found no further difference except the State Street workbook's pre-split basis (XLB, XLE, XLK, XLU, XLY, 15 payments of 2025: the workbook prints twice our split-adjusted amounts; the ratio is unaffected).

## 5. Crypto
Our Binance series (BTCUSDT, ETHUSDT) start on 2019-03-08 and have holes of 46 and 19 days in 2019. Yahoo daily closes were added as a SECOND source (6,944 rows `collected_yahoo_checked`, `price_field = close_usd_yahoo`; median difference from Binance 0.07%, largest 3.6% for bitcoin and 5.5% for ether). Suggested use: Binance from 2019-03-08, Yahoo before. **Ether has no data before 2017-11-09 in any source.** USDT is excluded as a product. Bitcoin ETFs exist only from January 2024.

## 6. Splits table
Until 13 Nov 2026 the `splits.csv` files held only 2 rows (VGT 2026-04-21 without a ratio, SCHP 2024-10-11). On 13 Nov (project-lead decision: include the split facts we hold) the 210 split events that Yahoo's event data lists inside the window for our products were added as labelled rows (131 stock events, 79 events of funds and other products):
- **48 rows `collected_yahoo_split_confirmed`**: 46 equal a split correction we had already proved from our own data (same product, date and ratio); NOBL's 2-for-1 of 2026-05-28 is confirmed by the issuer's own workbooks, which print exactly twice our split-adjusted amounts; and ONEQ's 10-for-1 of 2021-04-08 is confirmed by the fund's own annual report (13 Nov: it states the date and the ratio, and restates the FY2020 distribution from 3.42 to .34 per share).
- **162 rows `collected_yahoo_split_not_confirmed`: Yahoo is the ONLY evidence.** This includes all 131 stock events and 31 events of funds and other products. No issuer document or SEC filing was checked for them; one second check was tried (the shares-outstanding series of the iShares files) and it cannot confirm anything because that series is itself split-adjusted.
- Not added: events before 2016-11-10, and one event of an excluded foreign company. A split that Yahoo does not list is not in the table: the table is as complete as Yahoo's event list, no more.
- The rows RECORD events. Prices are already split-adjusted and distributions were put on the same basis where a mismatch was found (section 3, item 6): do not apply a split again. `ratio_from` is the number of old shares, `ratio_to` the number of new shares.

## 7. Annuities
Terms exist for about nine current products sold through one distributor (collected by hand on 11 Nov 2026 from its public pages): surrender schedules and charges of three variable annuities, six fixed deferred (MVA) annuities by guarantee period, rates by state. They are product terms, not any client's contract. The New York Life Clear Income fixed annuity page states that a surrender schedule exists but does not print it. **The licence terms of those pages were not checked (project-lead decision of 13 Nov 2026: skipped).**

## 8. Reference series (rates, CPI, indices)
As collected and standardised on 11 Nov 2026; not changed since. They are covered by the frozen verification only (`frozen_state_documents_2026-11-11/VERIFICATION_SUMMARY.md`).

## 9. Sources, licences, use
1. **Not cleared for redistribution.** `sources.csv` marks Nasdaq, iShares, S&P, ICE, Yahoo and Digrin as redistribution "no" or "unknown". **No licence review has been done.** How this data pack treats each source, and which tables it leaves out for that reason, is in `SOURCES_AND_LICENCES.md` at the top of the pack.
2. **Yahoo Finance** is used only where checked against SEC data or our own series (user rule of 12 Nov). Other sources barred by the project rules were not used.
3. Downloaded source documents (the `raw` and `manual` folders, SEC filings saved as HTML) are evidence, kept locally and NOT in this archive; each `FETCH_LOG.csv` lists address, size and SHA-256.

## 10. What was verified, and how far
- The frozen tables were verified on 11 Nov (row samples against the sources, mutation test); that report describes the FROZEN data and is in `frozen_state_documents_2026-11-11/`.
- Every later change is proved by script against the frozen tables or a backup: `prove_v2_changes.py`, `prove_qualified_column.py`, `prove_payment_character.py`, `prove_muni_fix.py`, `prove_fund_tax_update.py`, `prove_proxy_step.py` (all PASS on 13 Nov 2026).
- The documents in `frozen_state_documents_2026-11-11/` (old README, inventory, decisions, manifest, conversion log) were NOT regenerated. They are true for the frozen data only: for example they still say that stocks have no dividend rows. Use `README.md`, `PRODUCT_CATALOGUE.csv`, `products.csv` and `table_row_counts.csv` of this release, which are computed from the tables as they are now.

## 11. Constraints on the engine (decisions that bind the use of this data)
1. The engine must work with any data set; this data only decides which products can be back-tested.
2. Back-tests and projections use one present-law tax set and today's costs (see the tax data and `cost_data`).
3. Fund expense ratios are already inside fund prices and distributions: never deduct them again (`NOTE_expense_ratio_do_not_double_count.md`). Count a recurring cost only if the return series used is gross of it.
4. Synthetic or proxy data may be added only if clearly labelled (problem statement). Every proxy in this folder is listed in sections 3 and 4.

## 12. Label glossary (every label that occurs in the tables)
| column | label | rows | meaning |
|---|---|---|---|
| data_status | (empty) | all others | exactly as collected (the `qualified_income` cell of distribution rows may still have been written: see its own status) |
| data_status | split_adjusted | 875 distribution rows, 6,923 price rows | divided by a split ratio |
| data_status | collected_yahoo_confirmed | 14,281 | stock dividend from Yahoo, stock confirmed against SEC data |
| data_status | collected_yahoo_sec_checked | 866 | fund payment from Yahoo, fund checked against SEC annual figures |
| data_status | collected_issuer | 79 | from the issuer's own table |
| data_status | collected_yahoo_checked | 6,944 | crypto close from Yahoo, checked against our Binance series |
| data_status | replaced_with_yahoo_close | 2,670 | HON, IBKR closes replaced |
| data_status | derived_from_adjusted_close | 140 | money-market payment computed from two held columns |
| data_status | proxy_sec_annual_total_tbill_timing | 151 | money-market payment: real year total, proxy timing |
| data_status | proxy_tbill_minus_fee | 1 | money-market payment: Treasury-bill rate minus the fund's fee |
| data_status | proxy_sec_year_total_residual | 8 | Fidelity sector ETF payment missing in Yahoo |
| data_status | excluded_product | 15,840 price rows (13,323 of seven stocks + 2,517 of USDT), 189 dividend rows | product dropped by rule; rows kept, to be skipped |
| data_status (splits) | collected_yahoo_split_confirmed | 48 | Yahoo split event confirmed by data we hold, the issuer or the fund's own report |
| data_status (splits) | collected_yahoo_split_not_confirmed | 162 | Yahoo split event, no second evidence |
| qualified_income_status | as_collected | 72 | value held before 13 Nov |
| qualified_income_status | per_payment_issuer | 391 | issuer's own per-payment figure |
| qualified_income_status | computed_from_year_share | 3,404 | year share times the ordinary part |
| qualified_income_status | zero_by_share | 6,633 | zero share (bond, Treasury, cash, assumed-zero rows) |
| qualified_income_status | unknown | 5,410 | not known: cell empty |
| qualified_income_status | on_another_row_of_this_payment | 255 | the value is on another row of the same source and payment |
| qualified_income_status | not_written_source_total_differs | 61 | this source prints no usable amount for the payment |
| qualified_income_status | not_assessed_single_stock | 14,470 | single stocks: not assessed |

## 13. Closed by project-lead decision (13 Nov 2026), and what stays empty
These were listed as open on 13 Nov; the project lead decided to leave them (message of 13 Nov: 'now leave this'). They are stated limits, not work in progress.
1. **Split rows resting on Yahoo alone** (162 rows, section 6): not checked against issuer documents.
2. **Fund payments with unknown tax character** (4,630 payments have an empty `qualified_income`; 6,642 payments have unknown character, section 4), including the five SPY December payments of 2020-2024.
3. **Weak fills left as they are:** `nearest_published_year` (1,368 fund-years), State Street's single year carried to every year, the Vanguard years that could not be fetched, 41 payments on which sources disagree, 311 payments keyed by record date, three fund-years with open weighting, the preliminary EXR and DLR notices (section 4).
4. **Holes left as labelled:** DBC 2017/2020/2021 (genuinely no payment, SEC 10-K), SCHP's skipped months (genuine), the Binance gaps of 2019 and ether before 2017-11-09 (section 5), the New York Life Clear Income surrender schedule (the saved page does not print it).
5. **Spin-off level differences** (item 3 of section 2): ours kept.
6. **Licences:** **no licence review has been done** and none of the sources has been cleared for redistribution (section 9). The licence terms of the Fidelity annuity pages were not checked.
7. **Not in the data and not obtainable from a credible public source** (section 1, item 4): individual bonds, options, property, mortality tables, indexed and RILA annuities, money-market 7-day yields.
