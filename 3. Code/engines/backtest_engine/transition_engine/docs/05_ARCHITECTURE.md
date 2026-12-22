# ARCHITECTURE: transition-cost engine

## FINAL ARCHITECTURE v1 (14 Nov 2026): this block replaces the earlier status note; sections 1-9 below are the ORIGINAL 13 Nov design and are superseded wherever they conflict with it

**Shape.** Two calls. `prepare(ci, persona, moves)` runs once per client and per move set; `cost(prep, pi_weights, annuity=...)` runs once per weight vector and per annuity branch. A third helper, `annuity_branches(prep, pi)`, prices every keep/surrender subset; `rank_annuity_targets(prep, holding_id)` lists exchange targets.

```
CI + persona + moves ─► prepare:  validate (intake.py: schema + rules.check, R1) ─► model.build_state ─► moves.py (+ annuity.py, rmd.py): RMD first, then exchange / rollover / Roth conversion, each priced ONCE
                                    └─ moves' income becomes part of the baseline tax stack; moves' tax is a fixed cash due
PI weights (any number of products) ─► cost:  model.with_pi ─► solve.py (MILP, tax re-linearised; FAST mode milp=False) ─► evaluate.py (exact price of every candidate)
                                    └─ favours / base / against bands, post-transition record (postrecord.py), moves_cost + total_one_off_cost = grand_total_cost
```

