# PLAN: retirement projection engine (full version)

Last updated 16 Nov 2026. **Build stages 1 to 5 exist and are tested** (package `retirement/`, see `README.md` and `ASSUMPTIONS.md` part C12); stages 6 to 9 are not built. The short version is `PLAN_SHORT.md`. Every assumption has an ID in `ASSUMPTIONS.md` (RE-n decided or recommended, O-n open); if the two files disagree, `ASSUMPTIONS.md` wins.

## 1. What the engine is

It takes one client (persona) and one portfolio and shows, year by year, what happens to the money from today up to a last age set by the caller: growth, contributions, withdrawals, taxes, costs, and how likely the money is to last to each age. (Persona schema 0.12.0 no longer holds a plan-until age; see section 11.)

- **Independent** (RE-7): one entry point that any other engine calls. The comparison engine calls it once for the current portfolio and once for each proposed portfolio.
- **It reports facts, not verdicts** (RE-19). It never says which portfolio is better.

```
project(persona, portfolio, price_model, withdrawal_plan, tax, settings) -> result
```

| Input | What it is | Where it comes from |
|---|---|---|
| `persona` | one record, persona schema 0.12.0 | `inputs/PERSONAS_FINAL`, or `test_cases/*/persona.json` |
| `portfolio` | any CI-shaped record, schema 0.1.0: the current investment or a post-transition portfolio | the caller, or `test_cases/*/ci.json` |
| `price_model` | a model for simulating future prices (example: Monte Carlo, the baseline, RE-6) | built here, section 5 |
| `withdrawal_plan` | when to withdraw, how much, from what; static (RE-27) | built here, section 4 |
| `tax` | one year's income facts in, that year's tax out, always 2026 law (RE-1) | the tax engine in `tax_engine/` through an adapter that sends yearly facts (RE-68); a simple stand-in for the early build stages (RE-17) |
| `settings` | seed, number of paths, inflation case | the caller |

## 2. Architecture

```
 persona + portfolio
        |
   [1 Inputs] -- validate; name every missing field
        |
   [2 State]  -- household, accounts, lots, excluded-wealth pool
        |
        |        +-- [3 Price model]      pluggable
        v        +-- [4 Withdrawal plan]  pluggable, static
   [6 Year loop]-+-- [5 Tax]              pluggable
        |        +-- forced rules, contributions, fees, life events
        v
   [7 Outputs] -- path per year, summary, flags, assumptions used
```

| # | Part | What it does |
|---|---|---|
| 1 | Inputs | Validates both records against their schemas and the CI cross-field rules. A required field that is null either has a documented backend assumption or the run stops with `needs_input` and the field's path. Unknown is never zero. |
| 2 | State | One snapshot per year, never edited in place: each person's age, alive or not, working or retired; filing status; state; every account with holdings and cost basis; the excluded-wealth pool; carried tax facts (loss carryovers, prior-year balances). |
| 3 | Price model | Section 5. |
| 4 | Withdrawal plan | Section 4. |
| 5 | Tax | An interface. The engine builds the year's facts (wages, interest, dividends by character, realised gains by term, IRA and annuity income, Social Security, excluded-wealth withdrawals as ordinary income) and receives federal and state tax. "Cannot compute" stops that path with the reason; it is never read as zero. |
| 6 | Year loop | Section 3. |
| 7 | Outputs | Section 6. |

Account scopes: `in_scope` and `held_away` accounts are projected and drawn; `restricted` accounts (529, ABLE, UTMA, inherited IRA, equity compensation) are carried and reported but never spent (RE-26).

## 3. Workflow: what happens in one year

Two phases share one loop. 37 of the 54 personas are still working on the valuation date (RE-25), so the working phase is required.

