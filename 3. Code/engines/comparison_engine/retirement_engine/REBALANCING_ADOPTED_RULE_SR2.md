# Adopted rebalancing rule: 3-point group band, looked at every 6 months

Decision date: 2 Dec 2026. Decided by: the user, on an AI assistant's recommendation. Test name in the tools: `gb3look@6`. Replaces: SR-1 (today's rule) as the rebalancing trigger.

This file is meant to be enough, on its own, for someone who has to put this rule into the optimiser / projection engine: what the rule is, exactly how it works, how to check an implementation, why it was chosen, what it assumes, and where the evidence is thin.

## 1. Status and honesty note (read this first)
- **UPDATE 2 Dec 2026, about 09:30 IST (supersedes the next bullet): the review is closed. The loss stop was tested under a rule written before the run (`ROUND2_AMENDMENT5_LOSS_STOP.md`) and PASSED.** On the 30 clients on which the plain 6-month band failed, the breach share against today's rule falls from +3.07 to +0.40 points (floor 2) with the stop, events stay about 50% below today's rule; on 27 clients not used to design it no metric is worse (breach -0.29 points, events -40%). **The adopted rule is therefore the 3-point group band looked at every 6 months PLUS the loss stop** (`gb3stop@6` in the tools; `loss_stop`, default on, in the shared rule SR-2 of retirement, back-test  and comparison). Sections 2 to 11 below describe the band as first adopted; read them together with section 13.
- *(History, superseded by the first bullet:)* **UPDATE 2 Dec 2026, 07:35 IST: the pre-registered T7 re-check FAILED, on breach share (see 8.5).** On 30 unused clients the adopted rule's loss-limit breach share was 3.07 points worse than today's rule (frozen floor 2 points), driven by clients that start right at their own loss limit. The end-wealth artifact itself is resolved. **Under the rule written before the re-check, the adoption is to be revisited with the user; it has not been changed or withdrawn.** Treat the rule as adopted but under review until that is settled.
- **The user adopted this rule on 2 Dec 2026.**
- **The formal pre-registered adoption gates were NOT all passed.** The frozen rule from `ROUND2_PREREG.md` gave the verdict "keep today's rule", because under one secondary test (T7, income-need spending) the frozen analysis labelled this rule "reject". We believe that label is a calculation artifact (see section 8.3), but it is what the frozen rule produced. Adoption is therefore a **judgment call that overrides one frozen label**, not a mechanical result.
- Every post-hoc reading of that test (labelled post-hoc, written down before running) passes. A pre-registered re-check of T7 on fresh clients with a measure that cannot divide by zero **was run and failed on breach share** (see 8.5 and section 11).
- What the rule delivers is **cheaper rebalancing with about the same risk control**, not better client outcomes (section 6).

## 2. The rule in plain words
1. **Look** at the client's portfolio **every 6 months** (end of month 6, 12, 18,...). Today's rule looks every 3 months.
2. **Measure** drift on **five asset groups**, not on every asset class: equity, fixed income, cash, alternatives, balanced funds. For each group, compare its share of the portfolio now with its target share.
3. **If any one group is more than 3 percentage points away from its target, rebalance. Otherwise do nothing.** Today's rule rebalances when any single asset class is more than 10% (relative) off its own target.
4. **When it rebalances, do exactly what today's rule does:** trade every asset class back to its target, with the same trade planner, account order, lot order, minimum-trade and cost rules. **Only the trigger changes.**

## 3. Exact specification

### 3.1 Parameters
| Parameter | Value | Today's rule (SR-1) |
|---|---|---|
| `calendar_months` (look interval) | **6** | 3 |
| Band type | **absolute, on asset groups** | relative, on asset classes |
| Band width | **3 percentage points** of the portfolio (`0.03`) | 10% of each class's own target (`band_relative = 0.10`) |
| Group map | see 3.2 | none (class by class) |
| What is traded when triggered | every class back to target (`bands_return_to = "target"`) | same |
| Everything else | unchanged engine defaults (3.4) | same |

The 6-month look interval and the 3-point band are **fixed numbers for everyone**. They were not tuned per client and must not be. Persona-dependent versions were tested in Round 2 and not adopted (section 5).

