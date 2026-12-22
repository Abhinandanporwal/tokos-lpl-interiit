# Back-test engine: context for merging

For the team merging the back-test engine with the optimiser, the transition engine and the tax engine.
Engine 0.5.0 (backtest_engine_V11 on branch `backtest_engine_versions`; was 0.4.0 / V10). Updated 30 Nov 2026. 0.5.0: one rebalancing rule with the retirement engine, SR-1 (B55, REBALANCING.md). 0.4.0: tax from the team's tax engine v2 (B52), a CI computed once per client (B53), the CI vs PI comparison kept as evidence for the comparison engine (B54).

## 1. What it does

One portfolio in, one full back-test out. It replays a portfolio **as it stands today** month by month over our data (Dec 2016 to Oct 2026, 119 months) and reports what would have happened before fees, after fees and after tax. Two portfolios in (a CI and a PI): both run on the **same months** and the result is a full comparison.

It only scores portfolios. It never picks one. In the pipeline:

```
optimiser proposes PI weights
   -> transition engine prices the switch, returns the PI as a record (post_transition_record)
   -> back-test engine scores CI and PI after fees, costs and tax
   -> comparison engine reads this and the retirement projection, and picks (B54)
```

## 2. Folder and dependencies

```
LPL/
  transition_engine/        REQUIRED next to backtest_engine (imported, never copied): intake check, household
                            resolution, cost book, fallback tax model
  annual_tax_engine/        the team's tax engine v2 (branch tax-engine-v2-latest): computes every tax figure (B52);
                            before the merge, a copy in backtest_engine/external/tax_engine/
  backtest_engine/
    btengine/               the engine
      api.py                Backtester: run, run_pair, compare, walk_forward, common_span
      intake.py             any record or the simple format + household -> a Book
      windows.py            months: rolling, non-overlapping, full, holdout, stress, walk-forward; HOLDOUT_START
      sim.py                reference simulator, month by month, all levels (gross, net_fees, net_tax)
      fastsim.py            batched simulator for gross / net_fees (equal to sim.py to 1e-15; a test checks it)
      taxes.py              yearly tax on top of the household's income; IRA average-rate rule; picks the provider
      costs_bt.py           trade costs for rebalancing trades (SAM charge + half spread + exchange fee), scenarios
      metrics.py            every return, risk and benchmark measure
      compare.py            CI vs PI: gap, waterfall, holding swaps, win shares, break-even, risk test, bands
      tax_v2.py             calls the team's tax engine v2 (Route B), falls back per state / year, reports tax_source
      report.py             JSON output;  report_html.py: render(result) and render_compare(ci, pi, cmp)
      te.py                 the bridge to ../transition_engine/src (path set here)
      data/                 builds and reads the monthly panel
    cache/panel.npz         the monthly data panel (766 products x 119 months), built from the final asset bundle
    tests/                  46 tests on generated clients (random seed each run; replay with BT_SEED)
    tools/                  build_panel, check_panel, demo_ci_pi, soak, robustness, edge_cases, audit_tax_sweep,
                            setup_tax_check, run_sample, freeze / diff_frozen
    docs/                   DECISIONS (B1-B54), ASSUMPTIONS, LIMITATIONS, OPEN_QUESTIONS, OUTPUT_PARAMETERS, TAX_AUDIT,
                            architecture.html
    external/               (git-ignored) tax engine v2 copy made by tools/setup_tax_check.py
```

Python 3.10, `numpy`, `pandas`, `jsonschema`. No network: the data universe is closed (missing data is reported, never fetched).

