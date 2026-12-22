# optengine 1.1: the Optimization Engine (LPL Advisor Transition, Step 4)

A stand-alone Python library. For one client it builds **proposed investments (PIs)** per strategy, net of tax, exit charges,
costs and fees, and says for each PI whether it respects the client's risk limit and why.

- **Input:** the client's persona (JSON, schema 0.9.0) and current investment (CI, JSON, CI schema 0.1.0, down to every tax lot).
  There is **no advisor PI** as input: the engine builds the candidates itself.
- **Output:** per strategy, one or more PIs in the CI schema, each with its trade list (lot by lot), tax and cost, metrics,
  a feasibility mark with its reason, and provenance. There is no simulation, no ranking and no winner: those belong to the
  teams that read the PIs (`docs/INTERFACES.md`).
- **Strategies (11):** A1 CVaR options, three benchmarks (60/40, target-date, equal weight), A3 HRP and ERC, A5 glide path,
  A4 TIPS floor, two staged transitions (half split, bracket-filling) and A6 goals-based DP; plus the CI itself ("retain").
  `python -m optengine --list` shows each and what it needs.

**Every client, persona, account and lot it is run on is synthetic** (generated households). Values the data does not give are
labelled SYNTHETIC in `optengine/data/synthetic_data.json` and listed per run in `synthetic_used.json`. Nothing here is tax,
legal or investment advice.

## Install and run

```
python -m pip install -r requirements.txt            # Python 3.13; no network calls at run time
python -m optengine --list
python -m optengine persona.json current_investment.json out/            # every strategy + the CI
python -m optengine persona.json ci.json out/ --strategies a1_cvar_options,benchmark_60_40 --finisher milp
python -m optengine persona.json ci.json out/ --config overrides.json    # e.g. {"strategies.a3_hrp.on": false}
python -m optengine persona.json ci.json out/ --overwrite --reproducible  # reuse a non-empty folder; no timestamp in run.json
```
```python
import optengine as oe
eng = oe.Engine(data_root="...")                    # the folder holding the five FINAL data packages (below)
ctx = eng.prepare(persona="persona.json", ci="ci.json")
res = eng.run_all(ctx)                               # RunResult: every strategy + the CI baseline
one = eng.run(ctx, "a3_hrp")                         # or one strategy, alone
```

A run takes minutes, not seconds: on a laptop-class machine one client usually takes about 7 minutes with every strategy on
(median of 71 households measured several at a time, so a lone run is faster; the exact-tax loop and the 10,000-scenario
evaluation dominate); the largest households take 15 minutes or more (the slowest measured took 43), and one strategy alone is
faster. Details: `LATENCY.md`.

## Data

optengine reads the team data from a **data root** (it never copies it): the folder holding the five FINAL packages.

```
ASSET_DATA_FINAL/ASSET_DATA/   COSTS_FINAL/COSTS/   TAX_DATA_FINAL/TAX_DATA_FINAL/tax/ENGINE/
PERSONAS_FINAL/PERSONAS_FINAL/    CI_FINAL/CI_FINAL/
```
`CI_FINAL` must be the package whose schema knows the `schema_version` of the CI you give: **0.1.2** (`data/schemas_2026-12-01/CI_FINAL_0.1.2.zip`, project `main` branch) when the CI carries the insurer's quoted surrender value of an annuity (it is then the exit cost of that contract); an older package refuses such a CI at intake with one sentence.
Default: the nearest folder above the package holding `TAX_DATA_FINAL`; or `--data-root`, or `$OPTENGINE_DATA_ROOT`. Reference
tables, compiled state rules and the SYNTHETIC values are in `optengine/data/`. Inputs are validated strictly against the
persona and CI schemas and the CI `rules.py`; an invalid input is refused with the reason, never repaired. Data-shape
assumptions: `docs/DATA_DEPENDENCIES.md`.

## What a run writes

| File | Content |
|---|---|
| `pis/<label>.json` | a PI in CI schema 0.1.0 (`CI_retain.json` = the CI unchanged) |
| `pis/<label>_actions.json` | its trade list (sells by lot, buys by account), tax and cost detail, flags, risk-rule mark, round trip |
| `pis/<label>_extras.json` | plans and A6 only: the staged plan or the goals policy map |
| `candidates.csv`, `candidates_legend.csv` | one row per book, and one per strategy that made none (status and reason); the legend gives each column's basis |
| `run.json` | the manifest: version, input and data hashes (sha256), config, seeds, solver versions, timings, per-strategy status |
| `assumptions_log.json`, `synthetic_used.json`, `sources_log.csv` | what was assumed, which SYNTHETIC values were used, which files were read |

**Output folder.** A non-empty output folder is refused (exit 2). `--overwrite` reuses it and removes only files the engine
itself names: `run.json`, `candidates.csv`, `candidates_legend.csv`, `assumptions_log.json`, `synthetic_used.json`,
`sources_log.csv` and `pis/*.json`; any other file stays. `--reproducible` leaves the `created` timestamp out of `run.json`
(timings still vary). A new fund the data gives no distribution split for gets its income character from its sleeve, labelled
SYNTHETIC (`synthetic_used.json`); sleeves the rule does not cover stay unknown.

**Status.** Each strategy ends `ok`, `skipped` (does not apply, with the reason), `infeasible` (applies, but no book meets the
hard constraints, with the reason) or `failed` (an error; short trace, no folders). `run.json` is written even when a step
fails. A PI that cannot be written says why (`needs_new_taxable_account`, `placement_infeasible`,...) and keeps its row.

**Labels.** Every figure is **nominal** (there are no inflation-adjusted figures). Return, CVaR, VaR and probability columns
are **net** of tax, cost, fees and tax drag; `exp_return_1y_nominal_gross` is before them (weighted like the net return, by after-tax value, so
gross >= net). `transition_tax_usd_nominal` is floored at 0: a net
refund from loss offsets is not credited and is flagged (the raw number is `tax.tax_raw` in the `_actions` file). CVaR is the hard limit for the
optimiser; a book that breaks it on the 10,000 evaluation scenarios is flagged, never hidden.

**Guarantees.** Every book passes `check_book` (money adds up, per account and per tax pot; locked lots untouched; caps; floor;
the exact tax within `max_tax_this_year`; the liquidity reserve held, or its shortfall flagged; a settlement never sells a
held taxable position other than the cash sweep or a deposit). Every written PI is read back through the CI schema and rules, and its positions
equal the book to within $1. No absolute path or personal identifier is written.

## For other teams

`docs/INTERFACES.md`: the `TaxModel` and `CostModel` protocols (what the tax and transition-cost teams replace), the files and
Python objects the simulation and back-test teams read, config keys, and what the engine guarantees.
`docs/HOW_TO_ADD_A_STRATEGY.md`: a strategy is one small module. `docs/ARCHITECTURE_OPTENGINE_2026-11-15.md`: the design
and its decisions. `CHANGES.md`: every decision and difference, with its reason.

## Tests

Plain scripts (no pytest): `python tests/test_steps.py`, `test_strategies.py`, `test_contracts.py`, `test_invariants.py`.
They need the data packages; the generator-based ones skip with a reason when the generator is absent. Each prints PASS / FAIL
and exits 1 on a failure.
