# ASSUMPTIONS: transition-cost engine

Every assumption is labelled `[SOURCE]` (read from a document we hold), `[USER]` (user decision), `[ME]` (my assumption, change it if you disagree) or `[PROXY]` (a documented stand-in for something not public). Items marked **CONFIGURABLE** are parameters with a default, never hard-coded.

## 1. Valuation date, tax year, dollars
- **Valuation date** is the persona's `valuation_date`; all trades execute on that date, same day, same tax year. [USER, D04]
- **Tax year 2026**, federal rules from `TAX_DATA_STANDARD` (2026 value, else latest earlier year, stated per parameter). No forecast of law changes. [USER/ORGANISERS]
- **Dollars** are the persona's dollars (2026 USD, nominal). Results are after-tax; gross values shown where useful. [ORGANISERS Q&A 26]
- Settlement is T+1; proceeds are assumed available next business day and the plan is not split by settlement. [SOURCE: cost obs. O049]

## 2. Costs
- Cost values come only from `COST_TIERS_RULES.csv` and `COST_TABLE_BY_PRODUCT.csv`, at their three values (favours / base / against). The plan is chosen at base. [INHERITED]
- Percent units in the cost tables (0.11 = 0.11%); CI/persona schemas use decimals (0.0011). Conversion happens in one function. [SOURCE]
- Sale route of holdings that can move in kind: moved into SAM and sold there (cheapest route) at base; sold first in a brokerage account at 1.5% (min $30) in the against case. [SOURCE: COSTS_V2 assumption 3]
- Holdings that cannot move in kind (`transferable_in_kind = false`, employer plans, annuities, exchange-held crypto): sale cost per X01-X06. [SOURCE]
- Proposed-side program is **LPL SAM** unless configured otherwise; MWP is a sensitivity run; OMP is excluded (it cannot hold the proposed products). [SOURCE]
- The **advisory fee** is our own parameter (1.00% base, band 0.5%-2.5%). It is a **recurring** cost, so it is not part of the one-off minimum; the engine reports the run-rate of the post-transition account fees as a separate, labelled line for the downstream stage. [USER decision on fee; ME on placement, see open question Q3]
- Small-account fee ($40 a year below $100,000) and IRA maintenance ($60) both apply to a small SAM IRA. [USER, COSTS]
- Front-end load on proposed products is 0 (no fund in the SEC fee file reports one). [SOURCE assumption]
- Costs of staying (existing advisory fee, brokerage maintenance, annuity M&E) are not part of a one-off minimum; they are reported as the **run-rate that stops** on closing an account, flagged as a recurring item. [ME]