| Step | Working years | Retirement years |
|---|---|---|
| 1 Dated facts | retirement (from `retirement_age`); a one-off need from `liquidity.needs` is withdrawn in its year (RE-50) | Social Security start (from `claim_age`); one-off needs. The `life_events` list is ignored for now (RE-51) and the amount never changes on a spouse's death (RE-49) |
| 2 Money in | contributions from the persona's `contributions.*` fields and employer match, into the matching account types | Social Security, pensions, annuity payments, required distributions |
| 3 Target | none | the year's withdrawal amount (section 4) |
| 4 Withdraw | none (a required distribution due while still working is taken, taxed and reinvested, RE-47) | required distributions and portfolio annuity payments count toward the amount; the rest is drawn in the fixed pool order; Social Security and pensions come on top (RE-37); a required distribution above the amount pays its own tax and is reinvested in the taxable account (RE-46) |
| 5 Markets | the price model is applied to every holding and to the excluded pool | same |
| 6 Costs | advisory fee, plan fee, trading costs | same |
| 7 Tax | computed and paid (O-10) | same |
| 8 Record | one row | one row |

Withdrawals happen at the start of the year (RE-73). Rebalancing is an optional monthly step, off by default (RE-30, RE-141 to RE-152, `REBALANCING_PLAN.md`).

## 4. The withdrawal plan

**It is static (RE-27, user decision).** The whole plan is fixed on day one from the persona and the portfolio. It never reacts to prices: no "sell when an asset falls 5%", no market timing, no judgement about which holding looks better. The engine's job is to show what this fixed plan produces under many market paths, including whether the money lasts.

### 4.1 How much
- First withdrawal year (`retirement.withdrawal_start_age`): `withdrawal_rate` times total wealth (portfolio plus excluded wealth) in that year (RE-2, RE-21).
- Every later year: **the same amount in 2026 dollars** (RE-13). In the dollars of that future year it rises with inflation, so buying power is kept. This is what "inflation-adjusted withdrawals" means, and it is the persona's `spending_pattern: constant_real`. With `declining`, the amount shrinks by a stated rule (O-15).
- The amount is **after tax** (RE-84, 16 Nov): the engine finds the gross withdrawal whose own tax leaves exactly the amount; both figures are shown.
- The rate is not re-applied to the balance each year: that would make income swing with markets, which is a reaction to prices.

Whether this makes the money last is not assumed. It is the engine's main output: for each age, the share of market paths in which money is still left, and the depletion age on each path.

### 4.2 From what (fixed order)
Full design, exceptions and the plans tested: `WITHDRAWAL_PLAN.md`.
1. **Money that must leave the portfolio counts first** toward the amount: required distributions and payments from an annuity held in the portfolio. **Social Security, pensions and other outside income come on top of the amount; they do not reduce it (RE-37, corrected 15 Nov).**
2. **The rest** is drawn from the pools in this order (RE-40): excluded wealth, taxable accounts, a non-qualified annuity with no scheduled income, tax-deferred accounts, Roth accounts.
3. Never drawn: an annuity with a scheduled income, a health savings account, restricted accounts (RE-41, RE-42, RE-26).
4. Before age 59 and a half the penalised pools move to the end of the order (RE-43).
5. A holding still inside its surrender-charge period is drawn last within its pool (RE-29).
6. If every pool is empty: shortfall for the year, depletion age recorded.
7. A second static plan, drawing in proportion from every pool, is built for comparison (RE-48).

### 4.3 Which holding and which lot (RE-28)
- Inside a pool, each holding is sold in proportion to its value. No view is taken on which holding is better.
- Inside a holding, the oldest lot is sold first (the tax engine supports first-in-first-out only).

### 4.4 What the plan may respond to
Only dated facts and law, never market levels: a person's age (required distributions, the 59 and a half rule, Social Security and annuity start), a contract date (end of a surrender period), a life event in the persona, and a pool being empty.

### 4.5 Other static plans that can be added later
Same interface, different fixed rules: proportional draw from all pools; a different pool order; a fixed dollar amount from `income_need`. Each is a plan the comparison engine may test. None is built first.

