# Merge of the path generator  and the projection engine (19 Nov 2026)
What this branch is: the retirement engine of branch `retirement_engine` (rebalancing, 64 tests) plus the monthly path generator  of branch `path_generator` in ONE package, so a portfolio and persona go in and projections come out on the generator's paths, with no subprocess and no file hand-over.

## Use
```python
import retirement
from retirement import path_generator as G
out = G.generate_for_portfolio(ci, persona, last_age=100, paths=200, seed=1)   # monthly joint paths, one scenario set
res_ci = retirement.project(persona, ci, settings, scenario_set=out["scenario_set"])
res_pi = retirement.project(persona, pi, settings, scenario_set=out["scenario_set"])   # the SAME set for every portfolio (RE-16)
```
`project` reads the monthly set directly (`retirement/monthly_adapter.py`, RE-155).

## What changed against the two source branches
| Item | Change |
|---|---|
| `retirement/path_generator.py`, `price_data.py`, `config/` (calibration, monthly adjustment, monthly inflation path), `tools/`, `tests/test_path_generator.py`, `tests/test_price_data.py`, `price_model_lab/`, `docs/pathgen/` | copied unchanged from `path_generator/path_generator` (line endings of the three inflation CSVs normalised to LF, which its hash test requires) |
| `retirement/monthly_adapter.py`, `retirement/engine.py` (one block in `project`) | new: months to calendar years plus the monthly array (RE-155) |
| `retirement/tax_real.py`, `retirement/engine.py`, `config/settings.json`, `run_case.py` | new setting `tax_thresholds = indexed_by_law`, now the default (RE-154) |
| `tests/test_monthly_adapter.py`, one test in `tests/test_engine.py` | new |
| `tax_engine/annual_tax/policy.py`, `retirement/tax_real.py`, `tests/test_policy_index.py` | lookup index (about 20 times faster), price-level amounts rounded to the cent (RE-156) |
| `ASSUMPTIONS.md` | RE-154, RE-155, RE-156; O-36 answered |
`retirement/price_models.py` is the engine's (a superset of the generator's copy).

## Limits (unchanged from the sources, and new)
The tax engine runs about 4 ms per call (after the lookup index, RE-156; it was about 90 ms) and 8 to 9 calls per path-year: 100 paths of one portfolio take about 39 to 71 s on one core with the real tax engine (2.7 to 4.5 s with tax off), plus 2 to 6 s to generate the paths. State amounts are not split by indexing. The generator's own limits are in `docs/pathgen/` (monthly mean reversion of equities not modelled, one deterministic monthly inflation line, crypto tail set by caps). Single-stock paths (`holding_paths`) are produced separately; the engine does not read them yet.
