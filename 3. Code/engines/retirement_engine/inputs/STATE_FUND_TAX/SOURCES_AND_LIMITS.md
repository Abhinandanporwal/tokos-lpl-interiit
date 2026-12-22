# DATA_STATE_FUND_TAX_2026-11-23: what was collected, from where, and what is not here

Collected on 23 Nov 2026 at the user's request ("collect the data if you can") to close two gaps of round M-071: other states' municipal interest and the US-obligation share inside bond funds. Every number is read by `_build/build_state_fund_tax.py` from the four documents in `sources/`; nothing is typed by hand.

| File | What | Source (in `sources/`) |
|---|---|---|
| `fund_usgo_share_2025.csv` | share of a fund's ordinary dividends that is interest on US government obligations (tax year 2025) and whether the fund met the 50-percent-of-assets test of California, Connecticut and New York | Vanguard "U.S. government obligations income information, tax year 2025" (`vanguard_usgo_tax_year_2025.pdf`, 69 of our products); Fidelity "2025 Percentage of Income from U.S. Government Securities" (`fidelity_ty25_percentage_us_government_securities.pdf`, 13 of our products incl. SPAXX through its fund name). Vanguard's `*` = meets the test; Fidelity's `*` = did NOT meet it. |
| `fund_muni_state_shares_2025.csv` | the share of the Vanguard High-Yield Tax-Exempt Fund's (VWAHX) tax-exempt interest earned in each state, and in the territories (exempt in every state) | Vanguard "Tax-exempt interest dividends by state, tax year 2025", table 2, column High-Yield Tax-Exempt Fund (`vanguard_tax_exempt_by_state_tax_year_2025.pdf`) |
| `state_muni_treatment_2025.csv` | for each state, DC and New York City: whether interest on municipal bonds of OTHER states is taxable, and whether interest on its OWN bonds is taxable | Fidelity Capital Markets "State Tax Guide for tax year 2025" (February 2026), page 7 (`fidelity_capital_markets_state_tax_guide_tax_year_2025.pdf`) |

## What the data say
- The guide marks the interest of other states' municipal bonds as taxable in 42 of the 51 jurisdictions (50 states and DC) and as not taxable in 9: Alaska, Florida, Nevada, New Hampshire, North Dakota, South Dakota, Texas, Washington, Wyoming. Seven of those are states without a broad income tax; **North Dakota has an income tax but the guide marks it "not taxable"**, and **Tennessee is marked "taxable"** although its tax on investment income ended in 2021: both are the guide's statements, taken as they are, and should be checked against the states' forms. Own-state bonds are exempt except in Illinois, Iowa and Wisconsin (the guide marks them taxable). The guide's own caveats apply (Iowa exempts only certain bonds, Wisconsin only older ones).
- California, Connecticut and New York exempt US-obligation interest from a fund only when the fund held at least 50 percent of its assets in such obligations at each quarter-end (Vanguard's and Fidelity's own notes); every other taxing state exempts it pro rata.

## NOT collected (and why); each stays "not modelled" in the engines
- **iShares, State Street (SPDR) and Invesco products** (AGG, HYG, IEF, LQD, MUB, SHY, TLT, TIP, BIL, SGOV and the like): the stay-out rule of the cost phase (`COSTS/ZIP_STAY_OUT_RULE.md`) keeps their files out of every shipped copy. Their US-obligation shares and MUB's state split are therefore missing.
- **Schwab products** (SWAGX, SCHP, SWVXX): the per-fund tax documents were not reachable in the time available.
- **Fidelity FHIGX, FTABX and the Fidelity money-market fund SPAXX class names**: FHIGX and FTABX are not in Fidelity's 2025 letter; SPAXX is mapped through "Government Money Market Fund - All Classes" (50.90 percent, did not meet the test).
- **Other municipal funds** (the state split of any fund other than VWAHX; FHIGX if it is a municipal fund).
- **Direct holdings**: the universe holds no direct Treasuries or municipal bonds (all are funds).
- **Tax year**: 2025 documents are used for 2026 (the share of a fund moves from year to year); a state's rules for a fund are taken as stated by the guide, not read from the state's own forms (Illinois, Iowa and Wisconsin, in particular, should be checked against their forms before the numbers are relied on).
- Local (city) taxes, state AMT on private-activity bond interest, and state-specific funds' in-state exemption (a California resident in a California fund) are not modelled.

## Engines
Used by `retirement_engine` (inputs/STATE_FUND_TAX, `retirement/state_fund_tax.py`) only: the projection of the portfolio's own income. The transition engine and the back-test do not model the income of the portfolio's holdings at the state level (their baseline is the persona's own income), so they do not use these tables.

---
Note for this repository: only the three CSV tables are shipped here (inputs/STATE_FUND_TAX/). The four source documents (the PDFs of the sponsors) and the build script `_build/build_state_fund_tax.py` are kept in the team folder DATA_STATE_FUND_TAX_2026-11-23 (the tables are read from the documents by that script; nothing is typed by hand). The user has not yet confirmed that these sources may be shipped: confirm before any push.