**Paths that assume the layout:**
- `btengine/te.py`: `../../transition_engine/src` relative to `btengine/`. If the merge moves either folder, change `TE_ROOT` there (one line).
- `btengine/tax_v2.py`: looks for tax engine v2 in this order: env `BT_TAX_ENGINE`; `backtest_engine/external/tax_engine/annual_tax_engine`; `<repo root>/annual_tax_engine` (after merging the `tax-engine-v2-latest` branch); a `_tax_engine_v2/annual_tax_engine` folder next to the engines or the repo. Not found: the run still works on the fallback model and says FALLBACK in `tax_source.provider`.
- `cache/panel.npz` is committed (1.7 MB). To rebuild: `python tools/build_panel.py` with the bundle at `../_final_data/ASSET_DATA_FINAL/ASSET_DATA_V2`.

## 3. API (dict in, dict out, never raises)

```python
from btengine.api import Backtester
bt = Backtester()                                   # loads the panel once (keep one per process)

res = bt.run(record, persona=None, tax_profile=None, settings=None)
ci_res, pi_res, cmp = bt.run_pair(ci_record, pi_record, persona=None, tax_profile=None, settings=None,
                                  pi_fee=0.01, ci_fee="same")
cmp = bt.compare(res_a, res_b, labels=("CI", "PI"))
wf  = bt.walk_forward(ci_record, build_pi, persona=None, tax_profile=None, settings=None)

from btengine.report_html import render, render_compare
html_one = render(res);  html_pair = render_compare(ci_res, pi_res, cmp)
```

Every answer has `status`: `ok`, `refused` (with `error.code` and a plain `error.message`, e.g. `bad_settings`, `bad_record`, `record_invalid`, `needs_input`, `persona_unknown`, `span_too_short`, `no_common_data`) or `failed` (an internal error, never seen in the stress tests). Results carry internal paths under `_paths` for `compare`; use `report.strip_internal(res)` before saving JSON.

**Portfolio input** (`record`), any of:
- a CI-schema record (CI 0.1.0): the client's CI, or a PI as the transition gateway's `post_transition_record` (`ci_id` starting `PI_` works the same);
- the simple format: `{"format": "simple", "valuation_date", "accounts": [{"account_id", "tax_bucket": taxable | tax_deferred | tax_free, "fee_rate"?, "holdings": [{"ticker" | "CASH", "value" | "weight", "basis"? | "unrealized_gain"? | "acquired"?, "months_held"?}]}], "total_value"? (with weights)}`.

**Household:** a persona record (`persona=`), a plain tax profile (`tax_profile=`: state, filing_status, age, earned_income, spouse, social_security, other_income, dependents), or the reference persona matched by the record's `persona_id`. Nothing about a client is hard-coded. Engine-only facts go in `settings.client`: `plan_until_age`, `withdrawal_start_age`, `risk_answer` {`change_vs_current`: less | same | more, `max_tolerable_loss`}.

**Settings** (all optional, checked before any work; an invalid one is refused):
| Setting | Default | Meaning |
|---|---|---|
| `mode` | `full` | `fast` for search loops: key numbers only, ends Oct 2024 (before the holdout) unless `holdout=true` |
| `rebalance` | `shared` | the team's rule SR-1, the same file as the retirement engine (REBALANCING.md); `none` = drift; older per-account rules `annual`, `quarterly`, `threshold` |
| `rebalancing` | none | SR-1 settings, the retirement engine's keys (`calendar_months` 3, `band_relative` 0.10, `account_order`, `lot_order`, `min_trade`, `trade_costs`, `targets`) |
| `holdout` | false | fast mode / walk-forward may see Nov 2024 - Oct 2026 only when true |
| `lengths_years` | [1, 2, 4, 8] | rolling window lengths (1-9) |
| `span` | none | [first, last] month; run_pair sets it to the months both portfolios cover |
| `client` | none | engine-only client facts (above) |
| `tax_provider` | `v2` | `v2` = the team's tax engine v2 computes the tax (fallbacks listed in `tax_source`); `fast` = the transition engine's model only |
| `tax_fallback_check` | false | full mode: also show the fallback model against v2 on this run's tax years (diagnostic) |
| `use_proxies` | false | full mode: a labelled long-history run where late products borrow a full-history twin (SGOV <- BIL, IBIT <- BTC) |
| `proxy_run` | false | also a separate labelled proxy block inside a normal result |
| `walk_forward` | {train 3, test 1, anchored} | folds for a fixed portfolio; None turns it off |
| `fee_for_unstated` | none | yearly fee on managed accounts whose record states none (run_pair sets it) |
| `upgrade_legacy_ci` | false | accept an older-schema CI (same option as the gateway) |

