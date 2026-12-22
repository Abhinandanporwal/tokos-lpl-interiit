# Back-test output parameters (final, 2026-11-16)

Build note (engine 0.3.0): JSON for everything below, and two HTML pages (`report_html.render` for one portfolio, `render_compare` for CI vs PI). Also in a full result: `tax_source` (engine 0.4.0: what computed the tax, tax engine v2 commit, fallbacks by state), `tax_fallback_check` (when asked), `from_cache` (a reused result), `walk_forward`, `proxy_run` (when asked), `client` (the facts used and their source), `data_warnings`. CSV exports are not built.

This revises the team's one-shot "Output Parameters for the Advisor Transition Pipeline". It keeps only what the back-test produces. The transition ledger is the gateway's output; Monte Carlo and retirement belong to the projection engine; the decision belongs to the comparison stage.

## Rules for every field
1. **Fixed schema:** every field is always present. If it cannot be computed it is `null`, with a `status` and a `reason`.
2. **Every dollar is labelled** on two axes: `nominal` or `real` (CPI, Oct 2026 dollars), and `pre_tax` or `after_tax`.
3. **Three net levels:**
   - `gross`: market only;
   - `net_fees`: after advisory fees and trade costs;
   - `net_tax`: also after yearly tax and the after-tax ending value rule (ARCHITECTURE section 4).
4. **Every number is tied to a window**, and every window carries its dates and month count.
5. **Provenance:** the data version, proxies used, products excluded, tax provider and band, and the engine version.

## A. Run facts
`run_id`, `engine_version`, `mode`, `portfolio_id`, `persona_id` (or `tax_profile`), `valuation_date`, `panel_version`, `tax_provider`, `holdout_start`, `settings` (rebalance rule, billing, benchmark), `coverage` (first and last month for each holding, the common span), `refused_windows` (with reasons), `needs_input[]`, `flags[]`.

## B. Per window
Each window is reported at the three net levels (gross, net_fees, net_tax).

| Group | Fields |
|---|---|
| Returns | cumulative, CAGR (nominal and real), best and worst month, best and worst 12 months, % of positive months |
| Risk | annualised volatility, downside deviation, max drawdown with peak, trough and recovery dates, months to recover (`null` if not recovered), Ulcer index, historical VaR and CVaR 95% (monthly) |
| Risk-adjusted | Sharpe, Sortino (T-bill), Calmar |
| Against benchmark | beta, alpha (annual), correlation, tracking error, information ratio, up and down capture; one block per benchmark |
| Equal risk | risk-matched benchmark (VTI/BND mix with the same volatility: its stock share), excess return at equal risk, M² (%) |
| Rebalancing effect | full mode: `rebalanced` and `drift` (no trades) side by side, `difference_rebalanced_minus_drift`, `weight_drift` (share of the mix that moves if left, largest moves), `rolling` (per length: share of start months where rebalancing was ahead / behind / tied, gap worst-median-best); stress periods carry `inside_full_period` for both (B41) |
| Money | start value, end value pre-tax and after-tax (base and band), fees paid, trade costs, tax paid (federal, state, NIIT), income received by tax character; `trade_cost_band` (low / base / high cost figures, B42); `end_value_after_tax_basis_band` when a cost basis was assumed (B40) |
| Drag | fee drag %, tax drag %, cost drag % per year (gross CAGR − net CAGR, split by cause) |
| Make-up | turnover per year, number of trades, top-10 share, HHI, share locked by surrender or exit charges and the date it frees |

## C. Tables
- **Calendar-year table (2017–2026):** return gross, net_fees and net_tax; benchmark return; income; tax paid. The 2026 partial year is labelled.
- **Rolling summary per length (1, 2, 4, 8 y):** number of overlapping windows, and for CAGR, max drawdown and after-tax ending value: worst, P10, median, P90, best, plus % of windows losing money.
- **Non-overlapping table per length:** the back-to-back windows counted back from Oct 2026 (9, 4, 2, 1), each listed with its dates and result.
- **Stress table:** Q4 2018, Feb–Mar 2020, 2022 (and any named period): return, max drawdown, months to recover, benchmark return in the same period.
- **Attribution:** contribution to return by holding, by asset class and by account (full period); weight drift from the start.
- **Holdout (full mode only):** the window B block for Nov 2024 to Oct 2026, beside the same block for the in-sample period.