## 5. The price model ("model for simulating future prices")

The engine asks one question: for path p and year t, what did each holding do? The answer per holding is a price change, an income amount split by tax character (interest, ordinary dividend, qualified dividend, capital-gain distribution), and that year's inflation. The engine does not know how the answer was produced.

| Candidate | Idea | Role |
|---|---|---|
| Fixed rates | one path | hand-checkable tests |
| Monte Carlo | random yearly returns from a table of average, volatility and correlation per asset class | **baseline** (RE-6) |
| History reshuffling | draws blocks of the real 2016 to 2026 months | candidate |
| Regime switching | calm and crisis states | candidate |
| Fat tails | crashes more frequent than a bell curve | candidate |
| Linked inflation | inflation simulated together with returns | candidate |
| Stress scenarios | hand-built paths, for example a crash in the first retirement year | alongside any model |

Rules for every model: yearly steps and the 14 `exposure_class` groups (RE-15); fund returns from history are already net of the expense ratio (RE-20); an indexed annuity uses its client-stated terms and is flagged "return not modelled from data"; a fixed annuity grows at its contract crediting rate; the cash class also drives the excluded-wealth pool (RE-4, O-2).

### 5.1 What the model needs, and what our own data can supply (no web, RE-31)

| Need | In our data | Gap |
|---|---|---|
| Volatility and correlations per class | daily prices 2016-11-10 to 2026-11-10 for 775 products | none for a first version |
| Inflation, base case | market-implied 10-year rate 2.23% on 2026-11-06 (`04_TIPS/series.csv`, `breakeven_inflation:T10YIE_pct`); 30-year implied 2.19% (30-year Treasury 5.26% less 30-year inflation-protected 3.07%, same date) | superseded: the team's Path A is used (RE-100); these are market evidence, see `INFLATION_REVIEW.md` |
| Inflation, low and high | CPI yearly averages 1913 to 2024: 3.16% a year over the whole period, 2.52% since 1995; ten-year windows: middle 2.76%, lowest tenth -1.59%, highest tenth 6.15% | a decision on the two cases (O-5) |
| Average return, US shares | 6.92% a year above inflation, 1871-01 to 2023-09 (Shiller file in `other_tables/01_Equities_and_indices/index_series/shiller_long_run/`) | a decision to use it (O-7) |
| Average return, bonds | 2.44% a year above inflation, same file and period; today's 10-year inflation-protected yield 2.63% | a decision between the two (O-7) |
| Average return, cash and bills | today's 3-month Treasury 4.19% (2026-11-06) | a decision on its long-run level (O-7) |
| Average return, the other classes (international shares, growth shares, small and mid shares, listed real estate, gold and commodities, crypto, single stocks) | only the 2016 to 2026 window | **no long-run evidence in our data: needs a rule or numbers from the team (O-7)** |

All figures above were computed from the project files on 15 Nov 2026.

### 5.2 Decided since (15 Nov, fourth round)
- **Inflation (RE-100, 16 Nov):** the team's Path A from the main branch: 3.93% settling to 2.40%, 74 years, one line. It enters as a replaceable input (`config/inflation.json`), never as a number in the code. It replaced my temporary constants (RE-33, RE-34). Method, my check and limits: `INFLATION_REVIEW.md`.
- **Short-history classes use proxies (RE-35):** each class takes its long-run average return from a labelled stand-in; volatility and co-movement still come from our own prices. My proposed stand-ins are RE-36 (not confirmed). Gold and commodities and crypto have no stand-in in our data (O-16).

