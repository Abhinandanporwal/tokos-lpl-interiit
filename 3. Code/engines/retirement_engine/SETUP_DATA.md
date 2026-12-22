# SETUP_DATA: what is NOT in this branch, and where to put it

Everything the engine needs to run is in this folder **except** the two items below. They are left out on purpose (team-only data and copyrighted papers) and are listed in `.gitignore`.

| Missing item | Put it here (relative to this folder) | Needed for | Size |
|---|---|---|---|
| **Asset data** (prices, payments, product catalogue; the team's `ASSET_DATA_V2` / `ASSET_DATA_FINAL` package) | `inputs/ASSET_DATA_V2/` (the folder must contain `PRODUCT_CATALOGUE.csv` and the domain folders such as `01_Equities_and_indices/`) | `tools/sample_yields.py`; checking the sample yields and the ten-year-window return table (`config/fixed_rates.json`); the future price model. **The engine itself does not read it**, so projections and the 37 tests run without it | about 410 MB |
| The same asset data, a second copy, for the **tax engine's own cost tests** | `tax_engine/ASSET_DATA_V2/` | only the tax engine's cost tests (without it they error; this is by design in the tax engine's repository) | about 410 MB |
| **Research papers** (three PDFs, copyright notice) | `research_papers/` | only to read the sources behind `RESEARCH_PAPERS_REPORT.md`; nothing runs from them | about 6 MB |

## What is already in this branch (copied from the team's packages, so you can refresh them)

| Folder | What it is | Where it comes from | Read by |
|---|---|---|---|
| `inputs/PERSONAS_FINAL/` | persona schema 0.12.0 and the 54 records | `data/final_packages_2026-11-15` on `main` | `retirement/engine.py` (validation), `tools/measure.py` |
| `inputs/CI_FINAL/` | CI schema 0.1.0 and its validator rules | same | `retirement/engine.py` |
| `inputs/TAX_DATA_FINAL/` | the tax table (34,313 rows; includes the required-distribution tables) | same | `retirement/taxdata.py` |
| `inputs/COSTS_V2/` | cost tables | same | `retirement/trade_costs.py` (the cost of a rebalancing trade) |
| `inputs/INFLATION_PATH_2026-11-16/` | the team's inflation path | `main`, commit e5bb33c | `config/inflation.json` (its checksum is verified at run time) |
| `tax_engine/` | read-only copy of the annual tax engine, folder `annual_tax_engine` of branch `tax_person2` (commit b897b4f), plus that branch's root `ASSUMPTIONS.md` | the team's tax branch | `retirement/tax_real.py` |

To refresh any of these, replace the folder with the newer package; keep the folder names. Do not edit `tax_engine/` here (changes belong on the tax engine's own branch). `retirement/persona_converter.py` is a temporary bridge from persona 0.12.0 to the tax engine's 0.9.0; delete it when the tax engine reads 0.12.0.

## Check that it works

```
python -B -m unittest discover -s tests      # 63 tests, about 85 seconds, no asset data needed
python -B run_case.py test_cases/case_1_single_retiree
```
