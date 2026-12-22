# What ships, what does not (internal working note: never ship this file)

The rules are those of `anonymity.md` (the LPL version) and the anonymity section of the workspace `CLAUDE.md`. In short:
nothing that ships may reveal the team, the institute or a person; every client, persona, account and lot is synthetic and
the README says so; paths are relative; no run logs, stderr captures or working notes; supplied data zips only once the
organisers confirm redistribution.

## Ships (after the scan below)

| Path | Note |
|---|---|
| `optengine/` | the library, with `optengine/data/` (compiled state rules, `synthetic_data.json`, and `data/reference/`: public third-party tables copied from the team packages: FinanceDatabase lists, an S&P 500 constituents list and financials, web-collected yields and expense ratios). **Confirm the licences / redistribution of `data/reference/` before shipping** (9 MB); no `__pycache__` |
| `README.md`, `requirements.txt` | |
| `docs/INTERFACES.md`, `docs/HOW_TO_ADD_A_STRATEGY.md`, `docs/ARCHITECTURE_OPTENGINE_2026-11-15.md`, `docs/DATA_DEPENDENCIES.md` | read each once more for names and paths |
| `CHANGES.md` | the decision log; its "owner" wording is generic; scan it |
| `tests/test_steps.py`, `test_strategies.py`, `test_contracts.py`, `test_invariants.py`, `_harness.py`, `_gen.py`, `_paths.py`, `example_70_30.py`, `fixtures_final/` | these need only the data packages (or skip with a reason when the generator is absent); the fixtures are synthetic households |

## Does not ship (internal only)

| Path | Why |
|---|---|
| `tests/reference/` and `../Optimization_Engine_V1.0/tests/reference/` (184 MB) | frozen results of Step 4 v4.3: team working data |
| `tests/test_phase1.py` ... `test_phase5.py`, `test_data.py`, `tests/phase*.csv`, `tests/_grid/`, `tests/_strat/` | regression against the v4.3 reference, run logs, stderr captures, debug scripts, resume plans |
| `tools/` (all) | gates need the v4.3 reference; `robustness.py` and `run_all_gates.py` need the generator and the gates; `upgrade_inputs.py` is a test tool |
| `docs/PHASE0_REPORT.md`, `PHASE2_REPORT.md`, `STRATEGIES_REPORT_2026-11-15.md`, `STATE_RULES_CROSSCHECK.md`, `PROMPT_BUILD_OPTENGINE_V1.0.md`, `*_page.html`, this file | working reports and the build brief |
| `anonymity.md`, `tools_internal/`, the workspace `CLAUDE.md`, session notes | internal by rule |
| the data packages (`ASSET_DATA_FINAL`, `COSTS_FINAL`, `TAX_DATA_FINAL`, `PERSONAS_FINAL`, `CI_FINAL`) and the generator | team-supplied; ship only once the organisers confirm redistribution; `TAX_DATA_FINAL` says "no licence review has been done" |
| `generator_data_root/` | directory links to the real data: never zip it, never delete it recursively |

## Before any shared zip or submission

1. Build the staging copy of the "Ships" list in a scratch folder (never inside the repo).
2. `python tools_internal/anonymity_scan.py <staging folder>`: exit 1 means a High finding; fix every High and read every
   Review. Then the organisers' scanner.
3. Check by eye: no absolute path, no `Co-authored-by` or "Generated with" trace, no run log, no notebook output, no
   personal link. Submission commits are authored only as the team alias in `anonymity.md`.
4. Run `python tools/run_all_gates.py` in the team workspace first (unit tests, v4.3 gates, generator batch).

## Scan result of 16 Nov 2026 (staging copy of the Ships list: 182 files, 11 MB)

High 0 after the fix (the first run flagged the path pattern inside `tests/test_invariants.py`; the test was redundant with the
harness check and was removed). Review 81, all data: 80 "Indian mobile number" hits are 10-digit market-cap numbers in
`optengine/data/reference/sp500_financials_github.csv` (false positives), and 1 "copyright" hit is a mojibake in a fund name in
`financedatabase_funds.csv`. Re-run the scan before every shared zip.
