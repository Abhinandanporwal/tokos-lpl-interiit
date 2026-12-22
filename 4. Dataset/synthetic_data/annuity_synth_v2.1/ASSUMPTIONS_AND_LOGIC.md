# Synthetic annuity and longevity data: assumptions and logic

Version 2.0, 29 Nov 2026. Read with `config/assumptions.json` and `config/catalogue.json`. Each section below matches the `_section` id in those files.

## What "synthetic" means here, and what is NOT hardcoded

The package is **logic plus stated assumptions**, not a frozen set of numbers.

- **No record, client, date or product is built into the code.** Every function takes the client's ages, flags and dates, any valuation date covered by the data, and any contract's terms.
- **Every number is a named assumption** in `config/assumptions.json`, with its reason and the public figure it was set against. Structural choices (product shapes, proxy funds, data locations, record field names) are in `config/catalogue.json`. Changing one value changes every result. No code edit is needed.
- **Market inputs come from the team's data on the date asked:** Treasury nominal and real curves, the S&P 500 level, the S&P dividend yield (from SPY distributions), the fixed-annuity rate table, and fund expense ratios.
- **`reference_tables/` holds printed outputs** of the functions for one date (the latest curve in the data), plus monthly histories. They're a convenience. `python -m annuity_synth tables --date D` rebuilds them for any other date. Engines should call the functions rather than read the tables.
- **Validation checks properties, not expected numbers.** Examples: payout rises with age; a deeper buffer buys a lower cap; credits respect their floor and cap. The checks run on the dates, records and clients found in the data (`VALIDATION_REPORT.md`).
- **The client's own contract term always wins.** A synthetic value only fills a term the record lacks, and is labelled `synthetic default` with a flag.

Inputs are labelled three ways:
- **DATA:** our own tables.
- **MODEL:** standard actuarial and option-pricing maths, in `annuity_synth/maths.py`.
- **ASSUMPTION:** a parameter in the config.

Every public anchor was CHECKED against its published source on 30 Nov 2026 (v2.1). Status:

