# LPL improvement loop: protocol (written 25 Nov 2026, BEFORE round 1; frozen except by the change rule at the end)

## 1. Purpose
For a client whose current portfolio (CI) can be improved, the pipeline should recommend a proposal (PI) that is clearly better. It should say "keep" only when keeping is the right answer. "Keep" counts as trustworthy only if the pipeline also catches a damaged CI (planted-flaw suite).

## 2. What the loop may change
- Proposal generator (risk-matched: volatility and real worst fall at or below the CI's plus one bootstrap SE; maximise after-tax growth net of costs; several candidates per client).
- The end-to-end runner (optimiser -> transition -> back-test -> projection -> V15 decider), data handling, speed, reports.
- The decider (V15 rules) ONLY under section 6.

## 3. Data split
- **Development (the loop may read results):** 38 clients in `shared_inputs/dev_clients/`, the planted-flaw suite (`builder_r2/blind/`).
- **Holdout (the loop NEVER sees results):** the 62 unused clients of CLIENTS_100 and held-out time windows (the last 2 years of each back-test window, plus a different bootstrap seed). The lead reads the holdout ONCE per round, on frozen candidates, and publishes only the aggregate scores in section 4.
- Sealed key of the planted flaws (`builder_r2/SEALED_KEY.csv`) stays closed until the blind recommendations are recorded.

## 4. Scores (fixed now; every round is judged on these only)
On the holdout, with the V15 decider:
- S1 **winners**: share of clients with verdict "switch" to a PI that is better at risk NOT above the CI's (risk-matched). Higher is better. A switch that breaks the risk limit counts as a failure (S1 = 0 for it).
- S2 **honest keeps**: of the "keep" verdicts, share where no candidate PI is better at equal risk (checked by a separate test the decider does not use: paired bootstrap on net-of-cost after-tax end wealth at <= CI risk). Must not fall.
- S3 **planted flaws**: share of damaged cases not kept; share of controls kept. Both must be 100% at the end; no case may regress.
- S4 **stability**: same verdict on a second seed and on 200 paths. Must be >= 90%.
- S5 **cost**: Param core-seconds per client (lower is better), reported, not a gate.
A round counts as an improvement only if S1 rises or holds, S2, S3, S4 do not fall, and the change has a financial rationale (section 6).

## 5. Roles (Codex workers via Orca; lead = Claude)
- **Builder** proposes a change and builds it in its own folder.
- **Critic** (works blind first: writes its tests and attack list before reading the Builder's change) tries to break it: overfitting, leakage, cost/tax realism, cases a real client would hold on purpose.
- **Strategist** argues from finance (what a competent adviser would do and could defend on stage) and rejects changes with no economic story.
- **Lead (referee):** runs the pipeline on Param, reads the holdout once, applies the scores, records the decision. The advisor tool (the stronger reviewer, Opus 5.5, the user's instruction of 25 Nov) reviews the work after EVERY round, before the round is declared done and before its decisions are adopted; its advice and my response are logged. Workers never push, never use Param/IMC hub/logins, never touch frozen data or git.
- A change is adopted only if the Critic and the Strategist cannot find a defect after one rebuttal round and the lead's scores pass. Otherwise it is rejected and logged with the reason.

## 6. Decider change rule (the user's decision of 25 Nov 2026)
The V15 rules MAY change, but every change must:
1. have a written **financial rationale** that a finance jury would accept in Guwahati (what real-world principle, not "it improves the score");
2. be **general**: no client id, no threshold fitted to a number seen on the development set; any constant must come from a stated convention or from a standard error, not tuned;
3. pass a **no-overfit test**: improvement on the holdout, not only on development; effect on the planted-flaw suite and the controls; sensitivity to seed and paths;
4. be **logged** in `DECISIONS_LOG.md` with before/after verdict counts and the Critic's and Strategist's objections.
Changes that raise "switch" counts without S2 holding are rejected on sight.

## 7. Operating rules
- No push, ever, until the user says. All commits local; heavy compute on Param only (cpu/hm partitions, jobs named LPL_*, right-sized with `--durations`); never cancel others' jobs.
- User logs in to Param before leaving; when the session ends, heavy jobs queue and the loop continues with light work.
- Runs until the user places the file `LOOP_2026-11-24/STOP`. Each round: plan -> workers -> lead build/run -> scores -> advisor -> log. Alarm and push notification only at the end.
- Everything the lead decides alone is written in `DECISIONS_LOG.md` (what, why, alternatives) so the user can review later.

## 8. AMENDMENT A1 (25 Nov 2026, before any score is read; from the advisor's review)
1. **Controls and marginal cases (S3):** success is "same verdict as the unmodified base client's own run" (for F0 controls and F5 marginal cases), not "keep". Damaged cases (F1-F4) succeed when the verdict is not "keep" or, if the pipeline's proposal is not better at equal risk, the report flags the damage. The loop exists to find real switches, so rewarding "keep" is wrong.
2. **Holdout split:** the 53 holdout clients that have an optimiser answer (+ 9 with none, counted as "keep") are split with seed 20261125 into **validation (26, read every round)** and **sealed (27, read once, when the user returns, or when a decider change must be judged)**. Split file: `INTEGRATED_ENGINE_2026-11-17/loop/holdout_r0/split.json` (lead only). Any decider change is judged on the sealed set.
3. **One risk definition:** reuse the optimiser's D1 rule (`optengine/core/risk_rule.mark`: worst weekly fall within the loss limit L; weekly volatility of the PI versus the CI by a paired bootstrap (1,000 resamples, 95%): "less" = interval below 0, "same" = not wholly above 0, "more" = no direction limit), following the persona's own direction. No new constant. D-004's wording "CI + 1 bootstrap SE" is replaced by this rule; for "more" clients the D1 rule imposes no volatility limit (only L), logged here.
4. **Held-out time windows:** only if the back-test can truncate its window; otherwise dropped (to be checked in round 1; until checked, S1 to S4 use the client split and a second seed only).
5. **S2 (honest keeps)** needs a named, tested script (`pipeline/honest_keep_check.py`): for every "keep", is there a candidate with higher after-tax net return and lower or equal D1-passing risk found by an independent search? Built in round 1; until it exists S2 is reported as "not measured".
6. **Decider changes** are scored under the old and the new decider on the same frozen candidates, and judged on the sealed set.
7. **Round 0 (baseline):** today's pipeline + V15 on the holdout clients (job LPL_h0_cpu), before any code change. Findings of the cheap diagnostic (dev set, rows of the optimiser campaign): of 38 clients, only 7 have a feasible trusted PI with CVaR at or below the CI's and higher net return; 21 have one if the D1 rule is ignored; 26 have any PI with higher net return at any risk. So the candidate set is thin: the lever is a risk-matched generator (and passing several PIs to the decider), not only the selection step.

## 9. AMENDMENT A2 (25 Nov 2026, after the first blind read)
S3 detection is computed on cases fixable within the pipeline's scope (D-010). Round-1 baseline of S3: 0 of 2 fixable damaged cases detected (B02 weak, B11), controls and valid marginal cases all kept (as expected). Scope-limited cases (B06, B10) are reported separately until an in-plan generator exists. Round-1 baseline of S1 on validation: 1 of 26 (round 0). Everything else as before.

## 10. AMENDMENT A3: PRE-REGISTRATION OF THE SEALED READ (25 Nov 2026, before any sealed result is read for a decision)
- The 27 sealed holdout clients are NOT read by any script, summary or reply until the lead runs the one sealed read below. (The stage-B2 job already computed their outputs, in `INTEGRATED_ENGINE_2026-11-17/loop/param_pkg/r_811319`; no script may loop over the whole holdout; `holdout_read.py` reads one part at a time and the sealed part only with `--part sealed`, once.)
- Arms to be read, in this order and nothing else: (1) CONTROL (current engine, lead PI only, `_ctl` entries of stage B2 and later equivalents); (2) TREATMENT D-012 with one proposal (`v15k1`); (3) TREATMENT D-012 with up to three proposals (`v15`), plus its second seed (`v15s2`).
- Counting rule: a switch counts only if it holds on `v15s2` with the same winner AND is material (D-019: money gain at least 1% of investable wealth, or funded probability up by at least one point). Report also the floor sensitivity at 0.5%, 1% and 2%.
- Method: D-019 will be measured by a REAL run with `overlay_loop_r2` (not by the offline re-decision script, which was only an estimate).
- Pre-conditions: (a) the CL016 question is settled (D-020/D-021), (b) the Critic and Strategist have reviewed D-019 and the advisor has reviewed it, (c) the round-4 planted suite has run.
- The sealed read happens ONCE; whatever it shows is reported plainly, including a null result.

## 11. AMENDMENT A4 (25 Nov 2026 21:02; from the advisor's review of Round 10; written BEFORE any sealed result is read; supersedes the stack/denominator/third-seed details of A3)
1. **Frozen configuration for the sealed read:** generator = overlay_opt_r2 (D-012, A7, A8, A9, A10 as it stands); decider = overlay_loop_r2 + r3 + r4 (D-019, D-025, D-026) and, only if adopted after its real dev run and the Critic's review, + overlay_loop_r6 (D-031, floor base = max(today, CI projected end wealth)). Not in the stack: r5 / D-030 (withdrawn). The 0.5% / 1% / 2% floor sensitivity uses the same base as the adopted floor.
2. **Third seed (D-027b):** arm v15s3 (seed 20261122, 200 paths) is run on EVERY holdout client in the same job as v15 and v15s2, so no sealed result is read twice. Primary count = switch on v15, v15s2 AND v15s3 with the same winner and material (D-019/D-031). The two-seed count (v15 + v15s2, same winner) is reported next to it.
3. **Fresh computation:** the stage-B2 outputs in r_811319 were made with older engines and are NOT used for the sealed read. Stage A (job LPL_h7a, 62 clients, current generator) and stage B (all arms) are recomputed under the frozen stack. Per-client results of the sealed part are not printed or read by any script until the one sealed read; every glob over holdout folders filters through loop/holdout_r0/split.json; e2e_select builds files without printing sealed client ids.
4. **The 9 clients with no optimiser answer** are counted as "keep" and stay in the denominator; the report states: validation n, sealed n, no-PI n, and the denominator used for every share.
5. **Forking paths on the development set (to be stated with the result):** D-028 (win share / p10), D-029 (1-point loss floor), D-030 (symmetric 2 SE tolerance) were tried and rejected; D-031 (floor base) is the fourth and was chosen after looking at the CL020/CL089 gain table. The planted suite was opened (SEALED_KEY.csv), so it gives no blind evidence. The holdout is the real test.
6. **Report-only columns for every switch:** gain as a share of the CI's projected end wealth and per year; waived or marginal criteria (z-scores) of the winner; Day-0 cost; confirmation on s2 and s3.
7. If D-031 is not adopted, D-019 stays as it is and the report-only column in item 6 carries the near-copy risk.

## 12. AMENDMENT A5 (26 Nov 2026 00:05; from the advisor's review of the validation read; written BEFORE any sealed result is read)
1. **Old vs new decider on the same candidates (A1 item 6):** the read prints, for every part, the count under the r4 floor base (today's investable wealth) and under the adopted r6 base (max(today, CI projected end wealth)), at floors 0.5%, 1% and 2%, each for two seeds and for all three seeds with the SAME proposal dominating and material on every seed (replica validated against real runs: 0 mismatches). The adopted rule is r6; r4 is shown for comparison.
2. **Control and arms (A3):** (1) CONTROL = stage B2 arm ctl_v15k1 (old engine, lead PI only, ONE seed; 21 of the 26 validation clients have it, the others count as keep), read from r_811319 through split.json; (2) NEW v15k1 = frozen stack with one proposal (job LPL_h7c); (3) NEW v15 + v15s2 + v15s3. Because the control has one seed, treatment is also reported single-seed (v15 alone) for a like-for-like comparison. Round-0 baseline corrected: control on validation = 0 of 26 switches.
3. **S1 risk clause (section 4):** a switch scores S1 = 0 if the winner's breach share of the client's loss limit (limit_flag.breach_shares) exceeds the CI's. Printed per switch.
4. **Counting:** headline = three-seed rule (primary); the two-seed same-winner count is printed next to it; no_pi group is an informational line only (A4 item 4 stays: the 9 count as keep in the denominator of validation/sealed shares only if they are in those parts, which they are not: they are their own group).
5. **S4 and S2 are reported as scored.** S4 on validation = 22 of 26 = 85%, below the 90% target: reported as a FAIL, not tuned. S2 on validation = 22 of 25 keeps honest (88%); its baseline (the control's S2) is computed from the control's rows where they exist.
6. **Reviews:** Critic (D-031) done, Strategist (D-031) dispatched in parallel; the planted suite under the frozen stack (job LPL_h7d, S3 regression; NOT blind, the key was opened) runs in parallel. None of them changes the stack; if the Strategist finds a defect it is logged next to the sealed result, not fixed after it.
7. **Sealed read:** once, with --i-am-the-one-sealed-read, after job h7c is read on validation. Whatever it shows, including a null result, is reported plainly. After it, every decider change is post-hoc.
8. Loss-side materiality for the one-SE veto is FUTURE WORK (decider variant #5, designed on validation); not applied.

## A6 (15:57 real, 28 Nov; user instruction): anti-hallucination review
- The advisor reviews the whole state at fixed points: after every batch of worker reports (Claude or Codex), before any change to the stack is adopted, before any number goes into the dossier / stage page / a message to the user, and at least once every 2 hours of loop time.
- Every claim in a worker report that I rely on is checked by me against a file, a saved result or a cited source BEFORE it is used (a worker's text is data, not evidence). Claims I cannot check are labelled 'unverified' and are not used in the dossier.
- Every number that enters the dossier or the stage page carries its source (job id / file). Corrections are logged (D-xxx), as with the near-copy counts on 28 Nov.
- Workers: Claude sub-agents are not started further (usage); new workers are Codex workers through Orca after the running Claude workers finish.
