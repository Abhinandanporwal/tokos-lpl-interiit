# NOTE for whoever builds the transition and back-test engine: do not count the fund expense ratio twice

Written 2026-11-13 at the project lead's request. The reasoning below was prepared with AI assistance and agreed with the project lead as the working plan; the engine builder must confirm it against how the engine actually builds returns.

## The rule
A fund's published price history and its distributions are ALREADY NET of the fund's own expense ratio, because the fund charged it every year (the NAV is lower by it, the dividends are paid after it).
If the engine builds a fund's return from **our price table + our distribution table**, it must NOT subtract the expense ratio again. Doing so double-counts the cost, and applies today's ratio to years in which the fund charged something else.

## Which series have the expense ratio inside, which do not
| series in this folder | expense ratio already inside? | what to do |
|---|---|---|
| prices (`close_as_published`, `nav_per_share_ishares`, `nav_usd`) and distributions of ETFs, mutual funds, bond / TIPS / cash funds, REIT funds, gold and crypto ETFs | YES | do not deduct it |
| single stocks (table 01) | there is none | nothing to deduct |
| index series (e.g. NDX, the Shiller series), spot gold (`GOLD_PRICE`), spot BTC / ETH / USDT, CPI | NO (no fund exists) | if such a series stands in for a fund (a proxy), deduct that fund's expense ratio ONCE, using today's value |
| a forward projection (advisor's projected return, a return assumption) | depends on whether the figure is gross or net | ask which it is; deduct once if it is gross, never if it is net (the problem statement does not say) |

Costs that are NOT inside any price series and must be charged explicitly by the engine, at today's values: commissions or ticket charges, bid-ask spread, front-end loads, redemption fees and exit/surrender charges, the advisory fee, annuity annual charges.

## Where the expense ratio data is
`other_tables\02_ETFs_and_mutual_funds\facts_and_metadata\fund_metadata_SEC_all_funds__includes_fee_columns\fund_metadata.csv` (235 funds; SEC mutual-fund prospectus data, current snapshot, one prospectus per fund, 2025-2026):
- `expense_ratio_gross` (227 funds), `expense_ratio_net` (10), `management_fee`, `other_expenses`, `acquired_fund_fees`, `fee_12b1` (154), `fee_waiver` (10) with `fee_waiver_end_date`, `front_load` (25), `redemption_fee_pct` (25), `exchange_fee_pct` (40), `portfolio_turnover`, with `effective_date` and `source` / `tier` per row.
- **UNITS: these are fractions (0.0003 = 0.03%).** The separate Costs folder uses percent (0.03 = 0.03%). Do not mix them.
- Coverage: 218 of the 230 funds (USDN removed on 13 Nov, so one fewer than first counted), bond funds, TIPS and cash funds have a gross expense ratio. Missing: EEM, VEA, VGK, UUP, UDN, BNDX, BSV, VCIT, the duplicate listing IVV_2, and 3 funds listed without a ratio. Gold and silver trusts (GLDM, SGOL, BAR, SLV, SIVR, PSLV) and the crypto products have no expense ratio here (1 of 11 gold/commodity products, 0 of 7 crypto products). The 17 listed REIT stocks have none (not funds).
- It is one snapshot per fund, no history. That is fine for the cost line shown to the client and for projections; for fund history the price and distribution tables already contain the past ratios.

## Decision this follows
Project-lead decision 13 Nov 2026: the back-test uses TODAY's costs and fees for everything charged at the moment of the transition (same idea as the single present-law tax set, see memory/ the tax decision of 11 Nov). See `cost_data` (when created) and `ideas.md` for the cost plan.


## ADDED 13 Nov 2026 (project-lead decision, with advisor guard): the engine ALSO counts the costs of STAYING
If the client stays, they keep paying today's recurring costs of the current side; if they switch, those stop and the new side's costs start. The back-test counts both sides at today's level (extends the earlier "today's costs at the transition" decision; the project lead confirmed).
**Guard, written as a TEST (apply it to every recurring cost on either side):** count a recurring cost only if the return series used for that holding is GROSS of it.
- Fund expense ratio: already inside the fund's own price and distribution history -> NEVER counted again (this note, above).
- Advisory fee the client already pays (CI schema `accounts[].advisory_fee {rate, paid_from_account_id}`): not inside any price series -> COUNTED on the stay side; the new advisory fee is counted on the switch side.
- Account fees (brokerage maintenance $100/yr, IRA maintenance $60/yr, small-account fee): not inside prices -> COUNTED.
- Annuity mortality-and-expense and rider charges: depends on how the annuity's value path is built. If the path is net of them, do NOT count them; if it is a gross growth path, count them. Decide per series, write the answer next to the series, and do not guess.
The same test runs on the proposed side, so neither side is charged twice or left uncharged. See `../cost_data/NOTE_spread_and_commission_usage.md` item 9.
