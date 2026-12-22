# Persona input fields

Extracted from `persona.schema.json` — **schema_version 0.9.0**.

**216 leaf fields across 22 top-level groups.** 72 of them are nullable.

## How to read this

- **`req`** means the *key must be present in the JSON*. It does **not** mean a
  human has to supply a value — nearly every field is in `required`.
- **`null?`** means the value may be `null`. A null is **unknown, never zero**,
  and the field's JSON pointer belongs in the record's `unknown_fields` list.
- So the form's job is not 'collect 216 answers'. It is: collect what the client
  knows, write `null` for the rest, and list those pointers in `unknown_fields`
  so downstream code reports them as not computable instead of assuming zero.

## Groups at a glance

| Group | Fields | Nullable |
|---|---:|---:|
| `household` | 78 | 22 |
| `retirement` | 30 | 13 |
| `tax_inputs` | 21 | 7 |
| `wealth` | 18 | 8 |
| `flags` | 12 | 0 |
| `estate_and_giving` | 11 | 3 |
| `derived` | 9 | 9 |
| `liquidity` | 6 | 1 |
| `generation` | 5 | 4 |
| `provenance` | 5 | 0 |
| `profile` | 5 | 1 |
| `life_events` | 3 | 1 |
| `transition_preferences` | 3 | 2 |
| `risk` | 2 | 0 |
| `schema_version` | 1 | 0 |
| `persona_id` | 1 | 0 |
| `label` | 1 | 0 |
| `origin` | 1 | 0 |
| `seed` | 1 | 1 |
| `valuation_date` | 1 | 0 |
| `tax_year` | 1 | 0 |
| `unknown_fields` | 1 | 0 |