**Round 8 (14 Nov, R1-R10 built):** `intake.py` (illegal CI rejected), `events.py` (`transition_events`: one `ira_distribution` per owner with the RMD, the funding distribution and the conversion labelled, in the annual tax engine's vocabulary, for audit only), per-scenario moves and states for the bands (`_moves_for`, `_add_bands` in `engine.py`), `scaled_annuity` / `with_fractions` in `model.py` for a partial surrender, `blocked_annuities` for one contract one action, scenario-dependent unknown defaults (`exit_rate(..., scn)`, `unknown_free`, `unknown_basis`).

**Round 9 (14 Nov):** solver stages as built: stage 1 MILP (margin band, binaries for trade charges, loss-lot and refund switches; optional full-band second run), stage 2 per candidate = LP with stage 1's charge pattern fixed (free MILP only on a miss, capped), fixed-point on the tax with funding variants (as chosen / no IRA / no Roth), polish LP, hold shortcut, flex fallback; `form8606.py` (one ratio per owner); `tests/gen.py` + `tools/` for generator-driven testing. The 'dissolve and fill' strategy is NOT built into the engine (D99, Q46).

**Files built:** `model.py` (state, Config), `costs.py` (rule lookup), `taxmodel.py` (marginal one-off tax), `annuity.py` (catalogue: six fixed MVA annuities), `moves.py` (exchange, rollover in kind or liquidate-and-roll, Roth conversion), `rmd.py`, `solve.py`, `evaluate.py`, `postrecord.py`, `engine.py`; `freeze_tax_params.py`, `freeze_rmd.py`. Tests in `tests/` (75 on 14 Nov 15:54), batch in `tests/run_batch.py`, Q36 evidence in `results/q36_unknown_paths/`.

**Decisions that fix the shape:** the PI is a weights dictionary of any length (D65); placement is free; immediate transitions only (D04) and every transaction is ONE action (D74); moves are inputs priced once (D56-D62); annuity surrender is a branch priced per call and the engine never chooses it on cost (D68); the optimiser names the exchange target (D69); the engine returns dollars per product; one-off tax is this engine's own model, cross-checked against `tax_engine` (D76); the annual tax engine counts no transition income (D75).

**Specified, not yet built (build list R1-R10 in `12_ANNUITY_ROTH_PLAN_SPEC.md`):** intake validation; against-the-transition defaults and bands for unknown contract terms; partial annuity surrender; refusal of exchange-then-surrender of one contract; the handover rules for the annual tax engine and a `transition_events` output; unknown-field draws in the generator. Not planned: multi-year plans, variable or indexed annuities as targets, partial plan rollover, payout rates (value side, the back-test's).

**Owners.** Transition engine: this project. Optimiser: names move sets, target annuities, branches and weights; compares after-tax results after the back-test. Annual tax engine (`tax_engine`): yearly tax of the post-transition snapshot, counts no transition income.

Status: ORIGINAL design below, 13 Nov 2026 (no code yet when written). Decisions it rests on are in `01_DECISIONS.md`.

## 1. Where it sits
```
CI (CI-schema 0.1.0)  ─┐
PI (record or weights) ─┼─► NORMALISE ─► ENUMERATE/SOLVE ─► EVALUATE (price) ─► minimum-cost plan
persona (0.6.0)        ─┤                                          │
cost tables (COSTS) ─┤                                          ├─► itemised ledger (+ favours/base/against)
tax params (frozen)    ─┘                                          └─► post-transition CI-schema record
                                         tax engine (friend) ◄────────────┘  (annual tax of CI vs post-transition portfolio)
```
Callers: the optimiser ("how much would it cost to reach PI X?") and the comparison stage (CI vs advisor PI; CI vs our best PI). Many calls per run, so the engine must be fast and deterministic.

## 2. Modules (each small, each testable alone)
| Module | Job |
|---|---|
| `schema_io` | Load and validate CI, persona, PI; accept both PI forms; convert percent→decimal; hash inputs. |
| `normalise` | Build the internal arrays: lots (account, product, value, basis, acquired, ST/LT, exit terms), targets (account, product, weight), net-value target. |
| `feasibility` | Wrapper-routing matrix, scope/lock-up/annuitised checks, RMD-first, rollover eligibility, early-withdrawal flags. Produces the set of legal flows. |
| `costs` | Cost lookup per product and rule (T, X, P, C, F series) at favours/base/against. Sale cost of a lot, buy cost of a position, account fees, annuity surrender with free-withdrawal and contract year. |
| `tax_model` | Frozen 2026 federal+state parameters; baseline stack from the persona; marginal tax of an event set (gains by character, ordinary income, conversions, penalties, NIIT); piecewise-linear pieces for the solver. |
| `evaluator` | **`price(ci, pi, persona, plan) → ledger + post record`.** The only place a cost is computed. Deterministic. |
| `propose` | Turn the CI–PI diff into candidate plans: overlap netting, lot orders, route per holding, funding source, placement. Builds the LP/MILP (HiGHS) and returns K candidates. |
| `search` | Run propose → evaluator on every candidate, keep the best, report the optimality gap and the favours/base/against flip test. |
| `oracle` | Brute-force search over small cases (≤6 holdings) using only `evaluator`; used by tests, not in production. |
| `report` | Ledger, flags (unsourced cost, unknown basis, ranges), embedded gain left behind, run-rate fee lines, break-even-style sensitivities. |
| `gen` (tests) | Seeded random persona/CI/PI generator, realistic distributions, labelled synthetic. |

## 3. The plan (action grammar, CI_SCHEMA section 8)
A plan is a list of actions: `keep`, `sell_all`, `sell_part`, `exchange_1035`, `convert_to_roth`, `roll_over`, `replace`, `add_new`, each with `target_ids`, `amount`/`fraction`, `destination` (account type + product), `tax_funding_source` (outside cash / sale of taxable holdings / withheld), `timing` (fixed: valuation date), `fees`. Every created holding carries `lineage.source_holding_ids`. Lot selection (FIFO/LIFO/HIFO/specific) is part of `sell_*`.

## 4. What the search varies (immediate only)
- **Overlap netting:** never sell and rebuy the same product in the same account; keep the common part.
- **Lots to sell** (and how many units) and optional loss realisation (wash-sale-safe).
- **Route per holding:** in-kind transfer then sell in SAM vs sell first; annuity surrender vs 1035 vs keep; direct rollover vs distribution; Roth conversion amount (a continuous variable bounded by the PI and the persona's bracket headroom).
- **Funding of costs:** outside cash, sale of taxable holdings, withholding from a pre-tax account (with gross-up).
- **Placement** of each PI holding across accounts, only when the PI is portfolio-level.

## 5. Optimisation method
1. **Variables:** sold amount per lot (continuous), bought amount per PI position and account (continuous), route binaries per holding, cross-wrapper flow amounts, funding variables.
2. **Objective at base:** total one-off cost = trade charges (fixed per trade → binaries) + spreads (half per leg, linear in amount) + surrender and exit charges (linear in amount after free-withdrawal, kinked) + account fees (binary per account closed/opened) + tax (piecewise linear, see below) + penalty.
3. **Tax in the MILP:** the tax function is convex piecewise-linear *within* a character (ordinary brackets) but the preferential stack, NIIT threshold and Social Security taxability make it non-convex overall. The MILP uses a conservative piecewise-linear surrogate (a few tax pieces per character) to propose plans only.
4. **Candidates → evaluator:** each candidate is re-priced by `evaluator`; the evaluator's cost is the reported cost. Optimality gap = (best evaluator cost − MILP lower bound) / cost.
5. **Small cases:** the oracle enumerates route/lot/funding combinations and must match `search` exactly on every seeded small case.

## 6. Tax model, marginal (D32)
`transition_tax = T(baseline + events) − T(baseline)` for federal and state, in the same tax year. Components: ordinary income tax, preferential-rate tax, NIIT, 10% (or 25%) additional tax, state tax, and flags for IRMAA/ACA/SS-taxability cliffs. Baseline from the persona; unknown amounts become low/base/high ranges. The post-transition portfolio then goes to the tax engine for annual-tax comparison (their job).

## 7. Speed
Core arrays in numpy (lots × routes); the MILP via `scipy.optimize.milp` (HiGHS); the evaluator is a pure function over flat arrays so it can be called in a process pool (20 cores) when comparing thousands of random cases. No C until a profile shows a hot spot.

## 8. Layout
```
transition_engine/
  README.md
  docs/            decisions, assumptions, constraints, limitations, this file, interfaces, open questions, test plan
  reference/       frozen inputs: cost tables, CI schema + validator, persona schema + records, annuity terms, tax_params_2026.csv (to be frozen)
  src/transition/  schema_io, normalise, feasibility, costs, tax_model, evaluator, propose, search, report
  tests/           unit tests, property tests, oracle tests, seeded generator
  results/         run outputs (CSV/JSON)
```

## 9. Build order
1. Freeze `tax_params_2026.csv` from TAX_DATA_STANDARD with fact IDs. 2. `schema_io` + `normalise` + unit conversion tests. 3. `costs` (T/X/P/C/F, annuity surrender). 4. `tax_model` (marginal). 5. `feasibility`. 6. `evaluator` with ledger and post-record validation. 7. `oracle` + generator + property tests. 8. `propose`/`search` (MILP), validated against the oracle. 9. Reporting, sensitivities, flip test. 10. Speed pass and process pool.