## 3. Taxes (computed inside this engine, D05)
- **Marginal method:** tax(events) = tax(baseline + events) − tax(baseline), computed on the federal ordinary schedule, the preferential (long-term gain and qualified dividend) stack, NIIT, and the state schedule. [ME, method; SOURCE for parameters]
- **Social Security** is carried in the baseline as a benefit; its TAXABLE part is recomputed inside every tax calculation from provisional income (base amounts $25K/$34K single, $32K/$44K joint, 85% cap, from the frozen file), because a gain can make more benefits taxable (advisor review 3: a $50K gain for P02 adds about $42K of taxable benefit).
- **Baseline income** comes from the persona: earned income, Social Security, pension and other income streams, known tax inputs. Where the persona lists an amount as unknown (for example a pension whose amount is unknown) the engine uses a **flagged low/base/high range** and marks the tax line "range". [ME]
- Filing status, deduction method (standard or itemised) and the state come from the persona. Local taxes only where data exists (see limitations).
- Short-term vs long-term is decided from the lot's acquisition date and the valuation date (long-term if held more than one year).
- Lot disposal method is a **decision variable** (FIFO, LIFO, highest-cost-first, specific lot); default search includes all. [ME]
- Loss harvesting: allowed in the search, subject to the wash-sale rule (loss disallowed if the PI buys the same or substantially identical security in any of the client's accounts within 30 days either side). [ME; SOURCE for rule text CAP-02 where present]
- **Unknown basis**: if a taxable lot's basis is unknown the engine does not assume zero gain. It costs the sale at a configurable basis ratio range and flags "basis unknown". [ME]
- **Qualified vs ordinary treatment of distributions** that occur because of the transition is out of scope; only realised gains, conversions and retirement-account distributions are modelled as one-off events.

## 4. Account mechanics
- Within an account, trades are unrestricted and a pre-tax or Roth account has no tax on internal rebalancing. [SOURCE: tax law]
- Between wrappers, money moves only by the legal route: pre-tax → pre-tax by direct rollover (no tax); pre-tax → Roth by conversion (ordinary income, pro-rata rule); pre-tax → taxable by distribution (ordinary income, plus the 10% additional tax below 59½ unless an exception applies); Roth → Roth (no tax); Roth → taxable by distribution (tax depends on the five-year clock, age and basis); non-qualified annuity → annuity by 1035 (no tax); taxable → IRA only through contributions, which are limited and are **not** treated as transition flows (see limitations). [ME, from RET-03, ANN-02, FED rules]
- **Direct rollover** is assumed where a rollover is needed (no 20% mandatory withholding, no 60-day risk). Indirect rollover only if the persona/PI states it. [ME, CONFIGURABLE]
- **Required minimum distribution** for the year must be taken before any rollover or conversion from the same account when the owner is at or past the required-distribution age; the engine subtracts it from the movable amount. [SOURCE: RET-02 age rule]
- **Pro-rata rule:** a Roth conversion's taxable part is based on all traditional, SEP and SIMPLE balances at the prior year end and after-tax basis (CI `aggregates.prior_year_end_traditional_balance`, `retirement.after_tax_basis`). [SOURCE: CI schema]

## 5. Annuities
- A client's own contract is **not** in any product table. Its surrender schedule, contract year, free-withdrawal share, market value adjustment and M&E charge come from the CI record (`exit_terms`, annuity fact block). If the contract matches none of the nine catalogued products the engine needs a **labelled assumption** supplied with the CI. [SOURCE: COSTS_V2 section 6; ORGANISERS Q&A 43]
- The free-withdrawal share in the CI record (the fixed-annuity table prints 10% of the prior-anniversary value) is applied to the CURRENT value of a FULL surrender before the surrender rate: an ASSUMPTION, because the prior-anniversary value is not in the record. If the record has no share, 0% is applied (leans against the transition). A market value adjustment is flagged, not costed. [ME; contract terms SOURCE: footnotes of the fixed-annuity table]
- The meaning of "3% lifetime income" and "3.25% fixed return" in the PS is **not** modelled here (it is for the projection stage, Q&A 42). This engine only costs getting in and out. [ORGANISERS: research item]

## 5b. Cash
- Cash is a **separate liquid sleeve** (Q&A 22). Selling into cash and buying out of cash are two legs of the same plan; a money-market fund trades at NAV with the mutual-fund charge unless the cost table says otherwise. [ORGANISERS; SOURCE]

## 6. Randomised test portfolios (not client data)
- Generated holdings use real tickers from `PRODUCT_CATALOGUE.csv` and real cost rows. Lots, basis and dates are **drawn** from stated distributions and marked synthetic in provenance (the PS permits synthetic data only when labelled). [ORGANISERS; ME]
- No value, age, product or allocation from the PS example is used as a default or a rule anywhere. [INHERITED, PARAMETERS.md generality rule]


## UPDATE 14 Nov (later): sections 4 and 5 above describe the first design
Wrapper routing and the annuity treatment changed after the user described the pipeline. What is true now: **annuities move only annuity -> annuity** by an explicit `annuity_exchange` move and otherwise stay OUTSIDE the weight base (surrender-to-cash is off by default, `Config.annuity_surrender`); **employer plans stay out of the base unless a `rollover` move is given**; **Roth conversion is a move** (priced once, taxed in the baseline stack of the weights stage), never a search variable; the only cross-wrapper flows that exist are those moves. Annuity terms of the TARGET come from the catalogue (6 fixed MVA products: rates by state and guarantee period, surrender schedules with NY/CA variants, minimums, maximum issue age 85; base rate used, jumbo threshold unknown); the SOURCE contract's charge comes from the CI record. See decisions D56-D62 and limitations 41-49.

## Worked example of "the 100% base" (hypothetical client, for explanation only; dollars)
The household holds $700,000: taxable brokerage $200,000 (of which one $50,000 fund is locked), traditional IRA at LPL $200,000, Roth IRA $50,000, employer 401(k) $120,000 (still employed: no separation date), deferred annuity $100,000, and a spouse's held-away account $30,000 (200 + 200 + 50 + 120 + 100 + 30 = 700). The PI weights (say 60% VTI / 40% AGG) apply ONLY to the movable base: ($200,000 - $50,000 locked) + $200,000 + $50,000 = **$400,000**. The other **$300,000** is kept as it is and reported with its reason: 401(k) $120,000, annuity $100,000, held-away $30,000, locked fund $50,000. If the caller adds a `rollover` move for the 401(k) the base grows to $520,000 (less the rollover fee); an `annuity_exchange` move changes the annuity (it pays the old contract's surrender charge and becomes a new annuity) but it stays outside the base. The engine's output reports the base, the net dollars per product after costs, and the $300,000 untouched, so the optimiser can add them back for household totals.


