# COSTS_V2 — working folder for the transition-cost data (started 2026-11-13)

The original `Costs/` folder stays untouched (one note file was added there at the user's request). New cost work goes here.

**Read `LIMITATIONS_AND_CONSTRAINTS.md` before using the tables.** The engine reads two files: `COST_TIERS_RULES.csv` and `COST_TABLE_BY_PRODUCT.csv` (section 'The two tables the engine reads'). Released on 13 Nov 2026 as `COSTS_V2_2026-11-13.zip` (built by `ASSET_DATA_V2/_build_v2/build_release.py`; the saved source documents are not in the archive).

## Decisions (user, 13 Nov 2026)
1. The back-test uses TODAY's costs for everything charged at the moment of the transition (commission, spread, loads, exit/surrender charges, advisory fee), like the single present-law tax set.
2. The fund expense ratio is not deducted again from a fund's own price/distribution history (it is already inside): see `../ASSET_DATA_V2/NOTE_expense_ratio_do_not_double_count.md`.
3. Transaction costs are set per asset class AND liquidity tier, with a low / base / high value; the engine flags any client whose verdict changes across the band (`../ideas.md`, idea 2).
4. The advisory fee is our own parameter (one base value to build the PI, then a sensitivity band and the break-even fee, `../ideas.md`, idea 1).
5. Only reliable and credible sources; every source noted; nothing from memory or from a search summary enters a table.
6. The engine counts the costs of STAYING as well as the costs of switching (user, 13 Nov), under one test: a recurring cost is counted only if the return series used for that holding is gross of it (see `../ASSET_DATA_V2/NOTE_expense_ratio_do_not_double_count.md`, last section).

## Files
- `cost_observations.csv` — 113 observations (O110-O113 added 13 Nov: four more sponsors of LPL's ETF list; O108-O109 added 13 Nov: pilot spreads for AGG and HYG; O100-O107 added 13 Nov: LPL's lists of ETF and mutual fund sponsors in its No Transaction Fee Networks, FS06 footnotes 9 and 11, Vanguard schedule, LPL Form CRS; O096-O099 added 13 Nov: one outside custodian's commission schedule as a PROXY, and the Department of Labor 401(k) fee booklet, which gives no rates), each with value, unit, value kind (disclosed maximum / schedule item / current rate / regulator study value / rule text), document date, source id, page, an exact QUOTE and `quote_verified_in_saved_file = yes`. `_build/build_cost_tables.py` refuses to write a row whose quote is not found in the saved file. Units are PERCENT (0.40 = 0.40%); the SEC fund-fee file in ASSET_DATA_V2 uses FRACTIONS.
- 13 Nov, files saved by hand: `sources/manual/` (logged with hashes in `sources/MANUAL_LOG.csv`): LPL fee schedules FS06 / FS07, Binance spot fee page, iShares AOR page. Second round: iShares pages (AOK AOM IJH ITOT EFA IWM IYR), SPDR SPY, Binance Buy/Sell, MWP minimum. Third batch (QQQ, QQQM, RWR, XLRE spreads): observations now 95, sources 48.
- **ZIP RULE (user, 13 Nov): run `_build/zip_stayout_check.py --zip <file>` before any zip is shared; see `ZIP_STAY_OUT_RULE.md` and `ZIP_STAY_OUT_LIST.csv` (generated from `source_register.csv`).**
- **LOCAL ONLY, do not ship in any zip or public repo:** the iShares, State Street, Invesco, Binance and LPL files in `sources/manual/` and the iShares/Binance rows' source files in `sources/raw/` (site terms limit redistribution; see `Master Data/assets/AGENTS.md`). The numbers with their quotes in `cost_observations.csv` are the citation.
- `source_register.csv` — 55 sources (S01-S31 and S49-S55 downloaded by script, S32-S48 saved by hand) with organisation, title, date, class, licence/terms note, URL, saved file, SHA-256, retrieval time.
- `sources/raw/` (the saved documents) and `sources/FETCH_LOG.csv` (the file downloads, including refusals: lpl.com 403 or 404 on some files, Schwab 403, Binance empty; none worked around. NOT in it: two IAPD firm lookups for the brochure list, the web searches, and the LPL pages the web-fetch tool refused with 403).
- `COSTS_STATUS_MATRIX.csv` — cost type by asset class: what we have, what is missing, next step.
- `MANUAL_SAVE_LIST.md` — what the user has to save by hand from sites that refuse scripts.
- `COVERAGE_BY_PRODUCT.csv` - every non-stock product with its expense-ratio source and status, and its ADV tier or why it has none (mutual funds are priced at NAV: no spread, no ADV tier). `NOTE_spread_and_commission_usage.md` - full-spread and both-legs rules for the engine builder.
- `liquidity_spread_estimates.csv` — median daily dollar volume (basis for liquidity tiers). Its high-low spread column FAILED its sanity check and must not be used (ideas.md idea 3).

## What was found (all from primary documents)
- LPL advisory fees (Form ADV program brochures, 7 Oct 2026): maximum Account Fee 2.50% (SAM, OMP), 2.35% (MWP wrap); negotiable, may be tiered, billed quarterly in advance; SAM is not a wrap program (transaction charges $7 equities, $50 fixed income, $9 ETFs, $0 / $4.50 / $26.50 mutual funds; extra $10 per quarter below $100,000: BASE: user decided 13 Nov (after first choosing the schedule) to use the newer brochure; the schedule's $60 per year below $50,000 is the labelled alternative); OMP is not a wrap either ($5 per purchase or sale) and holds only Optimum Funds (cannot hold our proposed ETFs); MWP has no transaction charge but its Account Fee = Advisory Fee (max 2.35%) + Manager Fee (0% to 0.60%, per model) (13 Nov correction; obs O055-O061). SAM minimum $10,000 generally, OMP $1,000. The brochures are Form ADV Part 2A program brochures as published on lpl.com (the SEC IAPD lists them as submitted 10/8/2026). This confirms the earlier search-summary lead for the 2.50% cap, from the documents themselves.
- LPL brokerage (Brokerage Compensation and Conflicts Disclosure, Oct 2026): maximum commission 1.5% on equities / ETFs (minimum $30, never above 5% of principal, discountable to $0); mutual funds up to 8.5%, typically 5.75%; annuities typically up to 7%; alternatives up to 5.5%; UITs 1.85-3.95%.
- Fund fees for the products missing from the SEC fee file: 23 funds from their SEC filings (see the observations).
- Spreads: ETF median-spread rule verified; IVV 0.01%; small-cap stock anchor 0.11% (SEC DERA).
- Settlement: T+1.

## The two tables the engine reads (built 13 Nov 2026 by `_build/build_engine_cost_tables.py`)
- **`COST_TIERS_RULES.csv`** (36 rules): one row per cost rule with three values, named by their effect on the verdict: `favours_transition_value`, `base_value`, `against_transition_value`, and the basis of each cell (an observation id, `USER DECISION 13 Nov 2026`, or `ASSUMPTION`). Columns `side` (current / proposed), `timing` (one-off / recurring), `unit`, `charged_per`, `effect_on_verdict_when_higher` and `engine_rule` say how to apply it. A blank value always has a `status` that explains it (`no_source_not_charged`, `from_product_table`, `from_client_record`, `do_not_charge`, `not_applicable`, `informational`, `excluded_program`).
- **`COST_TABLE_BY_PRODUCT.csv`** (775 products = every product of `ASSET_DATA_V2/DATA_INVENTORY_PRODUCTS.csv`; the release build checks that they are exactly the products of the live price tables, listed in the asset release as `PRODUCT_CATALOGUE.csv`): the trade charge inside LPL SAM and the full bid-ask spread of each product, favours / base / against, with the rule id and basis; the exchange fee for crypto; the expense ratio for DISPLAY ONLY (never charged: it is inside the price history).
- The script stops if an observation is missing, if an observation no longer holds the value used, or if a product would get a blank or zero spread without a status. 70 of the 113 observations are used; the other 43 are reference rows (fund fees held for display, other programs).
- How to read them: percent means percent (0.11 = 0.11%); a spread is a FULL spread, charge HALF per leg; both legs pay; the advisory fee has its own band and is held at base inside the combined scenarios; combined scenarios are bounds, not likelihoods; count a recurring cost only if the return series of that holding is gross of it.

## Decisions behind the tables (user, 13 Nov 2026; details in `TIER_DESIGN_PROPOSAL.md` 6d-6e)
1. Advisory fee 1.00% (our assumption), band 0.50%-2.50%, break-even fee reported.
2. ETF trade charge $0 where the sponsor is on LPL's No Transaction Fee list (107 ETFs by our brand mapping), $9 otherwise (73 ETFs: Vanguard 46, Schwab 9, others; 13 of them matched to a listed sponsor only through a filing title: favours $0, base $9).
3. Mutual fund trade charge $26.50 (favours $0).
4. Stock spread 0.11% for all stocks (favours 0.01%, against 0.18%).
5. Stocks and ETFs that cannot move in kind: $30 per trade (against 1.5%, minimum $30).
6. Small-account fee $40 a year below $100,000 (newer brochure) and the $60 IRA fee both apply.
7. The costs of staying are counted (existing advisory fee, account fees), under the gross-series guard.
8. Stock spread against-case 0.18% (quoted spread, O048): first picked by the assistant, agreed by the user on 13 Nov.
9. The $0 ETF charge applies to all 107 ETFs whose sponsor is on LPL's list (the 14 proposed ETFs and 93 more): agreed on 13 Nov; the 93 were not examined one by one.
10. MWP manager fee 0.60%, sensitivity run only: accepted on 13 Nov as a labelled assumption.
11. The zips are for the team's own use; no licence review has been done.

## Assumptions inside the tables (each is labelled in its row)
- ETFs without their own spread (164): favours 0.01 / base 0.03 / against 0.11, a bracket of figures we hold, not the ETF's own figure (rule P02). Made while building the table; change one row to change it.
- "Displayed 0.00" spreads (IWM, SPY, QQQ): base 0.0025 = midpoint of the rounding interval.
- Sale route: holdings that can move in kind are assumed moved into SAM and sold there (cheapest route); the against case sells them in a brokerage account at 1.5%.
- MWP manager fee 0.60% (upper end of the printed range), sensitivity run only.
- Front-end load 0 for the proposed funds; no fund in our SEC fee file reports a load.
- Which ETF belongs to which sponsor is our mapping by brand name.

## What is left (state of 13 Nov 2026: FINAL, no work open)
Nothing blocks the engine. The items below were left as they are by user decision of 13 Nov ('now leave this'); they are stated limits listed in `LIMITATIONS_AND_CONSTRAINTS.md` section 11:
- No source, not charged, flagged in the output: dealer mark-up on individual bonds (P05), crypto market spread (P06), back-end loads of current funds (F03).
- From the client record, not from any table: a client's own annuity contract and contract year, the plan's own fees, the advisory fee already paid, whether an account is closed by the transition.
- Not collected (optional): own spreads of 164 ETFs (iShares 49 and State Street 25 reachable by script, about one minute each; the rest need a browser), Charles Schwab commission schedule, total expenses of UUP, UDN, DBC, PSLV (management fee held), other LPL program brochures.
- Unpublished: LPL's commission size schedule below the 1.5% maximum; the advisory fee actually charged.
- Not checked (user decision 13 Nov: skipped): licence terms of the Fidelity annuity pages behind `ASSET_DATA_V2/10_Annuities/`.
- New York Life Clear Income fixed annuity: the page saved states a surrender schedule exists but does not print it.
