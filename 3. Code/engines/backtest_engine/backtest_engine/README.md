# Back-test engine

One portfolio in, one full back-test out. The engine replays a portfolio as it stands today, month by month, over our data (Dec 2016 to Oct 2026, 119 months). It reports what would have happened before and after fees and tax. The portfolio can be a CI, an advisor's PI, the optimiser's PI, or a trial PI inside a search loop. The engine only back-tests; it never picks the best PI.

Design: `ARCHITECTURE.md` (also published as a page) and `docs/OUTPUT_PARAMETERS.md`. Plan: `PLAN.md`.

## Status
** (2 Dec 2026): the shared rebalancing rule is SR-2** (3-point asset-group band looked at every 6 months; the loss stop needs a risk model handed in, alone the band is applied; SR-1 by settings); the transition engine inside is 's. The status block below is the one of  and is kept as written.

## Status (2026-11-30, engine 0.5.0, backtest_engine: the shared rebalancing rule SR-1, B55)

| Part | State |
|---|---|
| D data panel | **Built.** 766 products × 119 months; 108 of 108 issuer calendar-year returns within 0.5 pp |
| I intake | **Built.** CI records, gateway PI records, and a `simple` format (tickers + values or weights). Household = a tax profile (any state), a persona record, or the reference persona by `persona_id`; engine-only facts (plan-until age, withdrawal-start age, risk answer) from `settings.client` |
| W windows | **Built.** Rolling 1/2/4/8 y, non-overlapping, full, holdout, stress, walk-forward folds |
| S simulator | **Built.** Reference loop (all levels) + batched numpy for gross / net_fees (`fastsim.py`, equal to the loop) |
| T tax | **Built.** Provider = the team's tax engine v2 (B52), the same engine as the retirement projection; where v2 has no state schedule the transition engine's model fills the state part, listed in `tax_source`; average-rate rule for IRA money; carryover keeps its character (docs/TAX_AUDIT.md) |
| M, X | **Built.** Metrics, compare, `run_pair` (a fee a record does not state is 1.00% on both sides, B50; labelled long-history pair with proxies, B51), sustained break-even, same-risk resampling test (no tolerance), rebalanced vs drift side by side, bands that can flip the answer, `walk_forward(ci, build_pi)` for the optimiser |
| R report | **Built.** JSON (`report.py`) and two self-contained HTML pages: `render(result)` (every output parameter) and `render_compare(ci, pi, cmp)` (CI against PI, everything side by side) |
| Extras | Allocation over time, labelled proxy run for late products, data warnings for products with unresolved corporate actions |
| Tests | 42 tests on generated clients (fresh random seed each run, replay with BT_SEED); on the final code: 504 edge-case runs (42 named cases x 12 seeds), 240 any-portfolio cases and 68 CI-vs-PI pairs (60 and 15 on the very last code), and a gateway soak of 18 clients / 54 PIs, all with 0 failures; tax sweep 900 households: federal and NIIT within 1 cent, carry-over exact |

## Run

```
python tools/build_panel.py                 # once: builds cache/panel.npz from../_final_data/ASSET_DATA_FINAL/ASSET_DATA_V2 (about 20 s)
python tools/check_panel.py                 # panel vs issuer calendar-year returns
python -W ignore -m unittest discover -s tests
python tools/demo_ci_pi.py                  # example client: CI + 3 PIs via the transition gateway -> results/demo/
python tools/soak.py 100 25                 # generated clients and PIs, invariants checked
python tools/robustness.py 1000 90          # any-portfolio sweep: every shape of portfolio and household
python tools/edge_cases.py 8 7200           # 42 named edge cases per seed: must run or refuse with a reason, never crash
python tools/setup_tax_check.py             # in a clone of the team repo: copy tax engine v2 (branch tax-engine-latest) to external/tax_engine
python tools/audit_tax_sweep.py 900 7       # the fallback tax model against v2 over random households in every state
python tools/freeze.py OUT 300 12; python tools/diff_frozen.py OLD NEW   # refactor guard: pre-tax results must not move
```

```python
from btengine.api import Backtester
bt = Backtester                                              # loads the panel once
res = bt.run(record, persona=None, tax_profile=None, settings={"mode": "full"})   # never raises
res = bt.run({"format": "simple", "valuation_date": "2026-11-06", "accounts": [{"tax_bucket": "taxable", "holdings": [{"ticker": "VTI", "value": 1e6}]}]},
             tax_profile={"state": "CA", "filing_status": "single", "age": 50, "earned_income": 150000},
             settings={"client": {"plan_until_age": 92, "risk_answer": {"change_vs_current": "same", "max_tolerable_loss": 0.2}}})
Path("report.html").write_text(render(res), encoding="utf-8")                   # from btengine.report_html import render, render_compare
wf = bt.walk_forward(ci_record, build_pi=lambda train_end: optimiser_pi(train_end), persona=persona)
ci, pi, cmp = bt.run_pair(ci_record, pi_record, persona=persona)               # same months, then compare
Path("ci_vs_pi.html").write_text(render_compare(ci, pi, cmp), encoding="utf-8")
```

Settings:
- `mode`: `full` or `fast`.
- `rebalance`: `shared` (the default: the team's rule SR-1, the same as the retirement engine, REBALANCING.md), `none` (drift), or the older per-account rules `annual`, `quarterly`, `threshold`.
- `rebalancing`: SR-1 settings with the retirement engine's keys (`calendar_months`, `band_relative`, `band_absolute`, `targets`, `min_trade`, `account_order`, `lot_order`, `trade_costs`); `None` = the defaults.
- `holdout`: `false` by default; fast mode never returns the holdout.
- `lengths_years`: `[1, 2, 4, 8]` by default.
- `span`: optional first and last month.
- `upgrade_legacy_ci`: accept an older-schema CI.
- `client`: plan_until_age, withdrawal_start_age, risk_answer (else the persona's, else flagged defaults).
- `tax_provider` (`v2` by default, or `fast`), `tax_fallback_check` (default false), `proxy_run` (default false), `use_proxies` (default false: the whole run with proxies for late products, labelled, B51), `walk_forward` ({train_years, test_years, anchored} or None), `allocation_over_time`.

Speed on this machine: about 9 to 13 s for a full run with tax engine v2 (2 to 4 times the old tax model: 2.3 to 5.3 s), 0.5 to 1.5 s for a fast run; the same pair again 0.2 s (B53). A finished result is reused for the same inputs (B53), so a client's CI is computed once.

The engine needs `../transition_engine` next to it, because it imports that engine's validator, tax model and cost rules. It also needs `numpy`, `pandas` and `jsonschema`. Tax needs the team's tax engine v2: run `python tools/setup_tax_check.py` in a clone of the team repo (or set `BT_TAX_ENGINE`); after the merge it is found at the repo root. Without it the run uses the transition engine's model and says FALLBACK in `tax_source`. `skeleton/` is the earlier skeleton, kept for reference only.
