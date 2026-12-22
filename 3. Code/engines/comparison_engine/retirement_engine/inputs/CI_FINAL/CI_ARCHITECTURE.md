# CI generator and architecture

Version 0.1, 12 Nov 2026. Companion to `ci/schema/CI_SCHEMA.md` (the record layout and rules). **Nothing here is built except the schema, the rule validator and their 23 tests**; this file says how the rest should be built and what it rests on. Decisions not yet confirmed by the user are marked [Me, recommended; not confirmed] (list in CI_SCHEMA.md section 9).

## 1. Where the CI sits

```
REFERENCE DATA (fixed)                INPUT               GENERATION                    OUTPUT
 ASSET_DATA_V2, COSTS_V2 (prices,     persona record      1 account budget              CI record (JSON)
   distributions, fund facts)         (schema 0.12.0,     2 holdings fill               + flat CSV views
 TAX_DATA_STANDARD (2026 rules)       read only)          3 lots and basis              + provenance
 product catalog (to be built)        seed, variant id    4 product-term overlays       + unknown_fields
 SCF calibration cells (to be built)                      5 boundary overlays (later)
                                                          6 reconcile and validate (ci/validators/rules.py)
                       gap-fill loops (teammate 1): fill fields whose status is unknown or default, with provenance
        CI + persona ---> optimizer (teammate 2) ---> PI actions (grammar: CI_SCHEMA.md section 8)
        ---> transition-cost engine (tax, exit, fees) ---> post-transition record (same schema, lineage field)
        ---> projection and back-test engine ---> metrics ---> recommendation ---> client proposal
```

Boundaries: persona and CI are immutable inputs to everything downstream (the engine writes only `derived`); gap-fill loops touch only unknown or default fields and write provenance; the optimizer emits actions and never edits the CI.

## 2. What the generator may rely on

**Persona fields read:** age and date of birth, filing status and spouse, employment status (employee, self-employed, retired), `covered_by_workplace_plan`, retirement age, `investable_wealth` (2026 dollars), the largest tolerable loss (`risk.max_tolerable_loss`; the "less, same or more risk than the CI" answer is **not** read, because it is relative to the CI being built), `guaranteed_income_preference`, `profile.exclusions`, `liquidity.needs`, `retirement.other_income` (pension and annuity streams; the CI annuity payout must reconcile with them, never add to them), state. The 54 personas have no contributions, no HSA and no 529, 17 retirees, 13 self-employed, 19 covered by a workplace plan.

**Calibration source.** The survey summary extract (the file the personas use) has the account balances needed; checked on the file on 12 Nov. In the persona frame (households aged 35 to 80 with $100K to $5M of financial assets, 40.6M weighted households), as shares of total financial assets, and the share of households holding each:

| Survey component | Share of assets | Households with some | Maps to |
|---|---|---|---|
| IRAs and Keoghs (IRAKH) | 26.5% | 60.9% | traditional, Roth, rollover, SEP, SIMPLE IRA (survey does not split them) |
| Thrift-type plans (THRIFT) | 21.3% | 51.8% | 401(k), 403(b), 457(b) (traditional or Roth: not split) |
| Account-type future pensions (FUTPEN) | 3.2% | 9.3% | **left out of the CI** (no data; user, 12 Nov): carried only in `excluded_value` |
| Current pensions (CURRPEN) | 2.1% | 4.0% | left out, same reason |
| Checking, savings, money-market deposit accounts and prepaid (CHECKING, SAVING, MMDA, PREPAID) | 13.0% | not computed as a group | `bank_deposit` (return from the FDIC national rate series) |
| Money-market mutual funds (MMMF) | 0.7% | 5.1% | `money_market_fund` (checked: MMA = MMDA + MMMF to a cent) |
| Call accounts, brokerage cash (CALL) | 0.7% | 5.9% | `money_market_fund` in a taxable brokerage account |
| Mutual funds not in retirement accounts (NMMF) | 11.4% | 22.9% | taxable `mutual_fund` / `etf` [definition not checked in the Fed text] |
| Stocks (STOCKS) | 10.5% | 34.1% | taxable `stock` |
| Certificates of deposit (CDS) | 1.4% | 11.8% | `cd` (FDIC national CD rate series, 1 to 60 months) |
| Bonds (BOND) | 0.7% | 1.6% | taxable bond fund or `individual_treasury` |
| Cash value of whole life (CASHLI) | 2.0% | 25.8% | **left out of the CI** (no price data); `excluded_value` |
| Annuities (ANNUIT) | 2.2% | 8.5% | `annuity_qualified` or `annuity_nonqualified` (survey does not say which) |
| Trusts (TRUSTS) | 2.7% | 5.2% | **left out of the CI** (no price data); `excluded_value` |
| Savings bonds (SAVBND) | 0.3% | 12.6% | **left out of the CI** (no price data); `excluded_value` |
| Other financial (OTHFIN) | 1.5% | 9.6% | **left out of the CI** (no price data); `excluded_value` |

