# Verification baseline (Person 3)

14 Nov 2026 (refreshed after the contracts, persona/CI bridge and run-context work: 600 tests). Records what the merged tree (Person 1 + Person 2 + the adapter) is and what its tests do. It is a fresh record of this tree only. The earlier audit's counts (165 tests, 60 errors) were for a different directory and are not reused.

## Environment
- Python 3.14.7 (CPython), Windows 11; the code declares Python 3.11 or newer.
- One third-party dependency: `jsonschema` 4.26.0 (pinned in `pyproject.toml`). Everything else is the standard library.
- Runtime is offline; the policy is read from the supplied `TAX_DATA_STANDARD` folder.
- Policy snapshot id: `2026-c75bbcfadf2bed1cf363c197ecfcd1c268a1d8540d6bc6155251c0ffbbb85e58` (target law year 2026; the selected federal bundle identity is stored in every adapter result).
- Local-only data: the cost code reads 4 small files from `ASSET_DATA/` (gitignored; copy them from the data folder). Without them 38 tests error with FileNotFoundError.

## How the tests were run
- `python -B -m unittest discover -s tests` and `python -B tools/run_tests.py`: **600 tests run: 597 passed, 3 expected failures (documented known limitation), 0 failures, 0 errors, 0 skipped** (about 70 s). The first record, before the contracts, bridge, run-context, end-to-end, rule-cache and benchmark work, was 484 of 484.
- Before the 4 asset files were in place: 437 run, 2 failures and 36 errors, all one cause (missing `ASSET_DATA/PRODUCT_CATALOGUE.csv`). Nothing else failed.
- `tools/run_tests.py` now prints a one-line summary and writes nothing by default. `--out PATH` saves the JSON and refuses to replace an existing file unless `--overwrite` is given (checked: the tracked `outputs/test_results.json` is unchanged).
- No report generator was run over existing artifacts to get this count.

## What the 600 tests are (tests per file; the kind is judged from the file name, not from each assertion)
| Kind | Files and test counts |
|---|---|
| Input validation and refusals | `test_inputs_events` 20, `test_new_ci` 28, `test_account_events` 13, `test_team1_delivery_a` 20, `test_team1_ci_mapping` 5, `test_fund_expenses` 7, `test_portfolio_costs` 24, `test_cost_cli` 1, `test_cost_tax_scenario` 3 |
| Helper arithmetic and ledger mechanics | `test_federal` 20, `test_federal_extensions` 22, `test_team1_delivery_b` 43, `test_team1_delivery_c` 31, `test_team1_distributions` 10, `test_team1_lot_ledger` 16, `test_team1_rule_cache` 7, `test_team1_wash_chain` 6 (3 expected failures), `test_team1_sellout_dust` 4, `test_team2_capital_tax` 15, `test_team2_annual_capital` 11, `test_team2_deductions` 6, `test_team2_reit_qbi` 5, `test_team2_illinois` 6 |
| Integration across modules | `test_integration` 17, `test_ci010_integration` 15, `test_synthetic_matrix` 11, `test_state_health` 14, `test_team1_integration` 19, `test_team2_annual_api` 13, `test_team2_federal_return` 9, `test_team2_bundle_public_integration` 3, `test_team2_public_carryovers` 2, `test_team3_event_adapter` 24, `test_team3_contracts` 27, `test_team3_persona_ci_bridge` 27, `test_team3_end_to_end` 12, `test_team3_manual_kit` 26 |
| Independent numerical goldens (hand-worked expected values) | `test_team2_official_goldens` 3, `test_team3_goldens` 3 (running 8 cases) |
| Policy and data selection | `test_policy` 7, `test_team2_policy_catalog` 6, `test_team2_2026_bundle` 11, `test_team2_year_selection` 5, `test_2026_policy_fallback` 7, `test_team1_asset_data_mapping` 3, `test_reporting` 2 |
| Performance | `test_team2_policy_performance` 3, `test_team3_benchmark` 3 |
| Packaging | `test_git_push_preparation` 5 |

Every test file appears in exactly one row. Passing tests are not numerical coverage of the whole tax code: only the golden rows compare against hand-worked values.

## Source hashes (SHA-256, first 16 characters)
| File | Hash |
|---|---|
| `annual_tax\__init__.py` | `98fb8c61210bda3b` |
| `annual_tax\__main__.py` | `f368f4696a48c5cb` |
| `annual_tax\account_events.py` | `292cf228a6470193` |
| `annual_tax\annual_federal.py` | `d6bd2bc536b8ee17` |
| `annual_tax\annuity.py` | `78c9f4fac8834805` |
| `annual_tax\capital_tax.py` | `7e4d64a7707ecf31` |
| `annual_tax\core.py` | `8a0ad6b429b63e19` |
| `annual_tax\cost_catalog.py` | `c80de0c6d045bae0` |
| `annual_tax\deductions.py` | `2f2f7552ee952490` |
| `annual_tax\distributions.py` | `a4793bea23f2ea8b` |
| `annual_tax\engine.py` | `b27f48f39b96bf00` |
| `annual_tax\event_adapter.py` | `61f6ae957d25c746` |
| `annual_tax\federal.py` | `231735971a3d88c6` |
| `annual_tax\federal_return.py` | `97a85210ed081bc8` |
| `annual_tax\fund_expenses.py` | `64c3871a1be5c898` |
| `annual_tax\health.py` | `71e71c9839829625` |
| `annual_tax\inputs.py` | `7157dbd1d8d646b1` |
| `annual_tax\jurisdictions.py` | `08162090e81160fe` |
| `annual_tax\lot_ledger.py` | `134c0a9df1b9179a` |
| `annual_tax\new_ci.py` | `69573414b105085f` |
| `annual_tax\persona_ci_bridge.py` | `cfe3762b08589945` |
| `annual_tax\policy.py` | `85af52eb72b3d148` |
| `annual_tax\policy_catalog.py` | `a923042a7027b31b` |
| `annual_tax\portfolio_costs.py` | `b57da9a60fb30087` |
| `annual_tax\realizations.py` | `fcaea3780460396b` |
| `annual_tax\reporting.py` | `f4f59fdf36dfd523` |
| `annual_tax\retirement.py` | `1de84ee88fec7855` |
| `annual_tax\rule_cache.py` | `a74585fe455db661` |
| `annual_tax\team_contracts.py` | `7a99471a576df6ac` |
| `annual_tax\transactions.py` | `b326d1ea7f168726` |
| `annual_tax\wash_sales.py` | `391d73fe9753305e` |
| `tools/run_tests.py` | `6f6489debba87314` |
| `tools/run_event_adapter.py` | `2c27c9d60ebd08dd` |
| `tools/benchmark_tax_engine.py` | `96da25ee6170714f` |
| `tools/manual_check.py` | `d20b1485593fdf1d` |
| `pyproject.toml` | `def824b0d825cbf2` |

## Not done here
Performance is recorded in `BENCHMARK.md`. No second-person review of any figure.