Speed (this machine): about 9 to 13 s for a full run with tax engine v2 (2 to 4 times the old tax model: 2.3 to 5.3 s), 0.5 to 1.5 s for a fast run; the same pair again 0.2 s (B53). Results are reused: the same record, household and settings return the stored result (`from_cache: true`), so a client's CI is computed once however many PIs are compared (B53).

## 4. What a result holds

`full_period` (levels gross / net_fees / net_tax: cumulative, CAGR, real CAGR, best / worst month and 12 months, volatility, downside deviation, max drawdown with dates and recovery, ulcer, VaR / CVaR 95%, Sharpe, Sortino, Calmar; `money`: start, end before fees / after fees / after tax / cash-out-today, fees, trade costs, tax federal / state / NIIT, tax at the end, IRA tax liability, income by tax type, bands; `drag`; `versus_benchmark` (60/40 VTI/BND, IVV); `equal_risk` (same-volatility VTI/BND mix, M²); `rebalancing_effect` (rebalanced vs drift); `makeup`), `calendar_years`, `rolling` (1/2/4/8 y, every start month), `nonoverlapping`, `stress` (Q4 2018, COVID 2020, 2022), `holdout` + `in_sample`, `walk_forward`, `attribution` (by holding, class, account), `charts` (series for every chart), `tax_source` (what computed the tax, fallbacks by state), `tax_fallback_check` (when asked), `household`, `client`, `flags`, `needs_input`, `data_warnings`, `checks` (value reconciles to the cent; no negative values), `disclosure`. Full list: `docs/OUTPUT_PARAMETERS.md`.

**Compare** (`cmp`): `transition_cost`, `after_tax_end` gap, `waterfall` (better markets -> switching cost -> fees and trading -> tax = net), `holding_swaps` (which products moved the result and by how much), `side_by_side` (about 30 measures, which side is better), `win_share` (rolling and independent windows), `break_even` (sustained, distribution, forward estimate), `risk_level` (same-risk test), `risk_answer_check`, `rebalancing_vs_drift`, `bands` (does any uncertain input flip the answer), `dominance`.

## 5. How the numbers are made (the rules that matter for merging)

- **Data:** one price source per product plus its distributions, monthly total return; no forward-fill (a gap refuses the window); splits from the bundle; benchmarks are total-return funds. Late-starting products shorten the run to the months every holding covers; under 12 shared months is refused.
- **A month:** market move and distributions (reinvested; taxable payouts tagged by tax type) -> annuity charges -> advisory fee (monthly, account rate / 12, pro-rata sale) -> rebalance if due -> tax every 12 months from the start -> record.
- **Tax:** computed by the team's tax engine v2 (B52): the extra tax the portfolio causes on top of the household's own income, 2026 law (with the 2025 senior deduction) and today's household every year (accepted by the user: that is what a back-test means). Loss carry-over keeps short / long character. Tax is paid by selling taxable holdings; no outside cash.
- **After-tax end value:** taxable = value minus the tax of selling everything; IRA / 401(k) = value minus the tax of withdrawing it evenly to the plan-until age (average rate, B27); non-qualified annuity = gain taxed the same way; Roth / HSA in full. A cash-out-today value (penalty, surrender charges) is shown beside it.
- **Fees (B50):** a managed account whose record states no advisory fee pays the proposed LPL fee, 1.00% a year, on BOTH sides, so a missing number never tilts the comparison. A stated fee is always used. `run_pair(ci_fee=None)` gives the CI as stated (0% where none is stated).
- **Same risk (B39):** no threshold. The two portfolios' monthly returns over the same months are resampled together (stationary block bootstrap, 6-month blocks, 4,000 times); if the middle 95% of the PI/CI volatility ratios contains 1 the risks are the same. Also reported: each side's equivalent stock share.
- **Missing cost basis (B40):** estimated from the product's price history (from the acquisition date, or the first month of the data); flagged; both ends of the band reported.
- **Bands:** unknown dividend tax type, trade-cost figures (low / high), missing cost basis; the comparison says whether any band flips the answer.
- **Holdout:** `windows.HOLDOUT_START = "2024-11"`. Fast mode and the walk-forward hook stop at Oct 2024 unless `holdout=true`.

