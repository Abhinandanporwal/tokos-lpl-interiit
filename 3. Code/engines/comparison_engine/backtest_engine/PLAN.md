# Back-test engine: plan (v0, 2026-11-16)

## What it does
**One portfolio in, one full back-test out.** The portfolio is a CI, or a PI after the switch. Replay it month by month on our real data and report every useful number, table and chart, before and after tax. **CI vs PI** is a thin layer on top: it runs the engine twice and compares the results.

## Rules
- **Any portfolio:** a CI, the advisor's PI, the optimiser's PI, or a trial PI inside the optimiser's loop. The engine only back-tests; it never decides which PI is best.
- **No hard-coded personas:** the tax facts are read from the persona record whose `persona_id` matches, or from a tax profile passed in. Nothing is keyed to P01, P22 and so on, and a client drawn from nothing works the same way.
- **Two modes:**
  - `full`: everything below.
  - `fast`: a small set of key numbers (CAGR, volatility, max drawdown, Sharpe, after-tax ending value) for loops that call the engine thousands of times. The holdout is never in `fast` mode, so a search can't peek at it.
- **Nothing filled:** unknown inputs give `needs_input`, never a guess.

## Input
| Field | What | Where it comes from |
|---|---|---|
| `portfolio` | A record in the final CI schema: accounts, holdings, lots, fees | CI: as given. PI: the transition engine's `post_transition_record` (gateway, `record=true`) |
| `persona` | Filing status, state, ages, income: only what tax needs | The persona record matched by `persona_id`, or a tax profile passed in |
| `start_value` | Starting dollars | CI: its value. PI: the value left after the transition cost |
| `settings` | Window lengths, rebalance rule, benchmark, cash flows | Defaults below |

**Getting a PI without the optimiser:** generator CI + any target weights → transition gateway → `post_transition_record`. Same path the optimiser will use later.

## Data reality (checked today)
- 775 products, daily prices **2016-11-10 to 2026-11-06**. 699 have the full history; 76 start late (crypto from 2019 to 2024, some ETFs).
- Monthly total returns: Dec 2016 to Oct 2026 = **119 months**, so a full 10-year window is 1 month short.
- In the bundle too: T-bills and CDs (folder 05), CPI (folder 12), S&P 500 and Nasdaq-100 indices, Fama-French factors, Treasury curve, and a Shiller long-run series.

## Output (one fixed JSON plus CSVs, then an HTML report)
1. **Returns:** cumulative, CAGR, best/worst month and year, and a calendar-year table (2017 to 2026), nominal and **real** (CPI).
2. **Risk:** volatility, downside deviation, max drawdown (peak, trough and recovery dates), VaR/CVaR 95%, worst 12 months.
3. **Risk-adjusted:** Sharpe and Sortino (T-bill), Calmar; against a benchmark: beta, alpha, tracking error, information ratio, up/down capture.
4. **Rolling (1, 2, 4, 8 y) + full period + 24-month holdout:** the distribution of returns (worst, P10, median, P90, best) and the share of windows that lose money.
5. **Stress periods:** Q4 2018, the COVID crash (Feb–Mar 2020), 2022 rates and inflation, plus any we name: return, drawdown, recovery.
6. **Cost and tax drag:** advisory fees, trade costs, yearly tax on distributions and rebalancing gains, and the ending value after tax if liquidated. Shown as gross → after fees → after tax.
7. **Income:** distributions per year and yield.
8. **Attribution:** contribution by holding, asset class and account; weight drift.
8a. **Rebalanced vs buy-and-hold:** every full run replays both and reports the rebalancing effect.
8b. **Different risk levels:** the client's risk answer is checked first, then each portfolio is compared at equal risk (risk-matched VTI/BND benchmark, M²), with downside measures beside return.
8c. **Portfolio make-up:** turnover and number of trades, concentration (top 10, HHI), correlation to the benchmark, and the share locked by surrender charges.
9. **Charts (data series in the output):** growth of $1, underwater drawdown, rolling return and volatility, calendar-year bars, return histogram, allocation over time.
10. **Disclosure:** period, data sources, proxies, gaps, assumptions, "history is not a guarantee".