## 6. Outputs (fixed schema, the same for every persona and portfolio)
- **Path:** one row per path and year: ages, balances by tax bucket and excluded pool, contributions, forced income, withdrawals by source, taxes (federal, state), costs, shortfall.
- **Summary across paths:** ending wealth, depletion age, shortfall years, total tax and cost, values at `retirement.checkpoint_ages` (an empty list means none preset), each as a spread across paths.
- **Checks:** whether the withdrawal covers `income_need` (RE-11); remaining wealth against `legacy_goal_amount`.
- **Always attached:** every assumption ID used, every flag ("assumed", "return not modelled from data", tax-engine notes), the seed, the input hashes.

## 7. Rules that make comparisons fair
1. The current and every proposed portfolio run on the same simulated paths (RE-16).
2. No forecast is typed into a portfolio: returns come only from the price model's table, keyed by exposure class.
3. An identical portfolio with a higher fee must come out worse (sanity invariant from the CI document).

## 8. Files

### 8.1 What exists now
| Path | What it is |
|---|---|
| `PLAN.md` | this file |
| `PLAN_SHORT.md` | one-page version |
| `WITHDRAWAL_PLAN.md` | the withdrawal plan in full: rules, exceptions, plans tested, limitations, questions |
| `PRICE_MODEL_SPEC.md` | **what price modelling must do, exact input and output formats (from the code), data needed, what to search for** |
| `PRICE_MODEL.md` | the framework for simulating future prices: layers, slots for research methods, checks, distinctive ideas |
| `README.md`, `LATENCY.md`, `TAX_ENGINE_CHECK.md` | how to run; measured speed; what the tax engine accepts on all 54 personas |
| `retirement/`, `tests/`, `config/`, `tools/` | the engine, its 26 tests, its settings, the measuring script |
| `PRICE_MODEL_BASELINE.md` | the baseline Monte Carlo: recipe, what our data says, how each decision changes the output |
| `INTERFACES.md` | the contracts between the parts: the public call, the scenario set, the withdrawal plan, tax, the result |
| `WITHDRAWAL_PLAN_EXPLAINED.md` | a reading guide to the withdrawal plan: why and how for each decision, what matters most, terms |
| `ASSUMPTIONS.md` | every decision, recommendation, open question and limitation |
| `test_cases/` | seven hand-made persona plus portfolio pairs, editable by hand; `test_cases/README.md` explains each |
| `inputs/PERSONAS_FINAL/` | persona schema 0.12.0 (merged from the main branch, 15 Nov), 54 synthetic personas, `PARAMETERS.md` |
| `inputs/CI_FINAL/` | portfolio schema 0.1.0, its validator (`validators/rules.py`) and tests; no portfolio records |
| `inputs/ASSET_DATA_V2/` | prices, distributions, rate and inflation series, 2016 to 2026; the Shiller long-run file |
| `inputs/COSTS_V2/` | advisory, trading and product costs |
| `inputs/TAX_DATA_FINAL/` | the 2026 tax table (`tax/ENGINE/current_values.csv`) |
| `tax_engine/` | the tax engine from branch `tax_person2` (commit b897b4f), read-only, with its own data inside; it runs here. It reads persona 0.9.0, so it is called with yearly facts, not with our persona records (section 11). `tax_engine/SOURCE.txt` says where it came from |
| `RESEARCH_PAPERS_REPORT.md` | a report on the three papers in `research_papers/`: uses, worth, assumptions, limits, combinations. Nothing chosen |
| `research_papers/` | the three PDFs supplied by the user |

### 8.2 What will be created when building starts (proposed)
```
retirement/            the engine package
  inputs.py  state.py  year_loop.py  outputs.py
  price_models/        one file per model
  withdrawal/          one file per static plan
  tax_real.py          the adapter to the real tax engine; persona_converter.py is temporary
tests/                 hand-worked cases
```
All paths relative to the project folder (RE-10).