## household

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `household.filing_status` | enum | ✓ |  | single, married_joint, married_separate, head_of_household, qualifying_surviving_spouse |  |
| `household.state` | enum | ✓ |  | AL, AK, AZ, AR, CA, CO, CT, DE, DC, FL, GA, HI, ID, IL, IN, IA, KS, KY, LA, ME, MD, MA,… | All 50 states plus DC are valid values. Which of them the tool actually supports is a separate configuration (the suppor |
| `household.retirement_state` | null | ✓ | ● |  | State of residence in retirement if different from state; null = same. |
| `household.primary.date_of_birth` | string | ✓ |  |  | format: date |
| `household.primary.retirement_age` | number | ✓ |  |  | Age at which this person stops full-time work. At or below current age means already retired. · minimum: 18 · maximum: 120 |
| `household.primary.life_expectancy_age` | number|null | ✓ | ● |  | Expected age at death for this person: the client's own estimate or a documented default from a public life table (sourc · minimum: 18 · maximum: 120 |
| `household.primary.earned_income.annual_gross` | number | ✓ |  |  | minimum: 0 |
| `household.primary.earned_income.real_growth_rate` | number | ✓ |  |  | Annual growth above inflation until retirement. · minimum: -0.5 · maximum: 1 |
| `household.primary.earned_income.self_employed` | boolean | ✓ |  |  |  |
| `household.primary.social_security.claim_age` | number | ✓ |  |  | minimum: 62 · maximum: 70 |
| `household.primary.social_security.annual_benefit_at_claim_age` | number | ✓ |  |  | minimum: 0 |
| `household.primary.social_security.benefit_at_full_retirement_age` | number|null | ✓ | ● |  | Annual benefit at full retirement age (basis for spousal and survivor benefits). · minimum: 0 |
| `household.primary.contributions.traditional_401k` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.roth_401k` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.after_tax_401k` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.traditional_ira` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.roth_ira` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.taxable_savings` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.employer_match` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.sep_or_solo_401k` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.simple_ira` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.hsa` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.education_529` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.nondeductible_ira` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.health_fsa` | number | ✓ |  |  | minimum: 0 |
| `household.primary.contributions.trump_account` | number | ✓ |  |  | minimum: 0 |
| `household.primary.new_investment_from_income.basis` | enum | ✓ |  | fixed_dollars, percent_of_earned_income | fixed_dollars: amount in today's dollars per year. percent_of_earned_income: amount is a share (0 to 1) of the person's  |
| `household.primary.new_investment_from_income.amount` | number|null | ✓ | ● |  | Null = asked but not answered (listed in unknown_fields). With the percent basis the value must not exceed 1 (validator) · minimum: 0 |
| `household.primary.tax_residency_status` | enum | ✓ |  | us_citizen, resident_alien, nonresident_alien, dual_status |  |
| `household.primary.employment_status` | enum | ✓ |  | employee, self_employed, business_owner, part_time, retired, unemployed |  |
| `household.primary.is_blind` | boolean | ✓ |  |  |  |
| `household.primary.can_be_claimed_as_dependent` | boolean | ✓ |  |  |  |
| `household.primary.has_valid_ssn` | boolean | ✓ |  |  | Has a valid taxpayer number for deductions and credits (the number is never collected). |
| `household.primary.covered_by_workplace_plan` | boolean | ✓ |  |  | Active participant in an employer retirement plan (traditional IRA deduction phase-out). |
| `household.primary.plan_features.allows_after_tax_contributions` | boolean|null | ✓ | ● |  | Plan accepts after-tax (non-Roth) employee contributions. |
| `household.primary.plan_features.accepts_incoming_rollovers` | boolean|null | ✓ | ● |  | Plan accepts rollovers from IRAs and other plans. |
| `household.primary.prior_year_fica_wages` | number|null | ✓ | ● |  | Prior-year wages subject to Social Security tax from the employer that sponsors the plan (mandatory Roth catch-up test). · minimum: 0 |
| `household.primary.separation_from_service_age` | number|null | ✓ | ● |  | Age at separation from the employer sponsoring a plan, if separated. · minimum: 18 · maximum: 120 |
| `household.primary.disabled_or_terminally_ill` | boolean | ✓ |  |  |  |
| `household.primary.military_status` | enum | ✓ |  | none, active_duty, veteran, military_retiree |  |
| `household.primary.five_percent_owner_of_employer` | boolean | ✓ |  |  |  |
| `household.primary.business_entity_type` | enum | ✓ | ● | sole_proprietor, partnership, s_corp, c_corp, other, None |  |
| `household.primary.qbi_eligible` | boolean|null | ✓ | ● |  |  |
| `household.primary.last_indirect_rollover_date` | string|null | ✓ | ● |  | Date of the last indirect IRA rollover (one per 12 months). · format: date |
| `household.primary.rmd_taken_this_year` | number|null | ✓ | ● |  | Required minimum distribution already taken this year. · minimum: 0 |
| `household.primary.health.coverage_before_medicare` | enum | ✓ |  | employer, aca_marketplace, cobra, retiree_plan, none, not_applicable |  |
| `household.primary.health.enrolled_in_medicare` | boolean | ✓ |  |  |  |
| `household.primary.health.hsa_eligible` | boolean | ✓ |  |  |  |
| `household.primary.health.ltc_insurance_policy` | boolean | ✓ |  |  |  |
| `household.primary.health.ltc_annual_premium` | number | ✓ |  |  | minimum: 0 |
| `household.primary.work_locality` | string|null | ✓ | ● |  | City or county where the person works, if it taxes income by work location; null = not asked or unknown. · maxLength: 80 |
| `household.primary.disabled_for_state_purposes` | boolean | ✓ |  |  | The person meets the state's own definition of disabled (for example permanently and totally disabled, or certified by t |
| `household.primary.service_connected_disability_rating` | number|null | ✓ | ● |  | A veteran's service-connected disability rating in percent; null = no rating or not a veteran. Used by the disabled-vete · minimum: 0 · maximum: 100 |
| `household.primary.aotc_years_claimed` | integer | ✓ |  |  | Tax years in which the American Opportunity Credit was already claimed for this student (the credit is limited to four t · minimum: 0 · maximum: 4 |
| `household.spouse` | object|null | ✓ | ● |  | Required for married_joint; must be null for single, head_of_household and qualifying_surviving_spouse; optional for mar |
| `household.dependents[].age` | integer | ✓ |  |  | minimum: 0 · maximum: 120 |
| `household.dependents[].relationship` | enum | ✓ |  | child, parent, other |  |
| `household.dependents[].annual_support_cost` | number | ✓ |  |  | minimum: 0 |
| `household.dependents[].supported_until_age` | number|null | ✓ | ● |  | The dependant's own age until which support continues; null = ongoing. · minimum: 0 · maximum: 120 |
| `household.dependents[].special_needs` | boolean | ✓ |  |  | Disability or special-needs dependant. |
| `household.dependents[].claimed_as_tax_dependent` | boolean | ✓ |  |  |  |
| `household.dependents[].months_lived_with_client` | integer | ✓ |  |  | minimum: 0 · maximum: 12 |
| `household.dependents[].full_time_student` | boolean | ✓ |  |  |  |
| `household.dependents[].own_gross_income` | number | ✓ |  |  | minimum: 0 |
| `household.dependents[].us_citizen_or_resident` | boolean | ✓ |  |  | Citizen or resident with a valid taxpayer number (the number itself is never collected). |
| `household.dependents[].custody_nights_per_year` | integer|null | ✓ | ● |  | minimum: 0 · maximum: 366 |
| `household.dependents[].aotc_years_claimed` | integer | ✓ |  |  | Tax years in which the American Opportunity Credit was already claimed for this student (the credit is limited to four t · minimum: 0 · maximum: 4 |
| `household.full_year_state_resident` | boolean | ✓ |  |  | Lived in the state of residence for the whole tax year. |
| `household.local_jurisdiction` | string|null | ✓ | ● |  | City, county or municipality of residence with a local income tax, or null. · maxLength: 80 |
| `household.school_district` | string|null | ✓ | ● |  | School district of residence in a state with school-district income taxes (OH, PA, IA), or null. · maxLength: 80 |
| `household.other_state_income_states[]` | enum | ✓ |  | AL, AK, AZ, AR, CA, CO, CT, DE, DC, FL, GA, HI, ID, IL, IN, IA, KS, KY, LA, ME, MD, MA,… | All 50 states plus DC are valid values. Which of them the tool actually supports is a separate configuration (the suppor |
| `household.planned_move` | null|object | ✓ | ● |  | Planned change of residence; null = none. |
| `household.spouse_death_year` | integer|null | ✓ | ● |  | Year the spouse died, if widowed (qualifying surviving spouse status lasts two years). · minimum: 1900 · maximum: 2200 |
| `household.mfs_facts` | null|object | ✓ | ● |  | Required when filing_status is married_separate; otherwise null. |
| `household.unmarried_partner` | boolean | ✓ |  |  | Lives with an unmarried partner (no joint filing, no spousal rollover). |
| `household.other_state_residence_facts[].state` | enum | ✓ |  | AL, AK, AZ, AR, CA, CO, CT, DE, DC, FL, GA, HI, ID, IL, IN, IA, KS, KY, LA, ME, MD, MA,… | All 50 states plus DC are valid values. Which of them the tool actually supports is a separate configuration (the suppor |
| `household.other_state_residence_facts[].days_in_state_this_year` | integer | ✓ |  |  | minimum: 0 · maximum: 366 |
| `household.other_state_residence_facts[].maintains_abode` | boolean | ✓ |  |  |  |

## retirement

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `retirement.withdrawal_start_age` | number | ✓ |  |  | Primary person's age when portfolio withdrawals start. · minimum: 18 · maximum: 120 |
| `retirement.withdrawal_rate` | number | ✓ |  |  | First-year withdrawal as a share of investable wealth at the start of withdrawals. · minimum: 0 · maximum: 1 |
| `retirement.income_need.annual_amount` | number | ✓ |  |  | minimum: 0 |
| `retirement.income_need.basis` | enum | ✓ |  | pre_tax, after_tax | Whether annual_amount is before or after income tax; withdrawals and need must be compared on the same basis. |
| `retirement.horizon_age` | number | ✓ |  |  | Plan-until age (primary person's age): the age until which the assets must last. Required from schema 0.5.0 (the client  · minimum: 18 · maximum: 120 |
| `retirement.checkpoint_ages[]` | number | ✓ |  |  | minimum: 18 · maximum: 120 |
| `retirement.spending_pattern` | enum | ✓ |  | constant_real, declining |  |
| `retirement.legacy_goal_amount` | number | ✓ |  |  | minimum: 0 |
| `retirement.other_income[].type` | enum | ✓ |  | pension, rental, business, annuity, part_time, interest, ordinary_dividends, qualified_… |  |
| `retirement.other_income[].owner` | enum | ✓ |  | primary, spouse, joint |  |
| `retirement.other_income[].annual_amount` | number | ✓ |  |  | minimum: 0 |
| `retirement.other_income[].start_age` | number | ✓ |  |  | Primary person's age when the stream starts. · minimum: 18 · maximum: 120 |
| `retirement.other_income[].end_age` | number|null | ✓ | ● |  | Primary person's age when it ends; null = lifelong. · minimum: 18 · maximum: 120 |
| `retirement.other_income[].inflation_indexed` | boolean | ✓ |  |  |  |
| `retirement.other_income[].taxable_fraction` | number|null | ✓ | ● |  | minimum: 0 · maximum: 1 |
| `retirement.other_income[].after_tax_basis` | number|null | ✓ | ● |  | minimum: 0 |
| `retirement.other_income[].source_state` | null | ✓ | ● |  |  |
| `retirement.other_income[].foreign_source_country` | string|null | ✓ | ● |  | maxLength: 60 |
| `retirement.other_income[].sponsor_type` | enum | ✓ | ● | private, federal, state_local_government, military, railroad, None | railroad = Railroad Retirement Board benefits (Tier II pension; Tier I is treated as Social Security). |
| `retirement.other_income[].material_participation` | boolean|null | ✓ | ● |  |  |
| `retirement.other_income[].personal_use_days` | integer|null | ✓ | ● |  | minimum: 0 · maximum: 366 |
| `retirement.other_income[].qualified` | boolean|null | ✓ | ● |  |  |
| `retirement.other_income[].state_exempt` | boolean|null | ✓ | ● |  |  |
| `retirement.other_income[].withholding` | number | ✓ |  |  | minimum: 0 |
| `retirement.health_costs.annual_before_medicare` | number | ✓ |  |  | minimum: 0 |
| `retirement.health_costs.annual_after_medicare` | number | ✓ |  |  | minimum: 0 |
| `retirement.legacy_importance` | enum | ✓ |  | none, nice_to_have, essential | How important leaving a legacy is to the client. |
| `retirement.pension_lump_sum_offered` | number|null | ✓ | ● |  | minimum: 0 |
| `retirement.survivor_spending_fraction` | number|null | ✓ | ● |  | Share of the couple's spending need that continues after one spouse dies. · minimum: 0 · maximum: 1 |
| `retirement.essential_spending_share` | number|null | ✓ | ● |  | Share of spending that is essential rather than discretionary. · minimum: 0 · maximum: 1 |

## tax_inputs

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `tax_inputs.deduction_method` | enum | ✓ |  | standard, itemized |  |
| `tax_inputs.itemized_amount` | number|null | ✓ | ● |  | Required when deduction_method is itemized; null otherwise. |
| `tax_inputs.capital_loss_carryover_short_term` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.capital_loss_carryover_long_term` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.itemized_components` | null|object | ✓ | ● |  |  |
| `tax_inputs.above_the_line_adjustments` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.magi_current_year_estimate` | number|null | ✓ | ● |  | minimum: 0 |
| `tax_inputs.magi_prior_year` | number|null | ✓ | ● |  | minimum: 0 |
| `tax_inputs.magi_two_years_ago` | number|null | ✓ | ● |  | minimum: 0 |
| `tax_inputs.tax_exempt_interest` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.prior_year_agi` | number|null | ✓ | ● |  | minimum: 0 |
| `tax_inputs.prior_year_total_tax` | number|null | ✓ | ● |  | minimum: 0 |
| `tax_inputs.expected_withholding` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.estimated_payments_made` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.suspended_passive_losses` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.nol_carryover` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.charitable_carryover` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.student_loan_interest_paid` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.education_expenses_paid` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.dependent_care_expenses` | number | ✓ |  |  | minimum: 0 |
| `tax_inputs.adoption_expenses` | number | ✓ |  |  | minimum: 0 |

## wealth

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `wealth.investable_wealth` | number | ✓ |  |  | minimum: 0 |
| `wealth.home_equity` | number | ✓ |  |  | minimum: 0 |
| `wealth.mortgage_balance` | number | ✓ |  |  | minimum: 0 |
| `wealth.other_debts` | number | ✓ |  |  | minimum: 0 |
| `wealth.other_assets` | number | ✓ |  |  | minimum: 0 |
| `wealth.home_value` | number | ✓ |  |  | minimum: 0 |
| `wealth.annual_property_tax` | number | ✓ |  |  | minimum: 0 |
| `wealth.mortgage_interest_rate` | number|null | ✓ | ● |  | minimum: 0 · maximum: 1 |
| `wealth.mortgage_payoff_year` | integer|null | ✓ | ● |  | minimum: 1900 · maximum: 2200 |
| `wealth.homestead_exemption_claimed` | boolean | ✓ |  |  |  |
| `wealth.plans_to_sell_home` | boolean | ✓ |  |  |  |
| `wealth.home_purchase_date` | string|null | ✓ | ● |  | Purchase date of the home; asked only if plans_to_sell_home. · format: date |
| `wealth.home_cost_basis` | number|null | ✓ | ● |  | Purchase price plus improvements; asked only if plans_to_sell_home. · minimum: 0 |
| `wealth.home_main_home_periods[].from` | string | ✓ |  |  | format: date |
| `wealth.home_main_home_periods[].to` | string|null | ✓ | ● |  | format: date |
| `wealth.home_exclusion_last_used` | string|null | ✓ | ● |  | Date a home-sale gain exclusion was last used, or null. · format: date |
| `wealth.other_debts_interest_rate` | number|null | ✓ | ● |  | minimum: 0 · maximum: 1 |
| `wealth.annual_rent_paid` | number|null | ✓ | ● |  | Rent paid in a year, today's dollars, by a client who does not own the home they live in (null = not a renter, or unknow · minimum: 0 |

## flags

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `flags.employer_stock` | boolean | ✓ |  |  |  |
| `flags.concentrated_position` | boolean | ✓ |  |  | Any single position over 20% of the portfolio under review. |
| `flags.expected_inheritance` | boolean | ✓ |  |  |  |
| `flags.dependent_care` | boolean | ✓ |  |  |  |
| `flags.widowed_or_divorced` | boolean | ✓ |  |  |  |
| `flags.health_driven_early_retirement` | boolean | ✓ |  |  |  |
| `flags.phased_retirement` | boolean | ✓ |  |  |  |
| `flags.planned_state_move` | boolean | ✓ |  |  |  |
| `flags.short_life_expectancy` | boolean | ✓ |  |  |  |
| `flags.business_sale_expected` | boolean | ✓ |  |  |  |
| `flags.equity_compensation` | boolean | ✓ |  |  |  |
| `flags.foreign_income_or_assets` | boolean | ✓ |  |  |  |

## estate_and_giving

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `estate_and_giving.has_will` | boolean | ✓ |  |  |  |
| `estate_and_giving.has_trust` | boolean | ✓ |  |  |  |
| `estate_and_giving.prior_taxable_gifts_total` | number | ✓ |  |  | minimum: 0 |
| `estate_and_giving.planned_annual_gifts` | number | ✓ |  |  | minimum: 0 |
| `estate_and_giving.beneficiary_relationship` | enum | ✓ |  | spouse, child, other_individual, estate, charity, trust, none_designated |  |
| `estate_and_giving.beneficiary_age` | number|null | ✓ | ● |  | minimum: 0 · maximum: 120 |
| `estate_and_giving.spouse_is_sole_beneficiary` | boolean | ✓ |  |  |  |
| `estate_and_giving.expected_inheritance` | null|object | ✓ | ● |  |  |
| `estate_and_giving.annual_charitable_giving` | number | ✓ |  |  | minimum: 0 |
| `estate_and_giving.qcd_or_daf_interest` | boolean | ✓ |  |  |  |
| `estate_and_giving.heirs_expected_marginal_rate` | number|null | ✓ | ● |  | Heirs' expected marginal tax rate (matters for Roth conversions and step-up). · minimum: 0 · maximum: 1 |

## derived

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `derived.risk_capacity` | enum | ✓ | ● | low, medium, high, None |  |
| `derived.funded_ratio` | number|null | ✓ | ● |  | Present value of guaranteed income plus sustainable withdrawals, divided by present value of the retirement income need, · minimum: 0 |
| `derived.funded_label` | enum | ✓ | ● | underfunded, on_target, well_funded, None |  |
| `derived.required_withdrawal_age` | integer|null | ✓ | ● |  | Age at which required minimum distributions start, from birth year (73 or 75). |
| `derived.marginal_federal_bracket` | number|null | ✓ | ● |  |  |
| `derived.capital_gains_rate` | number|null | ✓ | ● |  |  |
| `derived.niit_exposed` | boolean|null | ✓ | ● |  |  |
| `derived.state_marginal_rate` | number|null | ✓ | ● |  |  |
| `derived.risk_profile_conflict` | enum | ✓ | ● | none, willingness_above_capacity, capacity_above_willingness, None |  |

## liquidity

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `liquidity.needs[].amount` | number | ✓ |  |  | minimum: 0 |
| `liquidity.needs[].years_from_now` | number | ✓ |  |  | minimum: 0 · maximum: 100 |
| `liquidity.needs[].purpose` | enum | ✓ |  | home_repair, education, medical, home_purchase, family_support, business, other |  |
| `liquidity.emergency_reserve` | number | ✓ |  |  | minimum: 0 |
| `liquidity.max_lockup_years` | number|null | ✓ | ● |  | Longest the client accepts money being tied up (annuity surrender periods, lock-ups); null = no stated limit. · minimum: 0 · maximum: 100 |
| `liquidity.cash_available_for_taxes` | number | ✓ |  |  | minimum: 0 |

## generation

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `generation.tier` | enum | ✓ |  | realistic_pool, stress_pool, boundary_set, hand_specified |  |
| `generation.log_density` | number|null | ✓ | ● |  | Log-probability of the draw under the realistic generator (also computed for stress and boundary records, to show how un |
| `generation.density_percentile` | number|null | ✓ | ● |  | Percentile of log_density within the realistic pool; low = unusual. · minimum: 0 · maximum: 100 |
| `generation.passes_realism_checklist` | boolean|null | ✓ | ● |  |  |
| `generation.coverage_cell` | string|null | ✓ | ● |  | Binned levels used by the coverage selection, e.g. 'age55-64|joint|wealth500k-1m'. |

## provenance

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `provenance[].field` | string | ✓ |  |  | JSON pointer to the field, e.g. /retirement/withdrawal_rate |
| `provenance[].source_type` | enum | ✓ |  | client_input, lpl_reported, lpl_rule, research_benchmark, derived, public_proxy, team_a… |  |
| `provenance[].source` | string | ✓ |  |  | Document, dataset, table and year; or 'team assumption'. |
| `provenance[].note` | string | ✓ |  |  |  |
| `provenance[].confidence` | enum | ✓ |  | high, medium, low |  |

## profile

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `profile.investment_experience` | enum | ✓ |  | beginner, intermediate, advanced |  |
| `profile.investment_objectives[]` | enum | ✓ |  | income, growth, capital_preservation, tax_efficiency, liquidity, legacy, low_cost |  |
| `profile.exclusions[]` | string | ✓ |  |  | minLength: 1 · maxLength: 60 |
| `profile.guaranteed_income_preference` | enum | ✓ |  | none, some, strong |  |
| `profile.client_inflation_rate` | number|null | ✓ | ● |  | Client's own yearly inflation rate for a what-if run, as a decimal. Null = no client scenario (only the baseline run); i · minimum: -0.5 · maximum: 1 |

## life_events

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `life_events[].type` | enum | ✓ |  | move_state, move_abroad, marriage, divorce, spouse_death, business_sale, home_sale, inh… |  |
| `life_events[].year` | integer | ✓ |  |  | minimum: 1900 · maximum: 2200 |
| `life_events[].amount` | number|null | ✓ | ● |  | minimum: 0 |

## transition_preferences

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `transition_preferences.max_wait_days` | integer|null | ✓ | ● |  | minimum: 0 · maximum: 3650 |
| `transition_preferences.allow_next_year_realization` | boolean | ✓ |  |  |  |
| `transition_preferences.max_tax_this_year` | number|null | ✓ | ● |  | minimum: 0 |

## risk

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `risk.change_vs_current` | enum | ✓ |  | less, same, more | Does the client want less, the same or more risk than the current investment (CI) they hold? Replaces the five-level ris |
| `risk.max_tolerable_loss` | number | ✓ |  |  | Largest peak-to-trough fall in the portfolio the client says they can accept (0.25 = 25%). Required from 0.6.0; no defau · maximum: 1 |

## schema_version

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `schema_version` | any | ✓ |  |  |  |

## persona_id

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `persona_id` | string | ✓ |  |  | pattern: ^[A-Za-z0-9_-]{1,40}$ |

## label

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `label` | string | ✓ |  |  | Short human label, e.g. 'Near-retiree couple, large IRA'. Not a name. · minLength: 1 · maxLength: 120 |

## origin

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `origin` | enum | ✓ |  | realistic, curated, stress, boundary | realistic = a member of the realistic pool; curated = a realistic-pool member picked for the showcase coverage set; stre |

## seed

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `seed` | integer|null | ✓ | ● |  | Random seed that produced the record; null for hand-specified records (e.g. the PS reference scenario). |

## valuation_date

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `valuation_date` | string | ✓ |  |  | Date at which ages and balances are stated. · format: date |

## tax_year

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `tax_year` | integer | ✓ |  |  | minimum: 2020 · maximum: 2100 |

## unknown_fields

| Field | Type | req | null? | Values | Notes |
|---|---|:--:|:--:|---|---|
| `unknown_fields[]` | string | ✓ |  |  | maxLength: 200 |
