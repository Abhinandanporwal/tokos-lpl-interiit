# LIMITATIONS AND CONSTRAINTS of the cost data (final state of 13 Nov 2026)

Read this before using `COST_TIERS_RULES.csv` or `COST_TABLE_BY_PRODUCT.csv`. Every number in those tables is either an observation with an exact quote that was checked against the saved document (`cost_observations.csv`, 113 rows, 55 sources), or it is labelled `USER DECISION 13 Nov 2026` or `ASSUMPTION` in its own row. The release build script stops if a status used in the tables is not explained here.

**Status (13 Nov 2026): FINAL for this release.** No work is open. The items of section 11 were left as they are by project-lead decision; everything else in the tables is sourced, a project-lead decision or a labelled assumption. The data change only if the engine finds a defect or the project lead reopens an item. It is NOT true that every cost is sourced: section 5 lists the three costs that have no source and are not charged.

## 1. What the cost data is, and is not
1. **Today's costs, applied to every back-test year** (project-lead decision). There is no history of fees or spreads: a 2017 trade is charged at 2026 levels. Published spreads are 30-day medians as of 2026-11-11, a calm-market figure; no stress widening is modelled.
2. **One firm's programs.** Proposed-side costs are LPL Financial's Strategic Asset Management (SAM) program, from its public brochures and fee schedules of 2026. Model Wealth Portfolios (MWP) is a sensitivity run; Optimum Market Portfolios is excluded (it cannot hold the proposed investments). Other LPL programs were not read.
3. **Only maximums are published.** LPL publishes the maximum advisory fee (2.50%) and the maximum commission (1.5%, minimum $30). The fee actually charged and the commission size schedule are not published in any document we hold.
4. **Not covered at all:** taxes (separate tax data), market impact of large orders, bid-ask cost of individual bonds, crypto market spread, back-end loads of the client's current funds, costs of an outside custodian or employer plan, state or regulatory transaction levies, fees for alternative investments.

