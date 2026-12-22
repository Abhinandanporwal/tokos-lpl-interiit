# Architecture: how the optimiser, the transition engine and the tax engine work together (17 Nov 2026)

> **Status note (20 Nov 2026):** this is the 17 Nov PROPOSAL for how the optimiser, the transition engine and the tax engine work together. It has since been built and measured (optimiser -> transition pricing -> rule v2 -> back-test and retirement projection on path generator); the engine boundaries and the double-count rule below still hold, the speeds and open questions are historical. For the current picture of the tax engine see `ARCHITECTURE_FLOWCHARTS.md` in this folder.


Written at the user's request ("give me an architecture of how we would now integrate the optimisation engine with the latest tax and transition engines"). **A proposal, not a decision. Nothing here was built or run.** Facts come from the three engines' own documents and from our own measurements on the transition engine; the places where I have not verified something are marked **(unverified)**. The user asked for the advisor on this item, but the advisor tool was not available in this session, so this has had no second review.

## 1. The three engines in one table
| | Optimiser (`optengine` 1.1) | Transition engine (v2 copy) | Annual tax engine (v2 copy) |
|---|---|---|---|
| Job | builds proposed portfolios (PIs): 11 strategies + the CI itself, each with trade list, tax, cost, risk mark | prices the cheapest immediate route from the CI to ONE given PI; returns cost, plan (lots to sell, what to buy where), assumptions, independent re-check | tax of a year from established facts and events (federal, 50 states + DC resident tax); cost layer for explicit trades |
| Input | persona (**0.9.0**) + CI | CI + PI weights (or a PI record) + persona 0.12.0 or a small `tax_profile` | persona (0.12.0 through our converter) + CI + **events** + attestations |
| Entry point | `Engine.prepare / run_all`, or `python -m optengine` | `transition.gateway.price(request)` (never raises); `tools/price.py --serve`; HTTP `/api/price`; `PriceWorker` | `calculate_annual_return_v1(facts)`, `calculate_persona_ci_annual_federal_v1(...)`, `calculate_state_resident` |
| Speed (own docs / our runs) | median 397 s per client, p90 900 s, slowest 2,580 s, 1.15 GB RAM | exact: median 0.36 s, p90 3.5 s, p99 16.6 s per PI; 600+ lots up to about 160 s; 192 MB max | 25 to 35 ms per call (the projection team's adapter, not in the repo) |
| Python / libraries | 3.13, numpy 2.3, scipy 1.18, cvxpy | 3.10 on the owner's laptop; on the cluster 3.14, scipy 1.18.1 (HiGHS) | 3.11+, jsonschema 4.26 |
| Tax implementation | its own "M4" (stand-in behind a `TaxModel` interface) | its own `taxmodel.py` + `statetax.py` + `localtax.py` (pure Python, no numpy) | the engine of record for later years |

Three separate tax implementations exist today. That is the main integration risk (section 6).

## 2. What each engine is for in the final pipeline
There are three different tax questions, and each engine should answer only one of them.
| Question | Who answers | Why |
|---|---|---|
| A. "Roughly what does this portfolio cost to reach?" inside the optimiser's loop (thousands of calls) | the optimiser's own `TaxModel` / `CostModel` (stand-ins) | it needs milliseconds and linear coefficients (`linearise`, `marginal_rates`); the transition engine is itself a MILP at about 1 s per call and chooses lots, so inside the optimiser's loop the two would fight over lot choice; the tax engine cannot give a federal figure for 88 of 100 synthetic clients without events and refuses some states |
| B. "What is the exact Day-0 cost of this PI?" | **the transition engine** | it is built for exactly this, takes the optimiser's PI files as they are, and states every assumption |
| C. "What is the tax in the years after the switch?" | **the tax engine** (the projection) | the one-owner rule (DOUBLE_COUNT_RULES.md): switch-year tax belongs to the transition engine, later years to the tax engine |

## 3. Recommended architecture (processes, not one library)
```
persona 0.12.0 + CI
   │
   ▼  EDGE ADAPTER (one place; the only code that knows persona versions)
   │
   ├──► OPTIMISER process  ──►  pis/*.json (CI schema) + trade lists + its own tax/cost estimate (A)
   │                                   │
   │                                   ▼  every PI, one `pis` array per client
   ├──► TRANSITION process (price.py --serve / PriceWorker, supervised)
   │         returns per PI: cost (B), plan, flags, verification, post_transition_record, irmaa_info (info only)
   │                                   │
   │                                   ▼  the optimiser's Day-0 tax/cost is REPLACED by these, never added
   ├──► SELECTION: rank PIs by net outcome with the transition engine's cost (not built here: the simulation / back-test teams)
   │
   └──► TAX ENGINE process (projection, years after the switch) on `post_transition_record`   (C)
```
Why processes: the environments conflict (Python 3.10 / numpy 1.26 against 3.13 / numpy 2.3), HiGHS in scipy 1.18.1 can segfault on about 1 client in 80,000 (limitation 121; a supervised worker restarts and answers "not a verdict"), and memory differs by an order of magnitude. The boundary is JSON in the CI schema, which all three already speak.

**Optional second pass (decide later, not now):** after the PIs are priced, take the best few strategies and re-run the optimiser with the transition engine's measured cost as a constraint or penalty (for example `max_tax_this_year`). Same pipeline, one more loop; needs a convergence rule.

## 4. The interfaces, exactly
| From → to | What flows | Notes from the engines' documents |
|---|---|---|
| optimiser → transition | `pis/<label>.json` (a CI-schema record) as `pi`, or many as `pis` (up to 500 per request) | read by `pireader.py` as proportions over the accounts the engine may trade. Warning `pi_not_faithful` if the PI's tradable value differs from the client's by more than 1% |
| optimiser decisions → transition `moves` | Roth conversion, rollover, annuity exchange/purchase, cash transfer | the engine prices moves, never chooses them (D68). `grand_total_cost = weights_cost + moves_cost`; add the moves cost **once per move set** |
| persona → transition | persona 0.12.0 record or a `tax_profile` with the optional facts added 17 Nov (`mfs_lived_with_spouse`, `spouse_is_sole_beneficiary`, `locality`) | the engine accepts 0.12.0 |
| transition → everyone | `summary.grand_total_cost`, `ledger` (rule id per line), `plan`, `flags`, `trusted`, `post_transition_record` (with `options.record`) | `trusted: false`, `check_failed`, `solver_timeout` mean "no verdict", never "infeasible" |
| transition → tax engine | `post_transition_record` (lots carry the new basis) | the tax engine must NOT see the switch-year events |
| any → optimiser | persona **0.9.0** only | see section 7 |

## 5. Double counting: who owns what (full table: DOUBLE_COUNT_RULES.md)
| Item | Owner | Integration rule |
|---|---|---|
| Day-0 tax (sales, conversion, annuity surrender, rollover), federal + state + local | transition engine | the optimiser's own Day-0 `tax` and `cost` are replaced by the transition engine's for every PI that was priced; never summed |
| Day-0 trade charges, spreads, surrender/exit charges, closure and plan fees | transition engine | do not pass the same trades to the tax engine's cost layer |
| Tax in years after the switch, including local tax | tax engine (projection) | the tax engine does not yet calculate local tax: later years are under-counted until it does (never double counted) |
| IRMAA (Medicare surcharge, billed two years later) | projection | shown by the transition engine as information, `included_in_total: false` |
| Fund expense ratio | nobody deducts it | it is inside the fund's return |
| Advisory fee | projection, once a year | excluded on Day 0 |
| Staged plans (the optimiser's half-split and bracket-filling: Day 0 now, the rest in January) | **open (section 8, question 3)** | the transition engine prices one action on the valuation date only (D74) |

## 6. The risks, in order
1. **Three tax implementations.** The transition engine's federal tax equals the tax engine's to the cent and its state tax equals the team's calculator on 1,210 of 1,210 rows (its own tests); the optimiser's M4 has not been compared with either **(unverified)**. If they differ, a PI can look cheap to the optimiser and expensive to the pricer. A golden test is needed first: one list of lot sales for about 20 clients priced by all three, differences recorded. This is also the cheapest first step.
2. **Persona schema.** Data and the 100 clients are 0.12.0; the optimiser reads 0.9.0. The four fields removed in 0.10 to 0.12 (plan-until age, horizon age, life expectancy, funded ratio and label) are mentioned in 21 places of the optimiser (intake, the goals DP, the TIPS floor) **(whether each is a required read is unverified)**.
3. **The tax engine cannot yet be the Day-0 or in-loop tax.** 88 of 100 synthetic clients have no federal figure from persona + CI alone (events are the caller's job; the generator is not built; the projection team's adapter is not in the repo). It refuses Michigan and Utah, and head-of-household and married-separate in many states (we loaded more state data on 17 Nov: 149 of 210 state/status cells now resolve).
4. **Time.** The optimiser dominates: a client takes about 7 minutes of one core with every strategy on. Pricing 20 PIs adds roughly 20 s (median) and up to a few minutes for clients with 600+ lots.
5. **Weight base.** The transition engine's weights are shares of the tradable accounts only (employer plans, held-away accounts and kept annuities stay out). If an optimiser's weights are over the whole portfolio, the price is for rebalancing part of it. `describe` returns the base; the PI record form avoids the question.

## 7. Cores and memory (a formula, not a measurement)
`cores = ceil( clients × (t_optimiser + n_PIs × t_transition) / wall_clock)`, with `t_optimiser` about 400 s (their median, measured loaded), `t_transition` about 1 s per PI on average (median 0.36 s, p90 3.5 s), `n_PIs` about 20. Example: 100 clients in one hour is about 12 cores. **Memory is the binding limit:** 1.15 GB per optimiser process (about 8 parallel jobs on a 16 GB machine, their own note), 192 MB per transition process. The optimiser's market-data step (54 s) should run once per worker, not once per client. All of this is from the teams' own documents and our stress runs; no end-to-end run has been made.

## 8. Decisions for the user
1. **Roles.** Accept the three-role split (A optimiser's own estimate, B transition engine, C tax engine for later years) as the base design?
2. **Persona.** Should the optimiser be updated to read persona 0.12.0 (the removed plan-until fields then need a convention for its goals-based strategy), or should an adapter hand it 0.9.0 with those four fields filled by a stated default? Which one is the user's call.
3. **Staged plans.** The optimiser's two-year strategies conflict with "one action, never a plan over years" (D74). Options: price only the Day-0 leg (the intermediate portfolio as a PI record) and leave year 2 to the projection; or chain two calls (the first answer's `post_transition_record` becomes the next CI, priced under the same frozen 2026 law); or drop the staged strategies from the integrated pipeline.
4. **In-loop tax.** Keep the optimiser's M4 in its loop for now, or replace its `price` / `linearise` / `marginal_rates` with the transition engine's tax functions (pure Python, same federal and state results)? The second removes one of the three tax implementations but changes the optimiser's inner loop. **(not examined: whether its `drag`, `retirement_rate` and `retirement_need_tax` have a counterpart)**
5. **Second pass.** Do we want the optimiser to re-run with the transition cost as a constraint, or is price-then-rank enough?

## 9. What I would check first (nothing started)
(a) the golden tax comparison of the three engines on about 20 clients; (b) one optimiser PI file priced by `price` to see `pi_not_faithful` and the weight base on a real PI; (c) whether the transition engine's tests pass on numpy 2.x / Python 3.13 (needed only if one shared environment is ever wanted); (d) the 21 persona-field uses in the optimiser.