## UPDATE 14 Nov (round 7)
- **No outside cash** (D63): the persona's `cash_available_for_taxes` is not used. Tax is paid from the portfolio.
- **The base now also contains** the cash of an in-base IRA's RMD (a CASH holding in a taxable account) and, after a liquidate-and-roll move, the plan's proceeds (a CASH holding in a rollover IRA). Annuities stay OUT of the base unless a branch surrenders them; then their proceeds join it.
- **The PI is a weights dictionary of ANY length** (measured: 1, 2, 5, 10 products exact on 5 seeds each; 12-21 products in the 300-case batches; 25 and 40 products on 2-5 seeds; 60 was not completed and is NOT claimed). A product with no cost row is refused by name; a product that cannot be held in SAM (5 crypto products) is refused.
- **Hypothetical client of the "100% base" example, with the new rules:** the 401(k) of $120K joins the base if a `rollover` move is given (in kind, or liquidated and rolled if it is not transferable in kind); the annuity of $100K joins it only in a surrender branch; an RMD, if the owner is past the start age, moves part of the IRA into taxable cash first.
- **One-time transactions (D74, user 14 Nov):** every withdrawal, sale, conversion or exchange is a single action on the valuation date; no multi-year plan is built or suggested. Applies to taxable lots, pre-tax distributions, Roth conversion, plan rollover, RMD, Roth withdrawal and annuity exchange or surrender (spec section 1).
- **Unknown contract terms (ME, delegated, 14 Nov):** unknown surrender schedule = 7% (the highest rate in all 1,068 fixed-MVA schedules, verified 14 Nov) or the NYL 7-year schedule at the contract year; unknown free-withdrawal share = 0% (favourable band 10%); unknown basis = 70% of value (band 100% / 70% / 0%); `annuitised` unknown = not movable. Each is flagged and reported as a band. They are labelled assumptions, not LPL figures.
- **Annual tax engine counts no transition income (D75, user).** The one-off tax of the transition year is this engine's.
- **Built 14 Nov (R2-R5, D80-D84), what the engine now assumes for the client's OWN contract:** an incomplete surrender schedule (kind `surrender_charge`): own schedule's highest rate (anchor missing) or the 7-year shape 7,7,6,5,4,3,2 (schedule missing; years 8-10: the catalogue's per-year maximum 2%, 1%, 1%; past 10 years with no end date: no charge, flagged) or 7% (both), 0% in the favours band; free share unknown 0% (favours 10%); basis unknown 70% (favours 100%, against 0%), for annuities AND taxable lots; `annuitised` unknown = not movable. Bonus recapture and forfeited riders are flagged, never costed. All are labelled assumptions from our own annuity data, not LPL figures.
- **Partial surrender (D85):** the free share is applied to the amount withdrawn against the current value; income first; the charge is deducted from the amount before the income test (as the spec says); the remainder's basis is min(basis, value left).
- **Tax-engine event grammar (D86):** read from `tax_engine.zip` on 14 Nov, never run; `year_end_value` of an `ira_distribution` is the post-transition value on the valuation date; a Roth distribution that funds tax is qualified (taxable part 0).
- **Round 9 (14 Nov):** the Form 8606 ratio uses the owner's traditional IRA balances at the valuation date as line 9 (costs paid inside the IRAs ignored); the exit-schedule default is the fixed-MVA catalogue per-year maximum (D90); `roth_last_price` is my policy parameter, default 10.0 = the D63 order in effect (D98; the Roth still pays where nothing else is allowed to); at 0.5 the Roth pays when an IRA distribution costs more than 50 cents per dollar; a generated per-account PI is read as weights over the accounts in the base (limitation 74); an annuity never moves in kind, so `transferable_in_kind` is not a test for it (D95).

## Annuity purchase (D113, 15 Nov)
| # | Assumption | Source | Direction |
|---|---|---|---|
| P1 | A new catalogue annuity bought with taxable money carries NO up-front load: the product page builds its costs into the crediting rate and the insurer pays the commission. | same basis as the 1035 exchange target (`_annuity_exchange`) | against the client if a load exists (understates cost) |
| P2 | Buying is not a taxable event; only the SALES that raise the premium are taxed, in the weights stage. | tax law for a purchase with after-tax money | none |
| P3 | Investment in contract of the new annuity = the premium; owner and registration follow the source account; the issue date is the valuation date. | the move record | none |
| P4 | Issue-age eligibility uses the PRIMARY owner's age (as the exchange does), even if the account is the spouse's. | same as `_annuity_exchange` | may refuse or admit a case wrongly |
| P5 | The new contract's surrender schedule, free-withdrawal 10% and MVA flag are the catalogue's, anchored on the valuation date; the MVA amount is not costed (D110). | catalogue / `COSTS` | n/a |

## Final-bundle round (D120-D125, 15 Nov)
| # | Assumption | Source | Direction |
|---|---|---|---|
| F1 | Exit terms `none` on a deferred annuity are an unknown schedule: the highest catalogue rate is charged (0% in the favours band). | user answer, D121 | against the transition |
| F2 | The workplace plan fee (`plan_fee`) is an ongoing cost and is not charged as a transition cost. | CI schema description | none |
| F3 | An indexed annuity's return is not modelled; its exit price is its own schedule; forfeited index credits are flagged, not counted. | CI schema (`return_modelled_from_data: false`) | understates the cost of surrendering |
| F4 | Married-filing-separately Social Security bases are 0 (spouses lived together) and the capital-loss offset is $1,500. | statute; the bundle has a different edge row | against the client |
| F5 | Where the final bundle and the tax team's state file disagree the team's file is used. | D120 | unknown |
| F6 | A holding is a collectible for tax when the CI says so; when the CI is silent, when our short explicit list says so (GLD documented; IAU BAR GLDM SGOL SLV SIVR product type only). This is legal knowledge, not a data row. | D155 | OVERSTATES the tax if a listed fund is not one; understates if an unlisted one is |
| F7 | (, D169) A deferred annuity whose CI record lacks its surrender schedule is charged the default of its CONTRACT TYPE from the synthetic package (variable 7-year 7/7/6/5/4/3/2%, fixed-indexed 10-year 10% falling to 1%, index-linked 6-year 8% falling to 3%, fixed = the D109 schedule), when the package is configured. | D169 | OVERSTATES the cost for a contract that really has none or a shorter schedule; understates one with a longer one |
| F8 | (, D169) Bonus recapture = the contract's premium bonus rate x the unvested share (1 - (year - 1) / surrender years) x the investment in contract, counted as an exit cost; the market value adjustment = the package's factor on the amount above the free share, a positive one limited to the surrender charge. | D169 | Both are synthetic; either sign of error is possible |

## New annuity targets (D170, 30 Nov 2026,)
- Terms come from the synthetic annuity package (labelled; without it the move is refused, nothing is invented). Payout rate: `income.payout_rate` of the valuation date at the annuitant's age (the owner of the source account), base band, for the option, certain years, COLA, joint age and survivor share, deferral in whole years. The rate includes the premium load.
- A FIA / RILA gets the terms the package solves on the valuation date (cap, participation, spread, buffer, floor) and the package's default surrender schedule for the type; `return_basis` is `synthetic_index_model` (CI 0.1.1).
- Buying is not a taxable event; the premium is raised by sales in the source account (a pre-tax IRA is allowed for a qualified contract: no tax inside it); the move's own cost is $0 (the insurer's load is inside the rate).
- Not modelled: insurer credit risk, state guaranty limits, the interim value of a RILA, the QLAC latest start age, the RMD of a qualified annuity (flagged `not_modelled` by the RMD step).

##  (1 Dec 2026, TRIAL): `placement = follow_record` (D171, D172)
- A record's account choice is read as that account's MIX, not as fixed dollars: costs are only known after the plan.
- A record's account values may differ from the engine's by its own cost estimate: up to max($100, 1% of the base) is accepted (reused from; not derived for this use).
- The same allowance as the household rows, max($100, 0.02% of the base), applies to every account and product. With several accounts the allowed misses can add up to more than in the household reading. Not chosen by the user (Q59).

##  (1 Dec 2026, TRIAL): follow-through and required withdrawal (D174, D175)
- `min_completion` 0.9 (sent by the pipeline): a starting value chosen by the user; no data shows a right value (on 87 trusted first picks of an earlier run with follow_record, 26 / 34 / 39 were below 80 / 90 / 95%).
- A change under $1 per product is rounding.
- RMD cash under follow_record: invested in the source account's proposed mix (new account) or in the receiving account's own proposed mix (existing taxable account). An assumption, not the proposal's choice and not chosen for tax; always said in `pi_rmd_cash_placed`.