## 6. Integration points

**Transition engine**
- The PI to back-test is the gateway's `post_transition_record` (`gateway.price(request with options.record = true)`): a legal record of the client after the switch, already net of every transition cost. The back-test reads the cost as the CI's start value minus the PI's; it never recomputes or deducts it again.
- Shared code (imported from `transition_engine/src/transition`): `gateway` (household resolution, state codes), `intake` (CI validation), `taxmodel` (tax), `costs.CostBook` (trade costs, exit terms). A fix there lands in both engines. Keep ONE copy of `transition_engine/` after the merge.
- Known in the transition engine, reported: the after-switch record keeps the old `exposure_class` on swapped holdings (BQ8), so allocation is shown by holding.

**Optimiser**
- For search loops: `run(pi_record, persona, settings={"mode": "fast"})`, or `run_pair` in full mode for the final candidates. Fast mode never shows months from Nov 2024 (a test changes every later return and checks fast output does not move).
- Walk-forward: `bt.walk_forward(ci, build_pi)` calls `build_pi(train_end "YYYY-MM")` for each fold; it must return the PI chosen with data up to that month only (the engine cannot check what the optimiser read). Folds stop at Oct 2024 unless `holdout=true`. Each re-choice is assumed free (not re-priced).
- **Open (BQ1):** the optimiser must fit on data up to Oct 2024 only, so the 24-month holdout stays a real out-of-sample test.
- If the optimiser has its own "same risk" rule, it should use the same test (B39) so both stages agree.
- Simple-format PIs (tickers + weights) work, but only the gateway's record carries the real transition cost and lots.

**Tax engine (v2, branch `tax-engine-v2-latest`, folder `annual_tax_engine/`)** (B52)
- v2 is the back-test's tax provider, the same engine the retirement projection calls, so both tax the same way. The back-test calls Route B (`calculate_annual_federal_v1`, `calculate_state_resident_v1`) with the year's facts it states: the tax of each simulated year, the end sale, the IRA withdrawal.
- Where v2 cannot answer, the transition engine's model fills that part and the result lists it (`tax_source`): state tax in 55 of 204 state x filing-status cells (AL, AR, MA, MI, MS, NJ, PA, UT; married-separate or head-of-household in 12 more states; for households with someone aged 65+, 40 more cells, where v2's data has no state age-65 allowance (AZ, CT, HI, KY, LA, NY, WV in every filing status; ME, MT, NC, OH, RI, SC in some)); the 10% early-withdrawal tax is a flat 10%.
- No run-time checker: v2 checked against itself proves nothing. The fallback model agrees with v2 to the cent on federal tax, NIIT and carryovers (2,700 of 2,700 random cases); on state tax within $1 in 1,544 of 1,788, typically tens of dollars apart elsewhere (`docs/TAX_AUDIT.md`, `tools/audit_tax_sweep.py`).
- In a clone: `python tools/setup_tax_check.py` copies `annual_tax_engine/` from `origin/tax-engine-v2-latest` into `external/tax_engine/` (git-ignored). After merging that branch into the same tree, nothing is needed: it is found at the repo root.
- Do not add the back-test's yearly tax to the transition engine's switch-year tax for the same year: the transition engine prices day 0, the back-test the years after.

