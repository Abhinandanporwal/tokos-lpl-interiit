> **V20 (30 Nov 2026): historical.** The scales, weights and modes described here were removed; the decision is the dominance rule (`docs/DECISION_DESIGN_V15.md`, `cmpengine/dominance.py`, thresholds in `dominance.conventions()`).

# How the comparison engine decides the best portfolio

Written 20 Nov 2026. This is the core design decision of the comparison engine. Code: `cmpengine/scoring.py` (scales, gates, modes), `cmpengine/persona.py` (client facts and persona weights), `cmpengine/decide.py` (the decision and its reasons).

## 0. The problem

Every end-to-end run produces, for each candidate portfolio (the CI kept as it is, the advisor's PI, the optimiser's PI, any other PI):

| Source | What it tells us | Nature of the evidence |
|---|---|---|
| Transition engine | Day-0 cost of moving from the CI to the PI (tax, spreads, trade charges, surrender charges) | Certain, paid today |
| Tax engine (inside the back-test and the projection) | yearly tax and the tax drag of each portfolio | Rule-based, 2026 law |
| Back-test engine | what the portfolio would have done over the last ~10 years (Nov 2016 to Oct 2026): after-tax return, drawdowns, stress periods, risk-adjusted return, win share against the CI | Real history, but ONE decade (a bull market) |
| Retirement projection engine | what the client's plan looks like across many simulated futures to the last age: probability the money lasts, shortfalls, wealth and legacy, lifetime tax and costs | Forward-looking, model-based, many paths |

The two engines answer different questions. The back-test asks "did this mix behave well in real markets?". The projection asks "does this mix fund THIS client's life?". Neither can be dropped, and no single fixed split between them is right for every client: a 35-year-old saver and a 72-year-old retiree drawing 6% a year need different things from the same evidence.

## 1. The decision in five steps

```
 candidates ──► 1 SUITABILITY GATES ──► 2 SCORE six pillars on client-anchored 0-100 scales
                (pass / fail, CI too)        │
                                             ▼
                3 COMBINE by the chosen mode: FIXED | PERSONA | GOALS-PRIORITY
                                             │
                                             ▼
                4 INCUMBENCY HURDLE: a PI must beat the CI by more than the noise and switching margin
                                             │
                                             ▼
                5 ROBUSTNESS: all three modes, a weight sweep, a confidence grade
```

### Step 1. Suitability gates (no weights, pass or fail)
A portfolio the client cannot hold is never "best", whatever its score. Gates come from the client's own answers. The CI is gated too, so a report can say "your current portfolio already breaks your stated loss limit".

| Gate | Test | Source |
|---|---|---|
| G1 Loss tolerance | worst back-tested fall (max drawdown, after fees) is no more than 1.25 x the client's `risk.max_tolerable_loss`. Between 1.0x and 1.25x passes with a "near limit" warning | back-test, persona |
| G2 Risk direction | the PI does not break the client's answer "less / same / more risk than now" (the back-test's resampling test of the volatility ratio) | back-test compare |
| G3 Lock-up | money locked by surrender or exit charges does not stay locked longer than `liquidity.max_lockup_years` | back-test make-up |
| G4 Evidence | both engines returned `ok` for the candidate | engine status |

If no candidate passes every gate, the candidate with the smallest violation is shown as the "least unsuitable", the decision is marked `no_suitable_candidate`, and the report asks for an advisor conversation. Nothing is hidden.

### Step 2. Six pillars, each 0 to 100 on client-anchored scales
Every metric is turned into a 0-100 value with a stated scale. Where the client gave a number (loss limit, income need, legacy goal, horizon) the scale is anchored to it, so 100 means "fully meets the client's requirement", not "best of the three". Metrics without a natural anchor (wealth) are scored against the best candidate with a stated slope. Full list with scales: `METRICS.md`.

| Block | Pillar | Main metrics |
|---|---|---|
| Back-test | B1 Downside resilience | max drawdown against the client's loss limit, monthly CVaR 95%, worst 12 months, months to recover |
| Back-test | B2 Risk-adjusted return | after-tax real CAGR against the CI, Sharpe, Sortino, M2 against the CI, rolling after-tax win share against the CI |
| Back-test | B3 Cost and tax efficiency | tax drag, fee and trade-cost drag, historical break-even of the Day-0 cost |
| Projection | R1 Retirement income security | probability the plan is fully funded to the last age, share of lifetime spending left unfunded, bad-case (10th percentile) age the money runs out |
| Projection | R2 Wealth and legacy | median and bad-case real wealth at the last age, probability the legacy goal is met (when there is one) |
| Projection | R3 Lifetime tax and costs | median lifetime tax plus costs, against the cheapest candidate |

The Day-0 transition cost is already inside every outcome (a PI starts from the post-transition record, which is net of the cost), so it is NOT scored a second time; it appears through break-even (B3) and in the hurdle (step 4).

### Step 3. Three modes

**Mode FIXED (policy weights).** One stated split for every client: back-test block 40%, projection block 60% (`backtest_weight`, changeable), and fixed pillar shares inside each block (B1 40 / B2 40 / B3 20; R1 50 / R2 30 / R3 20). Use it when a firm wants one documented house rule for every client, or to compare clients on the same footing.

**Mode PERSONA (weights from the client; default).** The same six pillars, but each pillar's importance is derived from the client record by a published table of drivers. Every driver is a fact the client gave or a quantity computed from it. The back-test / projection split is NOT chosen; it falls out of the pillar weights.

