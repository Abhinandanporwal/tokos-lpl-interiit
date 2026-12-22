# SYNTHETIC_ANNUITY_LONGEVITY v2.0: start here

**Synthetic annuity and longevity logic for every engine.** Labelled assumptions, not LPL or insurer data. Nothing in it is fixed to a client, record, date or product. Every function takes the client, date and contract it is given. Every number is in `config/`, with its reason in `ASSUMPTIONS_AND_LOGIC.md`.

## What it covers

| Gap | Function (import `annuity_synth`) | Reference output |
|---|---|---|
| Planning horizon, checkpoints, survival (persona has no plan-until age or life expectancy) | `s.longevity.horizon(h)`, `.checkpoints(h)`, `.lifetime_success(h, depletion_ages)`, `.report(h)`; `s.household(persona)` | `01_*` |
| Mortality tables | `s.mortality.survival(basis, sex, age, year, mult)`, `.cohort_life_expectancy(...)` | `01_mortality_*` |
| Income annuity payout rates, value of a held income stream | `s.income.payout_rate(date, age, sex, certain_years=, cola=, joint_age=, survivor_pct=, defer_years=, death_benefit=, band=)`, `.value_of_income(...)` | `02_*`, `history/spia_payout_rate_monthly.csv` |
| Variable annuity return (funds inside VAs not priced) | `s.va.blend(category)`, `.contract_fees(class, stated)`, `.net_return(proxy_tr, blend, fees)` | `03_*` |
| GLWB rates and rider value lost on surrender | `s.glwb.withdrawal_rate(age, joint, family)`, `.benefit_base(...)`, `.forfeit_value(date, account_value, ...)` | `04_*` |
| Indexed (FIA) and RILA terms and credits | `s.indexed.solve_terms(date, strategy)`, `.credit(R, terms)`, `.credited_return(start, strategy)` | `05_*`, `history/index_strategy_terms_and_credits_monthly.csv` |
| MVA, renewal rate, nonforfeiture | `s.fixed.mva_factor(issue, guarantee, date)`, `.renewal_rate(date, band)`, `.nonforfeiture_minimum(...)` | `06_*` |
| Missing contract terms (incl. `kind: none`), bonus recapture, one call for all of the above | **`s.contracts.complete_contract(account, holding, valuation_date, persona)`** | `07_*` |
| Annuity test clients (client sets hold only fixed annuities) | `python -m annuity_synth test-cis --client-set DIR` (16 cases × every annuity holder of the set) | generated on demand |

## Use
```python
import sys; sys.path.insert(0, "<data root>/SYNTHETIC_ANNUITY_LONGEVITY")
from annuity_synth import Synth
s = Synth()                       # finds the data root; or Synth(data_root=...) / $ANNUITY_SYNTH_DATA_ROOT
h = s.household(persona)          # any persona record (schema 0.12.0 field paths in config/catalogue.json)
s.longevity.report(h)             # horizon (short / base / long), checkpoints, last-survivor expectancy
s.income.payout_rate(ci["valuation_date"], 67, joint_age=64, survivor_pct=0.5)
s.contracts.complete_contract(acct, holding, ci["valuation_date"], persona)
```
```
python -m annuity_synth validate                      # property checks -> VALIDATION_REPORT.md
python -m annuity_synth tables [--date YYYY-MM-DD]    # reference tables for any date
python -m annuity_synth horizon persona.json
python -m annuity_synth complete ci.json --persona persona.json
python -m annuity_synth test-cis --client-set ../client_sets/CLIENTS_100_2026-11-16 --out annuity_test_cis
```
Needs Python 3.10+, numpy, scipy, and jsonschema (only for `validate` and `test-cis`). The folder must sit inside, or be pointed at, a data root holding `asset_data`, `cost_data`, `persona_data`, `ci_schema` and `client_sets`.

## Status
- `VALIDATION_REPORT.md`: **88 of 88 property checks pass** on the latest data root. They cover every persona record found, four data-chosen dates, every completed index term, and all 16 test cases applied to every eligible client of every client set (771 test CIs, all valid against main's CI schema and rules).
- Headline outputs on the latest curve (6 Nov 2026):
  - single-premium immediate annuity at 65: 8.07% unisex;
  - 1-year FIA S&P cap: 8.21%;
  - RILA 10% buffer cap: 13.06%;
  - single-person planning horizon: about 100.

  At the lowest-rate date in the data (4 Aug 2020) the FIA cap is 2.0%. These are outputs, not inputs.

## Rules
1. Label every output that uses this package: "synthetic (SYNTHETIC_ANNUITY_LONGEVITY v2.0)".
2. The client's own contract term always wins.
3. Use the bands (low / base / high, short / base / long, favours / base / against). Keep base inside combined scenarios.
4. Four owner decisions are listed at the end of `ASSUMPTIONS_AND_LOGIC.md`.
5. Calibration anchors: checked against the published sources named in `ASSUMPTIONS_AND_LOGIC.md` on 30 Nov 2026 (package v2.1); outputs remain SYNTHETIC assumptions, not insurer data.