| Anchor | Value used | Status | Source |
|---|---|---|---|
| Period life expectancy at 65 / 85 | men 18.09 / 6.00, women 20.70 / 7.05 | **verified, values corrected** (v2.0 had 18.2 / 20.8 / 6.0 / 7.0) | [SSA 2019 period life table](https://www.ssa.gov/oact/STATS/table4c6_2019_TR2022.html) |
| Annuitant life expectancy at 65 | men 21.0, women 23.2 | **cross-checked**: above SOA Pri-2012 retirees (19.7 / 22.4 in 2019), as an annuity-buying group should be | [SOA Pri-2012 report](https://www.soa.org/globalassets/assets/files/resources/experience-studies/2019/pri-2012-mortality-tables-report.pdf) |
| Mortality improvement | 0.8% a year to 85, to 0 at 100 | **in range**: SSA intermediate about 0.7-0.8%, SOA MP about 1% | [SSA 2025 long-range demographic assumptions](https://www.ssa.gov/OACT/TR/2025/2025_Long-Range_Demographic_Assumptions.pdf) |
| Nonforfeiture minimum | 87.5% of premium at 5-yr CMT - 1.25%, floor 0.15%, cap 3% | **verified** (floor 0.15% since the 2020 amendment) | [NAIC Model 805](https://content.naic.org/sites/default/files/model-law-805.pdf), [KRS 304.15-365](https://apps.legislature.ky.gov/law/statutes/statute.aspx?id=57340) |
| VA M&E (B share) | 1.25% (was 1.15%), administration 0.15% | **verified, value corrected** | [SEC investor bulletin: variable annuities](https://www.sec.gov/investor/alerts/ib_var_annuities.pdf) |
| GLWB and FIA/RILA terms | solved from market data (option budget) or the three real VAs in the asset data | **data-based**, not an outside anchor | `asset_data/10_Annuities/facts.csv` |

## A0. Why these gaps, and only these

On 29 Nov the project lead decided:
- **in scope:** synthetic data for all annuity gaps, plus the longevity problem (persona 0.10.0-0.12.0 removed the plan-until age and life expectancy, and there was no mortality table);
- **out of scope:** tax, municipal data, absent asset classes and costs.

A gap was filled only if it is absent from the five data packages **and** a significant engine path reads it. The engine paths each gap blocks are in `ENGINE_FIX_PLAN`.

## A1. Mortality (`mortality.py`)

**Method.**
- Gompertz-Makeham hazard μ(x) = A + B·e^{θx}. For each basis and sex, B and θ are solved so the table reproduces the stated life expectancy at 65 **and** at 85.
- Two bases:
  - **population** (everyone);
  - **annuitant** (people who buy annuities, and wealthier households, who live about 3 years longer at 65).
- Unisex = survivor-weighted mix of male and female.
- Improvement = 0.8% a year to 85, falling to 0 at 100, applied by calendar year. Cohort figures therefore move with the date; the base year is the year of the latest market data.
- Health: the persona flags named in the config multiply the hazard (`short_life_expectancy` ×2.5, band 2.0-3.0; `health_driven_early_retirement` ×1.5, band 1.25-1.75).

**Why.**
- *Two targets:* 65 sets the level; 85 sets the old-age slope that drives annuity value and the tail of the horizon.
- *Parametric:* two stated numbers per sex can be defended. The table can be swapped for a published one without any engine change.
- *Unisex default:* the persona has no sex field, and unisex is the legal basis for employer-plan annuities. If a `sex` field is ever added, the persona field map already reads it.

**Limits.**
- About ±1 year at 65 if the anchors hold.
- Above 100, the 0.5 cap on q(x) is a modelling choice.

## A2. Planning horizon, checkpoints, lifetime success (`longevity.py`)

**The problem.** Personas no longer say how long the money must last, and `checkpoint_ages` is empty. In the latest versions:
- the optimiser uses a fixed 100;
- the retirement engine runs to a fixed 100;
- the comparison engine runs to a fixed 95;
- the optimiser's checkpoints are a fixed [60, 70, 80, 90].

None of them weights an age by the chance of being alive.

**Logic.** For any household:
- S(t) = P(at least one member alive t years from the valuation date). Couples are treated as two independent lives. Health flags apply to the primary.
- **Horizon** = the first primary age at which S falls to 10% (bands 25% and 5%), capped at 105.
- **Checkpoints** = every 5 years from 75 up to the horizon, plus the horizon. A record's own `checkpoint_ages` win.
- **Lifetime success** = Σ_t P(last death in year t) × (share of simulated paths still funded at t). It takes the engine's own depletion ages per path.

**Why 10%.** The plan must still work unless the household is among the luckiest 10% for longevity. 25% leaves 1 in 4 households outliving the plan; 5% costs most clients too much. The bands make the sensitivity visible.

**What it gives.** On the latest data:
- one person: about 100 at almost any current age (a Gompertz property);
- couples: 102-105.

Use the survival-weighted success as the headline figure. Use the horizon and checkpoints as the reporting ages.

## A3. Income annuities (`income.py`)

**Logic.**
- Payout rate = (1 − premium load) / annuity factor.
- The factor uses monthly payments in arrears, annuitant cohort survival from the purchase year, and discounting on the **Treasury curve of the pricing date** plus an insurer spread.
- Options: life only, life with N years certain, period certain, joint and survivor at any %, deferral (DIA/QLAC) with or without return-of-premium death benefit, fixed COLA, or CPI-linked (priced on the TIPS real curve).
- A held income stream is valued at the base spread with no load: what it is worth to its owner.

**Assumptions.**
- Spread 0.75% (band 0.35%-1.15%): credit assets earn about 1.0-1.5% over Treasuries, less defaults and costs.
- Load 3.5% (band 2.0%-5.0%): premium tax, commission and issue cost.

Neither is tuned to a quote. Plausibility bounds at 65 are used only as a review check.

**Limits.**
- Long deferrals (15+ years) are the least certain values. Use the low band for any decision that leans on a DIA.
- CPI-linked SPIAs are now scarce in the market; that option is a pricing reference.

## A4. Variable annuities (`variable.py`)

**Logic.**
- Subaccount categories map to index-fund blends that have prices in the asset data.
- Net contract return = proxy total return + proxy expense ratio (fund prices are already net of it) − subaccount fee − M&E − administrative charge − riders.
- When the allocation is unknown: balanced 60/40 as base, with bands 40/60 and 80/20.
- A stated fee layer in the CI's `annual_charges` wins over the share-class default.

**Anchors (DATA).** The fee layers sit within our three real VAs:
- Nationwide: 0.90% M&E, 0.80% funds, 1.30% GLWB.
- Pacific Life: 1.00%, 0.71%, rider 0.80%.
- Fidelity: 0.25% / 0.10%.

The B-share schedule is New York Life Premier's own schedule.

## A5. Guaranteed lifetime withdrawal (`glwb.py`)

**Logic.**
- Withdrawal rate by age at first withdrawal (single; joint 0.5% lower). The contract's own `payout_rate_by_age` wins.
- Benefit base: simple roll-up until the first withdrawal or the roll-up years, ratcheted to the account value.
- Value of the guarantee = PV of lifetime withdrawals.
- **Value forfeited on surrender** = max(0, PV − account value), with a ±0.75% rate band.

**Anchor (DATA).** The variable roll-up (5% simple for 10 years) is the term of both real GLWB products. Rate levels sit at the conservative end of recent offers.

## A6. Indexed and RILA (`indexed.py`)

**Logic.** Caps, participation rates and spreads are **solved on each date** from what the insurer's option budget buys:
- The insurer earns Treasury (surrender-period tenor) + 1% on its assets and keeps a margin of min(2%, 40% of that yield).
- The rest buys S&P 500 options, priced with Black-Scholes on our own data:
  - Treasury rate of the option term;
  - implied volatility = trailing one-year realised + 2 points, bounded 12%-40%;
  - dividend yield from SPY.
- A premium bonus cuts the budget by bonus / surrender years.
- RILA buffer and floor payoffs are replicated with options; 6-year terms use 6-year options. When the budget buys more than an uncapped call, the term is stated as uncapped with participation above 100%.
- `credited_return()` applies the terms to the actual index move over the term. This gives a history for any start month.

**What it gives.**
- 1-year FIA S&P cap: 8.2% on the latest date, 2.0% on the lowest-rate date.
- Over all completed terms, every credit respects its floor and cap (validation).

**Limits.**
- Trailing volatility lags a crash, so RILA caps for about 12 months after one are too high.
- Real spread strategies sit on volatility-controlled indices that are not in the data.
- One index stands in for every crediting index.

## A7. Fixed annuities and MVA (`fixed.py`)

- **New-money spread (DATA):** median catalogue rate minus the Treasury par yield of the same term on the catalogue's as-of date. New-money rate on any date = Treasury of the date + that spread.
- **Renewal:** max(guaranteed minimum, new-money 3-year rate − 0.50%), band 0.25%-1.00%.
- **MVA:** ((1+i)/(1+j+k))^n − 1. i = Treasury at issue for the guarantee, j = Treasury now for the remaining years, k = 0.25%. A positive MVA is limited to the surrender charge. It works for any contract with an issue date, because both rates come from our curve history.
- **Nonforfeiture minimum:** 87.5% of premium at the 5-year Treasury − 1.25%, bounded.

## A8. Missing terms and defaults (`contracts.py`)

`complete_contract(account, holding, valuation_date, persona)` reads any CI annuity and returns every term, each with its source:
- surrenderability, contract year and surrender rate (favours / base / against), free withdrawal, MVA, bonus recapture;
- the return model by type: VA blend and fees; FIA/RILA terms (client's own, else the default strategy solved on the date); fixed crediting (client's own, else the renewal rule after the guarantee);
- the value of an income stream, or an estimate of its income;
- the GLWB value and forfeit.

Rules for the defaults:
- Default schedules (catalogue `exit_schedules`) lean against the transition, with a 0% favours band, the team's rule.
- `kind: none` on a deferred annuity is priced with the type's default **and flagged**, because the schema cannot tell "no charge" from "unknown".
- Bonus recapture vests linearly over the surrender period.

## A9. Validation (`validate.py`, `VALIDATION_REPORT.md`)

Properties checked:
- mortality reproduces its targets, rises with age, and the unisex table lies between the sexes;
- every persona record found gets an ordered horizon;
- payouts rise with age, female < unisex < male, guarantees and COLAs lower the payout, joint < single, deferral raises the payout;
- caps stay within bounds and fall as protection deepens; bonuses cost cap; payouts and caps are higher at high rates;
- credits obey their rules in every month;
- the MVA has the right sign on random contracts;
- every VA proxy has prices and an expense ratio;
- every test case applied to every eligible client passes main's CI schema and rules.

Dates tested are chosen from the data: earliest, latest, and the lowest and highest 10-year yield.

## Open owner decisions (needed before some engines can use this)

1. The CI schema forces `indexed_terms.return_modelled_from_data = false`. Allow a `return_basis` value such as `synthetic_index_model`.
2. Keep unisex as the default sex, or add an optional persona `sex` field.
3. Confirm the planning threshold: 10%, with 25% and 5% bands.
4. Confirm that `kind: none` on any deferred annuity is priced at its type's default (the optimiser V11 already does this, with fixed-MVA rates, for every type).
