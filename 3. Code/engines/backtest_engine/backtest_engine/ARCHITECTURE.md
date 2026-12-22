# Back-test engine: architecture (final, 2026-11-16; build status at the end)

**One portfolio in, one full back-test out.** The engine replays a portfolio as it stands today, month by month, over our real data (Dec 2016 to Oct 2026). It reports what would have happened before and after fees and tax.

It does not choose the best PI or price the switch:
- the transition engine prices the switch;
- the optimiser picks the PI;
- the projection engine does Monte Carlo and retirement.

## 1. The flow

```
                  ┌──────────────── built once, reused by every call ───────────────┐
 asset bundle ──► │ D  DATA PANEL   monthly total return + income by tax character  │
                  │                 for 775 products, T-bills, CPI, deposit rates   │
                  └────────────────────────────────┬────────────────────────────────┘
                                                   │
 portfolio (CI or PI record) ─┐                    ▼
 household (persona / profile)┼─► I INTAKE ─► W WINDOWS ─► S SIMULATOR ◄── T TAX + C COSTS
 settings (mode, rule,...)  ─┘   positions,   rolling 1/2/   month by        (providers)
                                  lots, fees,  4/8 y, full,   month, all
                                  series       holdout,       windows at
                                               stress         once
                                                   │
                                                   ▼
                                           M METRICS ─► R REPORT  (JSON + CSV + chart data + HTML)
                                                   │
                         two results (CI, PI) ─► X COMPARE  (difference, win share, break-even)
```

**Where a PI comes from.** The transition gateway (`price(..., record=true)`) returns `post_transition_record`. That is a legal CI of the client after the switch, with lots, already net of every transition cost. The engine back-tests it like any other CI. The advisor's PI, the optimiser's PI and a trial PI inside a loop all take the same path. The PI's starting value is read from the record, so the cost is never deducted twice. The record carries every account, including kept annuities, held-away accounts and employer plans, so CI and PI cover the same total wealth.

**The PI's advisory fee.** The gateway's record carries no fee: the proposed side's fee is a backend figure (cost rule A01, LPL SAM 1.00% a year, band 0.50% to 2.50%). `run_pair` charges it on the PI's managed accounts (brokerage, IRA, Roth; not bank deposits, employer plans or annuity contracts). A fee a record states is always used. A managed account with no stated fee pays the same 1.00% on the CI side too (B50), so a missing input never tilts the comparison; `ci_fee=None` gives the CI as stated (0%). Held-away and non-advisory accounts pay no advisory fee on either side.

**Same months.** `run_pair(ci, pi)` runs both on the months both cover, then compares. `compare` refuses two results on different months.

## 2. Layers

| Layer | Job | Input | Output |
|---|---|---|---|
| **D Data panel** | Turn the raw bundle into one monthly table, once, and cache it | `ASSET_DATA` prices, distributions, splits, series; fund tax character | `Panel`: return, income (qualified, ordinary, capital-gain distribution, unknown), first and last month, and flags per product |
| **I Intake** | Read any CI-schema record and household into one shape. No persona is hard-coded | portfolio record; persona record matched by `persona_id`, or a tax profile | `Book`: positions per account (bucket, series, lots, advisory fee, exit terms) plus household tax facts; `needs_input` list |
| **W Windows** | Decide which months each test uses | coverage of the Book's series, settings | month lists: rolling 1, 2, 4, 8 y; full period; holdout; stress periods; walk-forward folds (hook) |
| **S Simulator** | Replay the Book month by month | Book, windows, panel, providers | per window: value path pre-tax and after-tax, cash flows, fees, taxes, trades, weights |
| **T Tax** | Tax on one year's events, on top of the household's own income | household, events (gains short and long term, dividends, interest) | federal, state, NIIT, total, flags |
| **C Costs** | Cost of rebalancing trades | product, amount | spread and fixed charges (COSTS_FINAL rules) |
| **M Metrics** | Turn paths into numbers | simulator output, benchmark paths, T-bill, CPI | the output parameters (`docs/OUTPUT_PARAMETERS.md`) |
| **X Compare** | Compare two results run on the same months | two results (e.g. CI and PI) | after-tax difference, win share, break-even three ways, cost waterfall |
| **R Report** | One fixed output, every field always present (`null` + reason when unknown) | all of the above | `result.json`, `paths.csv`, `holdings.csv`, chart series, HTML report |

**API (dict in, dict out, never raises, like the gateway):**
- `bt = Backtester(data_dir)` loads the panel once.
- `bt.run(portfolio, household, settings)` returns the result.
- `bt.compare(result_a, result_b)` compares two results.
- `bt.run_many([...], workers)` runs a batch for the optimiser's loops.

