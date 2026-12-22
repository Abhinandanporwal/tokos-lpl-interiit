# Test cases: persona plus portfolio pairs

Cases 1 to 3 made 15 Nov 2026, cases 4 to 7 (edge cases, built by `tools/build_edge_cases.py`) made 16 Nov 2026, for testing the retirement engine by hand. **All portfolio numbers are made up** (balances, lots, dates, the annuity contract). They are not real clients and not output of a portfolio generator.

Each folder holds:
- `persona.json`: an unchanged copy of one of the 54 synthetic personas (`inputs/PERSONAS_FINAL/records/`), schema 0.12.0 (regenerated 15 Nov after the main-branch merge; the earlier copies were 0.9.0).
- `ci.json`: a hand-specified portfolio in the CI schema 0.1.0. Tickers exist in `inputs/ASSET_DATA/PRODUCT_CATALOGUE.csv`.

| Folder | Persona | Who | Portfolio | Excluded wealth | What it exercises |
|---|---|---|---|---|---|
| `case_1_single_retiree` | P04 | single, born 1948, retired, Oregon, wealth 560,000 | taxable 200,000 (VTI two lots, BND at a loss, VMFXX); traditional IRA 254,000 (VBIAX); Roth IRA 50,000 (VOO) | 56,000 | withdrawals already running, required distributions, three tax buckets, the excluded pool |
| `case_2_working_couple` | P01 | married, born 1986, working, Illinois, wealth 489,000 | 401(k) 260,000 (VFIAX, VBTLX; plan fee 0.2%); spouse Roth IRA 69,000 (QQQ); joint taxable 160,000 (VTI three lots, VXUS at a loss, VMFXX) | 0 | 27 working years before withdrawals start at 67 |
| `case_3_early_retired_couple_with_annuity` | P24 | married, born 1965, retired, Missouri, wealth 538,000 | rollover IRA 250,000 (VBIAX); joint taxable 150,000 (SCHD, AGG); non-qualified fixed annuity 100,000 (4% crediting rate, surrender charge to 2029, pays 6,000 a year from age 65) | 38,000 | a retired couple aged 61 before Social Security and required distributions, a surrender period, annuity income starting later |
| `case_4_small_early_retired_couple_mixed_assets` | P46 | married, born 1971 and 1973, retired, Pennsylvania, wealth 188,000, no Social Security, stated need 190,000 | joint taxable 58,000 (Apple, bitcoin fund at a loss, real-estate fund at a loss, TIPS fund at a loss); joint bank certificate 10,000; traditional IRA 80,000 (international fund, bond fund); spouse Roth IRA 40,000 (gold fund) | 0 | a tiny portfolio against a huge stated need, individual stock with a large gain, crypto and gold, a certificate, losses in every taxable line, a state the tax engine refuses |
| `case_5_rich_single_concentrated_stocks` | P36 | single, born 1952, retired, Alaska, wealth 3,113,000, Social Security 161,000, medical need 249,000 in year 3 | taxable 1,450,000 (Apple two lots, Johnson & Johnson, Exxon at a loss, S&P 500 fund, an individual Treasury note, real-estate fund); IRA 1,000,000; Roth 250,000; inherited IRA 60,000 (restricted); health savings 42,000 | 311,000 | concentrated gains, high tax, required distributions, a big excluded pool taxed as ordinary income, an inherited IRA and a health savings account that are never drawn, a holding with no yield data (VOO) |
| `case_6_couple_still_working_past_73` | P54 | married, born 1948 and 1950, self-employed and employed (445,000 of income), Ohio, wealth 570,000 | SEP IRA 150,000; traditional IRA 200,000; spouse Roth 401(k) 90,000 (plan fee); joint taxable 130,000 | 0 | required distributions while working, high wages, retirement at 81, self-employment (a tax gap), a state the tax engine only partly handles |
| `case_7_early_retired_couple_crypto_gold_529_annuity` | P53 | married, born 1970 and 1972, retired, Kansas, wealth 2,358,000, need 485,000, home repair 189,000 in year 1 | rollover IRA 1,100,000; spouse 401(k) 400,000; taxable 450,000 (bitcoin, physical gold flagged as a collectible, T-bill fund, S&P 500 fund, real-estate fund); Roth IRA 120,000 with a 2024 conversion; 529 plan 70,000 (restricted); qualified fixed annuity 100,000 with surrender charges to 2031 | 118,000 | retirement before 59 and a half with most money in retirement accounts, crypto and physical gold, a conversion inside five years, a 529, a qualified annuity |

## Editing by hand
The files are plain JSON; change any value and rerun. Three sums must stay true or the validator rejects the portfolio:
1. A holding's `market_value` equals the sum of its lots.
2. An account's `value` equals the sum of its holdings; `total_value` and `value_by_scope` equal the sum of the accounts.
3. `total_value` + `wealth_reconciliation.excluded_value` equals the persona's `wealth.investable_wealth` (also copied in `wealth_reconciliation.persona_investable_wealth`), with `difference` 0.

To check a file after editing (from the project folder), validate it with `inputs/CI_FINAL/schema/ci.schema.json` and `inputs/CI_FINAL/validators/rules.py` (`rules.check(ci, persona)` returns an empty list when it passes). All seven cases passed both, and each persona passed its schema (cases 1 to 3 on 15 Nov, cases 4 to 7 on 16 Nov 2026).

## Known simplifications
- Since 16 Nov each taxable holding carries a real sample yield and tax character from the payment data (VTI, SCHD, BND, AGG, VXUS); VMFXX has none, because the data shows no payment in the last 12 months.
- `unknown_fields` is empty although many optional values are null (costs, income shares, units).
- Persona P01 has all contribution amounts at 0, so case 2 has no new money going in unless you edit them.
- The annuities in cases 3 and 7 are not catalogue products; the bank certificate, the Treasury note and the physical gold are made up.
- Yields of the cases 4 to 7 stocks and funds are trailing-12-month figures from `inputs/ASSET_DATA`; the character of single-stock dividends is not in the data (taxed as ordinary, never understated); bitcoin and gold are set to a yield of 0. VOO and VMFXX have no payment data, so they carry no yield and the run says so.
- Rebuild cases 4 to 7 with `python tools/build_edge_cases.py` (it validates against the schema and rules before writing).
