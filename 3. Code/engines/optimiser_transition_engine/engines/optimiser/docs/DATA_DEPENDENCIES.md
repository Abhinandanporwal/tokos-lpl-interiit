# Data dependencies: what optengine assumes about the team data (V1.1: the FINAL packages, 15 Nov 2026)

The owner said on 15 Nov 2026 that the team plans to update the CIs, ASSET_DATA, TAX_DATA, the personas and COSTS. This list
is the checklist for that update: every place optengine relies on a file, a field or a convention, and what to re-check when
it changes. Nothing here is changed yet (owner: "don't bother about the changes as of now"). Each later phase adds its rows.

## Files read
Every file is read through `optengine/data_bundle.py` and hashed into `run.json`, so a changed file shows up as a new
`data_bundle.sha256`.

| Data | Files | Read by | Re-check when it changes |
|---|---|---|---|
| Persona schema | `CI and Personas/personas_V2/PERSONA_SCHEMA.md` (JSON block) | step 1 | schema version 0.6.0 hard-wired in validation messages |
| CI schema + hard rules | `CI and Personas/Schemas/ci_schema/schema/ci.schema.json`, `validators/rules.py` (executed) | step 1 | `rules.py` is imported and run: a new version can raise new problems |
| Prices / distributions | `ASSET_DATA_V2/<domain>/prices.csv`, `distributions.csv` (domains 01–08), Yahoo dividends file | step 2 | price-field ranking, `excluded_product`, duplicate listings (`IVV_2`), crypto splice |
| Product metadata | `ASSET_DATA_V2/.../fund_metadata.csv` (SEC), `facts.csv` (03, 04, 06) | step 2 | expense-ratio precedence: CI file > SEC > COSTS_V2 display column > facts > web |
| Rate series | `03_.../series.csv` (Treasury par 3 m, 5 y), `04_TIPS/series.csv` (real 5 y, T5YIE), `05_Cash_and_T-bills/series.csv` (FDIC) | steps 2, 5 | series ids are matched by exact name |
| Annuity catalogue | `other_tables/10_Annuities/annuity_terms/.../compare_long.csv` rows "Surrender charges..." | step 1 | the D108 per-year maximum schedule is parsed from the printed text ("N%") |
| Tax | `TAX_DATA_STANDARD/tables/federal_facts.csv`, `state_facts.csv`, `local_facts.csv` | step 3 | year rule `2026_any_source`, tiebreak `loop`; param names matched by regex |
| State rules | `optengine/data/reference/state_rules/rules/<ST>.json` (copied from v4.3) | step 3 | rebuilt by v4.3 `tools/build_state_rules.py` from TAX_DATA: copy again after a tax-data update |
| Costs | `COSTS_V2/COST_TIERS_RULES.csv`, `COST_TABLE_BY_PRODUCT.csv` | steps 2, 3 | rule ids (A01, C03, P02, T03) and column names per case |
| Reference / SYNTHETIC | `optengine/data/reference/*` (S&P 500, financedatabase, web yields, market weights), `synthetic_data.json`, `synthetic_extra.json` | steps 2, 4, 5 | copied from v4.3 on 15 Nov 2026 |

## Fields and conventions
| Field / convention | Where | Assumption |
|---|---|---|
| Deposit = `product_type` `bank_deposit` / `cd` or `exposure_class` starting `bank_deposit` | M0 `_is_deposit` | D9 makes each one its own instrument `DEP_<holding_id>` |
| `account_facts.bank.rate`, else `income.trailing_yield` | D9 (`steps/deposits.py`) | a missing rate becomes the FDIC national rate, labelled SYNTHETIC |
| `account_facts.bank.maturity_date` | M0 `deposit_months`, D9 `tau_m` | months = days / 30.44 |
| **CD term** | D9, owner decision O6 | the CI has no term field: term = `exit_terms.anchor_date` → `end_date`, mapped to the nearest FDIC term (1/3/6/12/24/36/48/60 months; ties go short); 12 months (SYNTHETIC) without dates. **If the CI gains a term field, use it instead** |
| FDIC 60-month rate stored unrounded (1.4148…%) in series.csv | D9 | used as given; the data team may want to round it |
| FDIC series names `"<n> month CD <100M \| National Rate"`, `"Savings \| National Rate"` | D9 | latest value per series; the `Cap` and `>=100M` series are ignored |
| Annuity `exit_terms` (`kind`, `schedule`, `anchor_date`, `end_date`, `free_withdrawal_pct`, `market_value_adjustment`), `account_facts.annuity.investment_in_contract`, `bonus_recapture` | M0, D108–D110 | `kind: none` on an annuity = terms missing; rules.py requires a schedule or dates for a charged exit |
| Account `scope` (`in_scope`, `held_away`, `restricted`) | M0 `locked` | held-away / restricted lots are locked |
| Persona `retirement.*`, `profile.*`, `risk.*`, `liquidity.needs`, `transition_preferences.max_tax_this_year`, `earned_income`, `contributions` | M0 household profile | schema 0.6.0 names; unknown fields listed in `unknown_fields` |
| `risk.change_vs_current` (less / same / more) and `risk.max_tolerable_loss` | M1 gates, risk rule, core LP | the bridge table maps it to a v3 risk level for the M1 gates |
| Sleeve classification from fund names (regex table) | step 2 `lib/universe.py` | new fund names may fall outside the patterns (sleeve "") |

## V1.1 (FINAL data, 15 Nov 2026)
| Data | Now read from | Assumption |
|---|---|---|
| Tax | `TAX_DATA_FINAL/TAX_DATA_FINAL/tax/ENGINE/current_values.csv` (federal, state and local rows in one table) | row filter and source rule T1 (`lib/m4_tax.py` `TaxData`); 4 name aliases; federal brackets assembled from `bracket_rate` + `bracket_lower` / `bracket_upper` of one year and source; local rows = jurisdictions written `ST:place` |
| State rules | `optengine/data/reference/state_rules/rules/<ST>.json` (compiled from TAX_DATA_STANDARD by v4.3) + `updates.json` (owner-approved changes from the new rows) | the v4.3 builder cannot read the new table (review): a port must handle `not_applicable` filing status, upper-only and composite schedules |
| Persona | `PERSONAS_FINAL/PERSONAS_FINAL/PERSONA_SCHEMA.md` (schema 0.9.0; same JSON as `schema/persona.schema.json`) | the nine new tax fields are accepted, not used |
| CI | `CI_FINAL/CI_FINAL/schema/ci.schema.json`, `validators/rules.py` | `plan_fee` null = unknown (never 0); `tax_flags.qof.flag` true → kept; `indexed_annuity` / `fixed_indexed` / `index_linked` → kept (no index terms in the asset data); the CI schema has no version field and its label stays 0.1.0 (`CI_SCHEMA.md` §9 lists 8 design points still "not confirmed"). **V21 (1 Dec 2026): the schema and `rules.py` of the data root decide which `schema_version` a CI may declare.** A CI that carries the insurer's quoted surrender value (`account_facts.annuity.interim_surrender_value`) is schema **0.1.2** and needs the `CI_FINAL` package of `data/schemas_2026-12-01/CI_FINAL_0.1.2.zip` (project `main` branch); with an older package the CI is refused at intake with one sentence that names it |
| Asset / costs | `ASSET_DATA_FINAL/ASSET_DATA_V2`, `COSTS_FINAL/COSTS_V2` | the files read are identical to the 13 Nov release |
