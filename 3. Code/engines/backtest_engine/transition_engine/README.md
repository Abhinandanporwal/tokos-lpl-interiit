# transition_engine

Finds the **minimum-cost immediate transition** from a client's Current Investment (CI) to a Proposed Investment (PI): which lots to sell, where each product is held, what happens to annuities, retirement plans and Roth conversions, who pays the tax, and what it all costs (trade charges, spreads, surrender and exit charges, account fees, one-off tax). Every number is an itemised ledger line that cites the rule it came from.

Part of the LPL Financial hackathon solution ("Advisor Investment Transition"; final submission 4 Dec 2026). Three engines, three owners:

| Engine | Job | Owner |
|---|---|---|
| **Transition engine (this folder)** | Cheapest one-off route from CI to PI; returns the cost and the dollars landing in each product | this project |
| Portfolio optimiser | Builds candidate PIs, calls this engine once per weight vector, back-tests, compares after tax | optimiser team |
| Annual tax engine (`tax_engine`) | Yearly tax of a portfolio snapshot. Counts no transition income | tax team |

## Status (17 Nov 2026: updated to the latest persona, CI and state parameters; stress-tested on the lab cluster)

This copy (`INTEGRATION_2026-11-17/transition_engine/transition_engine/`) is the engine of 16 Nov updated: persona schema 0.12.0 (D135, D137), the tax engine's updated state data with each state's starting point and the age additions on the deduction side (D136; equal to the tax engine on 17,012 state rows and 6,000 federal scenarios, to the cent), and six repairs found by the stress test (D138 to D144). **279 tests pass, 6 skip** (they need the optimiser team's generator data); the 379-case catalogue passes. Four cluster rounds of 800 cores x 20 minutes priced several hundred thousand clients from 32 edge-case families, damaged twins and metamorphic checks (how it was tested: `INTEGRATION_2026-11-17/transition_engine/TEST_NOTES.md`). What the test found and did not repair is in limitations 113 to 123: time-limited plans (the answer carries `summary.time_limited`), the non-convex-tax `check_failed` on about 0.01% of clients, a validated size range of up to $100 million, and **one HiGHS native crash in about 80,000 clients, so call the engine through the supervised worker** (limitation 121). Tax data we hold and the engine does not use (state treatment of retirement income and Social Security, local tax, IRMAA...): limitation 120 and question Q58 for the user.

## Status (16 Nov 2026, the optimiser interface)

**Final data (D120):** the team's FINAL bundles (costs, assets, personas, CI schema, tax) are in `reference/` with provenance (`reference/FINAL_BUNDLE_SOURCE.md`); costs, assets, persona values and federal tax were unchanged, the CI schema (plan fee, QOF, annuity income terms, indexed annuities) and the state parameters changed. **Verification (D123)**, **scenario catalogue (D124)** and the **solver layers (D119)** are described in `docs/01_DECISIONS.md`. Older status text follows.

### Earlier status
Working engine for ANY client (any CI, any PI, any of the 51 states; the household as a `tax_profile` or a persona record; tested on clients drawn from nothing, D132) and fund swaps inside a kept employer plan without a rollover (`plan_weights`, D134), with an optimiser entry point (`src/transition/gateway.py`, contract in `docs/15_OPTIMISER_HANDOVER.md`; Python, `tools/price.py --serve`, or `POST /api/price`; 122 interface cases, a generator soak through it, a browser check), **272 tests pass** (6 of them need the optimiser team's generator data under `external/`, which is not in git, and skip without it). It prices the cheapest immediate route from a CI to a PI: sells per lot, buys per account and product, trade charges, spreads, surrender and exit charges, and the one-off tax, with the Roth-order, annuity and move choices left to the optimiser (D68, D115); a NEW annuity bought from a taxable account is a priced move (D113). Tested on cases from the optimiser team's generator ( and), not on hand-written CIs. Live (dashboard, Live run tab) and in `tools/soak.py`, fresh random clients are priced and every result is audited: the evaluator's checks, an independent re-price from the raw cost CSV, 12-13 alternative feasible plans that must not be cheaper, FAST against exact, a repeat. Soaks: 116 clients / 570 PIs, 0 failures BEFORE the annuity purchase and the merge search; since D113 / D118: 64 clients / 320 PIs, 0 failures (9 of those PIs carried a purchase; one random PI asked for a premium its account cannot fund together with a $91k conversion tax, reported as such, not a failure). An earlier soak found two minimality failures (one a lot-choice defect, fixed, D114; one unexplained, limitation 90) and the purchase check found a third, a split sale (fixed, D118). State tax is the team's parameters (D116: equal to the team's calculator on 1,210 of 1,210 compared rows); federal arithmetic equals the team's tax engine to the cent. Latency on the final code (`tools/latency_bench.py`, 8 clients x 20 random PIs, one process, a machine with about 2 GB free, so timings are noisy): exact mode averages 1.07 s per PI with the automatic ban search on (the default, D119, widened in D130) and 0.32 s with it off; FAST 0.25 s; the slowest exact call was 12.5 s (6.5 s with it off), so the 6 s MILP budget no longer bounds a call; `bands=True` on one PI took 2.1 s; maximum accuracy averaged 0.64 s against 0.22 s on small cases and can take tens of seconds on large ones. `cost_many` was 2.0x faster than all-exact with the same cheapest portfolio on 8 of 8 clients. Open: an intermittent native crash under low memory (limitation 81), the final sweeps (limitation 91).

Built: lot selection, free account placement, MILP + exact re-pricing + LP polish, FAST mode, RMDs, annuity 1035 exchange (whole contract only), plan rollover (in kind or liquidate-and-roll), Roth conversion with the Form 8606 pro-rata (one ratio per owner), annuity surrender as a priced branch (full or partial, one action), intake validation, bands and flags for unknown contract terms (the fixed-MVA catalogue is the default), `transition_events` for the tax engine (audit only), post-transition CI record.

**Not verified / not built:** the annual tax engine was never run, so the tax LEVEL is not independently checked (tax is 96% of the cost) and the handover events are an unverified draft; real LPL contract terms are not in the data; no generated IRA has after-tax basis (Form 8606 is tested by randomised draws); the new 'dissolve the unretained, fill the retained' strategy is measured, not built (`docs/08` section 8, Q46); a mixed IRA + Roth funding of a very large conversion is not searched; warm starts or a surrogate for the brute force; inherited-IRA, joint-life and still-working RMD cases; Roth 5-year clock and IRMAA; plans over several years (D74). Open questions: `docs/07_OPEN_QUESTIONS.md` (Q45-Q48).

## How it is used
Two calls. Moves (annuity exchange, rollover, Roth conversion) are inputs: the optimiser names them, they are priced once, and every weight vector reuses them.
```python
import sys; sys.path.insert(0, "src")
from transition.engine import prepare, cost, annuity_branches, rank_annuity_targets

# once per client and per move set: parses the CI, takes the RMD, prices the moves
prep = prepare(ci, persona, moves=[
    {"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}])

# once per weight vector (any number of products); annuity= "keep" (default) | "surrender_all" | {hid: True | False}   (no partial surrender, D100)
r = cost(prep, {"weights": {"VTI": 0.6, "AGG": 0.4}}, record=True)      # bands=True adds band_grand_cost / band_drivers
r["total_one_off_cost"], r["moves_cost"], r["grand_total_cost"], r["dollars_by_product"], r["plan"], r["ledger"], r["transition_events"]

rank_annuity_targets(prep, "AN1H0")     # exchange targets for a contract, best rate first
annuity_branches(prep, pi)              # every keep / surrender subset, each fully priced (the engine never chooses)
```
`FAST` mode (`Config(milp=False)`) is for the optimiser's brute force; stage 2 stays exact. Result keys and the full API: `docs/06_INTERFACES.md`.

Key facts the caller must know:
- `total_one_off_cost` is the weights stage only; `moves_cost` is added once per move set; `grand_total_cost` is their sum.
- Keeping something costs nothing, so **cost alone never picks a move**. The optimiser compares projected after-tax results after the back-test. `value_incl_kept_annuities` makes annuity branches comparable.
- Every transaction is **one action on the valuation date**, partial or full. The engine never plans over several years.
- A 1035 exchange is tax-free but not charge-free: the old contract's surrender charge applies unless the schedule has run out or the amount is within the free-withdrawal share.
- The annual tax engine counts none of the transition-year income; this engine counts it once. `transition_events` lists it in the tax engine's event vocabulary for audit and cross-check only; never emit it next to the snapshot of an annual run.
- An illegal CI is rejected by `prepare` (`status: infeasible`, `intake_errors`). A legal null is never a silent zero: it gets a default that leans against the transition, a band (`bands=True`) and a flag (`band:`, `needs_input:`, `unpriced:`).
- A contract the moves already acted on cannot also be surrendered in the same call (one contract, one action).

## Run the tests
```
python -m unittest discover -s tests -v          # 518 tests (30 Nov,; 354 on 18 Nov): 510 older + 13  tests in test_synth_annuity.py; 11 skipped, 12 more skip when the package is not configured (LPL_ANNUITY_SYNTH_PKG, LPL_ANNUITY_SYNTH_DATA_ROOT); about 18 minutes on a laptop in one process
                                                 # 1 Dec, an earlier TRIAL copy of the  changes built on, before D174: 544 pass, 11 skipped, with CLIENTS_100 (OPTENGINE_CLIENTS_100) and the synthetic package; run one file at a time; test_cost_many.py (5 tests) NOT run. Same way on: 538 pass, 11 skipped. On  itself the full suite has NOT been run
python tests/smoke.py 1 2 3                      # three random cases printed
python tests/run_batch.py 300 16                 # seeded batch -> results/SUMMARY.md, cases.csv
python results/q36_unknown_paths/run_unknown_paths.py > out.json   # unknown contract fields, not a unit test (the after-build run is saved beside the old one)
GEN_NULLS=0 python tests/run_batch.py 300 16     # the generator of before R9 (no null contract fields): reproduces the 14 Nov baseline exactly
FAST=1 python tests/run_batch.py 300 16          # FAST mode -> results/SUMMARY_fast.md
python tests/profile_speed.py 300 [FAST]       # one-process speed of prepare and cost over the seeded cases
python tools/setup_generator.py                  # once: extracts the optimiser team's generator and its 17 data files into external/ (git-ignored)
python tests/run_generated.py 300 12 9000        # generated cases, every PI, exact + FAST, annuity branches -> results/GENERATED_SUMMARY.md
python tools/run_case.py --ci ci.json --persona p.json --pi pi.json --bands      # YOUR OWN case, read the answer (manual testing)
python tools/strategy_eval.py 60 9000            # the 'dissolve and fill' strategy against exact and FAST
```
Python 3.10 on Windows, `numpy`, `scipy` (HiGHS MILP) and `jsonschema`, pinned in `requirements.txt` to the versions the tests ran on (`jsonschema` is used by intake validation and the tests). Use Windows or relative paths when running Python from Git Bash (`/c/...` paths fail).

## Folder map
| Path | What |
|---|---|
| `src/transition/` | the engine: `model.py` (state, Config), `costs.py`, `taxmodel.py`, `annuity.py`, `moves.py`, `rmd.py`, `solve.py`, `evaluate.py`, `postrecord.py`, `intake.py` (CI validation), `events.py` (`transition_events`), `form8606.py` (pro-rata), `engine.py`, plus `freeze_*.py` |
| `tests/` | unit, property and oracle tests, the seeded generator `gen.py`, batch runner |
| `reference/` | frozen inputs: cost tables, CI schema + validator, persona schema + 54 records, annuity terms, product catalogue, tax parameters, RMD table. **Do not edit** |
| `results/` | batch outputs and the Q36 unknown-path evidence |
| `docs/` | decisions, assumptions, constraints, limitations, architecture, interfaces, open questions, test plan, logs, suggestions, the build spec and the missing-data register |
| `an AI assistant.md` | rules for any an AI assistant session working here |
| `CONTEXT_FOR_BUILD.md` | the handoff for the build session: state, decisions, build list, answers to likely doubts |

## Read in this order
| File | What |
|---|---|
| `CONTEXT_FOR_BUILD.md` | start here |
| `docs/12_ANNUITY_ROTH_PLAN_SPEC.md` | the build spec: one-time rule, missing data, unknown-field defaults, partial surrender (REMOVED by D100), tax-engine handover, R1-R10 |
| `docs/13_MISSING_DATA_REGISTER.md` | what is missing, recorded as missing |
| `docs/01_DECISIONS.md` | every decision, who made it (D1-D78) |
| `docs/02_ASSUMPTIONS.md`, `03_CONSTRAINTS.md`, `04_LIMITATIONS.md` | assumptions, hard rules, what it cannot do |
| `docs/05_ARCHITECTURE.md` | final architecture v1 at the top; the original design below it |
| `docs/06_INTERFACES.md` | inputs, outputs, tax-engine contract |
| `docs/07_OPEN_QUESTIONS.md` | open and answered questions (Q1-Q41) |
| `docs/08_TEST_PLAN.md` | seeded random testing, property tests, oracle |
| `docs/09_SESSION_LOG.md`, `10_ADVISOR_LOG.md`, `11_SUGGESTIONS.md` | append-only logs and ideas |
| `results/SUMMARY.md` | latest batch |

## Rules inherited from the data folders
Today's costs only; never deduct a fund's expense ratio; charge half a full spread per leg and both legs pay; favours / base / against bands with a flip test; unsourced costs are flagged and not charged; unknown is never zero. The data is final. Missing data is recorded in `docs/13_MISSING_DATA_REGISTER.md` and never fetched.

## AI-assisted work
Built with an AI assistant (an AI assistant). To be disclosed in the final README and technical report as the problem statement requires. Every assumption is logged with its source in `docs/02_ASSUMPTIONS.md`; AI never produces the final numbers, the code does.

## Dashboard (local, 127.0.0.1 only; six tabs)
```
python dashboard/server.py                      # then open http://127.0.0.1:8765   (needs no saved data)
python tools/run_catalogue.py --max-accuracy    # the Test catalogue tab: every generalised case, proved (about 10 minutes, one process)
python tools/selfcheck.py                       # is this installation sound? (prices and verifies one client)
```
**Optimiser input** (paste or load the request the optimiser sends, see the answer, the warnings and the refusals), **Guide** (what the engine is for, the pipeline with its verification step, how to read an answer, a glossary), **Live run** (a NEW random client or any catalogue case, priced stage by stage; each result comes with a plain-English story of the cost, the plan, flags in plain words, and the PROOF: the arithmetic recomputed a second way (`src/transition/verify.py`) and other plans tried), **Test catalogue** (`tests/catalogue.py`: every case with what it tests, why it could go wrong, the answer stated in advance, and what is not covered), **Generated clients** (the saved run of the optimiser team's generator, marked stale when the engine changed), **Limits & decisions**. Deployment (Docker, health check, settings, licence limits): `docs/14_DEPLOYMENT.md`. The saved generated-client run (`python tools/setup_generator.py` then `python dashboard/build.py --target 12`) needs free memory and has not been rebuilt on the final data.

More tools: `python tools/soak.py 240 4` (fresh random clients through the live path with every audit; every failure is replayable from its seed), `python tools/latency_bench.py 16 30 5 20000 4` (all-exact against `cost_many`), `python tools/audit_federal_vs_tax_engine.py` and `audit_state_vs_tax_engine.py` (our tax against the team's calculators).

**17 Nov 2026 (later):** the user's answers are in (D146 to D153): MFS lived-apart fact, joint-life and inherited-IRA RMD, optional local tax, IRMAA info line (not in the total), check_failed repair, rescaling above $100 million, automatic MILP budget for many lots. 326 unit tests pass on the cluster; stress round 5: 210,159 clients, 0 crashes. See docs/01_DECISIONS.md D146-D153, docs/04_LIMITATIONS.md 124-127,../TEST_NOTES.md and../../DOUBLE_COUNT_RULES.md.

**30 Nov 2026:** new annuity targets (income annuity in every option, QLAC, FIA, RILA) as `annuity_purchase` / `annuity_exchange` moves with `kind`; CI schema 0.1.1 and persona schema 0.15.0. Full suite: 539 tests pass, 11 skipped (laptop, with the synthetic package). See docs 01 (D170), 02, 04, 10 and 15.

**1 Dec 2026 ( changes, first TRIAL, made on a copy of; this paragraph describes that trial):** new option `options.config.placement = 'follow_record'` makes the plan follow the account choices of a portfolio record, or says why it cannot. The default (`household`) is 's behaviour, and the pipeline does not send the option. Tried on CL050 and one gateway case with a taxable account, then on the 13 proposals with a large account gap (SYNTHETIC): 11 trusted, 1 untrusted, 1 refused (RMD account); 2 of the trusted ones make only 59% and 76% of the account-level changes. Tests, one file at a time: 544 pass, 11 skipped, `test_cost_many.py` not run ( the same way: 538 and 11); gateway cases 134 of 134 (: 131 of 131). Python 3.13 laptop; not run on Param; no independent review. Open: Q59, Q60. See docs 01 (D171, D172, D173), 02, 07, 09, 10 and 15.

**1 Dec 2026, later ( changes, second TRIAL round on the  copy, D174, D175):** `options.min_completion` (a plan making less than that share of a record's asked change is untrusted, `pi_partly_carried_out`; no trade is added) and, under `follow_record`, an RMD the record does not show is placed and said (`pi_rmd_cash_placed`). After these changes only SOME tests were run, on the user's instruction: the new file (15), `test_placement_follow` (6), `test_gateway` (17), `test_verify` (8), all pass; gateway cases 138 of 138. The 544 figure above is from BEFORE these changes; **the full suite has not been run since.** Pipeline  sends the settings. See docs 01 (D174, D175), 02, 07 (Q61), 09, 10, 15.

**1 Dec 2026,  (D176, D177):** the changes above on, published with pipeline; the default (`household`) is unchanged. Run on this code: the four test files named above (15, 6, 17, 8) and 138 of 138 gateway cases; **the full suite has not been run**; not run on Param; human review pending. See `../../WHAT_CHANGED.md`.
