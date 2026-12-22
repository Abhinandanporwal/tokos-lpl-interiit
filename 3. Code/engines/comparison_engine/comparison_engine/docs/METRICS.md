> **V20 (30 Nov 2026): historical.** The scales, weights and modes described here were removed; the decision is the dominance rule (`docs/DECISION_DESIGN_V15.md`, `cmpengine/dominance.py`, thresholds in `dominance.conventions()`).

# Metrics: what every number is, where it comes from, how it is scored

Scored metrics feed one pillar each (weights inside the pillar in brackets). Display-only metrics are in the report but do not move the score (they are either already inside a scored metric or are descriptive). Money in the projection is in 2026 dollars; back-test money is nominal unless marked real.

## Scored
| Pillar | Metric | Source | 0-100 scale |
|---|---|---|---|
| B1 Downside resilience | max drawdown, after fees (40%) | back-test, full common window | 100 at half the client's loss limit or less, 0 at 1.25 x the limit |
| | monthly CVaR 95% (20%) | back-test | 100 at 0, 0 at half the loss limit |
| | worst 12 months (20%) | back-test | 100 with no 12-month loss, 0 at the full loss limit |
| | months to recover from the max drawdown (20%) | back-test | 100 at once, 0 at 36 months or never |
| B2 Risk-adjusted return | real after-tax CAGR (30%) | back-test | 50 = the CI, ±25 per 1%/yr |
| | Sharpe (20%) | back-test (T-bill) | 0 at 0, 100 at 1.0 |
| | Sortino (15%) | back-test | 0 at 0, 100 at 1.5 |
| | M² (20%) | back-test (VTI/BND mix at equal volatility) | 50 = the CI, ±25 per 1%/yr |
| | rolling after-tax win share vs the CI (15%) | back-test compare, longest rolling length | the share itself; CI = 50 |
| B3 Cost and tax efficiency | tax drag (35%) | back-test | 100 at 0, 0 at 2%/yr |
| | fee and trade-cost drag (35%) | back-test | 100 at 0, 0 at 2%/yr |
| | break-even of the Day-0 cost (30%) | back-test compare (historical month, else forward formula) | 100 at once / no cost, 0 at 10 years or never |
| R1 Retirement income security | plan success: every year's spending funded to the last age (50%) | projection, all paths | 0 at 50%, 100 at 95% |
| | mean share of lifetime spending unfunded (25%) | projection | 100 at 0, 0 at 10% |
| | 10th-percentile age the money runs out (25%) | projection | 0 at the withdrawal start age, 100 beyond the last age |
| R2 Wealth and legacy | median real wealth at the last age (45%) | projection | 100 = the best candidate, 0 at half of it |
| | 10th-percentile real wealth at the last age (30%) | projection | same, relative to the best |
| | probability the legacy goal is met (25%, only with a goal) | projection | 0 at 50%, 100 at 95% |
| R3 Lifetime tax and costs | median lifetime tax + costs (100%) | projection | 100 = the cheapest, 0 at 50% more (floor: 2% of wealth) |

## Suitability gates (pass / fail)
G1 loss tolerance (max drawdown ≤ the client's limit plus one bootstrap standard error of the fall, V13; warning above the limit), G2 risk direction (the back-test's resampling test against the client's less / same / more answer; direction only), G3 lock-up (exit-charge lock-up vs `liquidity.max_lockup_years`), G4 evidence (both engines returned a result).

## Display only (in the report)
- **Back-test:** asset mix, largest holdings, contribution by asset class, tax source (v2 calculations and fallbacks); CAGR gross / after fees / after tax, nominal and real; cumulative; end values (gross, after fees, after tax, cash-out today); volatility; downside deviation; drawdown dates; Ulcer index; VaR 95%; best / worst month and 12 months; share of positive months; Calmar; beta, alpha, information ratio, up / down capture vs 60/40 and S&P 500; equal-risk stock share; fees, trade costs, yearly tax (federal, state, NIIT), deferred tax at the end; turnover, holdings, HHI, top-10 share, locked share; rolling windows (worst, P10, median, P90, best, share losing money) per length; stress periods (return, drawdown, recovery); calendar years; versus the CI: after-tax end difference, win shares (overlapping and independent), break-even (historical, rolling-start spread, forward, required extra return), risk level with interval, dominance, waterfall, bands that can flip the sign, holding swaps. Charts: growth of $1 after tax, drawdown, rolling 12-month return.
- **Projection:** money-lasts probability; money left at 75, 85, 90; need coverage; lifetime federal and state tax; withdrawals by account pool; cash flow and spendable income by age; shortfall mean and years; depletion age P10, P25, median; wealth P10 / P25 / median / P75 / P90 / mean; wealth when withdrawals start; average spendable income; lifetime tax, lifetime costs, first-year tax; paired vs the CI: success difference with its paired standard error, paths funded by one and not the other, share of paths ending richer, end-wealth difference P10 / median / P90. Charts: share of paths with money left by age; wealth fan by age.
- **Transition and tax:** Day-0 cost total, share of value and by category (tax, spread, trade charge, surrender); Day-0 tax; yearly tax in the back-test; first-year and lifetime tax in the projection.