### 3.2 Group map (class to group)
| Group | Classes |
|---|---|
| equity | `us_large_cap`, `us_growth_nasdaq`, `us_total_mid_small`, `international_equity`, `individual_stock`, `real_estate_listed` |
| fixed_income | `bonds_nominal`, `tips` |
| cash | `cash_and_t_bills`, `bank_deposit_cd` |
| alternatives | `gold_and_commodities`, `crypto` |
| balanced | `balanced_target_date` |
| other | any class not listed above (each such class falls into one shared group named "other") |
This map is `GROUPS` in `02_code/round2_tools/tools/proto_rules.py`. It is an **assumption to review**: it follows how the engine's generator assigns market paths (e.g. `individual_stock` has no path of its own and uses `us_large_cap`). Check it against the engine's path generator before relying on rules that touch those classes.

### 3.3 Trigger definition
Let `tgt[c]` be the target weight of class `c`, `val[c]` its current value, `total` = sum over the **tradable** accounts (the engine's `tradable`: in-scope taxable, tax-deferred and Roth accounts; no annuities, no inherited IRAs, no held-away accounts).
```
at the end of calendar month m (m counted from 1 in the first month of the projection, no break between years):
    if m % 6 != 0:  do nothing
    if total <= 0:  do nothing
    for each group g:
        now[g] = sum over classes c in g of val[c] / total
        want[g] = sum over classes c in g of tgt[c]
    if any |now[g] - want[g]| > 0.03 (+ 1e-12):  rebalance (call the engine's own planner: every class back to target)
    else:  do nothing
```
Notes: the band is on a group's **total** weight, so a move from one equity class to another equity class never triggers it. A group made of a single class (cash, balanced) behaves like a class band of 3 points. **Targets** are the engine's default: the starting mix of the tradable accounts by class, constant over time (no glide path).

### 3.4 What stays exactly as it is today (unchanged engine behaviour)
- Account order: tax-advantaged accounts trade first; lots with the highest basis per dollar sell first (`lot_order = highest_basis_first`).
- Small trades: a leg under 0.5% of the tradable portfolio, or costing more than 1% of itself, is skipped.
- Costs: product trade charge + half spread + exchange fee per leg from the cost table (`base` case); bank deposits and CDs are free.
- Trades happen at the end of the month; gains realised in taxable accounts go into that year's tax; wash sales and tax-loss harvesting are **not modelled**.
- Held-away accounts are never traded.

## 4. How to put it into the engine
The rule is shared by the retirement projection and the back-test engine: both call `shared_rebalance.outside_band(...)` from the **same file** (`retirement/shared_rebalance.py`, `btengine/shared_rebalance.py`). So the change must be made **identically in both**, and the SHA-256 fingerprint (`shared_rebalance.sha256`) and its test must be updated deliberately.
1. **Settings:** add a group band to the `rebalancing` settings block, for example `band_group_absolute: 0.03` and `group_map` (default as in 3.2); set `calendar_months: 6`, `band_relative: None`. Validate in `config`. Update `describe` and bump the rule id (suggest `SR-2`, with its date).
2. **Trigger:** in `outside_band(cfg, accounts, tgt)`, when `band_group_absolute` is set, compute group weights as in 3.3 and return True if any group is out of band. `check_due` already returns True on every `calendar_months`-th month when `calendar_months` is set, so no change is needed there.
3. **Planner:** do not change `plan_lines`, `filter_and_cost` or the lot sale. The test harness proved the trigger can be changed without touching them.
4. **Reference implementation (test patch):** `install` in `02_code/round2_tools/tools/proto_rules.py` replaces `outside_band` at run time (policy `gb3look`, `fixed_band = 3.0`, look interval 6 via `settings_for`). The engine change should give the **same results** as that patch.
5. **Keep the old rule available:** `calendar_months: 3, band_relative: 0.10, band_group_absolute: None` reproduces SR-1 exactly. That is the rollback.
6. **Process (project rules):** engine versions go only in the engine branches, nothing on `main`, push only on the user's word, never touch colleague' branches.

## 5. Acceptance checks for an implementation
**Checks that need no numbers:**
1. With SR-1 settings, results are identical to the unchanged engine.
2. Rebalancing events differ between SR-1 and the new rule. If they are identical, the new trigger is not active.
3. A drift inside one group (equity class A up, equity class B down, group total unchanged) does **not** trigger.
4. The engine's fingerprint test is green after the deliberate update.

**Reference numbers ( engine, commit 4bf0e81; annuity package v2.1; same seeds; they must match to rounding).** "events" = rebalancing events per path; "funded" = share of paths where the plan lasts.
| Client / seed | Rule | events | dollars traded | trade costs | funded | mean lifetime tax | median end wealth |
|---|---|---|---|---|---|---|---|
| G07_GB169 (400 paths, seed base 2000) | today's rule | 34.13 | 1,660,337 | 2,007 | 0.8875 | 488,540 | 2,225,638 |
| | new rule | 3.70 | 726,360 | 625 | 0.8850 | 438,158 | 2,214,493 |
| G08_GB178 (400 paths, seed base 2000) | today's rule | 49.50 | 2,259,417 | 2,257 | 0.5925 | 2,010,125 | 398,008 |
| | new rule | 15.97 | 1,621,750 | 1,044 | 0.6025 | 2,009,129 | 447,258 |
| F01_FR091 (1,000 paths, seed base 7000) | today's rule | 21.38 | 1,462,757 | 1,865 | 0.9840 | 447,598 | 1,110,375 |
| | new rule | 21.92 | 1,412,289 | 1,837 | 0.9840 | 447,105 | 1,113,829 |
| F10_GB039 (1,000 paths, seed base 7000) | today's rule | 63.88 | 4,066,086 | 3,385 | 0.8060 | 3,062,968 | 4,200,116 |
| | new rule | 30.78 | 3,594,737 | 2,590 | 0.8040 | 3,071,938 | 4,238,994 |
How to rerun: the plans and seeds are in `02_code/codes_r21/rebal_r21/plan.json` and `codes_r22a/.../plan.json`; run with `02_code/round2_tools/run_package_local.py` (or on the hub, as in `(internal note removed)`). Results used here: `ROUND2_RESULTS/merged/`.

## 6. What the rule does and does not do
- **Does:** about 40% fewer rebalancing events, about 14% to 21% fewer dollars traded, about 19% lower trade costs; risk control (portfolio kept near target, loss-limit breaches) nearly as good as today's rule.
- **Does not:** improve the chance the plan lasts or lower lifetime tax in any reliable way. Per-client effects on those are small and mixed.
- **Not uniform across clients.** About 4 in 5 clients see clearly fewer events (30 of 39 in the screen, 25 of 27 fresh, 55 of 66 under the second return model). A few see no change, because today's rule hardly trades them, and a few see **more** events (up to about +21%, e.g. E01_GB045). The reference table above includes one such client (F01_FR091).
- **Costs of the rule:** the portfolio is allowed to drift further between looks (on average +0.5 points, +1.1 points in bad cases, in group weights) and a fast move between two looks is not caught until the next one (up to 6 months).

## 7. Why we chose it
1. **Rebalancing is about risk, not return.** In the screen, never rebalancing ended with a higher median end wealth (about +4%, 27 of 37 clients) and about the same chance the plan lasts (+0.15 points, standard error 0.36), but left the portfolio about 7 points from target on average (16 points in bad cases), had 4.6 points more loss-limit breaches and about 5.6% lower 5th-percentile end wealth. The frozen rule rejected "never rebalance" on risk. So the question is how cheaply to buy the risk control.
2. **This rule buys it more cheaply.** It cuts trades by about 40% and trade costs by about 19% while breaches changed by +0.57 points (screen) and +0.04 points (fresh clients) and mean drift by about +0.5 points.
3. **It is the cheapest of the candidates that held up.** Looking every 6 months removes more events than the same band looked at every 3 months (about -41% vs -27% on fresh clients) and a 12-month look also passed (a plateau: neighbouring values both pass).
4. **Simpler rule.** Two fixed numbers, no per-client formula. The persona-dependent versions added complexity without earning it: the loss stop added almost nothing on top of the plain band, and the cost-aware band was rejected on fresh clients (lifetime tax 1.5% worse).
5. **No client is hurt in a way we could measure.** On fresh clients no client's chance of the plan lasting fell by more than 0.2 points. The worst fall anywhere was 1.25 points (H10 in the screen, about 1.5 standard errors; H18 under the second return model, about 1.2 standard errors). One client in 39 and one in 66 fell by more than a point.
6. **The user chose to adopt it** after the evidence and its limits were laid out, knowing the one frozen gate (T7) was not formally passed.

## 8. Evidence
All comparisons are paired: the new rule and today's rule run on the **same simulated market paths** for the same client. Effects are candidate minus today's rule. "se" = standard error across clients. Floors for "material" were frozen in `PREREG_FROZEN_2026-12-01.json` before any result.

### 8.1 Headline numbers
| Test set (seed) | Plan lasts | End wealth | Lifetime tax | Trade costs | Events | Dollars traded | Verdict (frozen rule) |
|---|---|---|---|---|---|---|---|
| Screen, 39 clients (2000) | +0.04 pts | +0.2% | -1.2% | -19% | -40% | -21% | candidate |
| **Fresh, 27 clients (7000)** | +0.07 pts (se 0.05) | +0.6% | +0.1% | -19% | -41% | -14% | **candidate** |
| Second return model, 66 clients (9000) | -0.02 pts | +0.4% | -0.6% | -19% | -40% | -18% | candidate |
Fresh-client risk measures: breach share +0.04 points, mean drift +0.56 points, 95th-percentile drift +1.23 points. Screen: breach +0.57 points, mean drift +0.52, 95th-percentile drift +1.10.

### 8.2 Robustness checks
- **Candidate on fresh clients at 2 standard errors too.**
- **Without the largest-gain client** (F05_FR077 fresh, H18 in the others): still a candidate.
- **By account type** (9 fresh clients each): taxable-heavy, IRA-heavy and mixed are all candidates.
- **Secondary tests, 22 high-gain clients:** default (T0), highest-basis-first withdrawals (T1), cash-flow steering (T2), trade costs halved (T4a) and tripled (T4b): all stay candidate. Friction-constant tests (T6) were run on the cost-aware band, not on this rule. Per-path risk (T8: worst drawdown, volatility, 5th percentile end wealth): differences tiny and mostly within noise.
- **T5:** 64 of 66 clients hold money away from the rule's reach; for 51 clients more than 10% of wealth and for 32 more than 30%.

### 8.3 The one failed test (T7) and the post-hoc readings
Under income-need spending (T7) the frozen analysis says **reject** (end wealth "worse"). Cause: 9 of the 22 clients have a baseline end wealth under $1,000 (as small as $10^-14), because they spend everything. End wealth is measured as a percentage of that baseline, which blows up (down to -7.7 x 10^14 for one client). In dollars the new rule ends about **$217,000 higher** (standard error $206,000).
| Reading | Result |
|---|---|
| (a) Frozen: all 22 clients | **reject** (artifact) |
| (b) 13 clients without the 9 (post-hoc) | candidate |
| (c) 13 + 9 replacement clients screened on baseline wealth, different seed (post-hoc, `ROUND2_AMENDMENT3_POSTHOC.md`) | candidate, no flip vs the default test |
| (d) All 22, with a measure that cannot divide by zero (pooled differences over pooled baselines) | +1.99% (se 1.25%): not worse |
The replacements are a different population (38% of high-gain candidates also run out of money under this test) and their own end-wealth effect is about zero, so the end-wealth gain in readings (a) to (d) is within the noise.

### 8.5 Pre-registered T7 re-check on 30 unused clients (07:18 to 07:35 IST): FAILED on breach share
Written down before the run: `ROUND2_AMENDMENT4_T7_RECHECK.md`. 30 unused high-gain clients, seed 8700, 3 x 200 paths, today's rule vs the adopted rule, under income-need spending (T7) and default settings (T0). Zero-wealth clients were kept (12 of 30 under T7); end wealth was measured with the pooled, divide-by-zero-safe ratio. Hub job 30916, 360 of 360 units, exit 0.
| | T7 | T0 |
|---|---|---|
| End wealth (pooled R) | +0.88% (se 0.42%): not worse | +0.50% (se 0.45%): not worse |
| Plan lasts | -0.033 pts (se 0.055) | -0.044 pts (se 0.045) |
| Trades / costs / dollars traded | -50% / -29% / -32% | -54% / -31% / -32% |
| Lifetime tax | -3.5% | -4.2% |
| **Breach share (floor 2 points)** | **+3.07 pts: worse** | **+3.07 pts: worse** |
**What drives it.** Four clients rise by more than 10 points (N31_HC195 +30.1, N21_GB188 +23.8, N25_GB196 +18.0, N23_GB194 +14.3); the three largest give 78% of the mean (without them +0.75 points). All start with a day-0 risk estimate only 0.002 to 0.015 below their own loss limit, so the drift the wider band allows pushes them over it; today's tighter 3-month rule kept them inside. 17 of the 30 clients are above their limit on every look already (unaffected) and 9 never breach. So the cost is concentrated in clients who sit right at their loss limit. The earlier sets showed the same direction but smaller (+0.57 points screen, +0.04 points on 27 fresh clients). The loss-stop variant (`gstop@3`, rebalance whenever drift alone pushes the risk estimate past the limit) had breach -0.53 points on the 27 fresh clients; it was **not** tested at a 6-month look and not on these 30.

### 8.4 What was run
Engine: retirement  (`<owner>/repository`, branch `retirement_engine_versions`, commit `4bf0e81`). Hub jobs 30850 (gate), 30854 (screen, 3,510 units), 30866 and 30880 (confirmation, 1,546 and 1,285 units), 30901 and 30903 (post-hoc, 342 and 144 units). All exit 0; every paired-paths check passed. Full report: `ROUND2_FINAL_REPORT.md`; raw results `ROUND2_RESULTS/`.

## 9. Assumptions
1. **Simulated returns.** Results come from the engine's scenario generator (default) plus one second return model (`borrowed_long_run`). In these models riskier assets earn more on average, which is why never rebalancing ends higher in the typical case. If expected returns were flatter, comparisons with doing nothing could change. The comparison between the two *rules* is less sensitive to this.
2. **Clients are synthetic personas** (FR, GB, HC client sets; 66 used), valued on 2026-11-07, with present-law 2026 tax rules fixed for the whole horizon (no future law changes) and no wash-sale modelling.
3. **Only the trigger changes.** Targets are the starting mix of the tradable accounts, held constant; trade size, account order, lot order and costs are the engine's.
4. **Group map and aliases** (section 3.2) are as the engine's generator assigns market paths; not independently verified.
5. **Costs** come from the cost table's `base` case; the non-tax friction constant (0.2% of dollars traded) was used only in persona-dependent variants that were not adopted.
6. **Risk limits:** "breach" and the stop use a normal-approximation 1-year CVaR that understates the empirical tail; breach shares are lower bounds. The adopted rule does not use that stop.
7. **Today's rule is the baseline** exactly as shipped in  (look every 3 months, 10% relative band, back to target).

## 10. Limitations
### Of the rule
- **Clients who start right at their own loss limit can drift over it** (8.5): on 30 unused clients the breach share rose 3.07 points on average, 14 to 30 points for four clients. The rule has no stop for this.
- Wider drift is tolerated and a shock between two looks waits up to 6 months; the loss-stop variant (which reacts to a breach) was not adopted because it added almost nothing in the tests.
- Benefit is operational (fewer trades, lower costs), not a better client result; the cost saving is a small share of wealth.
- Uneven across clients: some see no change or slightly more events.
- No tax-loss harvesting, no wash-sale rules, no glide-path targets, no per-client tuning, no treatment of held-away money (most clients hold some, so the rule controls only part of their wealth).

### Of the evidence
- **One frozen gate (T7) not passed**; the rule was adopted by judgment (section 1). The post-hoc readings were designed after seeing the result, even though their rules were written before the runs.
- **Small effects.** Plan-lasts and tax differences are within noise for most clients; the reliable effects are on trades and costs.
- **Sample.** 39 development clients, 27 fresh clients (9 per account type), 66 for the second return model; 200 to 1,000 paths per client; the FR client set has no unused high-gain clients left; 18 of the 20 hold-out clients came from FR.
- **Synthetic clients and one engine version.** Real clients, other return assumptions, or client behaviour (for example panic selling) are not covered.
- **H18 flagged in Round 1:** its chance of the plan lasting fell by 1.3 to 2.1 points under the plain 3-point band; for the 6-month band the fall was 0.75 to 1.25 points, within about 1.2 standard errors. Worth watching.
- **Not tested on fresh clients:** persona-dependent settings that were eligible in the screen but cut by the top-3 finalist limit (`gband_loss@3`, `gband_fric_stop@3/4/5`, `gband_fric_loss_stop@3/4/5`, `gstop@5`); some looked as good as the adopted rule in the screen. They may beat it; we do not know.
- X02 (married filing separately) cannot be run by  and was never tested.

## 11. Open items and what would make us revisit
1. **Run and FAILED on breach share (8.5): the adoption must be revisited with the user.** Options: keep the rule and accept the breach cost for clients at their limit; add a loss stop to the 6-month rule (not yet tested); or return to today's rule. A stop version should be tested on these 30 clients under a written rule before choosing.
2. Test the persona-dependent settings listed above on fresh clients (a possible Round 3).
3. If the team wants a definitive answer on rebalancing versus doing nothing: a dedicated test with several return assumptions and a client-behaviour scenario.
4. Review the group map (3.2) against the path generator.
5. Revisit if the engine's cost table, return model or tax rules change materially, or if real-client monitoring shows more drift-related breaches than the tests did.

## 12. Where everything is (run-kit folder)
`ROUND2_FINAL_REPORT.md` (full results, all gates, post-hoc addendum) · `ROUND2_AMENDMENT3_POSTHOC.md` · `ROUND2_RESULTS/` (all result files, merged files, `round2_report.json`) · `unzipped/LPL_RESUME/01_original_handoff_and_logs/` (`ROUND2_PREREG.md`, `SPEC_candidate_rules.md`, `FINAL_COMPILATION.md`, `results_template/DECISION_LOG.csv`) · `unzipped/LPL_RESUME/02_code/round2_tools/tools/proto_rules.py` (reference implementation) · `(internal note removed)` (how to run on the IMC hub).

## 13. The loss stop (added 2 Dec 2026, after Amendment 5)
At every look (month 6, 12, 18...), in addition to the 3-point group trigger of section 3.3: **rebalance when drift alone has pushed the client's 1-year risk estimate above the client's own loss limit**, but only for a client whose risk estimate at the target mix was at or below the limit.
- Risk estimate: normal-approximation 1-year CVaR95 of the current class weights, `-(w.mu - 2.0627 sqrt(w' S w))`, with `mu` and `S` the mean and covariance of the market model's 12-month compounded class returns pooled over all paths (the engine's own scenario set; a class without a path of its own uses its alias: `individual_stock` -> `us_large_cap`, `bank_deposit_cd` -> `cash_and_t_bills`). Limit: the persona's `risk.max_tolerable_loss`.
- Built in: `retirement/shared_rebalance.py` (= `btengine/shared_rebalance.py`): setting `loss_stop` (default true; false = the band alone, a risk-model dict = a model handed in), `model_from_annual_returns`, `risk_from_model`, `outside_band(cfg, accounts, tgt, risk=None)`. The retirement engine builds the model from its scenario set; the comparison engine builds it once from the full scenario set and hands the same model to the projection and to the back-test of every candidate (the back-test alone has no scenario set: without a model it applies the band only and says so).
- Rollback to today's rule: `calendar_months` 3, `band_relative` 0.10, `band_group_absolute` null, `loss_stop` false.
- **Reference numbers for the default (band + stop)**, same plans and seeds as section 5, run on the lab desktops with the engine (retirement): G07_GB169 (400 paths, seed base 2000): events 4.92, dollars traded 788,372, trade costs 708, funded 0.8875, mean lifetime tax 442,291, median end wealth 2,214,493; G08_GB178: identical to the band alone (events 15.97, 1,621,750 traded, costs 1,044, funded 0.6025, tax 2,009,129, median end wealth 447,258). The band-alone and SR-1 rows of section 5 are reproduced exactly by `loss_stop` false and by the SR-1 settings.
- Scope of the evidence: Amendment 5 tested the stop in the retirement projection only. Its use in the back-test, through a risk model handed in as a setting (the comparison engine builds one model from the full scenario set and hands it to both engines), follows from the shared-rule design and was not separately pre-registered.
- Evidence: `ROUND2_AMENDMENT5_LOSS_STOP.md` (pre-registered rule, then the result). Limits unchanged: the risk estimate understates the tail; the stop is for clients that start at or inside their limit; a client that starts above its limit is not touched by it.