## 9. Build order (each stage ends with a hand-checked test)
| Stage | Deliverable | Proof |
|---|---|---|
| 1 | Inputs and state from the three test cases | each loads, or names its missing fields |
| 2 | Year loop with the fixed-rate price model and the real tax engine | zero return, zero inflation, tax switched off: closed-form answer by hand |
| 3 | Working years: contributions and growth | test case 2 worked by hand to retirement |
| 4 | Static withdrawal plan and forced rules | depletion age by hand for test case 1 |
| 5 | Excluded-wealth pool | hand case with RE-4 and RE-5 |
| 6 | Baseline Monte Carlo price model | same seed gives the same result; the fee invariant holds |
| 7 | Outputs schema | one file validates for all cases |
| 8 | Real tax engine through the adapter | **built 16 Nov**: tested against the tax engine's published example and a hand-worked year; coverage and speed measured (`TAX_ENGINE_CHECK.md`, `LATENCY.md`) |
| 9 | Further price models, stress scenarios | after the baseline |

## 10. Limitations and open decisions
Limitations: `ASSUMPTIONS.md` section E. Open decisions: section D. Nothing blocks stages 1 to 5 of the build: the required-distribution factors for ages 72 to 120 are now in the tax data (O-19 closed, 15 Nov). Stage 6 (the baseline price model) needs RE-36 confirmed and O-16 answered; its specification, with input and output formats and what to search for, is `PRICE_MODEL_SPEC.md`.

## 11. Changes from the main-branch merge and the new tax engine (15 Nov 2026, late)

| Change | What it means for the plan | ID |
|---|---|---|
| Persona schema 0.12.0 removed `retirement.horizon_age` (the plan-until age), each person's `life_expectancy_age`, and `derived.funded_ratio` and `funded_label` | The engine no longer runs "to the plan-until age". It runs to a last age set by the caller and reports, for every age on the way, the share of paths with money left. The persona README says this is the intended design. Resolved 16 Nov: the last age is 100 and changeable (RE-72) | RE-67, O-29 |
| The tax table grew from 19,498 to 34,313 rows | Required-distribution factors for ages 72 to 120 are in `inputs/`, with the joint table for a much younger spouse | O-19 closed |
| `tax_engine/` is now the `tax_person2` engine and runs here | The real engine can be attached earlier than planned. It rejects persona 0.12.0 records on its persona path (it requires the three removed fields; tested 15 Nov), so the adapter uses its entry points that take yearly facts (built 16 Nov) | RE-68, RE-86 |
| The three test cases were regenerated on persona 0.12.0 | They pass the CI schema, the CI rules and the persona schema | RE-32 |

## 12. Build status (16 Nov 2026)

| Stage | Status | Where |
|---|---|---|
| 1 Inputs and state | built | `retirement/engine.py` (`validate`, `missing_inputs`, `build_state`) |
| 2 Year loop, fixed-rate path, real tax | built | `retirement/engine.py` (`_run_path`), `retirement/price_models.py`, `retirement/tax_real.py` |
| 3 Working years | built | contributions and wages in `_run_path` |
| 4 Static withdrawal plan and forced rules | built | `_withdrawal_groups`, `_draw`, `_take_from_account`; required distributions from `retirement/taxdata.py` |
| 5 Excluded-wealth pool | built | in `_draw` and the market step |
| 6 Baseline Monte Carlo | not built | waits for RE-36 and O-16 |
| 7 Output format | built in first form | the dict returned by `project()`; not yet a published schema file |
| 8 Real tax engine through an adapter | built | `retirement/tax_real.py`; temporary `retirement/persona_converter.py` |
| 9 Further price models | not built | |

Tests: `tests/test_engine.py`, 13 tests, all passing on 16 Nov. Decisions taken on 16 Nov and the simplifications of this first build: `ASSUMPTIONS.md` part C12.

Update, later on 16 Nov: stage 8 is built (`retirement/tax_real.py`, with the temporary `retirement/persona_converter.py`); the real tax engine is the default tax, and the yearly amount is an after-tax figure (RE-84). 17 tests pass. Details: `ASSUMPTIONS.md` part C13.
