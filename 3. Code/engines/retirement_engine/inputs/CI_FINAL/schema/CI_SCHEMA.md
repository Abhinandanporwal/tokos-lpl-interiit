# CI schema (current investment portfolio)

Schema version **0.1.0**, 12 Nov 2026. One CI is the portfolio under review for one persona, on the persona's valuation date. It is built to the fixed asset data (`ASSET_DATA_STANDARD/` of 11 Nov 2026, replaced on 13 Nov 2026 by the final `ASSET_DATA_V2`, release `ASSET_DATA_V2_2026-11-13.zip`), the cost data (`COSTS_V2`, 13 Nov 2026), the tax data (`TAX_DATA_STANDARD/` of 11 Nov 2026; replaced on 15 Nov 2026 by the engine table of `TAX_DATA_FINAL.zip`) and persona schema 0.12.0 (`personas/PERSONA_SCHEMA.md`; 0.6.0 until 15 Nov: the 15 Nov persona additions need no CI field and no rule here uses them). The generator and the later PI stage are described in `ci/CI_ARCHITECTURE.md`.

**0.1.2 (1 Dec 2026, additive).** `schema_version` is now 0.1.0, 0.1.1 or 0.1.2. Two OPTIONAL fields of `account_facts.annuity`: `interim_surrender_value` (the cash surrender value the insurer QUOTES for a full surrender today, USD, after its own surrender charge, market value adjustment and interim-value formula) and `interim_value_date` (the date of the quote, on or before the valuation date). Neither is required, so every 0.1.0 and 0.1.1 record stays valid; a record that carries a quote is written as 0.1.2. Rule: a quote must be positive, not on an annuitised contract, and not dated after the valuation date.

**Conventions (same as the personas).** Money is in US dollars, in the persona's dollars (2026). Rates and shares are decimals (0.04 = 4%). **Every field is always present**; a field that does not apply holds null (or an empty list), and a value nobody knows is null and listed in `unknown_fields`: unknown is never zero. Dates are ISO (YYYY-MM-DD). No names, account numbers, addresses or taxpayer numbers; account and holding IDs are synthetic. Tickers are allowed.

**Status: first complete draft, label 0.1.0.** It becomes the frozen schema once the open decisions in section 9 are answered. The version label moves whenever a change makes earlier records fail (rule 34 of `Context files/MISTAKES_AND_RULES.md`). Eight decisions were not answered when this was written, so each is built as my recommendation and tagged **[Me, recommended; not confirmed]** in section 9.

---

## 1. Record layout: four levels

| Level | Holds | Why here |
|---|---|---|
| Portfolio (root) | identity, versions, valuation date, total, wealth reconciliation, scope totals, pro-rata aggregates, derived block, provenance, unknown fields | what the engine and the optimizer read first |
| `accounts[]` | account type (the tax wrapper), tax bucket, owner, registration, scope, advisory fee already paid, type-specific facts | tax rules come from the wrapper |
| `accounts[].holdings[]` | product, asset class, data link, costs, exit terms, income character, liquidity, tax flags | cost and exit terms come from the product |
| `holdings[].lots[]` | acquisition date, basis, how acquired | basis and holding period are per lot |

The asset-class PDF (`FINAL Asset Classes LPL Transition Engine.pdf`, rule 5) says the same: IRAs and 401(k)s are wrappers; each holding carries both an account type and a product, and the tax engine applies the wrapper's rules to the underlying return.

---

## 2. What the data forced (and the v1.0.0 and v0.1 drafts could not know)

