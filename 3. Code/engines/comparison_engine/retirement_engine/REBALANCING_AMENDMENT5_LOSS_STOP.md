# Round 2, Amendment 5: pre-registered test of the 6-month group band WITH a loss stop (written 2 Dec 2026, BEFORE any run)

Why: the pre-registered T7 re-check of the adopted rule (`gb3look@6`, Amendment 4) failed on the loss-limit breach share: +3.07 points on 30 clients against the frozen floor of 2 (clients that start right at their own loss limit drift over it between two looks). The user's decision (2 Dec 2026): test a loss stop and, if it passes, make it part of the rule; if it also fails, keep the adopted rule as the default and state the failed gate and the limitation plainly (the 'under review' label is then replaced by 'adopted with a known limitation').

## The candidate
`gb3stop@6` = the adopted rule (3-point band on asset groups, looked at every 6 months) **plus the stop of `proto_rules.py`**: at a look, also rebalance when drift alone has pushed the client's 1-year risk estimate (normal-approximation CVaR95 of the current class weights, the kit's `make_cvar_fn`) above the client's own loss limit, and only for a client whose day-0 estimate was at or below the limit (`cv_target <= loss`). Nothing else changes (trade planner, minimum trades, costs, targets). The stop has been tested only at a 3-month look (`gstop@3`, `gband_fric_stop@*`); **at a 6-month look it has not been run.** No parameter is tuned: band 3 points, look 6 months, limit = the client's own `max_tolerable_loss`.

## Clients and runs (all with the  engine of the kit, the same code and the same annuity package as every earlier round)
Policies in every group: `sr1` (today's rule), `gb3look@6` (the adopted rule) and `gb3stop@6` (the candidate); the first two are re-run so that every comparison is self-contained and the results of job 30916 are reproduced (a check of the pipeline, see below).
| Group | Clients | Settings | Seed base, chunks x paths | Role |
|---|---|---|---|---|
| X5_N30_T0 | the 30 clients of Amendment 4 (N09... N39 as listed there) | default | 8700, 3 x 200 | the clients on which the adopted rule failed: does the stop repair it? (seen: the failure was observed on these) |
| X5_N30_T7 | same 30 | `spending_mode = income_need` | 8700, 3 x 200 | same, under income-need spending |
| X5_F27_T0 | the 27 fresh F clients of the confirmation (`conf_fixed`: F01... F27) | default | 7000, 5 x 200 | **out of sample for the stop**: the adopted rule was confirmed on them (breach +0.04); no result of the stop has been seen on them. Does the stop hurt where the rule worked? |
Units: (30 x 3 x 3 policies) x 2 groups + 27 x 5 x 3 = 540 + 405 = 945.

## Decision rule (fixed now, computed with the frozen tools `analyse.py` / `PREREG_FROZEN_2026-12-01.json`, candidate `gb3stop@6` against `sr1`)
- **Reproduction check first:** for X5_N30_T0 and X5_N30_T7, `sr1` and `gb3look@6` must reproduce the results of job 30916 (same numbers, paired paths); if they do not, the run is invalid and is reported as such.
- **End wealth under T7:** the pooled measure of Amendment 4 (R = sum of differences / sum of baselines, bootstrap over clients, 4,000 resamples, seed 0; worse if R < -1% and -R > 1 SE). All other metrics, all other groups: exactly the frozen rule and floors (breach share floor 2 points).
- **The candidate PASSES if** (a) on X5_N30_T0 and X5_N30_T7 **no metric is worse** against `sr1`, **and** (b) on X5_F27_T0 **no metric is worse** against `sr1` and the frozen verdict is `candidate` (a material gain on at least one cost metric, so that the stop does not cost the saving).
- 2-standard-error readings are reported beside each verdict, not required. Failed or refused clients are reported, not replaced. Also reported (not decision metrics): the breach share and events of `gb3stop@6` against `gb3look@6`, the number of clients whose stop fired, per-client changes.
- **If it passes:** the rule becomes `gb3stop@6` (the engines then need the stop built in: it needs the client's loss limit and a risk estimate inside the shared rule, a separate step) and the 'under review' is removed. **If it fails:** nothing is changed automatically; per the user's decision the adopted rule `gb3look@6` stays the default, and the notes of the engines say that the pre-registered re-check failed on breach share, why, and that the stop did not repair it.
- Nothing in the frozen rules, floors, seeds or clients is changed after the first result.

---

## RESULT (2 Dec 2026, about 09:30 IST): the pre-registered test PASSED
Hub job 30954 (LPL_r23a_lossstop): 400 lines, 945 of 945 units, all exit 0, no FAILED record; the paired-paths guard passed for every group. Rule applied exactly as written above (`INTEGRATED_ENGINE_2026-11-17/loop/v32_work/hub/analyse_a5.py`, result `a5_result.json`).
- **Reproduction check: valid.** `sr1` and `gb3look@6` reproduce the results of job 30916 exactly on both N30 groups (1,800 arrays compared per group, 0 different).
- Candidate `gb3stop@6` against today's rule `sr1`, pooled over clients (breach in points, others relative to today's rule):

| Group | Clients | Rule (a)/(b) | Breach share | Events | Trade costs | Dollars traded | Lifetime tax | Plan lasts (points) |
|---|---|---|---|---|---|---|---|---|
| X5_N30_T0 | 30 | PASS | +0.40 | -51.5% | -29.6% | -30.9% | -4.1% | -0.044 |
| X5_N30_T7 | 30 | PASS | +0.40 | -48.4% | -28.0% | -30.6% | -3.4% | -0.033 |
| X5_F27_T0 | 27 | PASS | -0.29 | -40.4% | -18.6% | -13.8% | +0.1% | +0.063 |

- **N30, T7 end wealth (pooled R, amendment 4's measure): R = +0.87% (se 0.42%), not worse**; 12 of the 30 clients have a baseline end wealth under $1,000 (kept).
- **What the stop repairs:** the breach share against today's rule on the 30 clients falls from **+3.07 points (adopted rule `gb3look@6`) to +0.40 points** (floor 2); the four clients that rose by 14 to 30 points now rise by 5.0 (N31_HC195), 4.0 (N21_GB188), 3.5 (N25_GB196) and 0.9 (N23_GB194) points. The price is a few more rebalancing events: +0.29 events per path (T0) and +0.08 (T7) against `gb3look@6`, (events remain 52% and 48% below today's rule).
- **Out of sample (F27, no result of the stop had been seen): no metric worse; breach -0.29 points against today's rule** (the adopted rule without the stop: +0.04); events -40%, trade costs -19%; frozen verdict `candidate`.
- **PRE-REGISTERED RESULT: PASS** (a) N30 under T0 and T7: no metric worse; (b) F27 under T0: no metric worse and verdict `candidate`; run valid.
- **Scope:** the test ran the stop in the retirement projection (the kit's patch). Its use in the back-test engine, with a risk model handed in as a setting, was not separately pre-registered.
- Caveats (unchanged): the breach measure is a normal-approximation 1-year CVaR (understates the tail); the 30 clients are high-gain, mostly taxable-heavy; the stop was designed after seeing the N30 failure, which is why the F27 clients (not used to design it) were part of the rule.
- **Consequence (per the user's decision of 2 Dec 2026): the rule is the 6-month 3-point group band WITH the loss stop (`gb3stop@6`); it is built into retirement, back-test  and comparison  as SR-2 (`loss_stop`, default on). The adoption is no longer under review.** The frozen T7 label of the original verdict and the failed re-check of Amendment 4 stay on record.