## 3. One month in the simulator (what happens, in order)

1. **Market move.** Each position grows by its product's price return. Its distributions are paid out as cash in the same account.
2. **Distributions.**
   - In a taxable account, each dollar is recorded by its tax character: qualified, ordinary, capital-gain distribution, or unknown.
   - It is then reinvested in the same product as a new lot (basis = amount).
   - IRA, Roth, HSA and annuity accounts reinvest without any tax event.
3. **Advisory fee.** Charged from the account at its billing period, monthly by default. Fund expense ratios are **never** charged, because fund prices already include them.
4. **Rebalance (if due).** The rule is the team's shared rule SR-1 by default (B55, REBALANCING.md: every 3 months, asset classes back to target when one is 10% of its target off, inside each account, IRAs first); none and the older per-account rules (annual, quarterly, a 5% threshold) are the alternatives. Every `full` run also replays the same portfolio **buy-and-hold (no rebalancing)** as a baseline. The difference between the two is the **rebalancing effect**: the return gained or lost, net of the tax and trade costs that rebalancing caused.
   - Trades stay inside each account and go back to the starting weights.
   - Sales pick lots by least tax first: losses first, then highest basis, the same rule as the transition engine.
   - Each trade pays its spread and fixed charges (C).
   - A taxable account's realised gain is recorded short- or long-term by holding period.