## 2. Decisions taken by the project lead (13 Nov 2026), each one a choice, not a fact
| Decision | Value | What it leans towards |
|---|---|---|
| Advisory fee | 1.00% a year, flat, band 0.50%-2.50%, break-even fee reported | our own assumption; no LPL document states it |
| ETF trade charge in SAM | $0 where the sponsor is on LPL's No Transaction Fee list, else $9 | for the transition |
| Mutual fund trade charge in SAM | $26.50 (favours case $0) | against the transition |
| Stock spread | 0.11% for every stock (favours 0.01%, against 0.18%) | against the transition (overstates large caps) |
| Stocks and ETFs that cannot move in kind | $30 a trade (against 1.5%, minimum $30) | for the transition |
| Small-account fee | $40 a year below $100,000 (the newer brochure); the fee schedule's $60 below $50,000 is the alternative | the two LPL documents disagree; this is a decision, not a reconciliation |
| Small-account fee and IRA fee | both apply | the documents are silent |
| Costs of staying | counted (existing advisory fee, account fees), under the gross-series guard | - |
| Stock spread, against-case | 0.18% (quoted spread, O048; assistant's pick, agreed) | against the transition |
| $0 ETF charge extended to 107 ETFs | the rule 'sponsor on LPL's list' applied to all ETFs of listed sponsors (agreed 13 Nov) | for the transition |
| MWP manager fee | 0.60%, sensitivity run only (labelled assumption, agreed) | against the transition |
| Circulation | no licence review has been done; see `SOURCES_AND_LICENCES.md` at the top of the data pack | - |

The three values below were first chosen by the assistant, not by the project lead, and were put to the project lead, who agreed to all of them on 13 Nov 2026. Their origin is kept so that the basis stays visible. (1) The 0.18% against-case of the stock spread: the quoted spread (O048) of the same SEC study as the 0.11% base (O047). (2) The extension of the $0 ETF charge from the 14 proposed ETFs to 107 ETFs: the rule 'sponsor on LPL's list' was applied to every other ETF whose sponsor is on the list: 79 more ETFs of the same three sponsors (BlackRock 51, State Street 25, Invesco 3) and 14 ETFs of three further sponsors (Fidelity 12, Van Eck 1, BNY Mellon 1). Aberdeen is on the list too, but its two ETFs (SGOL, SIVR) are matched only through a filing title and stay at $9. Counted from the product table on 13 Nov: 14 + 79 + 14 = 107. The 93 ETFs beyond the 14 were not examined one by one. (3) The MWP manager fee of 0.60% (sensitivity run only), accepted as a labelled assumption: still not a rate stated by LPL.

## 3. Assumptions inside the tables (status `assumption`, each labelled in its row)
1. **ETFs without their own spread: 164 of 180.** Favours 0.01% / base 0.03% / against 0.11%: a bracket of figures we hold (the most common ETF figure, the highest ETF figure, the small-cap stock figure), NOT the ETF's own figure (`ASSUMPTION_no_own_figure` in the product table, rule P02). Each ETF's own figure is published by its issuer and could be collected.
2. **Spreads displayed as 0.00%** (IWM, SPY, QQQ) are two-decimal roundings: base 0.0025% is the midpoint of the rounding interval; zero is never used.
3. **Sale route.** No document says how a client's holdings are sold. Holdings that can move in kind are assumed moved into SAM and sold there at the SAM charge (the cheapest route); the against case sells them in a brokerage account at 1.5%.
4. **MWP manager fee 0.60%** (upper end of the printed range 0%-0.60%; the model is not chosen). Used only in the sensitivity run; accepted by the project lead on 13 Nov 2026 as a labelled assumption (still not a rate stated by LPL).
5. **Front-end load 0.** No fund in our SEC fee file reports a load (25 report zero, the others report nothing).
6. **Which ETF belongs to which sponsor** is our mapping by brand name. 107 ETFs are matched through the fund or registrant name in the SEC fund file; 13 are matched only through the title of a filing and get base $9; 60 have no match (46 Vanguard, 9 Schwab, 5 others). For unit trusts and grantor trusts the legal sponsor may differ from the brand.

## 4. Proxies (a figure of someone else used because the right one is not public)
1. **Binance** stands for "the exchange" in every crypto fee (0.100% spot; 2% by card). It is the venue of our price data, not a venue shown to be the client's; its fee page is region-rendered.
2. **LPL's brokerage schedule** stands for an outside custodian or plan in the account-closing, transfer and fund-redemption fees ($125, $40, $15).
3. **$30 per trade** (LPL's minimum commission) stands for the sale cost of a stock or ETF that cannot move in kind; Fidelity's and Vanguard's published schedules ($0 online, $32.95 and $25 by phone) are held as reference rows only.
4. **SEC DERA small-cap spread** (0.11% effective, 0.18% quoted; stocks of $3 billion or less; 2016 data) stands for every stock. No current large-cap figure was found in four SEC documents searched page by page.

## 5. No source: not charged, flagged in the output (status `no_source_not_charged`)
Dealer mark-up on individual bonds (P05); crypto market spread (P06); back-end load (CDSC) of a current fund that is sold (F03: no fund in our SEC fee file reports one).

## 6. Comes from somewhere else (statuses `from_client_record`, `from_product_table`)
The advisory fee the client already pays; whether an account is closed by the transition; the client's own annuity contract and contract year; a plan's own fees: client record. Annuity surrender schedules and yearly charges: product terms in the asset data (`10_Annuities`), about nine current products only; a client's contract that is none of them needs a labelled assumption. ETF spreads with their own figure: the product table.

## 7. Other statuses
`sourced`: all three values come from observations. `user_decision`: section 2. `do_not_charge`: the fund expense ratio, already inside fund prices and distributions (never deduct it; the product table shows it for display only; four funds, UUP, UDN, DBC, PSLV, show a management fee only). `not_applicable`: mutual funds have no spread. `informational`: settlement (T+1), program minimum, the guard. `excluded_program`: Optimum Market Portfolios.

LPL states the $0 ETF charge for accounts that are not ERISA accounts (the sponsor payment is made for 'non-ERISA accounts on SAM'): a client's ETFs in an ERISA plan account may pay $9. The product table does not distinguish account types.

## 8. Things that can change without notice
LPL says its sponsor lists are "accurate as of the date of the publication but ... constantly changing" (document of October 2026). Fees may be waived or negotiated (the tables use the unwaived figure as base). The LPL documents are those of July to October 2026; the exchange and issuer pages are as displayed on 11 to 13 Nov 2026.

## 9. Documents and licences
1. The saved source documents (LPL, iShares, State Street, Invesco, Binance, Fidelity, Vanguard pages and PDFs, SEC filings) are kept locally and are NOT in this archive (their sites limit redistribution, or the project lead ruled so). The citation is the exact quote in `cost_observations.csv` with the address and SHA-256 in `source_register.csv`. `ZIP_STAY_OUT_RULE.md` and `_build/zip_stayout_check.py` enforce this.
2. A sell-order assessment and commission schedule of one outside custodian, and a labour-department booklet on plan fees, are reference rows: they give no rate for LPL or for any plan.
3. **Not checked (project-lead decision of 13 Nov 2026: skipped):** the licence terms of the annuity pages behind `asset_data/10_Annuities`.
4. **No licence review of any source has been done.** Source documents of sites whose terms limit redistribution (iShares, State Street, Invesco, Binance) and all LPL documents are NOT part of the data pack; the numbers and exact quotes in `cost_observations.csv` are the citation.
5. `liquidity_spread_estimates.csv`: its high-low spread column FAILED its sanity check and must not be used; only the volume column is valid. `tools/binance_fee_capture.js` was never run (no Node on the machine).

## 10. Constraints on the engine
1. A spread is a FULL spread: charge half per leg; both legs of a transition pay.
2. The advisory fee has its own band and is held at base inside the combined scenarios. Combined scenarios are bounds, not likelihoods. Every band was fixed before any verdict was seen.
3. Count a recurring cost only if the return series used for that holding is gross of it.
4. Maximums are ceilings, never typical rates.
5. Where a row says "flag the client output", the engine must show the client that a cost could not be sourced.

## 11. Left as they are by project-lead decision (13 Nov 2026: 'now leave this')
Listed as open on 13 Nov; stated limits, not work in progress.
1. Own spreads of the 164 ETFs that carry the assumption bracket 0.01 / 0.03 / 0.11% (section 3, item 1).
2. The Charles Schwab commission schedule (not collected); other LPL program brochures (not read).
3. Total expenses of UUP, UDN, DBC and PSLV (management fee shown; the expense ratio is never deducted anyway).
4. LPL's commission size schedule below the 1.5% maximum and the advisory fee actually charged: unpublished, cannot be collected.
5. The New York Life Clear Income surrender schedule: the saved page states one exists but does not print it.
6. The licence terms of the Fidelity annuity pages behind `asset_data/10_Annuities/`.
7. Not charged and flagged in the output: dealer mark-up on individual bonds, crypto market spread, back-end load of a current fund (section 5).
8. From the client record, not from any table: the client's own annuity contract and contract year, a plan's own fees, the advisory fee already paid, whether an account is closed by the transition.
