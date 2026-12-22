# Persona schema

Schema version 0.13.0 (19 Nov 2026; additive: optional client-stated fields for net profit, net rental amount, self-employed health insurance, QBI wages / property / service business, real estate professional and active participation; a 0.12.0 record stays valid; see `SCHEMA_0.13.0_CHANGE.md`). One persona is one household record. The questions that fill it, and when each is asked, are in `PARAMETERS.md`.

**Conventions.** Money is in US dollars, today's dollars unless stated. Ages are in years and refer to the primary person on the valuation date unless stated. Rates are decimals (0.04 = 4%). Couples are one record with a spouse sub-record. **Every field is always present in the record.** A field that was not asked holds its documented default; a value the client could not provide is null and listed in `unknown_fields`. Unknown is never treated as zero.

---

## 1. Record layout
| Block | Holds | Questions in `PARAMETERS.md` |
|---|---|---|
| `household` | filing status, state, full-year residency, local jurisdiction, school district, other-state income, **other-state residence facts (15 Nov: days and abode in another state)**, retirement state, planned move, dependants, spouse, married-filing-separately facts, unmarried partner, spouse's year of death, and the primary person | Tables 1, 2, 5, 8 |
| person record (`household.primary`, `household.spouse`) | date of birth, tax residency status, employment status, retirement age, earned income, amount invested from income, business entity and QBI, Social Security, contributions, blind, claimable as a dependant, taxpayer-number validity, workplace plan coverage, workplace plan features (after-tax contributions allowed, accepts incoming rollovers), prior-year FICA wages, separation age, disability, military status, 5% ownership, rollover date, required distribution taken, health coverage, work locality | Tables 1, 3, 4, 6, 7, 8, 11, 13 |
| `retirement` | income need, withdrawal start age and rate, checkpoint ages, spending pattern, essential share, survivor fraction, legacy goal and importance, health costs, pension lump sum, other-income list | Tables 1, 2, 6, 9, 11 |
| `wealth` | investable wealth, home value and equity, mortgage, property tax, homestead, plans to sell, home purchase date, cost basis, main-home periods and last exclusion used, **annual rent paid (15 Nov)**, other debts, other assets | Tables 1, 7, 11 |
| `risk` | risk direction relative to the current investment (less, same, more), largest tolerable loss | Table 1 |
| `profile` | investment experience, objectives, guaranteed-income preference, exclusions, the client's own inflation rate | Table 11 |
| `liquidity` | liquidity needs, emergency reserve, cash for transition taxes, maximum lock-up | Tables 1, 11 |
| `tax_inputs` | deduction method, itemized total and components, carryovers, adjustments, MAGI history, prior-year AGI and tax, withholding and payments, **adoption expenses (15 Nov)**, other tax-position items | Tables 1, 4, 5, 6, 7, 10 |
| `flags` | twelve yes/no flags | Tables 2, 3, 4, 6, 9, 14 |
| `estate_and_giving` | will, trust, gifts, beneficiary, expected inheritance, charitable giving, QCD or donor-advised-fund interest, heirs' tax rate | Table 9 |
| `life_events` | dated planned or recent events | Table 8 |
| `transition_preferences` | longest wait, next-year realisation, most tax this year | Table 11 |
| `unknown_fields` | JSON pointers of fields the client could not provide | all |
| `derived` | computed fields (section 2) | Table 14 |
| metadata and `provenance` | section 3 | |

---

## 2. Derived parameters (computed, never typed; null until computed)
| Parameter | Path | Values | Meaning |
|---|---|---|---|
| Risk capacity | `derived.risk_capacity` | `low`, `medium`, `high` | how much loss the client can objectively afford, from the situation |
| Risk profile conflict | `derived.risk_profile_conflict` | `none`, `willingness_above_capacity`, `capacity_above_willingness` | mismatch between the client's risk willingness (the loss limit and the direction answer) and risk capacity |
| Required-withdrawal age | `derived.required_withdrawal_age` | integer | age at which required minimum distributions start (from birth year) |
| Marginal federal bracket | `derived.marginal_federal_bracket` | number | |
| Capital-gains rate | `derived.capital_gains_rate` | number | |
| NIIT exposure | `derived.niit_exposed` | boolean | |
| State marginal rate | `derived.state_marginal_rate` | number | |

---

## 3. Record metadata
| Field | Values |
|---|---|
| `schema_version` | `0.12.0` |
| `persona_id` | letters, digits, `_` or `-`, up to 40 characters |
| `label` | short human label (not a name) |
| `origin` | `realistic`, `curated`, `stress`, `boundary` |
| `generation` | `tier` (`realistic_pool`, `stress_pool`, `boundary_set`, `hand_specified`); `log_density` (number or null); `density_percentile` (0-100 or null); `passes_realism_checklist` (boolean or null); `coverage_cell` (string or null) |
| `seed` | integer or null |
| `valuation_date` | date |
| `unknown_fields` | list of JSON pointers of fields the client could not provide; a null or defaulted value listed here is unknown, never zero |
| `provenance` | list of {`field`: JSON pointer; `source_type`; `confidence`; `source`; `note`} |
| `provenance[].source_type` | `client_input`, `lpl_reported`, `lpl_rule`, `research_benchmark`, `derived`, `public_proxy`, `team_assumption`, `synthetic` |
| `provenance[].confidence` | `high`, `medium`, `low` |

**Never collected:** name, SSN or taxpayer number, account numbers, address, government ID, immigration or health documents.

---

## 4. Rules

**Enforced by the schema:** married joint needs a spouse; single, head of household and qualifying surviving spouse must have none; head of household and qualifying surviving spouse need at least one dependant; married-filing-separately facts are required for married separate and null otherwise; an itemized deduction needs a total or components; unknown fields are rejected; enumerations and physical limits (ages 18-120, rates and shares within their ranges, money not negative) are checked. The schema does not check realism: extreme but valid values are accepted.

**Enforced by validators (need arithmetic, not expressible in the schema):** withdrawal start age at or after the retirement age; reporting ages, when set, above the primary person's current age; earned income, contributions and the amount invested from income zero once retired; Social Security and other-income start ages consistent with the primary person's age; each dependant's supported-until age at or above the dependant's age; months lived with the client at most 12; separation-from-service age not above the current age; the amount invested from income, when its basis is percent_of_earned_income, between 0 and 1; spouse's death year not in the future; liquidity needs not above liquid assets unless the record is a stress case; the two plan features are false for a person not covered by a workplace plan, and null (listed in `unknown_fields`) only for a covered person who does not know; after-tax 401(k) contributions are above 0 only if the plan allows after-tax contributions; the home-sale fields (purchase date, cost basis, main-home periods, last exclusion used) are null or empty unless the client plans to sell the home; every field listed in `unknown_fields` is null or a flagged default; every persona has a provenance entry (source type and confidence) for each of the PS's eight persona items except inflation: retirement income need, withdrawal rate, tax profile, state of residence, other income, risk (the direction answer and the loss limit) and liquidity need. Inflation is not a persona field; it is a backend assumption documented in the run's assumptions (see `PARAMETERS.md`, Backend assumptions).

**Not set is not unknown.** `retirement.checkpoint_ages` empty (no reporting ages chosen) and `profile.client_inflation_rate` null (no client inflation scenario requested) mean the client or analyst chose nothing, so they are not listed in `unknown_fields`. With no reporting ages the full year-by-year path is produced. **There is no plan-until age (the field `retirement.horizon_age` was removed in 0.10.0).** How long the money lasts is an output, not a client answer: the engine reports the probability that it lasts to chosen ages, as a consequence of the withdrawal rate. No age from the problem statement's example is a default.

**Unknown values:** a null in a nullable field, or a defaulted field listed in `unknown_fields`, means unknown. Engines must report it as a missing input and never treat it as zero.

---