The components left out (FUTPEN, CURRPEN, CASHLI, TRUSTS, SAVBND, OTHFIN) add to 11.8% of the frame's financial assets on average, so `excluded_value` is about that share of `investable_wealth` for a typical persona and varies by persona. These add to 100% within rounding: the persona's `investable_wealth` is the sum of ten of these components exactly (checked), and quasi-liquid retirement assets equal IRAKH + THRIFT + FUTPEN + CURRPEN (checked to 0.0001). Annuities plus trusts equal "other managed assets" (checked to a cent). The Fed's text defines FUTPEN as future pensions "accumulated in an account". The survey's KGSTMF is, in the Fed's macro text, "stocks and mutual funds: current value less gains/losses" (a current value less a recorded purchase value; the text does not use the word unrealized, so reading it as the paper gain is an inference, and the account types it covers are not stated). It can be used to check the gain distribution of a generated taxable portfolio, not to set it.
**Limits:** the survey does not split Roth from traditional, qualified from non-qualified annuities, or lots and basis; those come from labelled assumptions. The survey's dollars are 2025 dollars; the personas were converted to 2026, so calibrate on shares, not amounts.

## 3. Pipeline

| Stage | What it does | Reads |
|---|---|---|
| 1. Account budget | first sets aside `excluded_value` (the no-data components), then splits the rest of `investable_wealth` over account types with shares drawn around the cell target (cell = age band x work status x wealth tier, the persona cells), so the shares above are the target mean | age, filing, work status, wealth tier, workplace plan, self-employed, state |
| 2. Holdings fill | splits each account over exposure classes and products; products come from the catalog (section 4); only products with data or a labelled proxy are drawn | largest tolerable loss, age, exclusions, guaranteed-income preference, liquidity needs |
| 3. Lots and basis | builds lots in taxable accounts (several), acquisition dates, basis, income character; one lot elsewhere | age (holding period), wealth, how-acquired priors |
| 4. Product-term overlays | annuity terms and surrender schedules (from the real products in the asset data; older vintages labelled), account facts the data cannot give | age, retirement age, `other_income` |
| 5. Boundary overlays (later) | pushes one tax or age rule across its line | any |
| 6. Reconcile and validate | rounds to dollars so the totals match exactly, writes `unknown_fields` and provenance, runs the schema and `rules.check` | all |

**Plausibility.** A structural prior (Dirichlet or logit-normal around the cell target; width = how odd a CI can be) plus rule checks (equity share against age and the largest tolerable loss, Roth share against age, basis against holding period). Realistic tier keeps draws in the central 90%; stress removes the filter and keeps the hard rules; boundary starts from a realistic draw and forces one feature. Deliberate mismatches (a persona with a low loss limit in a high equity share, a surrender-charged annuity in a retiree's CI) at low probability, because that is where a good PI adds value. [User's idea, 7 Nov: a plausibility-weighted prior picks plausible CIs more often.]

**Hard rules for the generator** (on top of CI_SCHEMA.md section 5): the CI total plus `excluded_value` equals persona wealth to the dollar; SEP or solo 401(k) only for the self-employed; a retiree's 401(k) is an old-employer plan with a separation date; retirees under 62 hold enough accessible money before penalty-free access or the CI is flagged; annuity income starts no earlier than its start age and reconciles with `other_income`; the primary residence is never in the CI; held-away and restricted value is never transitionable.

