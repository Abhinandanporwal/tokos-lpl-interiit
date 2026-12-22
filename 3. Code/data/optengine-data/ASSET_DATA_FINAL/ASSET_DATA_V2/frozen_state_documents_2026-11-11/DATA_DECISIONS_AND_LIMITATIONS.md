# DATA DECISIONS AND LIMITATIONS (frozen 2026-11-11; annuity statements corrected 2026-11-12)

> **Correction of 12 Nov 2026 (at the user's request).** The 11 Nov text said annuity surrender schedules, fees and payout tables were "not found anywhere". That was wrong for part of the data: the folder holds real surrender schedules, charges and rates for about nine annuity products (see item C and section 3). Payout rates by age and sex, indexed-annuity terms and older contract terms are still missing. Only the annuity statements were changed; every other line is as frozen on 11 Nov. `FINAL_MANIFEST.csv` carries the new hash of this file.

Read together with `DATA_INVENTORY_COMPLETE_vs_INCOMPLETE.md` (what exists) and `README.md` (how it is formatted). This file records what was decided about the data, what we could not find, what the engine may take as input, and a draft wording for the proposal's assumptions.

## 1. Decisions of 11 Nov 2026 (by the user)

| item | decision | reason given |
|---|---|---|
| Window | Data from 2016-11-10 on only (already applied in this folder) | analysis window |
| A. Long history (FF factors from 1926, Damodaran from 1928, CPI from 1913), extra long-term return assumption sets | **Not added** | Monte Carlo simulations and stress tests will cover other market regimes |
| B. Annual fund tax information (qualified-dividend share, foreign tax, US-government-obligation share, muni state split) | **Not collected now** | most of it is expected in the tax data already collected |
| C. Annuity data (surrender schedules, M&E and rider fees, payout rates by age) | **Partly found (corrected 12 Nov 2026).** In the folder: surrender schedules and charges for three variable annuities (`10_Annuities\facts.csv`: New York Life Premier P Series 7%, 7%, 6%, 5%, 4%, 3%, 2%; Nationwide and Pacific Life 2% for five years; Fidelity Personal Retirement Annuity: none) and for six fixed deferred MVA annuities by guarantee period, with the New York variants in the footnotes, the 10% penalty-free withdrawal and MVA flags (`other_tables\10_Annuities\annuity_terms\fidelity_deferred_fixed_rates_by_state\compare_wide.csv` and `footnotes.csv`); mortality-and-expense, rider and fund charges for the variable products; base and jumbo rates by state (`rates_all_states.csv`, 1,068 rows). **Still not found:** payout rates by age and sex, indexed and RILA annuity terms, the terms of contracts bought years ago, and prices for the funds under the variable annuities. Open, later: the missing parts | needs another approach later for payout rates and indexed terms |
| D. Mortality / life tables | **Not needed** | the client gives the age until which assets must last |
| E. Crypto before 2019-03-08 | **Not available** (no source found) | |
| F. DBC distributions for 2017, 2020, 2021 (first payment in the files 2018-12-24); SCHP 257-day hole in distributions | **Not available** (no source found) | |
| Engine design | **The optimisation engine must work irrespective of the datasets used**; the proposal states from the start which inputs are supported because data was found only for these | |
| Status | **This data set is finalised as it stands** (hash manifest `FINAL_MANIFEST.csv`) | |

## 2. What the engine can take as input (supported products), computed from the inventory

Products with any data: 776. Tier counts over all products: Tier 1: prices + distributions + per-payment tax split: **15**; Tier 2: prices + distribution amounts, tax character not per payment: **167**; Tier 3: prices only (no distribution rows in the files; the product may pay none): **534**; Tier 4: partial / limited (see the reason): **60**.

The 46-ticker universe of the asset-class PDF:

**Tier 1: prices + distributions + per-payment tax split (15)**

AGG, AOK, AOM, AOR, HYG, IEF, IJH, ITOT, IVV, IWM, IYR, LQD, SHY, TLT, VNQ

**Tier 2: prices + distribution amounts, tax character not per payment (16)**

BIL, BND, FXAIX, MUB, QQQ, RWR, SPY, TIP, VBIAX, VFIAX, VGT, VOO, VTI, VWO, VXUS, XLRE

**Tier 3: prices only (no distribution rows in the files; the product may pay none) (5)**

FBTC, GLD, IAU, IBIT, SPAXX

**Tier 4: partial / limited (see the reason) (10)**

| product | reason |
|---|---|
| BTC | starts 2019-03-08; largest gap 46 days |
| DBC | first payment 2018-12-24; last payment 2025-12-22; no payment in 2017,2020,2021; 2 sources |
| EFA | last payment 2026-06-15; 2 sources |
| ETH | starts 2019-03-08; largest gap 46 days |
| FNCMX | last payment 2025-12-26; largest gap 368 days |
| PDBC | last payment 2025-12-22; largest gap 371 days; 3 sources |
| QQQM | starts 2020-10-13 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days; first payment 2020-12-21; no  |
| SCHP | largest gap 257 days; 3 sources |
| SGOV | starts 2020-05-26 (later than 2016-11-10: product inception or source limit; the reason is not recorded in the price file); 100.0% of trading days between first and last; largest gap 4 days; 2 dates that are not trading  |
| VMFXX | first payment 2017-07-31; last payment 2024-04-30; no payment in 2021,2025; 2 sources |

Some Tier 4 reasons are timing, not defects: an annual or semi-annual payer whose next payment is not yet due (FNCMX, EFA, PDBC: last payment December 2025 / June 2026) and the short history of products launched after 2016 (QQQM, SGOV). The real distribution holes are DBC (no payment rows for 2017, 2020, 2021), SCHP (257-day gap), VMFXX (payments only 2017-07 to 2024-04) and crypto before 2019-03.

Tier 2 products have the full dated distribution amounts but not the split between ordinary income, qualified dividends, short-term and long-term gains for each payment; the tax engine must either use annual fund-level percentages (where the SEC tables exist: BND, VBIAX, VMFXX, SPAXX, Fidelity funds) or an assumption that is labelled as such.

## 3. Not supported by this data (cannot be back-tested from it)

- **Annuities:** terms for about nine current products (surrender schedules, charges, free withdrawal, MVA flags, rates by state; see item C). Not supported: payout rates by age and sex, indexed and RILA terms, older contracts, the funds under the variable annuities (open item C).
- **Direct / non-traded property, private assets, collectibles; IRA and 401(k) rule tables** (the latter belong to the separate tax data).
- **Crypto before 2019-03-08**; bitcoin/ether ETFs only from January 2024 (IBIT 2024-01-05, FBTC 2024-01-11).
- **Products that start after 2016-11-10** have shorter back-tests (SGOV 2020-05-26, QQQM 2020-10-13, FNBGX/FUAMX 2017-10, SWAGX 2017-02, IBIT, FBTC, BKLC 2020-04). A longer window needs a proxy that must be labelled.
- **Money-market 7-day yields** (VMFXX one point; SPAXX, SWVXX none): money-market funds are priced at about 1.00 with distributions only.
- **Funds with no distribution rows** (Tier 3): the engine must treat them as price-only; check before assuming they pay nothing.
- **Monthly series before 2016-11-01** (the November 2016 point is kept by decision; nothing earlier).

## 4. Draft wording for the proposal (assumptions / data coverage); the team edits it

> **Data scope.** The engine accepts any portfolio described in its input schema and does not depend on a particular data set. The historical back-tests in this submission were run on public data that we could obtain for the following products only: US-listed ETFs and mutual funds in the broad US equity, international equity, Treasury, TIPS, investment-grade and high-yield bond, cash/T-bill, gold/commodity and listed-REIT classes (the supported list is in the Dataset), plus spot bitcoin ETFs from 2024. Prices and distributions cover 2016-11-10 to 2026-11-10; products launched later have shorter histories, stated per product. Where a product's per-payment tax character was not available, the tax calculation uses annual fund-level percentages or a stated assumption, and every such series is labelled. Annuity terms are included for the nine current products we could find (surrender schedules, charges, rates by state); annuity payout rates, indexed-annuity terms, older contract terms, direct property, private assets and cryptoassets before March 2019 are outside the data we could find; for these the engine uses user-supplied inputs or labelled proxy/synthetic series. Historical results are evidence for the decision, not a forecast; stress periods outside the 10-year window are covered by the Monte Carlo and stress-test modules, whose assumptions are documented separately.

## 5. Open items for the engine / the team (technical, not new collection)

1. **Total-return series** are not stored; they must be computed per product from one chosen price source plus distributions. Before relying on yields, compare each declared per-share amount with the close on the ex-date and look for a step at split dates (Nasdaq/Yahoo closes look split-adjusted while issuer amounts are as declared; VGT split 2026-04-21).
2. **November 2016 monthly point: restored (user decision, 11 Nov).** Monthly series dated the 1st (CPI, Shiller, ...) keep the observation of 2016-11-01; daily series still start 2016-11-10.
3. **Which source per product** is the user's/engine's choice (no source was ranked); iShares NAV files include weekend dates and should not be used for volatility or drawdown.
4. **Licensing for the Dataset deliverable:** the PS needs a dataset downloadable without authentication; `sources.csv` marks Nasdaq, iShares, S&P, ICE, Yahoo and Digrin as redistribution no or unknown. Internal use is fine; the user accepted this on 11 Nov ("that's fine"), so the folder is kept as it is; the licence column in `sources.csv` stays the reference if a public version is ever needed.
5. **Synthetic or proxy data:** the PS allows it only if clearly labelled; nothing in this folder is synthetic or filled.

## 6. Freeze

`FINAL_MANIFEST.csv` lists every delivered file with size and SHA-256 as of the freeze (the `_build` scripts are not listed). The tables were verified as described in `VERIFICATION_SUMMARY.md` (row sample, mutation test, full compare of other tables, date-order check, window-start check).