## D. Chart series (data only; the report or app draws them)
1. Growth of $1: pre-tax, after-tax, and the benchmarks.
2. Underwater (drawdown) curve.
3. Rolling 12-month return and volatility.
4. Calendar-year bars against the benchmark.
5. Histogram of monthly returns.
6. Allocation over time, by asset class and by account.
7. Rolling-window outcome spread (box per length).
8. Cost and tax waterfall: gross → fees → trade costs → tax → after-tax.

## E. Compare (two results on the same months; e.g. CI vs PI)
| Field | Meaning |
|---|---|
| `transition_cost` | read from the PI record's provenance (gateway); never recomputed |
| `delta_after_tax_end` | PI − CI, full period, plus worst, median and best over each rolling length |
| `win_share` | windows where the PI ends higher, after tax and before tax, given two ways: rolling (overlapping, e.g. 20 of 24) and non-overlapping (independent, e.g. 1 of 1). A rolling count is never presented as independent evidence |
| `risk_level` | the resampling test (B39): verdict `lower` / `same` / `higher`, the volatility ratio and its 95% interval, the worst-5%-of-months ratio interval, and each side's stock-share equivalent |
| `risk_answer_check` | the client's answer (less, same or more risk than now, and a max tolerable loss) checked with `risk_level`: `ok` or `breaks_answer`, with the rule used |
| `side_by_side` | every main measure for both sides, the difference and which side is better |
| `rebalancing_vs_drift` | each side's rebalanced and drift figures and the difference |
| `bands` | the after-tax gap at both ends of every band (dividend type, trade costs, cost basis) and `sign_changes_within`: the bands that can flip the answer |
| `equal_risk_delta` | PI − CI in M² and in excess return at equal risk |
| `break_even` | (1) historical: month the PI catches up, full period, and the distribution over rolling starts (median, P10, P90, % never); (2) forward: years, from the formula with each side's CAGR; (3) required spread: the extra yearly return the PI needs to break even in 2, 5 and 10 years |
| `risk_delta` | volatility, max drawdown, Sharpe, CVaR: PI − CI |
| `waterfall` | gross advantage → minus transition cost → minus fee difference → minus tax difference = net advantage |
| `dominance` | PI better on every main metric, on some, or dominated |

The comparison **reports**; it does not recommend.

## F. Checks (every run; a failure makes `engine_status = failed`)
- **Value reconciliation** each window: start + market gains + income − fees − trade costs − tax = end, within $0.01.
- Weights sum to 1 in each account after a rebalance.
- No negative balance; tax ≥ 0 when the year has a net gain.
- With no fees, tax or rebalancing, the path equals the product of the panel returns.
- **Disclosure:** test periods, data sources, proxies, gaps, assumptions, tax law and provider, survivorship (only funds alive today), the single bull-market decade, and "past results are evidence, not a guarantee".

## Moved out of the back-test (from the team's PDF)
- Monte Carlo, success probability, depletion age, safe withdrawal rate, checkpoint ages: these go to the projection engine.
- Transition ledger per holding: this is the gateway's `ledger`, referenced here, not redefined.
- Gates, score, recommendation enum: these go to the comparison and decision stage.
- "Tax paid from outside cash": dropped, because there is no outside cash.
- 1/3/5/10-year windows: replaced by 1/2/4/8 y, the full period and the holdout.

Also in every result (0.3.0): `household` (the tax facts used: state, filing status, age, incomes, deduction, source).

Compare, 0.3.1: `holding_swaps` = {rows: per product, its weight in each portfolio, the change (added / removed / more / less), its own growth a year and its effect in dollars; sum_of_effects; other; better_markets_step; text}. Attribution rows carry `product`, `value_start`, `own_growth_full_period`, `own_cagr_full_period`.