5. **Tax settlement (every 12 months from the window start).**
   - The year's events go to T **on top of the household's own income**: tax(income + events) − tax(income).
   - The tax is paid by a pro-rata sale across the taxable accounts. The gain that sale creates is taxed the following year (or in the end-of-window sale).
   - A year whose net effect is negative (a capital-loss deduction lowers the household's tax) is credited back to the taxable accounts.
   - **No outside cash** (your rule).
6. **Record.**
   - Value before tax.
   - Monthly time-weighted return.
   - Value after tax (rule in section 4).
   - Fees, taxes and trades of the month.

**Products without a market price** use their CI `performance_source.kind`:
- a fixed annuity grows at its credited rate;
- a deposit or CD takes the FDIC rate series;
- cash takes the T-bill series;
- a labelled proxy uses the CI's own `proxy_label`.

If none applies, the result is `needs_input`; nothing is invented.

**Speed.** Built: the plain per-window loop (the reference): a full run takes 1 to 2 s, a fast run 0.3 s. Planned: a batched numpy version (windows × positions) that must match the reference exactly in tests before it is trusted.

## 4. Tax: how it is charged and why

- **Law:** 2026 law in every year, with today's household (ages, income, state) and today's dollars. This is the shared team rule. A back-test asks "this portfolio under today's rules", not "what tax was in 2018".
- **Incremental tax:** the portfolio's tax is the **extra** tax it causes on top of the household's other income. A dividend therefore lands in the client's real bracket, not in a flat rate.
- **Unknown distribution character:** about half of the fund payments have no known tax character. These are never guessed. The engine runs a band: all-qualified (low) and all-ordinary (high). The base uses the fund's qualified share where the data has one, and the band is reported.

**After-tax ending value: ONE rule, applied the same to every portfolio:**

| Account bucket | After-tax value |
|---|---|
| Taxable | value − the actual tax of selling every lot at the end (T, one year, on top of income) |
| Tax-deferred (IRA, 401(k), 403(b),...) | value − the tax of withdrawing it evenly from the withdrawal-start age to the plan-until age, each year on top of the household's income (its average rate; B27) |
| Non-qualified annuity | value − its gain taxed the same way (the gain is also investment income for NIIT) |
| Roth, HSA (qualified) | full value |

- **Why marginal rate rather than cashing out:** the deferred money will come out over years, not in one lump. A lump-sum value would punish every IRA and make a Roth conversion look free.
- **Band:** the lump-sum, cash-out-today value, including the 10% penalty under 59½, is reported beside it as the pessimistic end.
- **Effect on a Roth conversion:** it is judged fairly. Its tax is paid at day 0 in the PI, and the CI carries the same tax as a deferred liability.

**Which tax engine (engine 0.4.0, B52):**
- The **provider is the team's tax engine v2** (branch `tax-engine-latest`, folder `annual_tax_engine/`), the same engine the retirement projection calls every projected year. The back-test calls its Route B with the year's facts: federal regular tax with the 2025 senior deduction, NIIT, taxable Social Security, capital-loss netting and the carryover by character, and residence-state tax. About 1 ms a call; repeated questions are answered from memory.
- **Fallback:** where v2 cannot answer (state tax in 55 of 204 state x filing-status cells, 95 for households with someone 65+; a refused year; v2 absent) the transition engine's model (`taxmodel.tax` + `statetax`) answers that part. Every result lists what came from where (`tax_source`). The 10% early-withdrawal tax is a flat 10%.
- **No run-time check any more:** the old check (B28) re-priced every year through `tax_person2` because the transition engine's model was the provider; checking v2 against itself proves nothing. `tax_fallback_check` and `tools/audit_tax_sweep.py` measure the fallback against v2 (federal, NIIT and carryovers to the cent; state typically tens of dollars apart where it differs; docs/TAX_AUDIT.md).
- **History:** 0.2-0.3.2 used the transition engine's model as the provider, checked against `tax_person2` (B11, B28, B48), because that engine left its federal total empty, needed attestations and could not compute half the state cases. v2 answers federal tax in every case and is fast enough.

## 5. Windows and the holdout

| Window | What | Used for |
|---|---|---|
| Rolling 1, 2, 4, 8 y | every run of that length, 1-month step (108, 96, 72, 24 windows) | spread of outcomes (worst, P10, median, P90, best) |
| Non-overlapping 1, 2, 4, 8 y | back-to-back runs counted back from Oct 2026 (9, 4, 2, 1 windows) | win counts that are really independent |
| Full period | Dec 2016 to Oct 2026, 119 months, labelled 9.9 y | headline numbers, charts |
| Holdout | last 24 months, Nov 2024 to Oct 2026 | out-of-sample check of an optimised PI |
| Stress | Q4 2018, Feb–Mar 2020, 2022 | how bad it got and how fast it recovered |
| Walk-forward | train to year k, test year k+1 | hook only; needs the optimiser per fold |

- **Overlap rule:** rolling windows share most of their months. The 24 eight-year windows are close to one result, not 24.
  - Rolling windows are used only for the **spread** of outcomes.
  - Every win share is reported two ways: rolling ("PI ahead in 20 of 24 overlapping windows") and non-overlapping ("1 of 1 independent").
  - The comparison never presents a rolling count as independent evidence.
- **Holdout rule:** `fast` mode stops at Oct 2024: its full period and rolling windows end before the holdout, unless `holdout=true` is passed. A test changes every return after Oct 2024 and checks that `fast` output does not move. The holdout block is only in `full` mode. A search loop that sees the holdout would make it in-sample. The optimiser must fit on data to Oct 2024 only; that is one shared constant, `HOLDOUT_START = 2024-11`.
- **Late-starting product:** only windows that every holding covers are used, and longer windows are refused with the reason. An optional second run fills the early years with the CI's labelled proxy and is reported separately, never mixed.

## 6. Data rules

- **Prices:** one basis per product. Use the as-published or NAV `close` plus distributions. **Never** `adjusted_close` plus distributions, which would count dividends twice.
- **Splits:** splits come from the bundle's split table. The skeleton's check for splits hidden in the dividends stays.
- **Acceptance test:** the calendar-year total returns the panel rebuilds must match the issuer figures in `facts.csv` (`calendar_year_total_return_YYYY`) within a tolerance. A product that fails is flagged.
- **No forward-fill.** A month missing for a held product refuses that window.
- **Benchmarks:** `SP500` and `NASDAQ100` are price indices with no dividends, so they are not used as benchmarks. Benchmarks are total-return funds from the panel: a 60/40 mix of VTI/BND, and IVV for the S&P 500.
- **Risk-free and inflation:** the risk-free rate is the T-bill series (folder 05), and inflation is CPI-U (folder 12).

## 7. Modes

| Mode | Returns | For |
|---|---|---|
| `fast` | CAGR, volatility, max drawdown, Sharpe, after-tax ending value (full period to Oct 2024 and rolling medians); no holdout months, no charts | the optimiser's loops |
| `full` | everything in `docs/OUTPUT_PARAMETERS.md`, chart series, holdout, the buy-and-hold baseline | reports, the advisor, the proposal |

`fast` runs only the chosen rebalance rule, so loops stay cheap.

## 7b. Comparing portfolios with different risk

A high-risk/high-return PI and a low-risk/low-return one cannot be ranked on return alone, and rebalancing doesn't fix that. The engine reports three things; weighing them is the comparison stage's job.

1. **The client's own risk answer first.** The persona records whether the client wants less, the same, or more risk than the current portfolio. The engine checks the PI against the CI on that answer (volatility and worst fall) and flags a PI that breaks it.
2. **Equal-risk comparison.** Each portfolio gets a **risk-matched benchmark**: a VTI/BND mix with the same volatility over the same months. The engine reports:
   - the **excess return at equal risk**;
   - **M²**, the portfolio's return rescaled to the benchmark's volatility, in %.

   A risky portfolio that earns less than simply taking that much risk cheaply shows up here.
3. **Downside beside return:** max drawdown, CVaR and Sortino, so the cost of extra return in bad years is visible.

## 8. Shared code and folders

The engine **imports** the transition engine's intake (CI and persona reading), tax model, state tax and cost rules instead of copying them. That gives one source of truth, so a tax fix lands in both. The two folders therefore ship together: `LPL/transition_engine` and `LPL/backtest_engine`.

```
backtest_engine/
  btengine/  data/  intake/  windows/  sim/  providers/  metrics/  compare/  report/  api.py
  tools/     build_panel.py  check_panel.py  check_panel_adjclose.py  demo_ci_pi.py  soak.py
  tests/     test_engine.py: arithmetic, households, data rules, holdout, compare, gateway PIs, generated clients
  docs/      OUTPUT_PARAMETERS.md, DECISIONS.md, ASSUMPTIONS.md, LIMITATIONS.md, OPEN_QUESTIONS.md
```

The skeleton's layers map onto this:
- L1 → D
- L2 → I
- L5 → W
- L4 → S
- L6 → M + X
- L7 → R

L3 (its own transition maths and stub tax) is dropped: the gateway does that job.

## 9. Known limits (start of the list)

- Today's portfolio is replayed. It is not the trades the client actually made.
- 2026 law and today's household are used in every year.
- Wash sales are not modelled; they are flagged.
- No cash flows by default. Withdrawals and RMDs belong to the projection engine, and an optional cash-flow list is accepted.
- 119 months only, with no 10-year window.
- Distribution character is unknown for about half the fund payments; this is reported as a band.
- Annuity riders and indexed crediting are not simulated beyond the CI's credited rate; they are flagged.
- **Survivorship:** the 775 products all exist today, and funds that closed since 2016 are missing, so history looks slightly better than it was. This is disclosed, not corrected.
- **One decade:** Dec 2016 to Oct 2026 was mostly a bull market for stocks with low rates until 2022, which favours high-risk portfolios. This is disclosed in every report.

## 10. Later (recorded, not in this build)

- **Long-history check:** test the portfolio's stocks/bonds/cash mix over 1973–74, 2000–02 and 2008 using the in-bundle Shiller long-run series. It would be labelled as a proxy and shown separately.

## 11. Build status (2026-11-30, engine 0.5.0)

| Part | Built? |
|---|---|
| D data panel, I intake (CI records, gateway PI records, and a simple tickers-and-values format), W windows (rolling, non-overlapping, full, holdout, stress, walk-forward), S reference loop, T tax (provider: tax engine v2, B52), M metrics, X compare + `run_pair`, R JSON | Yes |
| Batched simulator for gross and net_fees (`fastsim.py`), equal to the reference loop | Yes (B30) |
| Tax from the team's tax engine v2 (`tax.py`), fallbacks listed per run; the run-time check is retired | Yes (B52; docs/TAX_AUDIT.md) |
| Results reused: a client's CI computed once (B53); CI vs PI kept as evidence for the comparison engine (B54) | Yes |
| Average-rate rule for tax-deferred money; carryover character; surrender charges in the cash-out band | Yes (B27, B31, B32) |
| Allocation over time, proxy run, walk-forward (fixed portfolio and optimiser hook), data warnings | Yes (B33, B34) |
| HTML report (`report_html.py`) | Yes |
| Tests | 42 tests on generated clients (fresh random seed each run, replay with BT_SEED); on the final code: 504 edge-case runs (42 named cases x 12 seeds), 240 any-portfolio cases and 68 CI-vs-PI pairs (60 and 15 on the very last code), and a gateway soak of 18 clients / 54 PIs, all with 0 failures; tax sweep 900 households: federal and NIIT within 1 cent, carry-over exact |
| 0.5.0 | One rebalancing rule with the retirement engine, SR-1, in one shared file (B55) |
| 0.4.0 | Tax from tax engine v2 (B52), result cache (B53), comparison kept as evidence (B54) |
| 0.3.2 | Unstated fees equal on both sides (B50), labelled long-history pair with proxies (B51) |
| 0.3.1 | Holding swaps named (B46), every invalid input refused with a reason (B47), tax check runs in any clone (B48), CI compared as it is (B45) |
| 0.3.0 | Same risk by a resampling test (B39); cost basis estimated with a band (B40); rebalanced vs drift side by side (B41); exchange fee and trade-cost band (B42); full report and CI-vs-PI report (B44) |
| Fast after-tax model, PI fee band, Shiller check | Not built |

Section 4's after-tax rule for tax-deferred money is now the average rule (B27), replacing the marginal rate.
Decisions: `docs/DECISIONS.md`. Limits: `docs/LIMITATIONS.md`. Open questions: `docs/OPEN_QUESTIONS.md`.