## 5. JSON Schema (draft 2020-12)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "persona.schema.json",
  "title": "Client persona (household profile), schema 0.12.0",
  "description": "One record per client household. Money is in US dollars, today's dollars unless stated. Ages are in years and refer to the PRIMARY person on the valuation_date unless a field says otherwise. Rates are decimals (0.04 = 4%). Cross-field rules that need arithmetic are enforced by validators, not here. The schema checks structure and physical limits only, not realism. The persona holds NO personally identifying data: no name, SSN, account number or address.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "persona_id",
    "label",
    "origin",
    "generation",
    "seed",
    "valuation_date",
    "tax_year",
    "household",
    "retirement",
    "wealth",
    "risk",
    "profile",
    "liquidity",
    "tax_inputs",
    "flags",
    "derived",
    "provenance",
    "estate_and_giving",
    "life_events",
    "transition_preferences",
    "unknown_fields"
  ],
  "properties": {
    "schema_version": {
      "enum": [
        "0.12.0",
        "0.13.0",
        "0.14.0",
        "0.15.0"
      ],
      "description": "0.15.0 (30 Nov 2026) adds ONE OPTIONAL client-stated field (absent or null = not stated): household.<person>.sex, 'female' or 'male'. Not stated = the engines use unisex mortality (the legal basis for employer plans). 0.14.0 (22 Nov 2026) adds ONE OPTIONAL client-stated field (absent or null = not stated): other_income[].covered_by_social_security. 0.13.0 (19 Nov 2026) adds OPTIONAL client-stated fields (absent or null = not stated): earned_income.annual_net_profit, earned_income.se_health_insurance_premiums, person.qbi_w2_wages, person.qbi_unadjusted_basis, person.qbi_specified_service, person.real_estate_professional, other_income[].net_annual_amount, other_income[].active_participation. A 0.12.0 record stays valid unchanged: the fields are simply not stated. A 0.12.0 or 0.13.0 record stays valid unchanged."
    },
    "persona_id": {
      "type": "string",
      "pattern": "^[A-Za-z0-9_-]{1,40}$"
    },
    "label": {
      "type": "string",
      "minLength": 1,
      "maxLength": 120,
      "description": "Short human label, e.g. 'Near-retiree couple, large IRA'. Not a name."
    },
    "origin": {
      "enum": [
        "realistic",
        "curated",
        "stress",
        "boundary"
      ],
      "description": "realistic = a member of the realistic pool; curated = a realistic-pool member picked for the showcase coverage set; stress = drawn independently across the whole allowed range of every parameter, realism NOT required (synthetic); boundary = synthetic case that pushes one rule across a tax or age boundary (synthetic)."
    },
    "generation": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "tier",
        "log_density",
        "density_percentile",
        "passes_realism_checklist",
        "coverage_cell"
      ],
      "description": "How the record was produced. Hand-specified records (e.g. the PS reference scenario) carry null where a value does not apply. The stress and boundary tiers are for later rounds.",
      "properties": {
        "tier": {
          "enum": [
            "realistic_pool",
            "stress_pool",
            "boundary_set",
            "hand_specified"
          ]
        },
        "log_density": {
          "type": [
            "number",
            "null"
          ],
          "description": "Log-probability of the draw under the realistic generator (also computed for stress and boundary records, to show how unrealistic they are)."
        },
        "density_percentile": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 100,
          "description": "Percentile of log_density within the realistic pool; low = unusual."
        },
        "passes_realism_checklist": {
          "type": [
            "boolean",
            "null"
          ]
        },
        "coverage_cell": {
          "type": [
            "string",
            "null"
          ],
          "description": "Binned levels used by the coverage selection, e.g. 'age55-64|joint|wealth500k-1m'."
        }
      }
    },
    "seed": {
      "type": [
        "integer",
        "null"
      ],
      "description": "Random seed that produced the record; null for hand-specified records (e.g. the PS reference scenario)."
    },
    "valuation_date": {
      "type": "string",
      "format": "date",
      "description": "Date at which ages and balances are stated."
    },
    "tax_year": {
      "type": "integer",
      "minimum": 2020,
      "maximum": 2100
    },
    "household": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "filing_status",
        "state",
        "retirement_state",
        "dependents",
        "primary",
        "spouse",
        "full_year_state_resident",
        "local_jurisdiction",
        "school_district",
        "other_state_income_states",
        "planned_move",
        "spouse_death_year",
        "mfs_facts",
        "unmarried_partner",
        "other_state_residence_facts"
      ],
      "properties": {
        "filing_status": {
          "enum": [
            "single",
            "married_joint",
            "married_separate",
            "head_of_household",
            "qualifying_surviving_spouse"
          ]
        },
        "state": {
          "$ref": "#/$defs/state_code"
        },
        "retirement_state": {
          "oneOf": [
            {
              "$ref": "#/$defs/state_code"
            },
            {
              "type": "null"
            }
          ],
          "description": "State of residence in retirement if different from state; null = same."
        },
        "primary": {
          "$ref": "#/$defs/person"
        },
        "spouse": {
          "oneOf": [
            {
              "$ref": "#/$defs/person"
            },
            {
              "type": "null"
            }
          ],
          "description": "Required for married_joint; must be null for single, head_of_household and qualifying_surviving_spouse; optional for married_separate."
        },
        "dependents": {
          "type": "array",
          "description": "One record per dependant; empty array = none.",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "age",
              "relationship",
              "annual_support_cost",
              "supported_until_age",
              "special_needs",
              "claimed_as_tax_dependent",
              "months_lived_with_client",
              "full_time_student",
              "own_gross_income",
              "us_citizen_or_resident",
              "custody_nights_per_year",
              "aotc_years_claimed"
            ],
            "properties": {
              "age": {
                "type": "integer",
                "minimum": 0,
                "maximum": 120
              },
              "relationship": {
                "enum": [
                  "child",
                  "parent",
                  "other"
                ]
              },
              "annual_support_cost": {
                "$ref": "#/$defs/money",
                "description": "Yearly cost of supporting this dependant, today's dollars."
              },
              "supported_until_age": {
                "type": [
                  "number",
                  "null"
                ],
                "minimum": 0,
                "maximum": 120,
                "description": "The dependant's own age until which support continues; null = ongoing."
              },
              "special_needs": {
                "type": "boolean",
                "description": "Disability or special-needs dependant."
              },
              "claimed_as_tax_dependent": {
                "type": "boolean"
              },
              "months_lived_with_client": {
                "type": "integer",
                "minimum": 0,
                "maximum": 12
              },
              "full_time_student": {
                "type": "boolean"
              },
              "own_gross_income": {
                "$ref": "#/$defs/money"
              },
              "us_citizen_or_resident": {
                "type": "boolean",
                "description": "Citizen or resident with a valid taxpayer number (the number itself is never collected)."
              },
              "custody_nights_per_year": {
                "type": [
                  "integer",
                  "null"
                ],
                "minimum": 0,
                "maximum": 366
              },
              "aotc_years_claimed": {
                "type": "integer",
                "minimum": 0,
                "maximum": 4,
                "description": "Tax years in which the American Opportunity Credit was already claimed for this student (the credit is limited to four tax years per student); 0 if none or not a student."
              }
            }
          }
        },
        "full_year_state_resident": {
          "type": "boolean",
          "description": "Lived in the state of residence for the whole tax year."
        },
        "local_jurisdiction": {
          "type": [
            "string",
            "null"
          ],
          "maxLength": 80,
          "description": "City, county or municipality of residence with a local income tax, or null."
        },
        "school_district": {
          "type": [
            "string",
            "null"
          ],
          "maxLength": 80,
          "description": "School district of residence in a state with school-district income taxes (OH, PA, IA), or null."
        },
        "other_state_income_states": {
          "type": "array",
          "uniqueItems": true,
          "items": {
            "$ref": "#/$defs/state_code"
          },
          "description": "States, other than the state of residence, that source any of the household's income."
        },
        "planned_move": {
          "oneOf": [
            {
              "type": "null"
            },
            {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "year",
                "new_state",
                "new_country"
              ],
              "properties": {
                "year": {
                  "type": "integer",
                  "minimum": 1900,
                  "maximum": 2200
                },
                "new_state": {
                  "oneOf": [
                    {
                      "$ref": "#/$defs/state_code"
                    },
                    {
                      "type": "null"
                    }
                  ]
                },
                "new_country": {
                  "type": [
                    "string",
                    "null"
                  ],
                  "maxLength": 60
                }
              }
            }
          ],
          "description": "Planned change of residence; null = none."
        },
        "spouse_death_year": {
          "type": [
            "integer",
            "null"
          ],
          "minimum": 1900,
          "maximum": 2200,
          "description": "Year the spouse died, if widowed (qualifying surviving spouse status lasts two years)."
        },
        "mfs_facts": {
          "oneOf": [
            {
              "type": "null"
            },
            {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "lived_apart_all_year",
                "spouse_itemizes"
              ],
              "properties": {
                "lived_apart_all_year": {
                  "type": "boolean"
                },
                "spouse_itemizes": {
                  "type": "boolean"
                }
              }
            }
          ],
          "description": "Required when filing_status is married_separate; otherwise null."
        },
        "unmarried_partner": {
          "type": "boolean",
          "description": "Lives with an unmarried partner (no joint filing, no spousal rollover)."
        },
        "other_state_residence_facts": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "state",
              "days_in_state_this_year",
              "maintains_abode"
            ],
            "properties": {
              "state": {
                "$ref": "#/$defs/state_code"
              },
              "days_in_state_this_year": {
                "type": "integer",
                "minimum": 0,
                "maximum": 366
              },
              "maintains_abode": {
                "type": "boolean"
              }
            }
          },
          "description": "One entry per state other than the state of residence in which the client keeps a home or spends time: days spent there this year and whether the client keeps a permanent place of abode there. The statutory-residency tests of several states (183 days plus an abode) can make the client a resident of that state. Empty list = no such state."
        }
      },
      "allOf": [
        {
          "if": {
            "properties": {
              "filing_status": {
                "const": "married_joint"
              }
            },
            "required": [
              "filing_status"
            ]
          },
          "then": {
            "properties": {
              "spouse": {
                "type": "object"
              }
            }
          }
        },
        {
          "if": {
            "properties": {
              "filing_status": {
                "enum": [
                  "single",
                  "head_of_household",
                  "qualifying_surviving_spouse"
                ]
              }
            },
            "required": [
              "filing_status"
            ]
          },
          "then": {
            "properties": {
              "spouse": {
                "type": "null"
              }
            }
          }
        },
        {
          "if": {
            "properties": {
              "filing_status": {
                "enum": [
                  "head_of_household",
                  "qualifying_surviving_spouse"
                ]
              }
            },
            "required": [
              "filing_status"
            ]
          },
          "then": {
            "properties": {
              "dependents": {
                "minItems": 1
              }
            }
          }
        },
        {
          "if": {
            "properties": {
              "filing_status": {
                "const": "married_separate"
              }
            },
            "required": [
              "filing_status"
            ]
          },
          "then": {
            "properties": {
              "mfs_facts": {
                "type": "object"
              }
            }
          },
          "else": {
            "properties": {
              "mfs_facts": {
                "type": "null"
              }
            }
          }
        }
      ]
    },
    "retirement": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "withdrawal_start_age",
        "withdrawal_rate",
        "income_need",
        "checkpoint_ages",
        "spending_pattern",
        "legacy_goal_amount",
        "other_income",
        "health_costs",
        "legacy_importance",
        "pension_lump_sum_offered",
        "survivor_spending_fraction",
        "essential_spending_share"
      ],
      "properties": {
        "withdrawal_start_age": {
          "type": "number",
          "minimum": 18,
          "maximum": 120,
          "description": "Primary person's age when portfolio withdrawals start."
        },
        "withdrawal_rate": {
          "type": "number",
          "minimum": 0,
          "maximum": 1,
          "description": "First-year withdrawal as a share of investable wealth at the start of withdrawals."
        },
        "income_need": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "annual_amount",
            "basis"
          ],
          "properties": {
            "annual_amount": {
              "$ref": "#/$defs/money",
              "description": "Spending the client wants per year in retirement, today's dollars."
            },
            "basis": {
              "enum": [
                "pre_tax",
                "after_tax"
              ],
              "description": "Whether annual_amount is before or after income tax; withdrawals and need must be compared on the same basis."
            }
          }
        },
        "checkpoint_ages": {
          "type": "array",
          "uniqueItems": true,
          "items": {
            "type": "number",
            "minimum": 18,
            "maximum": 120
          },
          "description": "Primary person's ages at which outcomes are reported, for example the probability that the money lasts to that age. Empty = none preset; the full year-by-year path is always produced."
        },
        "spending_pattern": {
          "enum": [
            "constant_real",
            "declining"
          ]
        },
        "legacy_goal_amount": {
          "$ref": "#/$defs/money",
          "description": "Amount the client wants to leave, today's dollars; 0 = none."
        },
        "other_income": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/other_income_item"
          },
          "description": "Pension, rental, business, annuity, part-time work or other income streams. Social Security lives in each person record."
        },
        "health_costs": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "annual_before_medicare",
            "annual_after_medicare"
          ],
          "description": "Yearly out-of-pocket health costs in retirement (including premiums), today's dollars.",
          "properties": {
            "annual_before_medicare": {
              "$ref": "#/$defs/money",
              "description": "Per year, until Medicare starts."
            },
            "annual_after_medicare": {
              "$ref": "#/$defs/money",
              "description": "Per year, once Medicare has started."
            }
          }
        },
        "legacy_importance": {
          "enum": [
            "none",
            "nice_to_have",
            "essential"
          ],
          "description": "How important leaving a legacy is to the client."
        },
        "pension_lump_sum_offered": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0
        },
        "survivor_spending_fraction": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 1,
          "description": "Share of the couple's spending need that continues after one spouse dies."
        },
        "essential_spending_share": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 1,
          "description": "Share of spending that is essential rather than discretionary."
        }
      }
    },
    "wealth": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "investable_wealth",
        "home_equity",
        "mortgage_balance",
        "other_debts",
        "other_assets",
        "home_value",
        "annual_property_tax",
        "mortgage_interest_rate",
        "mortgage_payoff_year",
        "homestead_exemption_claimed",
        "plans_to_sell_home",
        "home_purchase_date",
        "home_cost_basis",
        "home_main_home_periods",
        "home_exclusion_last_used",
        "other_debts_interest_rate",
        "annual_rent_paid"
      ],
      "properties": {
        "investable_wealth": {
          "$ref": "#/$defs/money",
          "description": "Total in the portfolio under review (the CI will add up to this)."
        },
        "home_equity": {
          "$ref": "#/$defs/money"
        },
        "mortgage_balance": {
          "$ref": "#/$defs/money"
        },
        "other_debts": {
          "$ref": "#/$defs/money"
        },
        "other_assets": {
          "$ref": "#/$defs/money",
          "description": "Assets outside the review (cash outside the portfolio, 529, HSA, and so on)."
        },
        "home_value": {
          "$ref": "#/$defs/money"
        },
        "annual_property_tax": {
          "$ref": "#/$defs/money"
        },
        "mortgage_interest_rate": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 1
        },
        "mortgage_payoff_year": {
          "type": [
            "integer",
            "null"
          ],
          "minimum": 1900,
          "maximum": 2200
        },
        "homestead_exemption_claimed": {
          "type": "boolean"
        },
        "plans_to_sell_home": {
          "type": "boolean"
        },
        "home_purchase_date": {
          "type": [
            "string",
            "null"
          ],
          "format": "date",
          "description": "Purchase date of the home; asked only if plans_to_sell_home."
        },
        "home_cost_basis": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "description": "Purchase price plus improvements; asked only if plans_to_sell_home."
        },
        "home_main_home_periods": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "from",
              "to"
            ],
            "properties": {
              "from": {
                "type": "string",
                "format": "date"
              },
              "to": {
                "type": [
                  "string",
                  "null"
                ],
                "format": "date"
              }
            }
          },
          "description": "Periods lived in the home as the main home (to = null: still living there); empty = none or not asked."
        },
        "home_exclusion_last_used": {
          "type": [
            "string",
            "null"
          ],
          "format": "date",
          "description": "Date a home-sale gain exclusion was last used, or null."
        },
        "other_debts_interest_rate": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 1
        },
        "annual_rent_paid": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "description": "Rent paid in a year, today's dollars, by a client who does not own the home they live in (null = not a renter, or unknown if listed in unknown_fields). Used by the state renters' income-tax credits."
        }
      }
    },
    "risk": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "change_vs_current",
        "max_tolerable_loss"
      ],
      "properties": {
        "change_vs_current": {
          "enum": [
            "less",
            "same",
            "more"
          ],
          "description": "Does the client want less, the same or more risk than the current investment (CI) they hold? Replaces the five-level risk tolerance of 0.5.0. How each answer is applied (volatility ceiling with a bootstrap tolerance, hard cap on the worst fall) is set in the portfolio-optimisation stage; see PARAMETERS.md. Risk capacity is derived separately."
        },
        "max_tolerable_loss": {
          "type": "number",
          "exclusiveMinimum": 0,
          "maximum": 1,
          "description": "Largest peak-to-trough fall in the portfolio the client says they can accept (0.25 = 25%). Required from 0.6.0; no default (it was defaulted from the five-level label before)."
        }
      }
    },
    "liquidity": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "needs",
        "emergency_reserve",
        "cash_available_for_taxes",
        "max_lockup_years"
      ],
      "properties": {
        "needs": {
          "type": "array",
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "amount",
              "years_from_now",
              "purpose"
            ],
            "properties": {
              "amount": {
                "$ref": "#/$defs/money"
              },
              "years_from_now": {
                "type": "number",
                "minimum": 0,
                "maximum": 100
              },
              "purpose": {
                "enum": [
                  "home_repair",
                  "education",
                  "medical",
                  "home_purchase",
                  "family_support",
                  "business",
                  "other"
                ]
              }
            }
          },
          "description": "Known lump-sum cash needs; empty array = none."
        },
        "emergency_reserve": {
          "$ref": "#/$defs/money",
          "description": "Cash held outside the portfolio under review."
        },
        "max_lockup_years": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 100,
          "description": "Longest the client accepts money being tied up (annuity surrender periods, lock-ups); null = no stated limit."
        },
        "cash_available_for_taxes": {
          "$ref": "#/$defs/money",
          "description": "Cash held outside the portfolio under review that can pay taxes arising from a transition (for example on a Roth conversion)."
        }
      }
    },
    "tax_inputs": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "deduction_method",
        "itemized_amount",
        "itemized_components",
        "capital_loss_carryover_short_term",
        "capital_loss_carryover_long_term",
        "above_the_line_adjustments",
        "magi_current_year_estimate",
        "magi_prior_year",
        "magi_two_years_ago",
        "tax_exempt_interest",
        "prior_year_agi",
        "prior_year_total_tax",
        "expected_withholding",
        "estimated_payments_made",
        "suspended_passive_losses",
        "nol_carryover",
        "charitable_carryover",
        "student_loan_interest_paid",
        "education_expenses_paid",
        "dependent_care_expenses",
        "adoption_expenses"
      ],
      "properties": {
        "deduction_method": {
          "enum": [
            "standard",
            "itemized"
          ]
        },
        "itemized_amount": {
          "oneOf": [
            {
              "$ref": "#/$defs/money"
            },
            {
              "type": "null"
            }
          ],
          "description": "Required when deduction_method is itemized; null otherwise."
        },
        "capital_loss_carryover_short_term": {
          "$ref": "#/$defs/money"
        },
        "capital_loss_carryover_long_term": {
          "$ref": "#/$defs/money"
        },
        "itemized_components": {
          "oneOf": [
            {
              "type": "null"
            },
            {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "mortgage_interest",
                "state_local_taxes_paid",
                "charitable_gifts",
                "medical_expenses",
                "investment_interest",
                "other"
              ],
              "properties": {
                "mortgage_interest": {
                  "$ref": "#/$defs/money"
                },
                "state_local_taxes_paid": {
                  "$ref": "#/$defs/money"
                },
                "charitable_gifts": {
                  "$ref": "#/$defs/money"
                },
                "medical_expenses": {
                  "$ref": "#/$defs/money"
                },
                "investment_interest": {
                  "$ref": "#/$defs/money"
                },
                "other": {
                  "$ref": "#/$defs/money"
                }
              }
            }
          ]
        },
        "above_the_line_adjustments": {
          "$ref": "#/$defs/money"
        },
        "magi_current_year_estimate": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0
        },
        "magi_prior_year": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0
        },
        "magi_two_years_ago": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0
        },
        "tax_exempt_interest": {
          "$ref": "#/$defs/money"
        },
        "prior_year_agi": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0
        },
        "prior_year_total_tax": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0
        },
        "expected_withholding": {
          "$ref": "#/$defs/money"
        },
        "estimated_payments_made": {
          "$ref": "#/$defs/money"
        },
        "suspended_passive_losses": {
          "$ref": "#/$defs/money"
        },
        "nol_carryover": {
          "$ref": "#/$defs/money"
        },
        "charitable_carryover": {
          "$ref": "#/$defs/money"
        },
        "student_loan_interest_paid": {
          "$ref": "#/$defs/money"
        },
        "education_expenses_paid": {
          "$ref": "#/$defs/money"
        },
        "dependent_care_expenses": {
          "$ref": "#/$defs/money"
        },
        "adoption_expenses": {
          "$ref": "#/$defs/money",
          "description": "Qualified adoption expenses paid this year (federal adoption credit rows); 0 if none."
        }
      },
      "allOf": [
        {
          "if": {
            "properties": {
              "deduction_method": {
                "const": "itemized"
              }
            },
            "required": [
              "deduction_method"
            ]
          },
          "then": {
            "anyOf": [
              {
                "properties": {
                  "itemized_amount": {
                    "type": "number"
                  }
                }
              },
              {
                "properties": {
                  "itemized_components": {
                    "type": "object"
                  }
                }
              }
            ]
          }
        }
      ]
    },
    "flags": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "employer_stock",
        "concentrated_position",
        "expected_inheritance",
        "dependent_care",
        "widowed_or_divorced",
        "health_driven_early_retirement",
        "phased_retirement",
        "planned_state_move",
        "short_life_expectancy",
        "business_sale_expected",
        "equity_compensation",
        "foreign_income_or_assets"
      ],
      "properties": {
        "employer_stock": {
          "type": "boolean"
        },
        "concentrated_position": {
          "type": "boolean",
          "description": "Any single position over 20% of the portfolio under review."
        },
        "expected_inheritance": {
          "type": "boolean"
        },
        "dependent_care": {
          "type": "boolean"
        },
        "widowed_or_divorced": {
          "type": "boolean"
        },
        "health_driven_early_retirement": {
          "type": "boolean"
        },
        "phased_retirement": {
          "type": "boolean"
        },
        "planned_state_move": {
          "type": "boolean"
        },
        "short_life_expectancy": {
          "type": "boolean"
        },
        "business_sale_expected": {
          "type": "boolean"
        },
        "equity_compensation": {
          "type": "boolean"
        },
        "foreign_income_or_assets": {
          "type": "boolean"
        }
      }
    },
    "derived": {
      "type": "object",
      "additionalProperties": false,
      "description": "Computed fields, never typed in. null until the step that computes them has run. Tax-profile outputs stay null until the tax step exists.",
      "required": [
        "risk_capacity",
        "risk_profile_conflict",
        "required_withdrawal_age",
        "marginal_federal_bracket",
        "capital_gains_rate",
        "niit_exposed",
        "state_marginal_rate"
      ],
      "properties": {
        "risk_capacity": {
          "enum": [
            "low",
            "medium",
            "high",
            null
          ]
        },
        "required_withdrawal_age": {
          "type": [
            "integer",
            "null"
          ],
          "description": "Age at which required minimum distributions start, from birth year (73 or 75)."
        },
        "marginal_federal_bracket": {
          "type": [
            "number",
            "null"
          ]
        },
        "capital_gains_rate": {
          "type": [
            "number",
            "null"
          ]
        },
        "niit_exposed": {
          "type": [
            "boolean",
            "null"
          ]
        },
        "state_marginal_rate": {
          "type": [
            "number",
            "null"
          ]
        },
        "risk_profile_conflict": {
          "enum": [
            "none",
            "willingness_above_capacity",
            "capacity_above_willingness",
            null
          ]
        }
      }
    },
    "provenance": {
      "type": "array",
      "description": "One entry per sourced value or assumption.",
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
            "type": "string",
            "description": "JSON pointer to the field, e.g. /retirement/withdrawal_rate"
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
              "synthetic"
            ]
          },
          "source": {
            "type": "string",
            "description": "Document, dataset, table and year; or 'team assumption'."
          },
          "note": {
            "type": "string"
          },
          "confidence": {
            "enum": [
              "high",
              "medium",
              "low"
            ]
          }
        }
      }
    },
    "profile": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "investment_experience",
        "investment_objectives",
        "exclusions",
        "guaranteed_income_preference",
        "client_inflation_rate"
      ],
      "properties": {
        "investment_experience": {
          "enum": [
            "beginner",
            "intermediate",
            "advanced"
          ]
        },
        "investment_objectives": {
          "type": "array",
          "uniqueItems": true,
          "items": {
            "enum": [
              "income",
              "growth",
              "capital_preservation",
              "tax_efficiency",
              "liquidity",
              "legacy",
              "low_cost"
            ]
          },
          "description": "What the client wants from the portfolio. Descriptive only; empty = not stated."
        },
        "exclusions": {
          "type": "array",
          "uniqueItems": true,
          "items": {
            "type": "string",
            "minLength": 1,
            "maxLength": 60
          },
          "description": "Asset classes or product types the client wants excluded, named as in the tool's asset-class list; empty = none."
        },
        "guaranteed_income_preference": {
          "enum": [
            "none",
            "some",
            "strong"
          ]
        },
        "client_inflation_rate": {
          "type": [
            "number",
            "null"
          ],
          "minimum": -0.5,
          "maximum": 1,
          "description": "Client's own yearly inflation rate for a what-if run, as a decimal. Null = no client scenario (only the baseline run); it is not 0%. The baseline inflation is a backend assumption, not a persona field."
        }
      }
    },
    "estate_and_giving": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "has_will",
        "has_trust",
        "prior_taxable_gifts_total",
        "planned_annual_gifts",
        "beneficiary_relationship",
        "beneficiary_age",
        "spouse_is_sole_beneficiary",
        "expected_inheritance",
        "annual_charitable_giving",
        "qcd_or_daf_interest",
        "heirs_expected_marginal_rate"
      ],
      "properties": {
        "has_will": {
          "type": "boolean"
        },
        "has_trust": {
          "type": "boolean"
        },
        "prior_taxable_gifts_total": {
          "$ref": "#/$defs/money"
        },
        "planned_annual_gifts": {
          "$ref": "#/$defs/money"
        },
        "beneficiary_relationship": {
          "enum": [
            "spouse",
            "child",
            "other_individual",
            "estate",
            "charity",
            "trust",
            "none_designated"
          ]
        },
        "beneficiary_age": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 120
        },
        "spouse_is_sole_beneficiary": {
          "type": "boolean",
          "description": "True when the spouse is the sole beneficiary of the household's retirement accounts (the field's original scope: the beneficiary of retirement accounts or annuities). Together with the spouse being more than 10 years younger (from the two dates of birth) it is the input for deciding whether the Joint and Last Survivor Table is used for a required distribution. It is one household-level yes/no: it does not say whose accounts, so it cannot describe each spouse's own accounts separately. false is the default and, for a record that lists this path in `unknown_fields`, stands for 'not known': the engine must not read it as a client answer. Which table the engine uses when the fact is unknown is left for the engine loop."
        },
        "expected_inheritance": {
          "oneOf": [
            {
              "type": "null"
            },
            {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "amount",
                "year"
              ],
              "properties": {
                "amount": {
                  "$ref": "#/$defs/money"
                },
                "year": {
                  "type": "integer",
                  "minimum": 1900,
                  "maximum": 2200
                }
              }
            }
          ]
        },
        "annual_charitable_giving": {
          "$ref": "#/$defs/money"
        },
        "qcd_or_daf_interest": {
          "type": "boolean"
        },
        "heirs_expected_marginal_rate": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 1,
          "description": "Heirs' expected marginal tax rate (matters for Roth conversions and step-up)."
        }
      }
    },
    "life_events": {
      "type": "array",
      "description": "Dated planned or recent events that trigger tax re-evaluation; empty = none.",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "type",
          "year",
          "amount"
        ],
        "properties": {
          "type": {
            "enum": [
              "move_state",
              "move_abroad",
              "marriage",
              "divorce",
              "spouse_death",
              "business_sale",
              "home_sale",
              "inheritance",
              "large_purchase",
              "start_social_security",
              "start_withdrawals",
              "ltc_event",
              "retirement",
              "other"
            ]
          },
          "year": {
            "type": "integer",
            "minimum": 1900,
            "maximum": 2200
          },
          "amount": {
            "type": [
              "number",
              "null"
            ],
            "minimum": 0
          }
        }
      }
    },
    "transition_preferences": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "max_wait_days",
        "allow_next_year_realization",
        "max_tax_this_year"
      ],
      "properties": {
        "max_wait_days": {
          "type": [
            "integer",
            "null"
          ],
          "minimum": 0,
          "maximum": 3650
        },
        "allow_next_year_realization": {
          "type": "boolean"
        },
        "max_tax_this_year": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0
        }
      }
    },
    "unknown_fields": {
      "type": "array",
      "uniqueItems": true,
      "items": {
        "type": "string",
        "maxLength": 200
      },
      "description": "JSON pointers of fields the client could not provide. A null or defaulted value listed here is UNKNOWN, never zero."
    }
  },
  "$defs": {
    "money": {
      "type": "number",
      "minimum": 0
    },
    "state_code": {
      "enum": [
        "AL",
        "AK",
        "AZ",
        "AR",
        "CA",
        "CO",
        "CT",
        "DE",
        "DC",
        "FL",
        "GA",
        "HI",
        "ID",
        "IL",
        "IN",
        "IA",
        "KS",
        "KY",
        "LA",
        "ME",
        "MD",
        "MA",
        "MI",
        "MN",
        "MS",
        "MO",
        "MT",
        "NE",
        "NV",
        "NH",
        "NJ",
        "NM",
        "NY",
        "NC",
        "ND",
        "OH",
        "OK",
        "OR",
        "PA",
        "RI",
        "SC",
        "SD",
        "TN",
        "TX",
        "UT",
        "VT",
        "VA",
        "WA",
        "WV",
        "WI",
        "WY"
      ],
      "description": "All 50 states plus DC are valid values. Which of them the tool actually supports is a separate configuration (the supported-state list)."
    },
    "person": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "date_of_birth",
        "retirement_age",
        "earned_income",
        "social_security",
        "contributions",
        "new_investment_from_income",
        "tax_residency_status",
        "employment_status",
        "is_blind",
        "can_be_claimed_as_dependent",
        "has_valid_ssn",
        "covered_by_workplace_plan",
        "plan_features",
        "prior_year_fica_wages",
        "separation_from_service_age",
        "disabled_or_terminally_ill",
        "military_status",
        "five_percent_owner_of_employer",
        "business_entity_type",
        "qbi_eligible",
        "last_indirect_rollover_date",
        "rmd_taken_this_year",
        "health",
        "work_locality",
        "disabled_for_state_purposes",
        "service_connected_disability_rating",
        "aotc_years_claimed"
      ],
      "properties": {
        "date_of_birth": {
          "type": "string",
          "format": "date"
        },
        "retirement_age": {
          "type": "number",
          "minimum": 18,
          "maximum": 120,
          "description": "Age at which this person stops full-time work. At or below current age means already retired."
        },
        "earned_income": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "annual_gross",
            "real_growth_rate",
            "self_employed"
          ],
          "properties": {
            "annual_gross": {
              "$ref": "#/$defs/money",
              "description": "Current annual earned income before tax; 0 if retired."
            },
            "real_growth_rate": {
              "type": "number",
              "minimum": -0.5,
              "maximum": 1,
              "description": "Annual growth above inflation until retirement."
            },
            "self_employed": {
              "type": "boolean"
            },
            "annual_net_profit": {
              "type": [
                "number",
                "null"
              ],
              "description": "ONLY for a self-employed person, optional (absent or null = not stated): the net profit of the business for the year after business expenses (Schedule C line 31; the share of a partnership or S-corporation's income that is subject to self-employment tax), today's dollars. NEGATIVE = a loss (it offsets other income; the excess business loss limit applies). When given it replaces annual_gross as the self-employment income the tax is computed on."
            },
            "se_health_insurance_premiums": {
              "type": [
                "number",
                "null"
              ],
              "minimum": 0,
              "description": "ONLY for a self-employed person, optional: the health insurance premiums for the year that qualify for the self-employed health insurance deduction (not months in which an employer plan was available), today's dollars. Deducted up to the profit that remains after half the self-employment tax and the retirement-plan deduction."
            }
          }
        },
        "social_security": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "claim_age",
            "annual_benefit_at_claim_age",
            "benefit_at_full_retirement_age"
          ],
          "properties": {
            "claim_age": {
              "type": "number",
              "minimum": 62,
              "maximum": 70
            },
            "annual_benefit_at_claim_age": {
              "$ref": "#/$defs/money",
              "description": "Expected annual benefit at the claim age, today's dollars; 0 if not eligible."
            },
            "benefit_at_full_retirement_age": {
              "type": [
                "number",
                "null"
              ],
              "minimum": 0,
              "description": "Annual benefit at full retirement age (basis for spousal and survivor benefits)."
            }
          }
        },
        "contributions": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "traditional_401k",
            "roth_401k",
            "after_tax_401k",
            "traditional_ira",
            "roth_ira",
            "taxable_savings",
            "employer_match",
            "sep_or_solo_401k",
            "simple_ira",
            "hsa",
            "education_529",
            "nondeductible_ira",
            "health_fsa",
            "trump_account"
          ],
          "description": "Annual contributions until retirement, today's dollars; all zero if already retired. health_fsa: the employee's health flexible spending arrangement election (a salary reduction). trump_account: what the person puts into a Trump account for a child (federal rows trump_account_*).",
          "properties": {
            "traditional_401k": {
              "$ref": "#/$defs/money"
            },
            "roth_401k": {
              "$ref": "#/$defs/money"
            },
            "after_tax_401k": {
              "$ref": "#/$defs/money"
            },
            "traditional_ira": {
              "$ref": "#/$defs/money"
            },
            "roth_ira": {
              "$ref": "#/$defs/money"
            },
            "taxable_savings": {
              "$ref": "#/$defs/money"
            },
            "employer_match": {
              "$ref": "#/$defs/money"
            },
            "sep_or_solo_401k": {
              "$ref": "#/$defs/money"
            },
            "simple_ira": {
              "$ref": "#/$defs/money"
            },
            "hsa": {
              "$ref": "#/$defs/money"
            },
            "education_529": {
              "$ref": "#/$defs/money"
            },
            "nondeductible_ira": {
              "$ref": "#/$defs/money"
            },
            "health_fsa": {
              "$ref": "#/$defs/money"
            },
            "trump_account": {
              "$ref": "#/$defs/money"
            }
          }
        },
        "new_investment_from_income": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "basis",
            "amount"
          ],
          "description": "The part of this person's income that the client gives us to invest each year. It is separate from the client's own workplace and IRA contribution lines. The client fixes how much; the engine decides where it goes each year. Zero once retired.",
          "properties": {
            "basis": {
              "enum": [
                "fixed_dollars",
                "percent_of_earned_income"
              ],
              "description": "fixed_dollars: amount in today's dollars per year. percent_of_earned_income: amount is a share (0 to 1) of the person's gross earned income."
            },
            "amount": {
              "type": [
                "number",
                "null"
              ],
              "minimum": 0,
              "description": "Null = asked but not answered (listed in unknown_fields). With the percent basis the value must not exceed 1 (validator)."
            }
          }
        },
        "tax_residency_status": {
          "enum": [
            "us_citizen",
            "resident_alien",
            "nonresident_alien",
            "dual_status"
          ]
        },
        "employment_status": {
          "enum": [
            "employee",
            "self_employed",
            "business_owner",
            "part_time",
            "retired",
            "unemployed"
          ]
        },
        "is_blind": {
          "type": "boolean"
        },
        "can_be_claimed_as_dependent": {
          "type": "boolean"
        },
        "has_valid_ssn": {
          "type": "boolean",
          "description": "Has a valid taxpayer number for deductions and credits (the number is never collected)."
        },
        "covered_by_workplace_plan": {
          "type": "boolean",
          "description": "Active participant in an employer retirement plan (traditional IRA deduction phase-out)."
        },
        "plan_features": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "allows_after_tax_contributions",
            "accepts_incoming_rollovers"
          ],
          "description": "Workplace plan features that decide where new money can go. Both false when the person is not covered by a workplace plan; null = asked and unknown.",
          "properties": {
            "allows_after_tax_contributions": {
              "type": [
                "boolean",
                "null"
              ],
              "description": "Plan accepts after-tax (non-Roth) employee contributions."
            },
            "accepts_incoming_rollovers": {
              "type": [
                "boolean",
                "null"
              ],
              "description": "Plan accepts rollovers from IRAs and other plans."
            }
          }
        },
        "prior_year_fica_wages": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "description": "Prior-year wages subject to Social Security tax from the employer that sponsors the plan (mandatory Roth catch-up test)."
        },
        "separation_from_service_age": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 18,
          "maximum": 120,
          "description": "Age at separation from the employer sponsoring a plan, if separated."
        },
        "disabled_or_terminally_ill": {
          "type": "boolean"
        },
        "military_status": {
          "enum": [
            "none",
            "active_duty",
            "veteran",
            "military_retiree"
          ]
        },
        "five_percent_owner_of_employer": {
          "type": "boolean"
        },
        "business_entity_type": {
          "enum": [
            "sole_proprietor",
            "partnership",
            "s_corp",
            "c_corp",
            "other",
            null
          ]
        },
        "qbi_eligible": {
          "type": [
            "boolean",
            "null"
          ]
        },
        "last_indirect_rollover_date": {
          "type": [
            "string",
            "null"
          ],
          "format": "date",
          "description": "Date of the last indirect IRA rollover (one per 12 months)."
        },
        "rmd_taken_this_year": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "description": "Required minimum distribution already taken this year."
        },
        "health": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "coverage_before_medicare",
            "enrolled_in_medicare",
            "hsa_eligible",
            "ltc_insurance_policy",
            "ltc_annual_premium"
          ],
          "properties": {
            "coverage_before_medicare": {
              "enum": [
                "employer",
                "aca_marketplace",
                "cobra",
                "retiree_plan",
                "none",
                "not_applicable"
              ]
            },
            "enrolled_in_medicare": {
              "type": "boolean"
            },
            "hsa_eligible": {
              "type": "boolean"
            },
            "ltc_insurance_policy": {
              "type": "boolean"
            },
            "ltc_annual_premium": {
              "$ref": "#/$defs/money"
            }
          }
        },
        "work_locality": {
          "type": [
            "string",
            "null"
          ],
          "maxLength": 80,
          "description": "City or county where the person works, if it taxes income by work location; null = not asked or unknown."
        },
        "disabled_for_state_purposes": {
          "type": "boolean",
          "description": "The person meets the state's own definition of disabled (for example permanently and totally disabled, or certified by the state). Not the federal early-withdrawal meaning of `disabled_or_terminally_ill`. Used by state disability exclusions, credits and property-tax relief rows."
        },
        "service_connected_disability_rating": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 100,
          "description": "A veteran's service-connected disability rating in percent; null = no rating or not a veteran. Used by the disabled-veteran exemption and credit rows of several states."
        },
        "aotc_years_claimed": {
          "type": "integer",
          "minimum": 0,
          "maximum": 4,
          "description": "Tax years in which the American Opportunity Credit was already claimed for this student (the credit is limited to four tax years per student); 0 if none or not a student."
        },
        "qbi_w2_wages": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "description": "Optional: the W-2 wages the business paid in the year (the wage limit of the qualified business income deduction above the income threshold), today's dollars."
        },
        "qbi_unadjusted_basis": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "description": "Optional: the unadjusted basis immediately after acquisition of the qualified property of the business (the property limit of the qualified business income deduction above the income threshold), today's dollars."
        },
        "qbi_specified_service": {
          "type": [
            "boolean",
            "null"
          ],
          "description": "Optional: true when the business is a specified service trade or business (health, law, accounting, consulting, financial services, performing arts and the like): the qualified business income deduction is then phased out above the income threshold."
        },
        "real_estate_professional": {
          "type": [
            "boolean",
            "null"
          ],
          "description": "Optional: true when the person qualifies as a real estate professional (more than half of personal service time and more than 750 hours in real estate trades or businesses in which they materially participate): their rental activities are then not passive when they also materially participate."
        },
        "sex": {
          "enum": [
            "female",
            "male",
            null
          ],
          "description": "Optional. The person's sex as the client states it; used only by the synthetic annuity and longevity package (mortality, income annuity payout rates). Null or absent = not stated: unisex mortality."
        }
      }
    },
    "other_income_item": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "type",
        "owner",
        "annual_amount",
        "start_age",
        "end_age",
        "inflation_indexed",
        "taxable_fraction",
        "after_tax_basis",
        "source_state",
        "foreign_source_country",
        "sponsor_type",
        "material_participation",
        "personal_use_days",
        "qualified",
        "state_exempt",
        "withholding"
      ],
      "properties": {
        "type": {
          "enum": [
            "pension",
            "rental",
            "business",
            "annuity",
            "part_time",
            "interest",
            "ordinary_dividends",
            "qualified_dividends",
            "tax_exempt_interest",
            "royalties",
            "alimony",
            "unemployment",
            "trust_distribution",
            "other"
          ]
        },
        "owner": {
          "enum": [
            "primary",
            "spouse",
            "joint"
          ]
        },
        "annual_amount": {
          "$ref": "#/$defs/money",
          "description": "Today's dollars."
        },
        "start_age": {
          "type": "number",
          "minimum": 18,
          "maximum": 120,
          "description": "Primary person's age when the stream starts."
        },
        "end_age": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 18,
          "maximum": 120,
          "description": "Primary person's age when it ends; null = lifelong."
        },
        "inflation_indexed": {
          "type": "boolean"
        },
        "taxable_fraction": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0,
          "maximum": 1
        },
        "after_tax_basis": {
          "type": [
            "number",
            "null"
          ],
          "minimum": 0
        },
        "source_state": {
          "oneOf": [
            {
              "$ref": "#/$defs/state_code"
            },
            {
              "type": "null"
            }
          ]
        },
        "foreign_source_country": {
          "type": [
            "string",
            "null"
          ],
          "maxLength": 60
        },
        "sponsor_type": {
          "enum": [
            "private",
            "federal",
            "state_local_government",
            "military",
            "railroad",
            null
          ],
          "description": "railroad = Railroad Retirement Board benefits (Tier II pension; Tier I is treated as Social Security)."
        },
        "material_participation": {
          "type": [
            "boolean",
            "null"
          ]
        },
        "personal_use_days": {
          "type": [
            "integer",
            "null"
          ],
          "minimum": 0,
          "maximum": 366
        },
        "qualified": {
          "type": [
            "boolean",
            "null"
          ]
        },
        "state_exempt": {
          "type": [
            "boolean",
            "null"
          ]
        },
        "withholding": {
          "$ref": "#/$defs/money"
        },
        "net_annual_amount": {
          "type": [
            "number",
            "null"
          ],
          "description": "Optional (absent or null = not stated): for a rental, business or royalty stream, the income that is TAXABLE for the year after expenses, depreciation and the like (Schedule E line), today's dollars. NEGATIVE = a loss: a rental or other passive loss is deducted only as the passive-activity rules allow (against passive income, then the special allowance for active participation); an unused loss is carried forward. When given it replaces annual_amount as the taxable income of the stream."
        },
        "active_participation": {
          "type": [
            "boolean",
            "null"
          ],
          "description": "Optional: for a rental stream, true when the owner actively participates (makes management decisions such as approving tenants, setting rents, arranging repairs): a rental loss may then use the special allowance of up to 25,000 (phased out between 100,000 and 150,000 of income). Not stated = not active (leans against the client)."
        },
        "covered_by_social_security": {
          "type": [
            "boolean",
            "null"
          ],
          "description": "Optional (absent or null = not stated). For a pension from FEDERAL or STATE/LOCAL GOVERNMENT employment (sponsor_type federal or state_local_government): was that employment covered by Social Security, i.e. was Social Security tax paid on the wages? false = the service earned NO Social Security credit. That is the condition of the Vermont exemption of a government pension and of the Minnesota public-pension subtraction; the engines then apply those rules to the household's government pensions (an approximation when only one of several government pensions qualifies). true or null = the rules are not applied. Not meaningful for other income types."
        }
      }
    }
  }
}
```

## 6. Change log

The version label stayed 0.3.0 through the changes up to 15:31, so a save time was the only sign that the file had changed; it was bumped to 0.4.0 afterwards (last row). Check the save time of this file as well (see the header of `PERSONAS.md`).

| When (7 Nov 2026) | Change |
|---|---|
| 02:47 to 04:25 | Three changes under the same label (per `SESSION_CONTEXT.md`, sections 6.8 and 18): inflation removed, life expectancy and a contribution basis added, then the contribution basis replaced by `new_investment_from_income`. |
| 15:31 | Ten fields added after the tax-database review and the client-inflation request (`PARAMETERS.md`, last section): `household.school_district`, person `plan_features` (two booleans), person `work_locality`, `contributions.after_tax_401k`, `wealth.home_purchase_date`, `home_cost_basis`, `home_main_home_periods` (list of from/to), `home_exclusion_last_used`, `profile.client_inflation_rate`. All are required in every record (null, false, 0 or empty when not asked). Descriptions of `prior_year_fica_wages` and `local_jurisdiction` were reworded. The 54 records were patched to match (no existing value changed). |
| 16:01 | **Version label bumped from 0.3.0 to 0.4.0, at the project lead's request.** The ten fields added at 15:31 are required, so records written for 0.3.0 no longer validate; in a 0.x scheme that is a minor bump. The `schema_version` constant in the JSON Schema and the title were changed, `persona.schema.json` was re-synced from this file, and the `schema_version` of the 54 records was changed to match (nothing else in them). |

| When (12 Nov 2026) | Change |
|---|---|
| 12 Nov | **Version label bumped from 0.4.0 to 0.5.0, at the project lead's direction (11-12 Nov).** `retirement.horizon_age` (the plan-until age) is now required and no longer nullable, so 0.4.0 records (which hold null) no longer validate. The `schema_version` constant, the title, `persona.schema.json` and the tests were changed to match, and all 54 records were patched: `horizon_age` = the later of the household's life-expectancy ages in the primary's age (synthetic, low confidence), `schema_version` 0.5.0. In the same patch the survey dollars were converted to 2026 dollars (see `PERSONAS.md` section 12); that changes values, not the schema. |
| 12 Nov (later) | **Version label bumped from 0.5.0 to 0.6.0, at the project lead's direction.** `risk.tolerance` (five levels) is removed and `risk.change_vs_current` (`less`, `same`, `more`: the client's wish relative to the current investment) is added as a required field; `risk.max_tolerable_loss` is now a required question of its own with no default. Records on 0.5.0 no longer validate. The `schema_version` constant, the title, `persona.schema.json`, the tests and the 54 records were changed to match: `change_vs_current` was mapped from the old label (conservative to less, moderate to same, moderately aggressive to more) by a team assumption, low confidence, and the provenance entries were moved to the new pointer. `max_tolerable_loss` keeps its placeholder values. Script: `data_alignment/patch_risk_direction_12nov.py`. |
| 15 Nov | **Version label bumped from 0.6.0 to 0.7.0 (15 Nov; the project lead approved the six additions on 15 Nov, later; the version bump follows rule 34 of `MISTAKES_AND_RULES.md`).** Six additions that the tax engine table tests and the parameter set had not asked (evidence rows per candidate: `data_alignment/tax_engine_parameter_map_15nov.csv`): `contributions.health_fsa` and `contributions.trump_account` (per person, money per year, default 0), `wealth.annual_rent_paid` (money or null; renters' income-tax credits), `tax_inputs.adoption_expenses` (money, default 0), `household.other_state_residence_facts` (list of {state, days_in_state_this_year, maintains_abode}, default empty; statutory-residency tests), and the value `railroad` in `retirement.other_income[].sponsor_type`. The new fields are required, so 0.6.0 records no longer validate; the 54 records were patched by script (`data_alignment/patch_tax_fields_15nov.py`, not rebuilt; backup outside the project; leaf-by-leaf check: every old leaf identical, only the expected paths added, 79 `unknown_fields` pointers added in 37 records: `health_fsa` for the people whose other contributions are already listed unknown, `trump_account` for households with a dependant under 18, `annual_rent_paid` for the two renters P17 and P50). `persona.schema.json`, the block above, the tests (23, three new) and `PARAMETERS.md` follow. **Not added, with reasons:** `PARAMETERS.md`, "Data alignment (15 Nov 2026)". |
| 15 Nov (later) | **Version label bumped from 0.7.0 to 0.8.0 (the project lead said: "if we have the data for that, then add that as well, if it has tax implications"; the two fields are my reading of that, [Me, recommended; not confirmed]).** Two required person fields: `disabled_for_state_purposes` (boolean; the state's own definition; 57 recommended engine rows) and `service_connected_disability_rating` (percent 0-100 or null; 26 disabled-veteran rows). The 54 records were patched by script (`data_alignment/patch_disability_15nov.py`, backup outside the project): false and null for every person, no `unknown_fields` change (same convention as `is_blind`), every old leaf identical. The 0.7.0 additions of the same day are unchanged. |
| 15 Nov (later still) | **Version label bumped from 0.8.0 to 0.9.0 (the project lead: "add it", for the education-credit years question).** One required field, `aotc_years_claimed` (integer 0-4), on each person and each dependant: the tax years in which the American Opportunity Credit was already claimed for that student (the credit is limited to four tax years per student, 26 U.S.C. 25A(b)(2)). The engine table holds the credit amounts and phase-outs (96 education rows) and, since batch B0929, the four-year limit as two statute rows (`aotc_election_barred_after_prior_taxable_years` and `aotc_first_postsecondary_years_limit`, both 4). The 54 records were patched by script (`data_alignment/patch_aotc_years_15nov.py`, backup outside the project): 0 for every person and dependant, no `unknown_fields` change, every old leaf identical. The exact field is [Me, recommended; not confirmed]. |
| 15 Nov (latest) | **Version label bumped from 0.9.0 to 0.10.0 (the project lead: the question about the age until which the money must last is removed; the client would not know it, and it is illogical).** The required field `retirement.horizon_age` is deleted from the schema, the 54 records and their provenance (`data_alignment/patch_remove_horizon_age_15nov.py`, backup outside the project). Nothing was lost: in all 54 records the value equalled the primary's age plus the longer years-left of the household's `life_expectancy_age` values (tolerance 0.3 year), so it was a derived synthetic value (synthetic, low confidence), not client information. The project lead's design: the engine reports the probability that the money lasts to ages such as 60, 70, 80, 90 and 100 (Monte Carlo or other price simulation); lasting is a consequence of the withdrawal rate the client chooses, not a goal. Those reporting ages belong to the engine and are NOT stored in the records or set as defaults. `retirement.checkpoint_ages` stays (all 54 empty) and its description now names the probability reporting: that reading of the field is mine, [Me, not confirmed]. The `derived.funded_ratio` description lost its 'to the plan-until age' wording; nothing replaces it and the definition stays to be agreed. `life_expectancy_age` is unchanged. Versions 0.5.0 to 0.9.0 above are history and still mention the plan-until age. |
| 15 Nov (0.11.0) | **Version label bumped from 0.10.0 to 0.11.0 (the project lead: remove the per-person life expectancy too; a client may not know it).** The required person field `life_expectancy_age` is deleted from the schema, from the 54 records (89 values: 54 primaries and 35 spouses) and from their 89 provenance entries (`data_alignment/patch_remove_life_expectancy_15nov.py`, backup outside the project). It was never a client answer: all 89 provenance entries record one public life-table default (NCHS United States Life Tables 2024, research benchmark, medium confidence); no value in any record was given by a client. The validator rule 'life expectancy, when set, above the person's current age' is dropped with it. Nothing else in the records changed: `unknown_fields` and `flags` are identical (`flags.short_life_expectancy`, whether the person is disabled or terminally ill, is a different field and stays). `retirement.checkpoint_ages` is kept as it is (the project lead confirmed). With no life expectancy nothing in the persona says when a first death happens, so the survivor spending fraction has no timing input from the persona; that is left open for the engine loop. Versions 0.4.0 to 0.10.0 above are history and still mention the field. |
| 15 Nov (0.12.0) | **Version label bumped from 0.11.0 to 0.12.0 (the project lead: remove `derived.funded_ratio` and `derived.funded_label`).** Both optional derived fields are deleted from the schema, the 54 records and the derived table above. They were null in all 54 records (nothing computed them), so no value is lost. Reason: the engine's output is now the probability that the money lasts to chosen ages; the funded ratio was a single number comparing guaranteed income plus sustainable withdrawals with the retirement income need, and its need side was summed to an end age that no longer exists (0.10.0). The other derived fields are unchanged. The project lead also said the timing of a first spouse's death is left for the engine loop; nothing changed for it. Versions 0.4.0 to 0.11.0 above are history and still mention the removed fields. |
| 15 Nov (0.12.0, no version change) | **`estate_and_giving.spouse_is_sole_beneficiary` is reused as the sole-beneficiary input of the Joint and Last Survivor Table (the project lead chose to reuse it; I had wrongly said no field carried it).** The field existed (boolean, default false in all 54 records) without a description; it now has one (schema file and block above): true when the spouse is the sole beneficiary of the household's retirement accounts (the field's original scope), which together with the spouse being more than 10 years younger (from the two dates of birth) is the input for deciding whether Table II of Publication 590-B (Table 3 of 26 CFR 1.401(a)(9)-9) is used. No field was added and no record value changed; the label stays 0.12.0. For the 34 records with a spouse whose beneficiary is `none_designated` the default false is not a client answer, so the path was appended to `unknown_fields` (`data_alignment/patch_spouse_sole_beneficiary_15nov.py`, corrected by `patch_spouse_sole_beneficiary_fix_15nov.py`; backup outside the project); the 19 records without a spouse and P15 (its beneficiary is a child, so false is a fact) are untouched. Limit: it is one household-level yes/no; it does not say whose accounts, so it cannot describe each spouse's own accounts separately. Which table the engine uses when the fact is unknown is left for the engine loop. |
