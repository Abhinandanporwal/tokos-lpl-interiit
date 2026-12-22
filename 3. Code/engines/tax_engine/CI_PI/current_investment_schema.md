# Current Investment (CI) Schema

**Version:** 1.0.0 (Final)

**Pipeline Context:** 
This schema acts as the bridge between the **Persona Generator** and the **Transition/Tax Engine**. 
`[Persona] -> (Conditioned Generation) -> [CI] -> (Portfolio Optimizer) -> [PI]`

It is designed to support both the "Core/Realistic Phase" and the "Testing/Random Phase" of your pipeline. Every holding contains the exact parameters required to calculate upfront tax drag, surrender fees, and backtested performance.

## 1. Core Rules & Constraints

1. **Wealth Matching:** The `total_market_value` of all holdings **MUST** strictly equal the `wealth.investable_wealth` of the linked Persona.
2. **Generation Tracking:** The schema tracks whether the CI was generated for the realistic core phase or the randomized testing phase via the `generation_tier` flag.
3. **Engine Readiness:** No holding can have missing tax data. If public data lacks a cost basis or acquisition date, the imputation engine must supply it and flag `is_synthetic: true`.

## 2. Data Dictionary

### 2.1 Portfolio Level (Root)

| Field | Type | Required | Description | 
| ----- | ----- | ----- | ----- | 
| `ci_portfolio_id` | string | Yes | Unique identifier (e.g., "CI_P01_001"). | 
| `persona_id` | string | Yes | Foreign key to the parent Persona. | 
| `generation_tier`| enum | Yes | `realistic`, `random_test`, `edge_case`. Tells the backtester how to treat this CI. |
| `valuation_date` | string | Yes | ISO-8601 date (e.g., "2026-11-07") used as "Day 0" for all tax and age math. | 
| `total_market_value`| number | Yes | Total value of all holdings (Must match Persona wealth). | 
| `holdings` | array | Yes | List of asset objects currently held by the client. | 

### 2.2 Holding Level (Base Fields)

*Every holding must contain these fields to pass into the Tax and Optimizer engines.*

| Field | Type | Required | Description | 
| ----- | ----- | ----- | ----- | 
| `holding_id` | string | Yes | Unique identifier for the specific holding (e.g., "H01"). | 
| `account_type` | enum | Yes | `taxable_brokerage`, `traditional_ira`, `roth_ira`, `rollover_ira`, `sep_simple`, `401k_traditional`, `401k_roth`, `403b_457b`, `non_qualified_annuity`, `qualified_annuity` | 
| `product_type` | enum | Yes | `cash`, `bond_fund`, `individual_bond`, `equity_fund`, `etf`, `stock`, `target_date`, `reit`, `real_estate_fof`, `direct_real_estate`, `alternatives_mix`, `annuity_fixed`, `annuity_variable` | 
| `holding_name` | string | Yes | Human-readable name. | 
| `ticker_or_id` | string | No | Ticker symbol for market data mapping (if applicable). | 
| `market_value` | number | Yes | Current market value in USD. | 
| `cost_basis` | number | Yes | Total cost basis in USD. (Crucial for Capital Gains engine). | 
| `acquisition_date` | string | Yes | Date acquired (YYYY-MM-DD). (Crucial for Short-term vs Long-term Cap Gains). | 
| `expense_ratio` | number | Yes | Annual management fee (e.g., 0.0075 for 0.75%). | 
| `exit_fee_pct` | number | Yes | Flat exit/redemption fee (e.g., 0.01 for 1%). | 
| `is_synthetic` | boolean | Yes | `true` if exact cost basis/dates were imputed to fill data gaps. | 

### 2.3 Product-Specific Details (Conditional Objects)

**`annuity_details`** (Required if `product_type` contains "annuity")
* `guaranteed_payout_rate` (number): e.g., 0.03 for a 3% lifetime rider.
* `is_paying_income` (boolean): `true` if annuitized or rider activated.
* `is_1035_eligible` (boolean): `true` if it can be exchanged tax-free under IRS §1035.
* `surrender_schedule` (array of numbers): Declining penalty rates per year (e.g., `[0.07, 0.06, 0.05, 0.00]`).
* `surrender_end_date` (string): Date when the surrender penalty drops to 0%.

**`ira_details`** (Required if `account_type` is an IRA/401k)
* `after_tax_basis` (number): Non-deductible contributions (Form 8606 tracking).
* `prior_year_end_balance` (number): Required for RMD calculations at age 73/75.

**`alternative_details`** (Required for real estate / private alts)
* `illiquidity_penalty` (number): Estimated discount if forced to liquidate immediately (e.g., 0.05).
* `lockup_end_date` (string/null): Date when the asset can be freely sold.

## 3. Final JSON Schema Representation

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Current Investment Portfolio",
  "type": "object",
  "properties": {
    "ci_portfolio_id": { "type": "string" },
    "persona_id": { "type": "string" },
    "generation_tier": {
      "type": "string",
      "enum": ["realistic", "random_test", "edge_case"]
    },
    "valuation_date": { "type": "string", "format": "date" },
    "total_market_value": { "type": "number", "minimum": 0 },
    "holdings": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "holding_id": { "type": "string" },
          "account_type": { 
            "type": "string",
            "enum": ["taxable_brokerage", "traditional_ira", "roth_ira", "rollover_ira", "sep_simple", "401k_traditional", "401k_roth", "403b_457b", "non_qualified_annuity", "qualified_annuity"]
          },
          "product_type": { 
             "type": "string",
             "enum": ["cash", "bond_fund", "individual_bond", "equity_fund", "etf", "stock", "target_date", "reit", "real_estate_fof", "direct_real_estate", "alternatives_mix", "annuity_fixed", "annuity_variable"]
          },
          "holding_name": { "type": "string" },
          "ticker_or_id": { "type": ["string", "null"] },
          "market_value": { "type": "number", "minimum": 0 },
          "cost_basis": { "type": "number", "minimum": 0 },
          "acquisition_date": { "type": "string", "format": "date" },
          "expense_ratio": { "type": "number", "minimum": 0 },
          "exit_fee_pct": { "type": "number", "minimum": 0 },
          "is_synthetic": { "type": "boolean" },
          
          "annuity_details": {
            "type": "object",
            "properties": {
              "guaranteed_payout_rate": { "type": "number" },
              "is_paying_income": { "type": "boolean" },
              "is_1035_eligible": { "type": "boolean" },
              "surrender_schedule": { "type": "array", "items": { "type": "number" } },
              "surrender_end_date": { "type": ["string", "null"], "format": "date" }
            }
          },
          "ira_details": {
            "type": "object",
            "properties": {
              "after_tax_basis": { "type": "number" },
              "prior_year_end_balance": { "type": "number" }
            }
          },
          "alternative_details": {
            "type": "object",
            "properties": {
              "illiquidity_penalty": { "type": "number" },
              "lockup_end_date": { "type": ["string", "null"], "format": "date" }
            }
          }
        },
        "required": ["holding_id", "account_type", "product_type", "holding_name", "market_value", "cost_basis", "acquisition_date", "expense_ratio", "exit_fee_pct", "is_synthetic"]
      }
    }
  },
  "required": ["ci_portfolio_id", "persona_id", "generation_tier", "valuation_date", "total_market_value", "holdings"]
}
```