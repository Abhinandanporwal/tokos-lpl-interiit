# Retirement projection engine

** (2 Dec 2026):** collectibles gains use the tax engine collectibles event; RMD ages use the shared date-based rule with joint-life divisors; optional unstated advisory fees follow back-test eligibility; state-tax approximations and first-year RMD balance fallback are surfaced.  and earlier change notes remain historical.

Takes one client (persona, schema 0.12.0) and one portfolio (CI schema 0.1.0) and projects the money year by year: growth, contributions, withdrawals, tax, costs, and whether it lasts. Any other engine can call it.

** (30 Nov 2026):** the asset-class averages come from the paths (RE-168): each class earns cash + beta x the US market premium on the path generator's own risk, so share classes, real estate, gold and crypto no longer share one borrowed figure (RE-36 is still selectable with `return_table`). **:** rebalancing on by default with the shared rule SR-1.

**Status (19 Nov 2026):** build stages 1 to 5 work on one fixed-rate market path, and **rebalancing is built** (, 30 Nov: ON by default with the team's shared rule SR-1, the same file as the back-test's: every 3 months, asset classes back to target when one is 10% of its target off, IRAs first, least-tax lots; every value is a setting and `"none"` turns it off; `REBALANCING_SHARED_SR1.md`, `REBALANCING_PLAN.md` section 10). The engine also reads an optional monthly return array from the price model (`INTERFACES.md`). Tax comes from the real tax engine in `tax_engine/` (federal, and state where that engine can compute it), reached through a temporary converter of the persona from 0.12.0 to 0.9.0. The yearly amount is after tax. The price model is a fixed-rate placeholder (one path), so wealth figures are conditional on it, not forecasts; the engine says so in `summary.how_to_read_this`. The baseline Monte Carlo is not built: `PRICE_MODEL_SPEC.md` says what it must do and what to search for. Every result lists its flags.

## Run it

Needs Python 3.11 or later and the `jsonschema` package. From this folder:

```
python -B run_case.py test_cases/case_1_single_retiree
python -B run_case.py test_cases/case_2_working_couple --last-age 95 --plan proportional
python -B run_case.py test_cases/case_1_single_retiree --returns ten_year_window
python -B tools/measure.py          # refreshes LATENCY.md and TAX_ENGINE_CHECK.md
python -B run_case.py test_cases/case_3_early_retired_couple_with_annuity --json result.json
python -B -m unittest discover -s tests -v
```

Rebalancing is on by default (SR-1: every 3 months with a 10% band). Any value can be changed or set to `null`; `"none"` turns it off:

```python
retirement.project(persona, portfolio, {"rebalancing": {"enabled": True, "calendar_months": 3, "band_relative": 0.10}}, scenario_set=scen)
```

## Call it from other code

```python
import retirement
persona = retirement.load_json("test_cases/case_1_single_retiree/persona.json")
portfolio = retirement.load_json("test_cases/case_1_single_retiree/ci.json")
result = retirement.project(persona, portfolio, {"last_age": 100})
result["status"]      # "ok", "needs_input", "invalid_input" or "stopped"
result["path"]        # one row per year: the after-tax amount, the gross withdrawal, its tax, net spendable, balances, flags
result["summary"]     # money left by age, depletion age, lifetime tax and costs
result["run_record"]  # settings, flags, tax-table rows used, comparison key
```

To compare two portfolios, make one scenario set and pass it to both calls (`scenario_set=`), so both see the same market path.

## Change the settings

| File | What it holds |
|---|---|
| `config/settings.json` | last age (100), account order, ordered or proportional plan, rebalancing (off; calendar months, bands, minimum trade, account order, lot order, steering by cash flows, trading cost: `INTERFACES.md`), `withdrawal_lot_order`, tax part (`real`; `none` only for closed-form tests), return table (`borrowed_long_run` or `ten_year_window`), inflation case (`path_a`), tax thresholds (`indexed_with_inflation` or `frozen_2026`) |
| `config/inflation.json` | which inflation to use: the team's Path A (default) or a constant comparison rate; `INFLATION_REVIEW.md` explains and checks it |
| `config/fixed_rates.json` | the return of each asset class on the fixed-rate path; income yields (empty for now) |

Any setting can also be passed per run as the third argument of `project`.

## Where things are

| Path | Content |
|---|---|
| `retirement/` | the engine |
| `tests/` | 63 hand-checked tests: `test_engine.py` (37) and `test_rebalancing.py` (26); about 85 seconds, because most projections use the real tax engine |
| `retirement/rebalance.py`, `retirement/trade_costs.py` | rebalancing (triggers, trade planner, steering by cash flows) and the cost of one trade from `inputs/COSTS` |
| `REBALANCING_PLAN.md` | what rebalancing does, how it was designed, decisions of 18 Nov |
| `DECISIONS_FOR_RESEARCH.md` | every choice whose options can vary a lot, with its default and how to test it |
| `WORKLOADS.md` | the four independent work packages for the team |
| `SETUP_DATA.md` | **what is not in this branch and exactly where to put it** (asset data, research papers) |
| `tools/stress_latency.py` | worst-case speed test of the tax engine; writes `LATENCY_STRESS.md` |
| `tools/check_names.py` | pre-push check for names, e-mails and personal paths (must report 0 hits) |
| `tools/sample_yields.py` | reads trailing-12-month yields from the asset data (needs `inputs/ASSET_DATA`) |
| `tools/build_edge_cases.py` | builds and validates test cases 4 to 7 |
| `tools/measure.py` | measures the tax engine on all 54 personas and the speed of both engines; rewrites `LATENCY.md` and `TAX_ENGINE_CHECK.md` |
| `test_cases/` | seven editable persona plus portfolio pairs (cases 4 to 7 are edge cases) |
| `inputs/` | the data packages (equal to the main branch) |
| `tax_engine/` | **in this folder, as in: the tax engine from branch tax-engine-v3 (commit 04d3fa5), read-only (RE-157); in `retirement_engine/` and `retirement_engine/`: the older copy of branch tax_person2.** The path generator here is  (RE-158) Attached through `retirement/tax_real.py`. Documents here that say "branch tax_person2" describe the earlier copy |
| `retirement/state_social_security.py`, `tools/state_ss_check.py`, `tests/test_state_social_security.py`, `docs/CHANGES.md` | ** (RE-159):** which states exempt Social Security (the project's tax table and the tax engine's state record), the adapter's use of it (the federally taxed Social Security is subtracted from the state base; setting `state_social_security`, `off` =), its cluster checks, 15 tests, and what changed and what is not fixed |
| `retirement/persona_converter.py` | TEMPORARY: turns a 0.12.0 persona into 0.9.0 for the tax engine; delete when the tax engine reads 0.12.0 |
| `LATENCY.md`, `TAX_ENGINE_CHECK.md` | measured speed of the tax engine and of this engine; what the tax engine accepts and refuses (rewritten by `tools/measure.py`) |
| `ASSUMPTIONS.md` | every decision, assumption, open question and limitation |
| `PLAN_SHORT.md`, `PLAN.md` | the plan |
| `INFLATION_REVIEW.md` | how the team's inflation path is modelled, my check of it, its limits, and how it is used here |
| `PRICE_MODEL_SPEC.md` | what price modelling must do, its exact input and output formats, and what to search for |
| `WITHDRAWAL_PLAN.md`, `WITHDRAWAL_PLAN_EXPLAINED.md`, `PRICE_MODEL.md`, `PRICE_MODEL_BASELINE.md`, `RESEARCH_PAPERS_REPORT.md` | the designs and the paper report |
| `INTERFACES.md` | how the parts connect, matching the code |