**Boundary list (later rounds):** age 59½; required-distribution age 73 or 75; Roth five-year clock at 4 years 364 days; long-term holding at one year less a day; wash-sale window; 1035 look-backs; surrender-free date one day away; IRA with after-tax basis; annuity issued before 14 Aug 1982; NIIT and Medicare surcharge thresholds; QSBS issue-date edge.

## 3b. Missing-data policy [Me, recommended; PARKED by the user on 12 Nov: to be discussed later; the gaps will be filled with proxies or synthetic data, labelled]
The user's question (12 Nov): how do we generate what the database lacks? The PS allows synthetic data only where real data is unavailable and only if it is clearly labelled; the organisers asked for a confidence level on assumed values. The proposal below is the rule set for every field the CI needs and no source gives.

**Principles**
1. **Derive before you invent.** If a real series fixes the quantity, compute it from the series (price history, rates, statute), not from a draw.
2. **Draw only the decisions, from sourced distributions.** What is unknowable (when a client bought, which annuity, how the account is split) is drawn from a distribution whose parameters come from a named source (survey cell shares, product catalog), never from a number in the PS example.
3. **Label every generated field**: provenance source type `synthetic` or `scf_calibration`, confidence, the generator and its seed, and the status `synthetic` in the status map. Sourced values are never overwritten by the gap-fill loops.
4. **Reproducible:** same persona, seed and versions give the same CI.
5. **Show the uncertainty.** For every generated parameter that can change a recommendation (gain level, Roth share, annuity vintage), keep low, base and high values; the engine reruns the comparison across them and reports whether the recommendation flips.
6. **A gap that cannot be sourced or bounded is flagged, not guessed**: the PI action that needs it is marked not costed.
7. **Each CI carries a data-status summary** (share of value on sourced, proxy and synthetic inputs), so a result can say how much of it rests on assumptions.

**Method by gap**
| Gap | Method | Real data it leans on |
|---|---|---|
| Purchase dates, basis and lots of taxable holdings | **User, 12 Nov: the engine takes the inputs it can process (the disclaimer), so basis and acquisition dates are input parameters, not derived from price history.** For generated CIs they are drawn (method parked); a lot bought inside the data window can take its basis from the real price on the buy date; the survey's stock and mutual-fund gain variable (KGSTMF) can check the resulting distribution | 775 price series (from 2016-11-10); KGSTMF |
| Prior-year-end balances (required distributions, pro-rata rule) | compute from the holding's real 12-month return | price series |
| Roth versus traditional, 401(k) versus IRA, qualified versus non-qualified annuity | the survey does not split them: labelled assumptions with low, base and high values; a public source (for example a plan-participant study) would be better and needs the user's permission to look up | none held |
| Annuity: which product, guarantee period, premium, issue date, state, value now | draw from the real catalog (about nine products); apply the product's schedule and charges; value now = premium grown at the guaranteed rate to today; issue date drawn; terms of an older contract assumed equal to today's, labelled. **Variable annuities:** their underlying funds (Fidelity VIP FundsManager portfolios) are not in the price data, so the back-test uses a labelled balanced-fund proxy net of the contract charges | the annuity facts and the rates by state |
| Distribution character for funds without per-payment data (Tiers 2-4) | annual fund-level percentages where the SEC tables exist, else an asset-class assumption with a range | SEC annual filings tables; tax rules (CAP-05) |
| Product costs missing from the SEC data | **13 Nov:** read `COSTS_V2/COST_TABLE_BY_PRODUCT.csv` (775 products; ETFs without their own spread carry a labelled bracket, stocks the SEC DERA small-cap figure as a labelled proxy); a cost with no source (dealer mark-up on bonds, crypto market spread, back-end load) is left empty and flagged, never filled with a median | `COSTS_V2` |
| Account facts with no data (separation date, SIMPLE start, QLAC, rollovers) | draw from persona fields by rule (retirement age, employment status) | persona record |
| Back-test history shorter than the window | labelled proxy (ETF twin or index), disclosed | the longer series |
| Assets with no price data (life-policy cash value, trusts, savings bonds, other financial, pension lump sums) | **left out of the CI (user, 12 Nov)**; only their total is recorded as `wealth_reconciliation.excluded_value`; how that value is set for a generated CI is parked | none |

