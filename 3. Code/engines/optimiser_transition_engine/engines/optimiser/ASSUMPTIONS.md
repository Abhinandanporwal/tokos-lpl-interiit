# optengine 1.1: assumptions

Every client, persona, account and lot the engine is run on is synthetic. This file lists what the engine assumes where the data does
not say. Every value below is labelled SYNTHETIC and listed per run in `synthetic_used.json`. Nothing here is tax, legal or investment
advice. Changing a data parameter (a rate, a threshold, a cost) is a decision for the owner of the data; see `CHANGES.md`.

## A. SYNTHETIC values in the data table (`optengine/data/synthetic_data.json`)
| key | value | unit | reason | replace with |
|---|---|---|---|---|
| `vfifx_proxy_weights` | {"VTI": 0.54, "VXUS": 0.36, "BND": 0.1} | weights | VFIFX (Target Retirement 2050, held in the CI 401(k)) has no price or distribution data in ASSET_DATA_STANDARD; its returns are modelled as a fixed bl | VFIFX NAV and distribution history, or the fund's published glide-path allocatio |
| `cash_sweep_proxy` | {"return_series": "SGOV", "expense_ratio": 0.0} | mapping | CI holding H03 (High Yield Cash Sweep) has no ticker; its return is modelled with the T-bill ETF series. It is held but not buyable; new cash is bough | the sweep's actual yield history |
| `sgov_history_splice` | {"before": "2020-06-30", "use": "BIL"} | splice | SGOV starts 2020-05-26; months before June 2020 use BIL (also a T-bill ETF) so every fund has the same 2016-11 to 2026-10 window. | none needed if the window is shortened |
| `distribution_character_shares` | {"us_equity": {"qualified_share_of_income": 0.95}, "intl_equity": {"qualified_share_of_inc | share | distributions.csv has amounts but no qualified / ordinary split for most of these funds (qualified_income blank). Shares are applied to the data's 12- | funds' annual tax-character (Form 1099-DIV) reports |
| `treasury_interest_share` | {"SGOV": 1.0, "BIL": 1.0, "BND": 0.0, "CASH_SWEEP": 0.0, "sleeve:tips": 1.0, "sleeve:treas | share of income distributions | TAX_DATA_STANDARD ST-04 (IL) exempts US Treasury interest from state tax. Fund-level shares of income that come from Treasury obligations are not in t | funds' annual 'US government obligations' percentage notices |
| `market_risk_premium` | 0.05 | per year | Sets the risk-aversion coefficient lambda in Black-Litterman. | team decision documented with a source (e.g. long-run equity premium from the Sh |
| `bl_views` | {"us_real_earnings_growth": 0.018, "intl_minus_us_excess_return": 0.01, "confidence": {"BN | per year / share | Views combine data and assumptions: BND view = 5-yr Treasury yield - 3-mo T-bill (DATA); SCHP view = 5-yr real yield + 5-yr breakeven - T-bill (DATA); | views.csv agreed by the team (building blocks or one published capital-market as |
| `ibit_history_splice` | {"fund": "IBIT", "use": "BTC"} | splice | USER DECISION (12 Nov 2026): IBIT (spot bitcoin ETF, launched Jan 2024) has 33 months of data; months before its first full month use spot BTC returns | none (a longer IBIT history does not exist) |
| `stock_dividend_return` | {"method": "monthly total return = price return + trailing 12-month dividend yield / 12"} | method | 01_Equities_and_indices holds split-adjusted prices only (no dividend rows, no adjusted close). Dividends are added as a constant monthly yield from t | adjusted-close or dividend history per stock |
| `trading_cost_per_dollar` | 0.001 | fraction of dollars traded | Product_Cost_Dataset/transaction_costs.csv is empty (header only). Applied to ETF and stock trades in the taxable account. | broker commission + bid-ask spread data |
| `advisory_fee` | 0.0 | fraction per year | Neither the CI nor the PI states an advisory fee and advisory_fee_schedules.csv is empty; 0 is used so the comparison is fee-neutral. Change it here t | advisory fee schedule (team decision) |
| `muni_interest_state_taxable_fraction` | 1.0 | fraction | Fallback only: used when TAX_DATA_STANDARD ST-04 has no 'municipal_bond_out_of_state' row for the persona's state (v3.1 reads ST-04 first). National m | state ST-04 rule for municipal interest |
| `persona_gaps` | {"risk.max_tolerable_loss": {"value_used": 0.2, "note": "listed in unknown_fields; mapped  | various | Persona fields that are null or placeholders but needed by M0-M4. | client answers |
| `m5_m6_persona_gaps` | {"essential_spending_share": 0.6, "survivor_spending_fraction": 0.7, "checkpoint_ages": [6 | share / ages | USER DECISION (13 Nov 2026): the persona has essential_spending_share = null, survivor_spending_fraction = null and checkpoint_ages = []; M5 guardrail | client answers |
| `state_capital_gains_treatment` | {"IL": "as_ordinary_income"} | rule | TAX_DATA_STANDARD ST-03 has no IL rows; Illinois taxes capital gains at its flat income-tax rate. | an IL ST-03 fact with evidence |
| `milp_min_trade_usd` | 250.0 | USD | minimum size of a partial sale or a buy; no source in COSTS_V2 | LPL minimum trade rule if published |
| `a4_gamma` | 2.0 | risk aversion | A1 objective at the middle of gamma_grid, m = 1 for the upside sleeve | owner decision |
| `emergency_reserve_months` | {"retired": 6, "working": 3} | months of spending | v3.2 assumption: kept liquid in reserve sleeves | persona liquidity.emergency_reserve when stated |
| `other_income_taxable_fraction_when_null` | 1.0 | fraction | persona other_income.taxable_fraction is null: taxed in full (conservative); all 54 V2 records have amount 0 | owner decision / taxable_fraction in the record |
| `m3_less_dispersion_factor` | 0.9 | ratio of mean absolute deviati | the team rule needs volatility strictly below the CI's; M3 targets 10% less scenario-wealth dispersion so that M7's bootstrap 'wholly below 0' test ca | owner decision |

## B. Extra SYNTHETIC values (`optengine/data/synthetic_extra.json`)
| key | value | reason |
|---|---|---|
| `goals_dp_inflation` | 0.025 | The goals-based DP works in real dollars and needs a single inflation rate to turn the nominal M2 return scenarios into real ones. No inflation foreca |

## C. Assumptions made in code, by owner decision (details and dates in `CHANGES.md`)
| Assumption | Rule | Label |
|---|---|---|
| Emergency reserve | the larger of the persona's stated value and the months rule (`emergency_reserve_months`) | owner, 16 Nov |
| Liquidity reserve | hard for new money; soft only down to the CI's own level when the CI starts below it | owner, 16 Nov |
| Tax refunds | tax is floored at 0 in the cash accounting; the raw number stays as `tax_raw`, flagged | owner, 16 Nov |
| Settlement | never trims a taxable held position into an implied sale; a shortfall is flagged | owner, 16 Nov |
| Equity share of real estate, gold, silver, commodities, crypto, multi-asset, target-date sleeves | the market model's look-through (equity beta to an equal-weighted equity benchmark, limited to 0-1) | SYNTHETIC |
| Target-date fund with no fund data | vintage glide: 0.90 equity 25+ years before the vintage, linear to 0.50 at the vintage (`market_model.sleeve_equity_glide`) | SYNTHETIC |
| Income character of a new fund holding with no distribution split | inferred from its sleeve (bond / cash / TIPS ordinary, muni tax-exempt, equity qualified, real estate REIT); gold, commodities, crypto, multi-asset, target-date stay unknown | SYNTHETIC, source "sleeve rule" |
| Inflation for A4 / A6 deflation of non-indexed income | the A6 goals-DP inflation setting | SYNTHETIC |
| CD term (the CI has no term field) | `exit_terms` anchor date to end date, nearest FDIC term; 12 months without dates | SYNTHETIC |
| Surrendered non-qualified annuity with no taxable account of that owner | a new taxable account is assumed and flagged on the PI (no PI file is written for it) | owner, 16 Nov |
| Unknown cost basis on a taxable lot | not sold, flagged (no basis is invented) | owner, 16 Nov |
| Married filing separately | the primary's own wages and ages only; joint-owned income taxed in full, flagged; no senior deduction (confirm against the law) | owner, 16 Nov |
| After-tax income need | grossed up for the TaxModel and the A4 floor; A6 uses it as stated | owner, 16 Nov |
| Local income tax | resident rates only, matched by "ST:Place"; New York City by the household's bracket row | owner, 16 Nov |
| Wash sale | a purchase of the same security in any of the client's accounts in the 30 days before the valuation date disallows a loss | audit, 16 Nov |
| Returns | every figure is nominal; gross return is weighted like the net return (kappa) | owner, 16 Nov |