| Driver (persona field) | Computed as | Effect |
|---|---|---|
| Funding pressure | yearly spending the portfolio must supply (income need less Social Security, pensions and other income at the start of withdrawals) / investable wealth | high pressure (5%+) raises R1 up to x1.6 and lowers R2; low pressure (2.5% or less) lowers R1 to x0.7 and raises R2 (a surplus is about wealth and legacy) |
| Time to withdrawals | `withdrawal_start_age` less today's age | 5 years or less (or already drawing): sequence risk, B1 x1.4, R1 x1.15; 20+ years: growth matters, B2 x1.25, B1 x0.85 |
| Loss tolerance | `risk.max_tolerable_loss` | 10% or less: B1 x1.5; 35% or more: B1 x0.8 |
| Legacy | `legacy_importance`, `legacy_goal_amount` | none x0.6, nice_to_have x1.0, essential x1.6 on R2; the legacy-probability metric is used only with a goal |
| Essential spending / guaranteed income | `essential_spending_share`, `guaranteed_income_preference` | share 0.7+ or a strong preference raises R1 (x1.25) and B1 (x1.1) |
| Stated objectives | `investment_objectives` | income -> R1 x1.25; growth -> B2 x1.2, R2 x1.15; capital_preservation -> B1 x1.3; tax_efficiency -> B3 x1.4, R3 x1.4; low_cost -> B3 x1.3, R3 x1.2; legacy -> R2 x1.3; liquidity -> B1 x1.1 |
| Near-term cash needs | `liquidity.needs` within 5 years, as a share of wealth | 10%+ of wealth: B1 x1.25 |
| Tax exposure | share of the CI in taxable accounts | 50%+: B3 x1.25, R3 x1.25 |
| Experience | `investment_experience` | beginner: B1 x1.15 (drawdowns drive selling at the bottom) |
| Life expectancy | `flags.short_life_expectancy` | R1 x0.75, B1 x1.15 |
| Evidence length | months in the common back-test window | fewer than 60 months scales the whole back-test block down by months / 60 (less history, less weight) |

Base importances before the drivers (a neutral client): R1 1.0, R2 0.6, R3 0.4, B1 0.8, B2 0.8, B3 0.4. Multipliers are applied and the six weights are normalised to 100%. The report prints the table for the client: every driver, its value and its effect.

**Mode GOALS-PRIORITY (no weights; suggested third mode).** A financial planner's "needs before wants" order. Candidates pass rung by rung; at each rung those materially worse than the best are dropped, those within the materiality margin stay:
1. Suitability gates (step 1).
2. Income security: probability the plan is fully funded. Margin: the larger of 2.5 points and twice the paired standard error of the difference (the same simulated paths are used for every candidate, so the error is computed path by path).
3. Legacy (only if the client has a legacy goal and calls it nice_to_have or essential): probability the goal is met, same margin.
4. Downside: back-tested max drawdown. Margin 3 points of drawdown.
5. Efficiency: real wealth at the last age, paired on the same paths. A candidate is dropped only if the best one leads it by more than 1% and more than two paired standard errors; among those left, the lowest Day-0 cost wins (keeping the CI costs nothing).
This mode needs no weights at all. It is the most explainable to a client ("both portfolios fund your retirement equally well, so we looked at which one protects you better in a crash ...").

### Step 4. Incumbency hurdle (when to keep the CI)
Switching is never free (tax, costs, the client's time) and the evidence is noisy. A PI replaces the CI only if:
* the CI fails a gate that the PI passes (a suitability reason), or
* the PI's total score beats the CI's by at least the hurdle: 3 points out of 100 (FIXED and PERSONA modes), or the PI survives a rung the CI does not (GOALS-PRIORITY mode).
Between two PIs within 1 point, the lower Day-0 cost wins. The answer is one of: `switch_to:<label>`, `keep_current`, `no_suitable_candidate`.

### Step 5. Robustness, every run
* All three modes are run and shown; the selected mode decides, the other two are a cross-check.
* Weight sweep: the back-test share is moved from 0% to 100% (FIXED pillar shares inside blocks) and the report shows the range of back-test weight over which each candidate wins: "the advisor PI wins for any back-test weight from 0% to 70%".
* Confidence grade: HIGH when all three modes agree and the winner's margin is at least twice the hurdle; MEDIUM when two of three agree or the margin is between one and two hurdles; LOW otherwise. LOW means: present the trade-off to the client, do not present a single answer.

## 2. Why this design and not another

| Option | Why not chosen as the decider |
|---|---|
| One fixed weighted score for every client | the same 40/60 split treats the 35-year-old saver and the 72-year-old retiree alike; kept only as the FIXED mode and as the sweep |
| Thresholds only (pass / fail on every metric) | throws away how far above or below a threshold a candidate is; kept only for suitability, where pass / fail is the right concept |
| Min-max normalisation across the candidates | with three candidates a 0.1% difference becomes 0 vs 100; scores change when an unrelated candidate is added. Our scales are anchored to the client, so scores are stable |
| A single utility function (CRRA certainty equivalent) | theoretically clean but needs a risk-aversion number the client never gave, and is hard to explain; the persona drivers carry the same idea transparently |
| The optimiser's own 10-year advantage rule | uses the optimiser's expected returns, not the evidence of the two engines; it is the optimiser's internal choice, the comparison engine is the independent check |

## 3. What a reader must not assume
* Scores rank candidates for THIS client; they are not grades of the funds.
* The back-test covers one decade, mostly a bull market; the projection depends on the price model's assumptions. Both are evidence, not guarantees.
* The FIXED mode's 40/60 and every scale anchor are stated conventions, changeable in `cmpengine/scoring.py` (`SCALES`, `FIXED_WEIGHTS`) and listed in `DECISIONS.md`.