**Comparison engine** (B54)
- Read, never re-run: from `run_pair` take `cmp.after_tax_end`, `cmp.risk_level`, `cmp.win_share`, `cmp.break_even`, `cmp.bands`, `cmp.waterfall`, `cmp.holding_swaps`, and the stress rows of each side (`stress`, `full_period.rebalancing_effect`). The back-test reports evidence with its uncertainty; it never names a winner.
- Run each client's CI once: `Backtester` keeps finished results (B53); keep one `Backtester` per process.

## 7. Merge checklist

1. `main` and the engine branches have **unrelated histories**: merging needs `--allow-unrelated-histories`. A test merge of `backtest-engine` into `main` had no conflicts. `backtest-engine` already contains `transition_engine/` (as on branch `transition-engine`) plus `backtest_engine/`.
2. Keep one `transition_engine/` next to `backtest_engine/`, or update `TE_ROOT` in `btengine/te.py`.
3. Git-ignored and rebuilt, never committed: `__pycache__`, `external/`, `out/`, transition `results/dashboard/`.
4. After the merge, run:
   ```
   cd backtest_engine
   python tools/setup_tax_check.py            # unless annual_tax_engine/ is now in the tree
   python -m pytest -q tests                  # 45 tests, random seed; all pass (one needs the optimiser's generator)
   python tools/edge_cases.py 2 7000          # 42 odd-input cases per seed: run or refuse with a reason, never crash
   python tools/soak.py 700 6                 # generated clients -> gateway PIs -> back-test -> compare
   python tools/run_sample.py <folder>        # a folder of ci/ pi/ personas/ cases -> reports + summary.csv
   ```
5. Displays: the transition engine has a live dashboard (`transition_engine/dashboard/server.py`, port 8765, `/api/price`); the back-test makes static HTML pages (`render`, `render_compare`). They are not combined yet: the plan is to add `/api/backtest` and `/api/compare` to the same server and a back-test tab per priced client. Wait for the go-ahead.
6. Submission anonymity: commits carry personal git identities and must be rewritten to the team alias; `anonymity.md` on `main` is internal-only and must not ship.

## 8. Decisions, assumptions, limits (where to look)

- `docs/DECISIONS.md` B1-B55 (who decided: USER or ME, and why). Key ones: B27 IRA average rule, B39 same risk, B40 missing basis, B41 rebalanced vs drift, B42 trade costs, B43 assumptions accepted by the user, B46 holding swaps, B47 input checks, B50 fee on both sides, B51 long-history proxies.
- Accepted by the user as they are: 2026 law and today's household every year; IRA withdrawals stacked on today's income; state tax as computed; PI fee 1.00%; one mostly-bull decade; today's portfolio replayed; unknown dividend type as a band; tax every 12 months; no cash flows; no wash sales; dividends at month end; flat advisory fees; FDIC / T-bill rates for cash.
- `docs/LIMITATIONS.md`, `docs/OPEN_QUESTIONS.md` (open: BQ1, optimiser holdout discipline).

## 9. Evidence

- 45 tests on generated clients (no hand-typed expected numbers).
- Edge-case catalogue: 42 named odd inputs x 12 seeds, 0 broken (5 crashes found and fixed).
- Any-portfolio sweep: 240 random portfolios of every shape and 68 CI-vs-PI pairs, 0 failures.
- Gateway soak: 18 generated clients, 54 PIs priced by the transition gateway and compared, 0 failures.
- Data: 108 of 108 issuer calendar-year returns rebuilt within 0.5 pp.
- 20-client pipeline sample (`results/pi_sample_20/summary.csv`): all 20 ran; the back-test agreed in direction with the optimiser's 10-year forecast for 16 of 19.