| Finding | Source | Consequence for the schema |
|---|---|---|
| The persona's `investable_wealth` is the survey's total financial assets, which is exactly the sum of 10 components: liquid accounts (bank deposits, money-market, call), CDs, non-money-market funds, stocks, bonds, quasi-liquid retirement accounts, savings bonds, cash value of life insurance, other managed assets (annuities plus trusts), other financial | checked on the survey file 12 Nov | The CI holds the components we have data for. Deposits and CDs have FDIC rate series (next row). Whole-life cash value, trusts, savings bonds, other financial assets and pension lump sums have no price data and are **left out of the CI** (user, 12 Nov); their value is carried only as `wealth_reconciliation.excluded_value` |
| 775 products have a price history (2016-11-10 to 2026-11-10; counted on 13 Nov from `PRODUCT_CATALOGUE.csv` and `DATA_INVENTORY_PRODUCTS.csv`; the catalogue's `02_` folder lists 195 funds and its real-estate folder 22 because three REIT stocks, DOC, O and REG, sit in the first folder): 502 stocks, 192 ETFs and funds, 28 bond and Treasury, 5 TIPS, 5 cash and T-bill, 11 gold and commodity, 7 crypto, 25 listed real estate; 8 are flagged `excluded_product` (seven foreign companies and USDT; the engine skips them) | `PRODUCT_CATALOGUE.csv` in `ASSET_DATA_V2_2026-11-13.zip` (the 12 Nov counts of 776 products and 193 ETFs and funds each fall by one: USDN was removed) | `performance_source` links each holding to a series; a holding without its own series takes a labelled proxy with its reason. Every holding has one |
| Annuities: real terms for about nine products: six fixed deferred (MVA) annuities with surrender schedules by guarantee period (including the New York variants), a 10% penalty-free withdrawal, MVA flags and base and jumbo rates by state (1,068 rows); three variable annuities with surrender schedules, mortality-and-expense, rider and fund charges (NYL Premier P Series 7%, 7%, 6%, 5%, 4%, 3%, 2%; Nationwide and Pacific Life 2% for five years); Fidelity's variable annuity with no surrender charge; two income-annuity types with no cash value. Not in the data: payout rates by age and sex, indexed-annuity terms, the terms of contracts bought years ago. **Deposits and CDs: FDIC national weekly rate series** (savings, interest checking, money market; CDs of 1 to 60 months; 2016-11-14 to 2026-10-19). No data: direct real estate, individual municipal and corporate bonds, life policies, private assets | `10_Annuities/facts.csv` (72 rows), `other_tables/10_Annuities/.../compare_wide.csv`, `rates_all_states.csv`; `05_Cash_and_T-bills/series.csv`. The frozen `DATA_DECISIONS_AND_LIMITATIONS.md` item C was out of date and was corrected on 12 Nov | annuity holdings take `exit_terms` and charges from a catalog row; deposits and CDs have `performance_source.kind = deposit_rate`; indexed annuities, direct real estate and life policies are not CI types |
| Fund costs: the SEC fee data has the gross expense ratio for 227 funds, a front load for 25, a 12b-1 fee for 154, a redemption fee for 25; **no deferred sales charges**, no tax-reporting form, no legal structure. **13 Nov:** `COSTS_V2` adds expense ratios for 19 more funds (from SEC filings) and a management fee only for 4, spreads, commissions, trade charges and account fees (`COST_TABLE_BY_PRODUCT.csv`, 775 products); the expense ratio is shown only and is never deducted again (fund prices already contain it); a back-end load of a current fund is not charged and must be flagged | `fund_metadata.csv`, `COSTS_V2/` | `costs` and `exit_terms` are overrides on a catalog row; K-1 versus 1099 and similar flags are null unless a source gives them |
| Tax character of distributions: per-payment split exists for 15 of the 46 universe funds (Tier 1), amounts only for 16 (Tier 2), price only for 5 (Tier 3), partial for 10 (Tier 4). **13 Nov:** `ASSET_DATA_V2/other_tables/fund_tax_character/` adds a per-payment character table (12,578 fund payments, 6,642 of them still unknown and labelled so) and a qualified share per fund and year | `DATA_DECISIONS_AND_LIMITATIONS.md` section 2 (11 Nov), `fund_payment_character.csv`, `fund_qualified_dividend_share.csv` | `income.character_source` and `performance_source.distribution_data_tier` say how good the tax inputs are |
| Short histories: SGOV from 2020-05-26, QQQM from 2020-10-13, crypto from 2019-03-08, spot bitcoin ETFs from January 2024; total-return series are not stored | same | `performance_source.first_date`; the back-test must use a labelled proxy before it |
| One fixed present-law tax set (2026, else latest earlier year), back-tests and projections alike | user, 11 Nov | the CI carries `tax_year` and holds no tax rule; rules come from `TAX_DATA_STANDARD` |
| Personas are in 2026 dollars and are schema 0.12.0 (0.5.0 on 12 Nov, before the risk question changed; 0.6.0 until 15 Nov; the plan-until age they carried from 0.5.0 to 0.9.0 was removed in 0.10.0, the per-person life expectancy in 0.11.0, and the derived funded ratio and label in 0.12.0) | 12 Nov | `dollar_basis`, `persona_schema_version` |

---

## 3. Enums, and the data behind each

### 3.1 Account types (21)
Aligned to `PARAMETERS.md` Table 12. **Differences from Table 12:** `inherited_roth_ira` is added (an inherited Roth IRA is tax-free, so it cannot share the inherited traditional IRA's bucket); `bank_deposit` is added (checking, savings and money-market accounts are 13.0% of the frame's financial assets; absent from Table 12) and `direct_real_estate` is left out (user, 12 Nov). Equity compensation is kept as an account type for its dated facts. **Left out on 12 Nov (no data):** `pension_lump_sum`, `life_policy_cash_value`, `trust_account` and the catch-all `other`.

| Account type | Tax bucket | Fact block (required, else null) | Used by the 54 personas? |
|---|---|---|---|
| `taxable_brokerage`, `bank_deposit`, `utma_ugma`, `equity_compensation` | taxable | none; `bank`; `education_or_custodial`; `equity_compensation` | brokerage and bank: yes; the rest boundary tier |
| `traditional_ira`, `rollover_ira`, `sep_ira`, `simple_ira`, `plan_401k_traditional`, `plan_403b`, `plan_457b_governmental`, `plan_457b_nongovernmental` | tax_deferred | `retirement` | IRAs and 401(k) yes; SEP for the 13 self-employed; 403(b), 457(b), SIMPLE only if a persona has them |
| `annuity_qualified`, `inherited_ira` | tax_deferred | `annuity`; `inherited_ira` | annuity yes (retirees); inherited boundary |
| `roth_ira`, `plan_401k_roth`, `hsa`, `education_529`, `able`, `inherited_roth_ira` | tax_free | `roth`; `roth`; `hsa`; `education_or_custodial`; `education_or_custodial`; `inherited_ira` | Roth yes; HSA, 529, ABLE, inherited Roth boundary (no persona has them) |
| `annuity_nonqualified` | after_tax_deferred_growth | `annuity` | yes (the survey does not say qualified or not) |

Scopes: `in_scope` (the PI may change it), `held_away` (counted in the total and the projections, kept as it is), `restricted` (529, ABLE, UTMA, inherited IRA, equity compensation: not the client's own transition money). All value in the CI counts toward the persona's wealth; the part left out is `excluded_value`.

### 3.2 Product types (13) and what data stands behind them
| Product type | Data (asset data 11 Nov) | Status |
|---|---|---|
| `stock` | 502 priced stocks and indices | supported |
| `etf`, `mutual_fund` | 192 priced ETFs and funds (13 Nov; 180 ETFs in the cost table); costs from `COSTS_V2` | supported |
| `money_market_fund` | VMFXX, SPAXX, SWVXX priced; 7-day yields almost absent (VMFXX one point) | price at about 1.00 plus distributions |
| `individual_treasury` | TreasuryDirect lists (52 TIPS issues with coupon and dates; a price list that looks like one date, not verified); history by bond-ETF twin only | proxy |
| `crypto_spot` | BTC, ETH from 2019-03-08 | supported from that date |
| `gold_spot` | gold price series; trusts GLD, IAU, GLDM, SGOL are ETFs | supported |
| `bank_deposit`, `cd` | FDIC national rate series (savings, interest checking, money market; CDs 1 to 60 months), weekly 2016-11-14 to 2026-10-19 | supported as a rate series (the return is the national rate: a labelled proxy for an individual bank) |
| `indexed_annuity` (15 Nov) | no data: the client supplies the terms (index, cap, participation rate, spread, buffer, floor, term); the return is NOT modelled from data | recorded with client terms; return is a labelled assumption (`indexed_terms.return_basis`) or not modelled |
| `fixed_annuity`, `variable_annuity`, `income_annuity` | real terms for about nine products (surrender schedules, charges, free withdrawal, MVA, rates by state); income annuities have no cash value and no payout rates | supported, except payout rates and older vintages |

The PS-example enums of v1.0.0 (`real_estate_fof`, `alternatives_mix`, `direct_real_estate`) are removed: a REIT fund is an `etf` with exposure class `real_estate_listed`, and an alternatives sleeve is separate gold, commodity and crypto holdings.

### 3.3 Exposure classes (14) and data domains (9)
`exposure_class` follows the proxy-ticker universe of the asset-class PDF: `us_large_cap`, `us_growth_nasdaq`, `us_total_mid_small`, `international_equity`, `bonds_nominal`, `tips`, `cash_and_t_bills`, `balanced_target_date`, `real_estate_listed`, `gold_and_commodities`, `crypto`, plus `individual_stock`, `annuity`, `bank_deposit_cd`. `data_domain` is the PDF's domain of the product (`equities_and_indices`, `etfs_and_mutual_funds`, `bonds_nominal_treasuries`, `tips`, `cash_and_t_bills`, `gold_and_commodities`, `bitcoin_ethereum`, `real_estate_listed`, `annuities`). There is no `no_data` domain: assets without data are not in the CI. Direct property (the PDF's domain 9) and the IRA wrapper domain (11) are not holding domains.

---

## 4. Fields: what each level carries
Every field below is present in every record. The JSON Schema in section 6 is the authority.

| Level | Fields |
|---|---|
| Root | `schema_version`, `ci_id`, `persona_id`, `persona_schema_version`, `variant_id`, `origin` (persona vocabulary: realistic, curated, stress, boundary), `generation` {tier, seed, generator_version, plausibility_score, plausibility_percentile, coverage_cell}, `valuation_date`, `tax_year`, `dollar_basis`, `total_value`, `wealth_reconciliation` {persona_investable_wealth, excluded_value, difference, tolerance, pass}, `value_by_scope`, `aggregates.prior_year_end_traditional_balance` {primary, spouse}, `accounts`, `derived`, `provenance`, `unknown_fields` |
| Account | `account_id`, `account_type`, `tax_bucket`, `owner`, `registration`, `scope`, `custodian_other_firm`, `transferable_in_kind`, `advisory_fee` {rate, paid_from_account_id}, `plan_fee` {annual_amount, rate} (the employer plan's own yearly fee; null = unknown), `value`, `account_facts` (8 blocks, each an object or null), `holdings` |
| Holding | `holding_id`, `holding_name`, `product_type`, `exposure_class`, `data_domain`, `product_ref` {ticker, cusip, catalog_id}, `market_value`, `units`, `performance_source` {kind, series_ref, first_date, proxy_label, proxy_reason, distribution_data_tier, data_tier_label}, `costs`, `exit_terms`, `income`, `liquidity`, `tax_flags` {qsbs, **qof** (15 Nov: flag, deferred_gain, investment_date), k1_reporting, collectible, foreign_tax_paid, purchased_within_30_days}, `lots` |
| Exit terms | `kind` (none, redemption_fee, deferred_sales_charge, surrender_charge, early_withdrawal_penalty), `applies_to`, `anchor_date`, `end_date`, `schedule` [{from_year, rate}], `free_withdrawal_pct`, `market_value_adjustment`. The schedule is anchored to a date, so a surrender charge is computable on any valuation date |
| Lot | `lot_id`, `acquisition_date`, `units`, `market_value`, `basis_total`, `basis_status` (known, unknown, not_applicable), `how_acquired`, `donor_basis`, `gift_date_value`, `date_of_death_value`. Holding period is derived by the engine |
| Account facts | `retirement` (after-tax basis, prior-year-end balance, separation date, SIMPLE start date, employer stock, 457(b) rollovers, QLAC, distributions and RMD taken), `roth` (first contribution year, conversions, distributions), `annuity` (type, qualified, investment in contract, issue date, paying, income start date, exclusion-ratio return, rider value, bonus recapture, charges, 1035 dates, state of issue; **15 Nov 2026:** the income it pays and from which age: `annuitant` (whose age), `income_start_age`, `annual_income_amount`, `payout_option`, `period_certain_years`, `survivor_percent`, `income_cola` {kind, fixed_rate}; rider terms: `rider_rollup_rate`, `rider_rollup_end_age`, `payout_rate_by_age` [{from_age, rate}]; `guaranteed_minimum_crediting_rate`, `premium_bonus_rate`; the surrender rates are in the holding's `exit_terms`), `hsa`, `bank`, `education_or_custodial`, `inherited_ira`, `equity_compensation` |
| Derived | after-tax liquidation value, embedded gain short and long term, exit charges, largest position share, blended expense ratio, fee drag, equity share, income yield, guaranteed income at start age, annualised volatility and worst back-test fall (the CI's own risk, which the client's "less, same or more risk than the current investment" answer is compared with), tax-bucket shares. Null until the engine runs; **metrics never live in the CI proper** |

**Costs are facts, forecasts are not.** The CI stores terms and balances. Expected returns, volatility and correlations come from one backend table keyed by `exposure_class` and `performance_source`, so a PI cannot win because a projected return was typed into it.

---

## 5. Rules

**Enforced by the JSON Schema:** all fields present and typed; enums; non-negative money; shares within 0-1; ISO dates; at least one account, holding and lot; no exit schedule when the exit kind is none; the fact block that each account type needs is an object (IRA types need `retirement`, Roth types `roth`, annuity types `annuity`, `hsa` needs `hsa`, `bank_deposit` needs `bank`, 529, ABLE and UTMA need `education_or_custodial`, `inherited_ira` and `inherited_roth_ira` the `inherited_ira` block, `equity_compensation` its own); every holding has a performance source of one of four kinds; no extra keys.

**Enforced by `ci/validators/rules.py` (arithmetic and cross-field; 33 tests in `ci/tests` with the schema tests, after the 15 Nov additions):**
1. Holdings sum to the account value; lots sum to the holding value; accounts sum to `total_value`; `value_by_scope` equals the accounts by scope.
2. **Wealth matching:** `total_value` plus `wealth_reconciliation.excluded_value` equals the persona's `wealth.investable_wealth`; the difference (`total_value + excluded_value - investable_wealth`) must be within `wealth_reconciliation.tolerance`, whose default is 0 (strict). `excluded_value` is the part of the persona's wealth held in assets we have no data for; it is not an account and is never modelled. The tolerance field stays so a later decision can loosen it without a schema change.
3. Tax bucket matches the account type; a fact block is present exactly for the account types that need it; annuity `qualified` agrees with the account type; restricted scope only for 529, ABLE, UTMA, inherited IRA, equity compensation.
4. Basis: a taxable account's lots have basis `known` or `unknown`, other accounts' lots say `not_applicable` and each such holding has exactly one lot; `known` needs a number, `unknown` needs none.
5. No lot acquired and no exit schedule anchored after the valuation date; exit end date not before its anchor; schedule years strictly increasing.
6. Income character shares sum to at most 1; a `price_series` needs a `series_ref`; a `labelled_proxy` needs its label and the reason it was chosen (`proxy_reason`); a `deposit_rate` series must be an FDIC National Rate series, never a Rate Cap series (the cap is a regulatory ceiling, not a rate paid); the schema allows no holding without a performance source (assets with no data are not in the CI; the one exception, user-approved on 15 Nov, is an indexed annuity, whose return is a labelled assumption flagged "return not modelled from data", rule 10).
7. Annuity products sit only in annuity accounts; an advisory fee is paid from an account that exists; a plan fee belongs only to an employer-plan account (401(k), 403(b), 457(b)). Whether an account is closed by the transition is NOT a CI field: the engine derives it from the proposed move (user, 13 Nov 2026).
8. Against the persona: same persona id, tax year and valuation date; the persona wealth quoted equals the persona record; no spouse or joint owner when the persona has no spouse.
9. **Annuity income (15 Nov 2026):** `period_certain_years` only with a payout option that has a period; `survivor_percent` only with a joint-and-survivor payout; `income_cola.fixed_rate` only when the kind is `fixed_rate`; `payout_rate_by_age` has strictly increasing ages; when both `guaranteed_payout_rate` and `income_start_age` are given, the rate equals the table row that applies at that age; an annuitised contract has an income amount or a start (age or date). **Age and date:** `income_start_age` and `income_start_date` describe the same fact; when both are given and a persona is available, the age must agree with the annuitant's date of birth at that date within one year (rule in `check(ci, persona)`); the engine uses the date when it is present and the age otherwise. **Whose age:** `income_start_age` is the age of the `annuitant` (primary, spouse or other), which can differ from the account owner. **Which block the engine reads:** the income of an annuity held in the CI is read from this block; an annuity outside the portfolio under review is a persona income stream (`retirement.other_income`, type `annuity`); one contract is never in both (a generator rule, see below).

10. **Indexed annuities (15 Nov 2026, user-approved recommendation):** a holding of product type `indexed_annuity` sits in an annuity account whose annuity block has `annuity_type` `fixed_indexed` or `index_linked`; `indexed_terms` is present exactly for those two types; `return_basis` `client_stated_crediting_rate` needs `crediting_rate`, `contract_guaranteed_floor` needs `guaranteed_minimum_crediting_rate`; a buffer belongs to an `index_linked` annuity; the holding's performance source is a labelled proxy whose reason says "return not modelled from data", and `indexed_terms.return_modelled_from_data` is always false: **every output that uses such a holding must flag it "return not modelled from data"**. No index model is built. If the client gives no terms, the contract is not an account: its value goes to `wealth_reconciliation.excluded_value`.

**To be added with the generator** (need the persona or the catalog): account types consistent with employment history (SEP or solo 401(k) only for the self-employed; a retiree's 401(k) only as an old-employer plan with a separation date); retirees under 62 hold enough accessible money; annuity income consistent with the persona's `other_income` and never counted in both places; no persona primary residence (it is outside `investable_wealth`); every `product_ref` exists in the product catalog and the data domain.

---

## 6. JSON Schema (draft 2020-12)
Generated by `ci/schema/build_schema.py` into `ci.schema.json` and this block; a test fails if they differ.

<!-- SCHEMA:BEGIN -->
```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Current investment (CI) portfolio, schema 0.1.2",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "ci_id",
    "persona_id",
    "persona_schema_version",
    "variant_id",
    "origin",
    "generation",
    "valuation_date",
    "tax_year",
    "dollar_basis",
    "total_value",
    "wealth_reconciliation",
    "value_by_scope",
    "aggregates",
    "accounts",
    "derived",
    "provenance",
    "unknown_fields"
  ],
  "properties": {
    "schema_version": {
      "enum": [
        "0.1.0",
        "0.1.1",
        "0.1.2"
      ]
    },
    "ci_id": {
      "type": "string",
      "pattern": "^[A-Za-z0-9_-]{1,40}$"
    },
    "persona_id": {
      "type": "string",
      "pattern": "^[A-Za-z0-9_-]{1,40}$"
    },
    "persona_schema_version": {
      "type": "string",
      "pattern": "^[0-9]+\\.[0-9]+\\.[0-9]+$"
    },
    "variant_id": {
      "type": "string",
      "maxLength": 40
    },
    "origin": {
      "enum": [
        "realistic",
        "curated",
        "stress",
        "boundary"
      ]
    },
    "generation": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "tier",
        "seed",
        "generator_version",
        "plausibility_score",
        "plausibility_percentile",
        "coverage_cell"
      ],
      "properties": {
        "tier": {
          "enum": [
            "realistic_pool",
            "stress_pool",
            "boundary_set",
            "hand_specified"
          ]
        },
        "seed": {
          "type": [
            "integer",
            "null"
          ]
        },
        "generator_version": {
          "type": [
            "string",
            "null"
          ],
          "maxLength": 80
        },
        "plausibility_score": {
          "type": [
            "number",
            "null"
          ]
        },
        "plausibility_percentile": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 100
        },
        "coverage_cell": {
          "type": [
            "string",
            "null"
          ],
          "maxLength": 80
        }
      }
    },
    "valuation_date": {
      "$ref": "#/$defs/date"
    },
    "tax_year": {
      "type": "integer",
      "minimum": 2016
    },
    "dollar_basis": {
      "type": "string",
      "pattern": "^[0-9]{4}_usd$",
      "description": "Same dollars as the persona record (2026_usd)."
    },
    "total_value": {
      "$ref": "#/$defs/money",
      "description": "Sum of all accounts (held-away and restricted value counts). total_value + wealth_reconciliation.excluded_value must equal the persona's wealth.investable_wealth within wealth_reconciliation.tolerance (0 unless a decision loosens it)."
    },
    "wealth_reconciliation": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "persona_investable_wealth",
        "excluded_value",
        "difference",
        "tolerance",
        "pass"
      ],
      "properties": {
        "persona_investable_wealth": {
          "$ref": "#/$defs/money"
        },
        "excluded_value": {
          "$ref": "#/$defs/money",
          "description": "Part of the persona's investable wealth that is not in this CI because we hold no data for it (whole-life cash value, trusts, savings bonds, other financial assets, pension lump sums, an indexed annuity whose terms the client does not supply). Not an account, not modelled."
        },
        "difference": {
          "type": "number",
          "description": "total_value + excluded_value - persona_investable_wealth."
        },
        "tolerance": {
          "$ref": "#/$defs/money"
        },
        "pass": {
          "type": "boolean"
        }
      }
    },
    "value_by_scope": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "in_scope",
        "held_away",
        "restricted"
      ],
      "properties": {
        "in_scope": {
          "$ref": "#/$defs/money"
        },
        "held_away": {
          "$ref": "#/$defs/money"
        },
        "restricted": {
          "$ref": "#/$defs/money"
        }
      }
    },
    "aggregates": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "prior_year_end_traditional_balance"
      ],
      "properties": {
        "prior_year_end_traditional_balance": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "primary",
            "spouse"
          ],
          "properties": {
            "primary": {
              "$ref": "#/$defs/money_or_null"
            },
            "spouse": {
              "$ref": "#/$defs/money_or_null"
            }
          },
          "description": "All traditional, SEP and SIMPLE IRA balances of each person at the prior year end (pro-rata rule). Computed, not typed."
        }
      }
    },
    "accounts": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "account_id",
          "account_type",
          "tax_bucket",
          "owner",
          "registration",
          "scope",
          "custodian_other_firm",
          "transferable_in_kind",
          "advisory_fee",
          "plan_fee",
          "value",
          "account_facts",
          "holdings"
        ],
        "properties": {
          "account_id": {
            "type": "string",
            "maxLength": 40
          },
          "account_type": {
            "enum": [
              "taxable_brokerage",
              "traditional_ira",
              "roth_ira",
              "rollover_ira",
              "sep_ira",
              "simple_ira",
              "plan_401k_traditional",
              "plan_401k_roth",
              "plan_403b",
              "plan_457b_governmental",
              "plan_457b_nongovernmental",
              "annuity_qualified",
              "annuity_nonqualified",
              "hsa",
              "education_529",
              "able",
              "utma_ugma",
              "inherited_ira",
              "inherited_roth_ira",
              "bank_deposit",
              "equity_compensation"
            ]
          },
          "tax_bucket": {
            "enum": [
              "taxable",
              "tax_deferred",
              "tax_free",
              "after_tax_deferred_growth"
            ]
          },
          "owner": {
            "enum": [
              "primary",
              "spouse",
              "joint",
              "trust"
            ]
          },
          "registration": {
            "enum": [
              "individual",
              "joint",
              "community_property",
              "trust"
            ]
          },
          "scope": {
            "enum": [
              "in_scope",
              "held_away",
              "restricted"
            ]
          },
          "custodian_other_firm": {
            "type": [
              "boolean",
              "null"
            ]
          },
          "transferable_in_kind": {
            "type": [
              "boolean",
              "null"
            ]
          },
          "advisory_fee": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "rate",
              "paid_from_account_id"
            ],
            "properties": {
              "rate": {
                "$ref": "#/$defs/share_or_null"
              },
              "paid_from_account_id": {
                "type": [
                  "string",
                  "null"
                ],
                "maxLength": 80
              }
            },
            "description": "Advisory or wrap fee already being paid on this account (rate), and which account pays it. This is the client's existing fee; the proposed side's fee is a backend assumption (COSTS_V2) and is never written here."
          },
          "plan_fee": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "annual_amount",
              "rate"
            ],
            "properties": {
              "annual_amount": {
                "$ref": "#/$defs/money_or_null"
              },
              "rate": {
                "$ref": "#/$defs/share_or_null"
              }
            },
            "description": "The workplace plan's own yearly fee on this account (record-keeping, administration, per-participant charges), as a money amount a year or as a rate of the balance; null means unknown and is never read as zero. It is not the funds' expense ratios and not the advisory fee. Only for employer-plan account types (401(k), 403(b), 457(b)); the cost data holds no public figure for it, so it comes from the client's plan statement."
          },
          "value": {
            "$ref": "#/$defs/money"
          },
          "account_facts": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "retirement",
              "roth",
              "annuity",
              "bank",
              "hsa",
              "education_or_custodial",
              "inherited_ira",
              "equity_compensation"
            ],
            "properties": {
              "retirement": {
                "type": [
                  "object",
                  "null"
                ],
                "additionalProperties": false,
                "required": [
                  "after_tax_basis",
                  "prior_year_end_balance",
                  "separation_date",
                  "simple_first_participation_date",
                  "employer_stock",
                  "amounts_rolled_into_457b",
                  "qlac_purchased",
                  "distributions_taken_this_year",
                  "rmd_taken_this_year"
                ],
                "properties": {
                  "after_tax_basis": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "prior_year_end_balance": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "separation_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "simple_first_participation_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "employer_stock": {
                    "type": [
                      "object",
                      "null"
                    ],
                    "additionalProperties": false,
                    "required": [
                      "cost_basis",
                      "value"
                    ],
                    "properties": {
                      "cost_basis": {
                        "$ref": "#/$defs/money_or_null"
                      },
                      "value": {
                        "$ref": "#/$defs/money_or_null"
                      }
                    }
                  },
                  "amounts_rolled_into_457b": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "qlac_purchased": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "distributions_taken_this_year": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "rmd_taken_this_year": {
                    "$ref": "#/$defs/money_or_null"
                  }
                },
                "description": "Traditional IRA, rollover IRA, SEP, SIMPLE, 401(k), 403(b), 457(b)."
              },
              "roth": {
                "type": [
                  "object",
                  "null"
                ],
                "additionalProperties": false,
                "required": [
                  "first_contribution_year",
                  "conversions",
                  "distributions_this_year"
                ],
                "properties": {
                  "first_contribution_year": {
                    "type": [
                      "integer",
                      "null"
                    ],
                    "minimum": 1998
                  },
                  "conversions": {
                    "type": "array",
                    "items": {
                      "type": "object",
                      "additionalProperties": false,
                      "required": [
                        "year",
                        "amount"
                      ],
                      "properties": {
                        "year": {
                          "type": "integer",
                          "minimum": 1998
                        },
                        "amount": {
                          "$ref": "#/$defs/money"
                        }
                      }
                    }
                  },
                  "distributions_this_year": {
                    "type": "object",
                    "additionalProperties": false,
                    "required": [
                      "amount",
                      "taxable_part"
                    ],
                    "properties": {
                      "amount": {
                        "$ref": "#/$defs/money_or_null"
                      },
                      "taxable_part": {
                        "$ref": "#/$defs/money_or_null"
                      }
                    }
                  }
                },
                "description": "Roth IRA and Roth 401(k)."
              },
              "annuity": {
                "type": [
                  "object",
                  "null"
                ],
                "additionalProperties": false,
                "required": [
                  "annuity_type",
                  "qualified",
                  "investment_in_contract",
                  "issue_date",
                  "annuitised",
                  "income_start_date",
                  "exclusion_ratio_expected_return",
                  "guaranteed_payout_rate",
                  "income_rider_value",
                  "bonus_recapture",
                  "guarantee_period_years",
                  "crediting_rate",
                  "guaranteed_minimum_crediting_rate",
                  "premium_bonus_rate",
                  "annuitant",
                  "income_start_age",
                  "annual_income_amount",
                  "payout_option",
                  "period_certain_years",
                  "survivor_percent",
                  "income_cola",
                  "rider_rollup_rate",
                  "rider_rollup_end_age",
                  "payout_rate_by_age",
                  "indexed_terms",
                  "annual_charges",
                  "owner_annuitant_beneficiary_differ",
                  "spousal_continuation",
                  "state_of_issue",
                  "earlier_1035_exchange_date",
                  "partial_1035_dates",
                  "death_benefit"
                ],
                "properties": {
                  "annuity_type": {
                    "enum": [
                      "fixed",
                      "variable",
                      "immediate_income",
                      "deferred_income",
                      "fixed_indexed",
                      "index_linked"
                    ]
                  },
                  "qualified": {
                    "type": "boolean"
                  },
                  "investment_in_contract": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "issue_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "annuitised": {
                    "type": [
                      "boolean",
                      "null"
                    ]
                  },
                  "income_start_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "exclusion_ratio_expected_return": {
                    "type": [
                      "number",
                      "null"
                    ],
                    "minimum": 0
                  },
                  "guaranteed_payout_rate": {
                    "$ref": "#/$defs/share_or_null"
                  },
                  "income_rider_value": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "bonus_recapture": {
                    "type": [
                      "boolean",
                      "null"
                    ]
                  },
                  "guarantee_period_years": {
                    "type": [
                      "integer",
                      "null"
                    ],
                    "minimum": 0
                  },
                  "crediting_rate": {
                    "$ref": "#/$defs/share_or_null"
                  },
                  "guaranteed_minimum_crediting_rate": {
                    "$ref": "#/$defs/share_or_null"
                  },
                  "premium_bonus_rate": {
                    "$ref": "#/$defs/share_or_null"
                  },
                  "annuitant": {
                    "enum": [
                      "primary",
                      "spouse",
                      "other",
                      null
                    ]
                  },
                  "income_start_age": {
                    "type": [
                      "number",
                      "null"
                    ],
                    "minimum": 0,
                    "maximum": 120
                  },
                  "annual_income_amount": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "payout_option": {
                    "enum": [
                      "life_only",
                      "life_with_period_certain",
                      "joint_and_survivor",
                      "period_certain",
                      "other",
                      null
                    ]
                  },
                  "period_certain_years": {
                    "type": [
                      "integer",
                      "null"
                    ],
                    "minimum": 0
                  },
                  "survivor_percent": {
                    "$ref": "#/$defs/share_or_null"
                  },
                  "income_cola": {
                    "type": "object",
                    "additionalProperties": false,
                    "required": [
                      "kind",
                      "fixed_rate"
                    ],
                    "properties": {
                      "kind": {
                        "enum": [
                          "none",
                          "fixed_rate",
                          "cpi_linked",
                          null
                        ]
                      },
                      "fixed_rate": {
                        "$ref": "#/$defs/share_or_null"
                      }
                    }
                  },
                  "rider_rollup_rate": {
                    "$ref": "#/$defs/share_or_null"
                  },
                  "rider_rollup_end_age": {
                    "type": [
                      "number",
                      "null"
                    ],
                    "minimum": 0,
                    "maximum": 120
                  },
                  "payout_rate_by_age": {
                    "type": "array",
                    "items": {
                      "type": "object",
                      "additionalProperties": false,
                      "required": [
                        "from_age",
                        "rate"
                      ],
                      "properties": {
                        "from_age": {
                          "type": "number",
                          "minimum": 0,
                          "maximum": 120
                        },
                        "rate": {
                          "$ref": "#/$defs/share"
                        }
                      }
                    }
                  },
                  "indexed_terms": {
                    "type": [
                      "object",
                      "null"
                    ],
                    "additionalProperties": false,
                    "required": [
                      "index_name",
                      "crediting_term_years",
                      "cap",
                      "participation_rate",
                      "spread",
                      "buffer",
                      "floor",
                      "return_basis",
                      "return_modelled_from_data"
                    ],
                    "properties": {
                      "index_name": {
                        "type": [
                          "string",
                          "null"
                        ],
                        "maxLength": 80
                      },
                      "crediting_term_years": {
                        "type": [
                          "integer",
                          "null"
                        ],
                        "minimum": 0
                      },
                      "cap": {
                        "$ref": "#/$defs/share_or_null"
                      },
                      "participation_rate": {
                        "type": [
                          "number",
                          "null"
                        ],
                        "minimum": 0,
                        "maximum": 10
                      },
                      "spread": {
                        "$ref": "#/$defs/share_or_null"
                      },
                      "buffer": {
                        "$ref": "#/$defs/share_or_null"
                      },
                      "floor": {
                        "type": [
                          "number",
                          "null"
                        ],
                        "minimum": -1,
                        "maximum": 1
                      },
                      "return_basis": {
                        "enum": [
                          "client_stated_crediting_rate",
                          "contract_guaranteed_floor",
                          "not_modelled",
                          "synthetic_index_model"
                        ]
                      },
                      "return_modelled_from_data": {
                        "type": "boolean"
                      }
                    },
                    "description": "Only for annuity_type fixed_indexed or index_linked (null otherwise). The client supplies the terms (no data exists for them). return_basis says what stands in for the return: client_stated_crediting_rate (the annuity block's crediting_rate) or contract_guaranteed_floor (guaranteed_minimum_crediting_rate), both labelled assumptions, or not_modelled. return_modelled_from_data is always false: every output that uses this holding must say 'return not modelled from data'. No index model is built. D1 amendment (30 Nov 2026, additive): return_basis synthetic_index_model = the synthetic index-crediting model (annuity_synth.indexed, labelled synthetic); only then may return_modelled_from_data be true."
                  },
                  "annual_charges": {
                    "type": "object",
                    "additionalProperties": false,
                    "required": [
                      "mortality_and_expense",
                      "administrative",
                      "rider",
                      "subaccount"
                    ],
                    "properties": {
                      "mortality_and_expense": {
                        "$ref": "#/$defs/share_or_null"
                      },
                      "administrative": {
                        "$ref": "#/$defs/share_or_null"
                      },
                      "rider": {
                        "$ref": "#/$defs/share_or_null"
                      },
                      "subaccount": {
                        "$ref": "#/$defs/share_or_null"
                      }
                    }
                  },
                  "owner_annuitant_beneficiary_differ": {
                    "type": [
                      "boolean",
                      "null"
                    ]
                  },
                  "spousal_continuation": {
                    "type": [
                      "boolean",
                      "null"
                    ]
                  },
                  "state_of_issue": {
                    "type": [
                      "string",
                      "null"
                    ],
                    "pattern": "^[A-Z]{2}$"
                  },
                  "earlier_1035_exchange_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "partial_1035_dates": {
                    "type": "array",
                    "items": {
                      "$ref": "#/$defs/date"
                    }
                  },
                  "death_benefit": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "interim_surrender_value": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "interim_value_date": {
                    "$ref": "#/$defs/date_or_null"
                  }
                },
                "description": "Surrender schedule, free-withdrawal share and market-value adjustment are in the holding's exit_terms, not here. Income it pays: annual_income_amount (per year, in the contract's own dollars) from income_start_age (the age of the annuitant; annuitant says whose age, and may differ from the account owner) or income_start_date; payout_option, period_certain_years and survivor_percent say how long and to whom it is paid; income_cola says whether it grows. A rider's terms: income_rider_value (benefit base), rider_rollup_rate and rider_rollup_end_age, payout_rate_by_age (the contract's table of payout rates by the age at which income starts); guaranteed_payout_rate is the rate that applies at the income start. The engine reads the income of an annuity held in the CI from this block; an annuity outside the portfolio under review is a persona income stream (retirement.other_income, type annuity), and the same contract is never in both."
              },
              "bank": {
                "type": [
                  "object",
                  "null"
                ],
                "additionalProperties": false,
                "required": [
                  "rate",
                  "maturity_date",
                  "early_withdrawal_penalty_months",
                  "fdic_insured"
                ],
                "properties": {
                  "rate": {
                    "$ref": "#/$defs/share_or_null"
                  },
                  "maturity_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "early_withdrawal_penalty_months": {
                    "type": [
                      "number",
                      "null"
                    ],
                    "minimum": 0
                  },
                  "fdic_insured": {
                    "type": [
                      "boolean",
                      "null"
                    ]
                  }
                },
                "description": "Bank deposit accounts and CDs."
              },
              "hsa": {
                "type": [
                  "object",
                  "null"
                ],
                "additionalProperties": false,
                "required": [
                  "distributions_this_year"
                ],
                "properties": {
                  "distributions_this_year": {
                    "type": "object",
                    "additionalProperties": false,
                    "required": [
                      "qualified_medical",
                      "other"
                    ],
                    "properties": {
                      "qualified_medical": {
                        "$ref": "#/$defs/money_or_null"
                      },
                      "other": {
                        "$ref": "#/$defs/money_or_null"
                      }
                    }
                  }
                }
              },
              "education_or_custodial": {
                "type": [
                  "object",
                  "null"
                ],
                "additionalProperties": false,
                "required": [
                  "beneficiary_relationship",
                  "open_date",
                  "contributions_total",
                  "custodial"
                ],
                "properties": {
                  "beneficiary_relationship": {
                    "enum": [
                      "spouse",
                      "child",
                      "other_individual",
                      "estate",
                      "charity",
                      "trust",
                      "none_designated",
                      null
                    ]
                  },
                  "open_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "contributions_total": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "custodial": {
                    "type": [
                      "boolean",
                      "null"
                    ]
                  }
                },
                "description": "529, ABLE, UTMA/UGMA."
              },
              "inherited_ira": {
                "type": [
                  "object",
                  "null"
                ],
                "additionalProperties": false,
                "required": [
                  "owner_death_date",
                  "beneficiary_relationship",
                  "owner_reached_required_beginning_date"
                ],
                "properties": {
                  "owner_death_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "beneficiary_relationship": {
                    "enum": [
                      "spouse",
                      "child",
                      "other_individual",
                      "estate",
                      "charity",
                      "trust",
                      "none_designated",
                      null
                    ]
                  },
                  "owner_reached_required_beginning_date": {
                    "type": [
                      "boolean",
                      "null"
                    ]
                  }
                }
              },
              "equity_compensation": {
                "type": [
                  "object",
                  "null"
                ],
                "additionalProperties": false,
                "required": [
                  "grant_type",
                  "grant_date",
                  "vest_date",
                  "exercise_date",
                  "strike_price",
                  "shares",
                  "fair_market_value"
                ],
                "properties": {
                  "grant_type": {
                    "enum": [
                      "rsu",
                      "nso",
                      "iso",
                      "espp",
                      null
                    ]
                  },
                  "grant_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "vest_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "exercise_date": {
                    "$ref": "#/$defs/date_or_null"
                  },
                  "strike_price": {
                    "$ref": "#/$defs/money_or_null"
                  },
                  "shares": {
                    "type": [
                      "number",
                      "null"
                    ],
                    "minimum": 0
                  },
                  "fair_market_value": {
                    "$ref": "#/$defs/money_or_null"
                  }
                }
              }
            },
            "description": "Type-specific facts. A block is an object for the account types that need it (see allOf below) and null otherwise."
          },
          "holdings": {
            "type": "array",
            "minItems": 1,
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "holding_id",
                "holding_name",
                "product_type",
                "exposure_class",
                "data_domain",
                "product_ref",
                "market_value",
                "units",
                "performance_source",
                "costs",
                "exit_terms",
                "income",
                "liquidity",
                "tax_flags",
                "lots"
              ],
              "properties": {
                "holding_id": {
                  "type": "string",
                  "maxLength": 40
                },
                "holding_name": {
                  "type": "string",
                  "maxLength": 80
                },
                "product_type": {
                  "enum": [
                    "stock",
                    "etf",
                    "mutual_fund",
                    "money_market_fund",
                    "individual_treasury",
                    "bank_deposit",
                    "cd",
                    "crypto_spot",
                    "gold_spot",
                    "fixed_annuity",
                    "variable_annuity",
                    "income_annuity",
                    "indexed_annuity"
                  ]
                },
                "exposure_class": {
                  "enum": [
                    "individual_stock",
                    "us_large_cap",
                    "us_growth_nasdaq",
                    "us_total_mid_small",
                    "international_equity",
                    "bonds_nominal",
                    "tips",
                    "cash_and_t_bills",
                    "balanced_target_date",
                    "real_estate_listed",
                    "gold_and_commodities",
                    "crypto",
                    "annuity",
                    "bank_deposit_cd"
                  ]
                },
                "data_domain": {
                  "enum": [
                    "equities_and_indices",
                    "etfs_and_mutual_funds",
                    "bonds_nominal_treasuries",
                    "tips",
                    "cash_and_t_bills",
                    "gold_and_commodities",
                    "bitcoin_ethereum",
                    "real_estate_listed",
                    "annuities"
                  ]
                },
                "product_ref": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "ticker",
                    "cusip",
                    "catalog_id"
                  ],
                  "properties": {
                    "ticker": {
                      "type": [
                        "string",
                        "null"
                      ],
                      "maxLength": 12
                    },
                    "cusip": {
                      "type": [
                        "string",
                        "null"
                      ],
                      "maxLength": 12
                    },
                    "catalog_id": {
                      "type": [
                        "string",
                        "null"
                      ],
                      "maxLength": 80
                    }
                  }
                },
                "market_value": {
                  "$ref": "#/$defs/money"
                },
                "units": {
                  "type": [
                    "number",
                    "null"
                  ],
                  "minimum": 0
                },
                "performance_source": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "kind",
                    "series_ref",
                    "first_date",
                    "proxy_label",
                    "proxy_reason",
                    "distribution_data_tier",
                    "data_tier_label"
                  ],
                  "properties": {
                    "kind": {
                      "enum": [
                        "price_series",
                        "labelled_proxy",
                        "crediting_rate",
                        "deposit_rate"
                      ]
                    },
                    "series_ref": {
                      "type": [
                        "string",
                        "null"
                      ],
                      "maxLength": 80
                    },
                    "first_date": {
                      "$ref": "#/$defs/date_or_null"
                    },
                    "proxy_label": {
                      "type": [
                        "string",
                        "null"
                      ],
                      "maxLength": 80
                    },
                    "proxy_reason": {
                      "type": [
                        "string",
                        "null"
                      ],
                      "maxLength": 400
                    },
                    "distribution_data_tier": {
                      "enum": [
                        1,
                        2,
                        3,
                        4,
                        null
                      ]
                    },
                    "data_tier_label": {
                      "enum": [
                        "A",
                        "B",
                        "C",
                        null
                      ]
                    }
                  },
                  "description": "Where this holding's back-test return comes from: a price series in ASSET_DATA_V2 (series_ref, first_date), a labelled proxy (proxy_label names it; proxy_reason says why it was chosen), or a crediting or deposit rate. Every holding has one: assets with no data are not in the CI (exception, user-approved 15 Nov: an indexed annuity, a labelled proxy whose reason says 'return not modelled from data'). distribution_data_tier is the asset-data tier 1-4; data_tier_label is the asset-class PDF's Tier A (real), B (proxy), C (assumption)."
                },
                "costs": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "expense_ratio_gross",
                    "expense_ratio_net",
                    "fee_12b1",
                    "front_load",
                    "cost_to_sell_per_trade",
                    "cost_to_sell_pct",
                    "expense_source"
                  ],
                  "properties": {
                    "expense_ratio_gross": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "expense_ratio_net": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "fee_12b1": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "front_load": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "cost_to_sell_per_trade": {
                      "$ref": "#/$defs/money_or_null"
                    },
                    "cost_to_sell_pct": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "expense_source": {
                      "enum": [
                        "sec_fund_metadata",
                        "issuer_page",
                        "cost_dataset",
                        "team_assumption",
                        "client_input",
                        "unknown"
                      ]
                    }
                  },
                  "description": "Ongoing and selling costs of the product. The 12b-1 fee is informational (it is inside the expense ratio). front_load matters only for purchases (PI). The expense ratio is for display: fund prices and distributions already contain it, so it is never deducted again (ASSET_DATA_V2/NOTE_expense_ratio_do_not_double_count.md); spreads, commissions and account fees are in COSTS_V2."
                },
                "exit_terms": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "kind",
                    "applies_to",
                    "anchor_date",
                    "end_date",
                    "schedule",
                    "free_withdrawal_pct",
                    "market_value_adjustment"
                  ],
                  "properties": {
                    "kind": {
                      "enum": [
                        "none",
                        "redemption_fee",
                        "deferred_sales_charge",
                        "surrender_charge",
                        "early_withdrawal_penalty"
                      ]
                    },
                    "applies_to": {
                      "enum": [
                        "sale",
                        "withdrawal",
                        "both",
                        null
                      ]
                    },
                    "anchor_date": {
                      "$ref": "#/$defs/date_or_null"
                    },
                    "end_date": {
                      "$ref": "#/$defs/date_or_null"
                    },
                    "schedule": {
                      "type": "array",
                      "items": {
                        "type": "object",
                        "additionalProperties": false,
                        "required": [
                          "from_year",
                          "rate"
                        ],
                        "properties": {
                          "from_year": {
                            "type": "integer",
                            "minimum": 1
                          },
                          "rate": {
                            "$ref": "#/$defs/share"
                          }
                        }
                      },
                      "description": "Charge by year counted from anchor_date (year 1 = first year after the anchor date). Empty when kind is none."
                    },
                    "free_withdrawal_pct": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "market_value_adjustment": {
                      "type": [
                        "boolean",
                        "null"
                      ]
                    }
                  },
                  "description": "Redemption fee, deferred sales charge, surrender charge or early-withdrawal penalty. Dates anchor the schedule; nothing here is a PS example value.",
                  "allOf": [
                    {
                      "if": {
                        "properties": {
                          "kind": {
                            "const": "none"
                          }
                        },
                        "required": [
                          "kind"
                        ]
                      },
                      "then": {
                        "properties": {
                          "schedule": {
                            "maxItems": 0
                          }
                        }
                      }
                    }
                  ]
                },
                "income": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "trailing_yield",
                    "ordinary_interest",
                    "ordinary_dividend",
                    "qualified_dividend",
                    "tax_exempt_interest",
                    "tax_exempt_issuer_state",
                    "treasury_interest",
                    "reit_dividend",
                    "capital_gain_distribution",
                    "return_of_capital",
                    "character_source"
                  ],
                  "properties": {
                    "trailing_yield": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "ordinary_interest": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "ordinary_dividend": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "qualified_dividend": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "tax_exempt_interest": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "tax_exempt_issuer_state": {
                      "type": [
                        "string",
                        "null"
                      ],
                      "pattern": "^[A-Z]{2}$"
                    },
                    "treasury_interest": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "reit_dividend": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "capital_gain_distribution": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "return_of_capital": {
                      "$ref": "#/$defs/share_or_null"
                    },
                    "character_source": {
                      "enum": [
                        "per_payment_data",
                        "annual_fund_percentages",
                        "assumption",
                        "unknown"
                      ]
                    }
                  },
                  "description": "Share of each distribution by tax character (shares of the distribution, summing to at most 1). The catalog is the normal source; per-holding values are overrides. null = unknown."
                },
                "liquidity": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "sellable",
                    "days_to_sell",
                    "lockup_end_date",
                    "redemption_frequency"
                  ],
                  "properties": {
                    "sellable": {
                      "type": "boolean"
                    },
                    "days_to_sell": {
                      "type": [
                        "integer",
                        "null"
                      ],
                      "minimum": 0
                    },
                    "lockup_end_date": {
                      "$ref": "#/$defs/date_or_null"
                    },
                    "redemption_frequency": {
                      "enum": [
                        "daily",
                        "monthly",
                        "quarterly",
                        "other",
                        null
                      ]
                    }
                  }
                },
                "tax_flags": {
                  "type": "object",
                  "additionalProperties": false,
                  "required": [
                    "qsbs",
                    "qof",
                    "k1_reporting",
                    "collectible",
                    "foreign_tax_paid",
                    "purchased_within_30_days"
                  ],
                  "properties": {
                    "qsbs": {
                      "type": "object",
                      "additionalProperties": false,
                      "required": [
                        "flag",
                        "issue_date",
                        "issuer_gross_assets_at_issue"
                      ],
                      "properties": {
                        "flag": {
                          "type": [
                            "boolean",
                            "null"
                          ]
                        },
                        "issue_date": {
                          "$ref": "#/$defs/date_or_null"
                        },
                        "issuer_gross_assets_at_issue": {
                          "$ref": "#/$defs/money_or_null"
                        }
                      }
                    },
                    "qof": {
                      "type": "object",
                      "additionalProperties": false,
                      "required": [
                        "flag",
                        "deferred_gain",
                        "investment_date"
                      ],
                      "properties": {
                        "flag": {
                          "type": [
                            "boolean",
                            "null"
                          ]
                        },
                        "deferred_gain": {
                          "$ref": "#/$defs/money_or_null"
                        },
                        "investment_date": {
                          "$ref": "#/$defs/date_or_null"
                        }
                      },
                      "description": "Qualified opportunity fund: the gain that was deferred by investing in the fund and the date it was invested (the 180-day reinvestment window and the basis step-ups are federal rows, topic CAP-05). null = unknown."
                    },
                    "k1_reporting": {
                      "type": [
                        "boolean",
                        "null"
                      ]
                    },
                    "collectible": {
                      "type": [
                        "boolean",
                        "null"
                      ]
                    },
                    "foreign_tax_paid": {
                      "$ref": "#/$defs/money_or_null"
                    },
                    "purchased_within_30_days": {
                      "type": [
                        "boolean",
                        "null"
                      ]
                    }
                  },
                  "description": "null = unknown. Fund-level facts (K-1 versus 1099, collectible treatment of a gold trust) come from the catalog with a source; they are not assigned here from memory."
                },
                "lots": {
                  "type": "array",
                  "minItems": 1,
                  "items": {
                    "type": "object",
                    "additionalProperties": false,
                    "required": [
                      "lot_id",
                      "acquisition_date",
                      "units",
                      "market_value",
                      "basis_total",
                      "basis_status",
                      "how_acquired",
                      "donor_basis",
                      "gift_date_value",
                      "date_of_death_value"
                    ],
                    "properties": {
                      "lot_id": {
                        "type": "string",
                        "maxLength": 40
                      },
                      "acquisition_date": {
                        "$ref": "#/$defs/date_or_null"
                      },
                      "units": {
                        "type": [
                          "number",
                          "null"
                        ],
                        "minimum": 0
                      },
                      "market_value": {
                        "$ref": "#/$defs/money"
                      },
                      "basis_total": {
                        "$ref": "#/$defs/money_or_null"
                      },
                      "basis_status": {
                        "enum": [
                          "known",
                          "unknown",
                          "not_applicable"
                        ]
                      },
                      "how_acquired": {
                        "enum": [
                          "purchase",
                          "gift",
                          "inheritance",
                          "reinvested_dividends",
                          "employer_plan",
                          "exchange_1035",
                          "rollover",
                          "other",
                          null
                        ]
                      },
                      "donor_basis": {
                        "$ref": "#/$defs/money_or_null"
                      },
                      "gift_date_value": {
                        "$ref": "#/$defs/money_or_null"
                      },
                      "date_of_death_value": {
                        "$ref": "#/$defs/money_or_null"
                      }
                    },
                    "description": "One tax lot. Taxable accounts: one or more lots with basis. Every other account type: exactly one lot with basis_status not_applicable (basis there is an account fact)."
                  }
                }
              },
              "description": "One product inside one account. Cost, exit and income terms live here; tax treatment comes from the account; basis and dates live on the lots."
            }
          }
        },
        "description": "One account. The wrapper (account type) decides the tax rules applied to the return of what it holds.",
        "allOf": [
          {
            "if": {
              "properties": {
                "account_type": {
                  "enum": [
                    "traditional_ira",
                    "rollover_ira",
                    "sep_ira",
                    "simple_ira",
                    "plan_401k_traditional",
                    "plan_403b",
                    "plan_457b_governmental",
                    "plan_457b_nongovernmental"
                  ]
                }
              },
              "required": [
                "account_type"
              ]
            },
            "then": {
              "properties": {
                "account_facts": {
                  "properties": {
                    "retirement": {
                      "type": "object"
                    }
                  }
                }
              }
            }
          },
          {
            "if": {
              "properties": {
                "account_type": {
                  "enum": [
                    "roth_ira",
                    "plan_401k_roth"
                  ]
                }
              },
              "required": [
                "account_type"
              ]
            },
            "then": {
              "properties": {
                "account_facts": {
                  "properties": {
                    "roth": {
                      "type": "object"
                    }
                  }
                }
              }
            }
          },
          {
            "if": {
              "properties": {
                "account_type": {
                  "enum": [
                    "annuity_qualified",
                    "annuity_nonqualified"
                  ]
                }
              },
              "required": [
                "account_type"
              ]
            },
            "then": {
              "properties": {
                "account_facts": {
                  "properties": {
                    "annuity": {
                      "type": "object"
                    }
                  }
                }
              }
            }
          },
          {
            "if": {
              "properties": {
                "account_type": {
                  "enum": [
                    "hsa"
                  ]
                }
              },
              "required": [
                "account_type"
              ]
            },
            "then": {
              "properties": {
                "account_facts": {
                  "properties": {
                    "hsa": {
                      "type": "object"
                    }
                  }
                }
              }
            }
          },
          {
            "if": {
              "properties": {
                "account_type": {
                  "enum": [
                    "bank_deposit"
                  ]
                }
              },
              "required": [
                "account_type"
              ]
            },
            "then": {
              "properties": {
                "account_facts": {
                  "properties": {
                    "bank": {
                      "type": "object"
                    }
                  }
                }
              }
            }
          },
          {
            "if": {
              "properties": {
                "account_type": {
                  "enum": [
                    "education_529",
                    "able",
                    "utma_ugma"
                  ]
                }
              },
              "required": [
                "account_type"
              ]
            },
            "then": {
              "properties": {
                "account_facts": {
                  "properties": {
                    "education_or_custodial": {
                      "type": "object"
                    }
                  }
                }
              }
            }
          },
          {
            "if": {
              "properties": {
                "account_type": {
                  "enum": [
                    "inherited_ira",
                    "inherited_roth_ira"
                  ]
                }
              },
              "required": [
                "account_type"
              ]
            },
            "then": {
              "properties": {
                "account_facts": {
                  "properties": {
                    "inherited_ira": {
                      "type": "object"
                    }
                  }
                }
              }
            }
          },
          {
            "if": {
              "properties": {
                "account_type": {
                  "enum": [
                    "equity_compensation"
                  ]
                }
              },
              "required": [
                "account_type"
              ]
            },
            "then": {
              "properties": {
                "account_facts": {
                  "properties": {
                    "equity_compensation": {
                      "type": "object"
                    }
                  }
                }
              }
            }
          }
        ]
      }
    },
    "derived": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "after_tax_liquidation_value",
        "embedded_gain_short_term",
        "embedded_gain_long_term",
        "exit_charges_total",
        "max_position_share",
        "blended_expense_ratio",
        "effective_fee_drag",
        "equity_share",
        "income_yield",
        "guaranteed_income_at_start_age",
        "annualised_volatility",
        "worst_backtest_fall",
        "tax_bucket_shares"
      ],
      "properties": {
        "after_tax_liquidation_value": {
          "type": [
            "number",
            "null"
          ]
        },
        "embedded_gain_short_term": {
          "type": [
            "number",
            "null"
          ]
        },
        "embedded_gain_long_term": {
          "type": [
            "number",
            "null"
          ]
        },
        "exit_charges_total": {
          "type": [
            "number",
            "null"
          ]
        },
        "max_position_share": {
          "type": [
            "number",
            "null"
          ]
        },
        "blended_expense_ratio": {
          "type": [
            "number",
            "null"
          ]
        },
        "effective_fee_drag": {
          "type": [
            "number",
            "null"
          ]
        },
        "equity_share": {
          "type": [
            "number",
            "null"
          ]
        },
        "income_yield": {
          "type": [
            "number",
            "null"
          ]
        },
        "guaranteed_income_at_start_age": {
          "type": [
            "number",
            "null"
          ]
        },
        "annualised_volatility": {
          "type": [
            "number",
            "null"
          ]
        },
        "worst_backtest_fall": {
          "type": [
            "number",
            "null"
          ]
        },
        "tax_bucket_shares": {
          "type": [
            "object",
            "null"
          ],
          "additionalProperties": false,
          "required": [
            "taxable",
            "tax_deferred",
            "tax_free",
            "after_tax_deferred_growth"
          ],
          "properties": {
            "taxable": {
              "$ref": "#/$defs/share_or_null"
            },
            "tax_deferred": {
              "$ref": "#/$defs/share_or_null"
            },
            "tax_free": {
              "$ref": "#/$defs/share_or_null"
            },
            "after_tax_deferred_growth": {
              "$ref": "#/$defs/share_or_null"
            }
          }
        }
      },
      "description": "Computed by the engine, null until then. Metrics never live in the CI proper."
    },
    "provenance": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "field",
          "source_type",
          "confidence",
          "source",
          "note"
        ],
        "properties": {
          "field": {
            "$ref": "#/$defs/pointer"
          },
          "source_type": {
            "enum": [
              "client_input",
              "lpl_reported",
              "lpl_rule",
              "research_benchmark",
              "derived",
              "public_proxy",
              "team_assumption",
              "synthetic",
              "catalog",
              "scf_calibration"
            ]
          },
          "confidence": {
            "enum": [
              "high",
              "medium",
              "low"
            ]
          },
          "source": {
            "type": "string",
            "maxLength": 300
          },
          "note": {
            "type": "string",
            "maxLength": 600
          }
        }
      }
    },
    "unknown_fields": {
      "type": "array",
      "uniqueItems": true,
      "items": {
        "$ref": "#/$defs/pointer"
      },
      "description": "JSON pointers of fields whose value is unknown (null or a flagged default). Unknown is never zero."
    }
  },
  "$defs": {
    "money": {
      "type": "number",
      "minimum": 0
    },
    "money_or_null": {
      "type": [
        "number",
        "null"
      ],
      "minimum": 0
    },
    "share": {
      "type": "number",
      "minimum": 0,
      "maximum": 1
    },
    "share_or_null": {
      "type": [
        "number",
        "null"
      ],
      "minimum": 0,
      "maximum": 1
    },
    "date": {
      "type": "string",
      "format": "date"
    },
    "date_or_null": {
      "type": [
        "string",
        "null"
      ],
      "format": "date"
    },
    "state_code": {
      "type": "string",
      "pattern": "^[A-Z]{2}$"
    },
    "pointer": {
      "type": "string",
      "pattern": "^/"
    }
  }
}
```
<!-- SCHEMA:END -->

---

## 7. What the engines compute from the CI (upfront tax drag, surrender fees, back-test)

| Quantity | CI fields | Tax or other data it meets | Data status |
|---|---|---|---|
| Embedded gain, short or long term | lots (market value, basis, acquisition date) | capital-gain bands and rates (FED-03, 2026), NIIT (FED-04), state rules (ST-03) | federal 2026; state ST-03 mostly 2025 fallback |
| Tax on selling a fund | lots, account tax bucket, income character | basis rules (CAP-03), wash sales (CAP-02, 2025), asset-class tax matrix (CAP-06, 2025) | partly 2025 |
| Tax on distributions during a back-test | `income` shares, `character_source`, `distribution_data_tier` | CAP-05 (2026); per-payment split only for 15 of 46 funds | partial: Tier 2-4 need fund-level percentages or a labelled assumption |
| Roth conversion tax | retirement block (after-tax basis, prior-year-end balances), `aggregates` | pro-rata and Roth rules (RET-03, 2025), brackets and Medicare thresholds (2026) | supported |
| Required distributions | `prior_year_end_balance`, owner | RMD tables (RET-02) | supported (loop edition 2025, tax team 2026) |
| Annuity surrender charge and 1035 | `exit_terms` (schedule, anchor, free-withdrawal, MVA), annuity block (basis, issue date, 1035 dates) | s.1035 (ANN-02) and annuity tax (ANN-01), both without a year | rules yes; contract terms from the catalog (about nine products); older vintages and payout rates missing |
| Exit and redemption fees | `exit_terms` | SEC fee data (redemption 25 funds; no CDSC); `COSTS_V2` charges nothing for a current fund's back-end load and says the output must flag it | partial |
| Cost drag | `costs`, `advisory_fee` | `COSTS_V2` (spreads, commissions, trade and account fees; expense ratio display only). The proposed side's fee is a backend decision (1.00% a year, SAM base; band 0.50% to 2.50%; user, 13 Nov), not a CI field | partial: the fee the client already pays comes from the CI record |
| Back-tested return of the CI | `performance_source` (series, first date) and `lots` | price and distribution data, 2016-11-10 to 2026-11-10 | supported; short histories need a labelled proxy |
| Concentration, liquidity | `market_value`, `liquidity` | n/a | supported |

---

## 8. Connection to the PI stage

A PI is a list of actions that point at CI IDs; the post-transition portfolio is a CI-shaped record, so one engine treats both sides identically. Nothing in the CI is edited by the optimizer.

**Action grammar (draft, for the PI step):** `action_id`, `type` (keep, sell_all, sell_part, exchange_1035, convert_to_roth, roll_over, replace, add_new), `target_ids` (holding or account IDs), `amount` or `fraction`, `destination` (account type and product from the catalog), `tax_funding_source` (outside cash, sale of taxable holdings, withheld), `timing` (date, phased, next tax year), `fees` (advisory and transaction). Every holding created by a PI carries `lineage.source_holding_ids` in the post-transition record.

**Coverage check (the CI is complete only if every action can be costed from CI plus persona):**

| PI action | CI fields needed | Persona fields needed |
|---|---|---|
| Sell or replace a fund | lots (basis, dates), `exit_terms`, `costs.cost_to_sell_*`, account tax bucket, `income` | filing status, state, income, tax inputs |
| Roth conversion | traditional balances, after-tax basis, `aggregates`, owner | age, MAGI inputs, state, cash for taxes |
| Annuity 1035 exchange or surrender | `exit_terms`, annuity block | age, other income |
| Rollover | account type, separation date, employer stock | `plan_features`, last indirect rollover |
| Brokerage to advisory | `advisory_fee`, `costs`, lots | liquidity needs, most tax this year |
| Add guaranteed income | annuity terms, liquidity | guaranteed-income preference |
| Keep as is | value, `exposure_class`, `performance_source` | none |

**Rules for the optimizer:** actions are validated before costing (a Roth conversion only from pre-tax accounts; nothing on `held_away` or `restricted`; nothing on a surrender-locked holding unless the PI states it). A PI identical to the CI with a higher fee must lose; this sanity test does not depend on any output metric.

---

## 9. Decisions and doubts

**Answered by the user (12 Nov):** (1) the CI includes everything for which we have data; (2) no direct real estate; (3) the missing-data question is **parked**, to be decided later (the gaps will be filled with proxies or synthetic data, labelled); (4) deposits and CDs are included: the asset data does hold FDIC national rate series for them (my earlier "no data" statement was wrong); (5) account-type pensions were first mapped to `pension_lump_sum` with an assumption note, **superseded on 12 Nov (later): pension lump sums have no data and are left out, see below**; (6) include individual bonds only where we have data; (7) `ci/` is the right folder; (8) indexed annuities are left out; (9) the CI follows the disclaimer that the engine takes the inputs it can process: basis and acquisition dates are input parameters, not derived from price history; (10) the annuity surrender costs are in the asset data (corrected here and in the asset decisions file).

**No-data assets left out (user, 12 Nov, later):** whole-life cash value, trusts, savings bonds, other financial assets and pension lump sums are not in the CI. Removed from the schema: account types `pension_lump_sum`, `life_policy_cash_value`, `trust_account`, `other`; product type `whole_life_cash_value` and `other`; exposure classes `life_insurance_cash_value` and `other`; data domain `no_data`; performance kind `none`; fact blocks `life_policy` and `trust`.

**Wealth rule (strict, with the excluded part stated):** `total_value + wealth_reconciliation.excluded_value` equals the persona's `investable_wealth` to the dollar (tolerance field kept, default 0). I chose `excluded_value` over lowering the persona's wealth so the personas stay as they are; **[Me, not confirmed]**.

**Still built as my recommendation, not confirmed:** lots (several in taxable accounts, one elsewhere); calibration on cell-level survey shares; variants per persona as a config value; "persona parameters and brackets" read as `PARAMETERS.md`.

**Open, with my suggestion (asked in chat, 12 Nov):**
- **Whole-life cash value, trusts, savings bonds, other financial assets, pension lump sums:** decided, left out of the CI (above). Open: how `excluded_value` is set for a generated CI (parked with the missing-data work).
- **`excluded_value` is not a real check yet.** The strict wealth rule now passes by construction: any shortfall can be labelled "excluded", and nothing ties the number to the five components. Candidate fix (not built): a breakdown of five nullable money fields that must sum to `excluded_value`, or a required provenance entry whenever `excluded_value` is above 0.
- **Withdrawals no longer line up.** `withdrawal_rate` is a share of `investable_wealth`, but the CI holds only about 88% of it on average. Open: is the excluded wealth held static outside the projection, or do withdrawals scale to `total_value`? Left for the gap discussion; it does not change the schema.
- **Owner `trust`:** `owner` and `registration` may still say `trust`. That means a trust-titled account holding priced products, not the excluded survey component "trusts".
- **Individual Treasuries:** decided (12 Nov): kept, with labelled bond-ETF proxies chosen by duration; see `ci/reference/proxy_register.csv` (PX-T01 to PX-T05).
- **Variable annuities:** the funds under them are not priced. Proxy deferred to the missing-data discussion (the earlier AOR or VBIAX suggestion is not adopted).
- **Roth versus traditional:** primary source found (ICI 2026 Fact Book, Figure 8.11: IRAs $19.2T, traditional $15.9T, Roth $2.4T at year-end 2025; Roth about 12.5% of IRA assets); no 401(k) Roth share found. Recorded in `ci/reference/SOURCE_FACTS.md`; not used in any record yet (missing-data discussion).

---

## 10. Where v1.0.0 and v0.1 changed

| v1.0.0 (teammate) | Now |
|---|---|
| flat `holdings[]` with `account_type` on each | accounts contain holdings contain lots |
| `total_market_value` equals persona wealth | kept (strict, tolerance 0), plus a reconciliation block and scope totals |
| `generation_tier`: realistic, random_test, edge_case | persona vocabulary `origin` plus `generation.tier` |
| `cost_basis`, `acquisition_date` on every holding | per lot, and only in taxable accounts; account-level basis elsewhere |
| `exit_fee_pct` | `exit_terms` with kind, anchor date, schedule, free withdrawal, MVA |
| `is_synthetic` flag | per-field `provenance` and `unknown_fields` |
| 10 account types, 13 product types incl. PS-example items | 21 and 12, from the data and Table 12 |
| `expense_ratio` required | nullable with a source; catalog row first |
| `annuity_details`, `ira_details`, `alternative_details` | ten account fact blocks; alternatives are separate holdings |

| v0.1 (mine) | Now |
|---|---|
| "2022 dollars" | 2026 dollars |
| persona schema 0.4.0 | 0.5.0 |
| SCF category balances unverified | verified; see `CI_ARCHITECTURE.md` |
| `asset_class_id` foreign key | `exposure_class` and `data_domain`, from the asset-class PDF |
| scope in/held-away/restricted with a tolerance | kept; tolerance default 0 |

## 11. Change log
| Date | Change |
|---|---|
| 12 Nov 2026 | Version 0.1.0 written from the fixed asset and tax data, the persona schema 0.5.0, and the two earlier drafts. |
| 12 Nov 2026 (later) | Assets with no data left out of the CI at the user's request: 4 account types, 2 product types, 2 exposure classes, the `no_data` domain, performance kind `none` and 2 fact blocks removed; `wealth_reconciliation.excluded_value` added; deposit series must be a National Rate series. No records exist yet, so the version label stays 0.1.0. |
| 13 Nov 2026 | Aligned with the final asset data (`ASSET_DATA_V2`, 775 products) and the new cost data (`COSTS_V2`): data statements, counts and cost rows updated, persona schema 0.6.0 named; the descriptions of `costs` (expense ratio shown only, never deducted again) and of `advisory_fee` (the fee the client already pays, not the proposed side's) were extended. No structural change and no records exist, so the version label stays 0.1.0. |
| 13 Nov 2026 (later) | `accounts[].plan_fee` {annual_amount, rate} added at the user's request (optional values, null = unknown; only for employer-plan accounts; rule and 3 tests added). Account closure by the transition is derived by the engine and is not a field. No CI records exist, so the version label stays 0.1.0. |
| 15 Nov 2026 (later) | **Indexed annuities added** (the user approved the recommendation: record the contract with the client's terms, use the client's stated crediting rate or the contract's guaranteed floor as a labelled assumption, never an invented index model, flag the output, and send it to `excluded_value` when the client gives no terms): product type `indexed_annuity`, annuity types `fixed_indexed` and `index_linked`, annuity block field `indexed_terms` {index_name, crediting_term_years, cap, participation_rate, spread, buffer, floor, return_basis, return_modelled_from_data (const false)}, rule 10 and 1 test (33 in all). The earlier test that used `indexed_annuity` as an invalid value now uses `structured_note`. No CI records exist, so the label stays 0.1.0. [Me, recommended; the exact fields are not confirmed.] |
| 15 Nov 2026 | Annuity block extended (the banked note of 14 Nov, which the user asked to be implemented; the fields and the qualified-opportunity-fund flag were approved by the user on 15 Nov, later: "the rate of surrender, the income it pays and from which age and all data related to it"): the surrender rates were already in `exit_terms`; added `annuitant`, `income_start_age`, `annual_income_amount`, `payout_option`, `period_certain_years`, `survivor_percent`, `income_cola`, `rider_rollup_rate`, `rider_rollup_end_age`, `payout_rate_by_age`, `guaranteed_minimum_crediting_rate`, `premium_bonus_rate` (all required, null or empty when unknown); `tax_flags.qof` (qualified opportunity fund deferral; engine rows CAP-05 `oz_*`); rule 9 (with a persona-link check of the start age against the date) and 4 tests (32 in all). **Not added:** indexed and index-linked annuity terms (cap, participation, spread, buffer): no data exists for them (CI includes only what the data covers). No CI records exist yet, so the version label stays 0.1.0 (the rule: the label moves when earlier records would fail). The asset data holds no payout rates by age and sex: these fields are filled from the client's contract or left null. |
| 15 Nov 2026 (latest) | Persona schema named as 0.10.0: the persona no longer carries a plan-until age (the user removed the question: the client would not know it; the engine reports the probability that the money lasts to chosen ages instead). The CI never held that age; the text of `CI_ARCHITECTURE.md` (what the CI reads from the persona), the persona-version statements and the 'add guaranteed income' reads-from row were corrected. No CI field, rule or test changed, so the version label stays 0.1.0 (no records exist). |
| 15 Nov 2026 (persona 0.11.0) | Persona schema named as 0.11.0: the persona no longer carries a per-person life expectancy either (the user removed it: a client may not know it). The CI never read that field; only the persona-version statements in `CI_SCHEMA.md` and `CI_ARCHITECTURE.md` changed. No CI field, rule or test changed, so the version label stays 0.1.0 (no records exist). |
| 15 Nov 2026 (persona 0.12.0) | Persona schema named as 0.12.0: the persona no longer carries the derived funded ratio and label (the user removed them). The CI never read those fields; only the persona-version statements in `CI_SCHEMA.md` and `CI_ARCHITECTURE.md` changed. No CI field, rule or test changed, so the version label stays 0.1.0 (no records exist). |