## 4. Reference tables to build (before any generator code)

| Table | Content | Source | Status |
|---|---|---|---|
| `product_catalog.csv` | one row per product the generator may draw: ticker, product type, exposure class, data domain, first date, distribution tier, expense ratio, loads, redemption fee, tax-reporting form, collectible and K-1 flags (null unless sourced) | `ASSET_DATA_V2` (775 priced products, `PRODUCT_CATALOGUE.csv`), `COSTS_V2` (`COST_TABLE_BY_PRODUCT.csv`), SEC fee data (227 funds) | to build; many flags will be null |
| `deposit_and_cd_rates` | deposit and CD return series | FDIC national weekly rates in `ASSET_DATA_V2/05_Cash_and_T-bills/series.csv` (savings, interest checking, money market, CDs 1 to 60 months, 2016-11-14 to 2026-10-19) | held; to be linked in the catalog |
| `annuity_catalog.csv` | one row per annuity product: type, issuer, guarantee periods, surrender schedule by period (with the New York variant), free-withdrawal, MVA, charges (mortality-and-expense, rider, fund), minimums, rates by state | `ASSET_DATA_V2/10_Annuities` (about nine products; 1,068 rate rows) | to build; payout rates, indexed terms and older vintages are gaps |
| `calibration_cells` | weighted account shares per persona cell | the survey file (section 2) | to build |
| `expected_returns` | backend table keyed by exposure class | method not decided (PARAMETERS.md, Backend assumptions) | not decided |

## 5. Validation and the gap-fill contract
- Schema (draft 2020-12, `ci/schema/ci.schema.json`), then `ci/validators/rules.py`, then the persona cross-checks.
- A status map per path, one of `known`, `default`, `imputed`, `synthetic`, `unknown`; only `unknown` and `default` are open to the gap-fill loops; every write adds a provenance entry (source, method, confidence).
- The JSON is canonical; three flat CSV views (`ci_accounts`, `ci_holdings`, `ci_lots`) with fixed columns serve the results file and the dataset deliverable.
- Tests first: bad records rejected (spouse account for a single filer, holding sum mismatch, surrender end date before its anchor, basis in an IRA), edge values accepted, determinism (same seed and versions give byte-identical output).

## 6. Repository layout
```
ci/
  CI_ARCHITECTURE.md            this file
  schema/ CI_SCHEMA.md, ci.schema.json, build_schema.py     [built]
  validators/ rules.py                                       [built]
  tests/ test_ci_schema.py (26 tests)                        [built]
  reference/                    proxy_register.csv, SOURCE_FACTS.md [built]; product catalog, calibration cells, synthetic terms [not built]
  generator/                    stages 1-6, one module each                           [not built]
  records/                      CI JSON and flat CSV views                            [not built]
```
Run the tests from `ci/` with plain `python -m unittest discover -s tests` (needs `jsonschema`).

## 7. Order of work
1. Answer the open decisions (CI_SCHEMA.md section 9); freeze the schema label.
2. Run the action-to-field check (CI_SCHEMA.md section 8) against every transition type in the PS list.
3. Build the reference tables (section 4), then the calibration cells.
4. Build generator stages 1 to 4, then 6, then 5.
5. Hand the first set to the gap-fill and optimizer teammates; agree the status-map and action formats in writing.

**Known weaknesses to state in the README:** persona wealth and several incomes are placeholders; 18 personas come from 3 or 4 survey households; the survey cannot show account-level terms (surrender schedules, fees, Roth share, lots), so those are catalog or synthetic and labelled; annuity terms exist only for about nine current products (older contracts are labelled assumptions; no payout rates or indexed terms); whole-life cash value, trusts, savings bonds, other financial assets and pension lump sums have no price data and are left out of the CI (only their total is recorded); tax inputs for Tier 2 to 4 funds are fund-level percentages or assumptions; most state tax values for 2026 come from the tax team's unverified file.