**Compare (CI vs PI):** after-tax difference (worst, median, best), PI win share over rolling windows, break-even three ways (historical, forward, required spread), and the transition cost taken from the gateway.

## Steps
1. **Set up:** skeleton in `backtest_engine/`, 67 tests pass, one fixture runs. **Done.**
2. **Architecture page:** layers, contracts and the revised output parameters (`docs/`).
3. **L1 data:** read the final asset bundle (V2 layout) into a monthly total-return panel for all 775 products, cached once.
4. **L2 inputs:** read the final CI and persona schemas by reusing the transition engine's intake.
5. **L3 transition:** delete the skeleton's own transition maths and use the gateway's result.
6. **Tax:** plug in the real tax engine for yearly tax and liquidation value (replaces the flat stub). Use the real cost data for rebalancing trades.
7. **L4 to L6:** lot tracking, the full metric list, stress windows, benchmarks.
8. **L7 report:** JSON, CSV and HTML report, plus the CI vs PI page.
9. **Test:** hand-checked cases, generator CIs and PIs from the gateway, an invariant soak; then docs (decisions, assumptions, limitations, open questions).

## Changes I'm making to your files
- **Skeleton:** it was written against older schemas (persona 0.5.0, CI 0.1.0, `ASSET_DATA_STANDARD`) with a stub tax and its own transition maths. Steps 3–6 replace those parts.
- **Output parameters PDF:** written in one pass for all engines. For the back-test I will:
  - keep only the back-test parts;
  - point the transition ledger to the gateway's output instead of redefining it;
  - **drop "tax paid from outside cash"** (you decided: no outside cash);
  - replace 1/3/5/10-year windows with 1/2/4/8, full period and the holdout;
  - add real returns, stress periods, the calendar-year table and attribution;
  - move Monte Carlo and retirement to the projection engine.
- **Teammate names in the PDFs:** none go into the repo.

## Windows and out-of-sample (decided 2026-11-16)
- **Rolling 1, 2, 4 and 8 years**, 1-month step, over all 119 months. 8 years gives 24 rolling windows. They overlap, so they are used for the spread of outcomes. Win counts are also given on **non-overlapping** windows (9, 4, 2, 1), which are independent.
- **Disclosed, not corrected:** survivorship (only funds alive today) and the single bull-market decade. **Later:** a long-history check of the mix with the Shiller series. A **full-period** run is shown too, labelled 9.9 years, never "10".
- **Holdout = the last 24 months (Nov 2024 to Oct 2026).** Shown separately as the out-of-sample result. This only means something if the optimiser picks its PI using data up to Oct 2024. That cut date is one shared constant, and the optimiser team must agree to it.
- **Walk-forward** (fit on years 1..k, test on year k+1): built as a hook. It runs once the optimiser can be called once per fold.
- **A CI is not optimised**, so it has no in-sample or out-of-sample; it uses the rolling windows.
- **Late-starting products:** use only the windows every holding covers and refuse the longer ones, saying so. Optionally, a second run with a labelled in-bundle proxy, shown separately.
- **Monte Carlo and retirement:** a separate projection engine, which reads this engine's return series.
- **Tax engine:** branch `tax_person2` (Persona 0.9.0). Its interface gets checked in the architecture step.

## Defaults (veto any)
- **Rebalance:** the portfolio's rule, else annual, inside each account.
- **Benchmark:** 60/40 (VTI/BND) and S&P 500.
- **Risk-free rate:** T-bill series. **Inflation:** CPI-U.
- Today's portfolio is replayed with **2026 tax law** in every year.
- No forward-fill. A product with no data in a window refuses that window.
