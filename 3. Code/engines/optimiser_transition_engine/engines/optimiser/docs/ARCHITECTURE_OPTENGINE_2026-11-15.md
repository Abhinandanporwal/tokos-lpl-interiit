# optengine: architecture of the Optimization Engine (V1.0 design of 15 Nov 2026; V1.1 built on the FINAL data)

> **V1.1 note.** The design below stands. What V1.1 changed: persona schema **0.9.0** and the FINAL data packages; the core, the
> 11 strategies, the two finishers and step 7 (PI writer, round trip, outputs) are built; the owner decisions made while
> building them (settlement per pot, deposits as cash, exact tax with outside cash, account-capability and sleeve tables, ...)
> are in `CHANGES.md`. Interfaces for other teams: `docs/INTERFACES.md`; adding a strategy: `docs/HOW_TO_ADD_A_STRATEGY.md`.

**What it is:** an importable Python library.
- **You give it:** a client **persona** JSON (schema 0.9.0) and their **current investment (CI)** JSON (CI schema 0.1.0, down to tax lots).
- **You call:** any strategy by name.
- **You get back:** one or more **proposed investments (PIs)** in the same CI schema, each with its trade list, costs, metrics and provenance.

**What it is not:** tax engine, transition-cost engine, simulation, back-test and decision.
- They plug in later through defined interfaces.
- Until then, today's tax code (M4) and cost table (COSTS_V2) sit behind those interfaces as stand-ins.

**Built from:** the code of `Step4_M0_M8_v4.2`, which stays untouched. Strategies that need an advisor PI as input (PI-tracking, Advisor PI) are not included.

---

## 1. Decisions (owner, 15 Nov 2026)
| # | Decision |
|---|---|
| D1 | **Seven steps**, with a separate Universe Screening step (the market model needs the shortlist and the tax rates) |
| D2 | Library name **`optengine`** |
| D3 | Tax and costs: **today's M4 + COSTS_V2 behind `TaxModel` / `CostModel` interfaces**; the team's engines replace them later |
| D4 | **A1's grid is a shared, memoised core result**: staged transition and A6 can be called alone, and the grid is solved once per client |
| D5 | **Risk rule marks, never drops**: every PI is returned with `feasible` yes/no and the reason |
| D6 | **Safe placement step**: the optimiser decides per tax pot; a tested step puts buys into real accounts, and cash never crosses between accounts or owners. Account-level optimising comes in V1.1 |
| D7 | **All strategies included; `run_all` runs every one** (A3 HRP/ERC included); relax-and-round is the default finisher, MILP the alternative |
| D8 | **A6 returns its Day-0 PI plus a versioned policy-map file** for the simulation engine; its own success estimate is labelled "internal" |
| D9 | **Deposit flaw fixed in V1.0**: every bank deposit / CD earns its **own recorded rate** (`account_facts.bank.rate`) until maturity, then the **FDIC national rate for the same CD term** (ASSET_DATA_V2 cash series); savings accounts keep their own rate |

**Improvements adopted from the design review:**
1. **Tax interface:** the tax interface returns *linear coefficients* as well as exact prices, so the exact-tax loop survives a new tax engine.
2. **Step order:** inputs → data → tax/cost → screening → market model.
3. **No hidden state:** frozen context objects, with no caches or private keys inside `cfg`.
4. **`check_book()`:** re-checks every final book after the finishers have run.
5. **Kind-aware de-duplication:** staged plans are never removed as copies of their parent option.
6. **Candidate recipe:** each candidate carries its solve recipe, so finishers can re-solve it.
7. **Typed outcomes:** `ok / skipped / infeasible / failed`, with the true solver status.
8. **The CI ("retain") is always returned** as the baseline.
9. **Data versioning:** the data bundle is versioned and hashed in the run manifest; seeds, solver names and versions are recorded.
10. **Regression tolerance:** regress on metrics (within 1 bp, tax within $1), not on identical books, because linear programmes have tied optima.

---

## 2. The pipeline
```
             persona.json   ci.json
                   │            │
  ┌────────────────▼────────────▼────────────────┐
  │ STEP 1  client_intake                         │  validate, lot table, household profile, gates
  └────────────────┬─────────────────────────────┘
  ┌────────────────▼─────────────────────────────┐   (household-independent, loaded once per Engine)
  │ STEP 2  market_data                           │  prices, distributions, monthly & weekly returns,
  │                                               │  Treasury / TIPS / breakeven / CPI / FDIC rates
  └────────────────┬─────────────────────────────┘
  ┌────────────────▼─────────────────────────────┐
  │ STEP 3  tax_cost_models                       │  TaxModel (rates, exact price, linearise, bracket room)
  │                                               │  CostModel (spreads, tickets, fees, exit, closure)
  └────────────────┬─────────────────────────────┘
  ┌────────────────▼─────────────────────────────┐
  │ STEP 4  universe_screening                    │  hygiene → gates → ranking → shortlist per sleeve
  └────────────────┬─────────────────────────────┘
  ┌────────────────▼─────────────────────────────┐
  │ STEP 5  market_model                          │  Ledoit–Wolf Σ, Black–Litterman μ, bootstrap scenarios,
  │                                               │  after-tax returns, κ, tax drag, deposit returns
  └────────────────┬─────────────────────────────┘
             Context (frozen)  ──►  core: solver · a1_grid (memoised) · risk_rule · placement
  ┌────────────────▼─────────────────────────────┐
  │ STEP 6  strategies/  (one script each)        │  a1_cvar_options · benchmark_60_40 · benchmark_equal_weight
  │                                               │  benchmark_target_date · a3_hrp · a3_erc · a5_glide_path
  │                                               │  a4_tips_floor · staged_transition · a6_goals_dp
  │                      finishers/               │  relax_round (default) · milp_finish
  └────────────────┬─────────────────────────────┘
  ┌────────────────▼─────────────────────────────┐
  │ STEP 7  output_validation                     │  check_book · risk rule (mark) · placement into accounts
  │                                               │  dedupe · PI JSON + actions + extras · round trip · manifest
  └────────────────┬─────────────────────────────┘
                   ▼
        StrategyResult(s): status, PIs[], notes      →  (later) simulation · back-test · decision
```

---

## 3. Public API
```python
import optengine as oe

eng = oe.Engine(data_root="<data root>")                     # loads step 2 + static step-3 tables once (reused across clients)
ctx = eng.prepare(persona="persona.json", ci="ci.json") # steps 1, 3 (household), 4, 5 -> frozen Context; dicts also accepted
oe.list_strategies()                                    # names, kinds, what each needs
res = eng.run(ctx, "a1_cvar_options")                   # StrategyResult(status, pis[], notes, timings)
res = eng.run(ctx, "a6_goals_dp")                       # uses ctx.a1_grid() (solved once, memoised)
everything = eng.run_all(ctx)                           # every strategy + the CI baseline, one finisher pass
for pi in everything.pis:
    pi.save("out/")                                     # PI JSON (CI schema 0.1.0) + _actions.json + _extras.json

# one-liner
pis = oe.run_strategy("a5_glide_path", persona="p.json", ci="c.json", data_root="<data root>").pis

# swap in the team's engines later
eng = oe.Engine(data_root="<data root>", tax=TeamTaxModel(), costs=TeamCostModel())
```

**`StrategyResult.status`** is one of:

| Status | Meaning |
|---|---|
| `ok` | PIs returned |
| `skipped` | the strategy does not apply, with the reason (e.g. "no buyable TIPS fund in the shortlist") |
| `infeasible` | no book meets the constraints (true solver status kept) |
| `failed` | error, with the traceback in the notes |

**`PI` holds:**
- **identity:** `label`, `strategy`, `kind` (optimizer / benchmark / allocator / plan / goals_dp / retain);
- **portfolio:** `doc` (CI-schema JSON), `positions`, `sells` by lot, `buys` by instrument × bucket, `placement` (buys per real account);
- **costs:** `tax`, `cost`, `cash_for_taxes_used`;
- **metrics:** expected after-tax return, CVaR₉₅, VaR₉₅, P(loss > L), meets L, risk rule (feasible + reason), turnover, break-even years;
- **recipe:** mode, target, λ, floor, γ, m, τ_eff;
- **`extras`:** A6 policy map, staged year-2 plan;
- **notes:** `flags`, `synthetic_used`.

---

## 4. Package layout
```
optengine/
  __init__.py           version, Engine, run_strategy, list_strategies
  engine.py             Engine: prepare(), run(), run_all()
  config.py             one config: core limits, grids, every strategy's settings next to its switch
  contracts.py          frozen dataclasses: ClientProfile, LotBook, MarketData, TaxCostModels, Universe,
                        MarketModel, Context, Candidate, PI, StrategyResult, RunManifest
  steps/
    s1_client_intake.py     validation (schema, rules.py, gates, exclusions) + lot table + household profile
    s2_market_data.py       prices, distributions, monthly/weekly returns, rate series (incl. FDIC)
    s3_tax_cost_models.py   builds TaxModel + CostModel for this household
    s4_universe_screening.py
    s5_market_model.py
    s7_output_validation.py
  interfaces/
    tax.py               TaxModel protocol + DefaultTaxModel (wraps m4_tax / state_tax)
    costs.py             CostModel protocol + DefaultCostModel (wraps costs.py / COSTS_V2)
  core/
    solver.py            LP: optimise mode + tracking mode, CVaR, risk-direction cone, exact-tax loop, settle book
    a1_grid.py           memoised γ × m grid (shared by A1, staged, A6)
    evaluate.py          scenario metrics, break-even
    risk_rule.py         D1 rule (weekly worst fall ≤ L, paired-bootstrap volatility direction): single shared function
    check_book.py        invariants on every final book
    placement.py         safe placement of buys into real accounts
    dedupe.py            kind-aware L1 de-duplication
  strategies/            one script per strategy, each: NAME, KIND, applies(ctx), build(ctx) -> [Candidate]
    a1_cvar_options.py  benchmark_60_40.py  benchmark_equal_weight.py  benchmark_target_date.py
    a3_hrp.py  a3_erc.py  a5_glide_path.py  a4_tips_floor.py  staged_transition.py  a6_goals_dp.py
  finishers/
    relax_round.py  milp_finish.py
  output/
    pi_writer.py         Candidate -> PI JSON (CI schema 0.1.0), actions, extras
    roundtrip.py         exported PI back through step 1 (schema + rules.py + positions gap)
    manifest.py          run.json: inputs (relative paths), data-bundle hash, config, seeds, solver versions, timings
  schemas/
    policy_map.v1.json   A6 map format (for the simulation team)
    staged_plan.v1.json  year-2 plan format
tests/  unit per step and strategy · contract test · invariants · regression vs v4.2 · generator batch
```

---

## 5. Steps
### Step 1: `client_intake`
**In:** persona JSON, CI JSON.

**Does:**
- **Validation:**
  - schema validation (persona 0.6.0, CI 0.1.0);
  - hard rules (`rules.py`: sums, buckets, lots, wealth reconciliation, persona links);
  - persona gates and exclusion mapping.
- **Lot table:** one row per tax lot, with instrument, bucket, value, basis, gain fraction, term, exit fee, locked, sellable, annuity facts.
- **Deposits (fix D9):** each deposit becomes its own instrument `DEP_<holding_id>`, carrying rate, maturity and penalty.
- **Household profile:**
  - ages, horizon = max(plan age, life expectancy, 90);
  - need, Social Security by claim age, other income;
  - loss limit L, risk direction, cash for taxes, max tax this year, liquidity needs.

**Out:** `ClientProfile`, `LotBook`, validation report. A failed hard rule raises `IntakeError` with every problem listed.

### Step 2: `market_data` (household-independent, cached per Engine)
**In:** `ASSET_DATA_V2`.

**Does:**
- **Prices:** one price source per product, plus distributions.
- **Returns:**
  - monthly total returns (window 2016-11 to 2026-10, jump repair, proxy splices);
  - weekly total returns (for the risk rule).
- **Rate series:** 3-month and 5-year Treasury, TIPS 5-year real yield, 5-year breakeven, CPI, FDIC national rates (savings, CDs by term).
- **Product master:** sleeve classification, expense ratios, yields.

**Out:** `MarketData`.

### Step 3: `tax_cost_models`
**In:** tax tables (`TAX_DATA_STANDARD/tables` + state rules), `COSTS_V2`, `ClientProfile`, `LotBook`.

**Does:** builds `TaxModel` and `CostModel` for this household.

| `TaxModel` method | Returns |
|---|---|
| `marginal_rates()` | short-term, long-term and ordinary rates |
| `retirement_rate()` | τ_ret |
| `price(sells)` | exact tax increase + realised short/long/ordinary gains |
| `linearise(lots, sells=None)` | per-lot tax coefficients for the LP |
| `bracket_room(extra_gain_base, tol)` | room left in the current long-term-gain bracket |
| `drag(yield_split)` | yearly tax drag of a fund's distributions |

| `CostModel` method | Returns |
|---|---|
| `per_dollar(instrument)` | half spread |
| `ticket(instrument)` | SAM ticket charge |
| `exit_fee(lot)` | exit or surrender charge |
| `closure_fee(account)` | account-closure fee |
| `advisory_fee_new()` | fee on moved assets (A01, 1.00%) |
| `fee_ci(position)` | the client's current fee |

**Out:** `TaxCostModels`. The defaults wrap today's code and reproduce v4.2.

### Step 4: `universe_screening`
**In:** `MarketData`, `ClientProfile`, `TaxModel.drag`.

**Does:** the 11 screening steps, then the within-sleeve pick.
1. **Hygiene:** remove duplicates and broken records.
2. **History:** at least the minimum number of months.
3. **Expense ratio:** under the cap.
4. **Liquidity:** average daily volume high enough.
5. **Tax drag:** computed at the client's rates.
6. **Exclusions:** the persona's excluded asset classes are dropped.
7. **Risk tolerance:** allowed groups plus a volatility cap.
8. **Experience gates:** products the client's experience level allows.
9. **Liquidity objective:** applied when the persona asks for liquidity.
10. **Correlation clusters:** the best member of each cluster is kept.
11. **Shortlist:** 2 funds per sleeve, plus reserve funds if a liquidity need falls within 3 years.

The within-sleeve pick (step 12) considers incumbent holdings.

**Out:** `Universe`: shortlist, sleeves, buyable instrument × bucket pairs, and a log row for every product with the reason it was kept or dropped.

### Step 5: `market_model`
**In:** `Universe`, `MarketData`, `TaxModel` (rates, drag), `LotBook` (deposits, annuities).

**Does:**
- **Covariance:** Ledoit–Wolf Σ.
- **Expected returns:** Black–Litterman μ, with 4 views.
- **Scenarios:** one-year stationary-bootstrap scenarios (2,000 to optimise, 10,000 to evaluate).
- **Special instruments:** deposit returns (fix D9) and annuity crediting rates.
- **After-tax terms:** after-tax returns per bucket, κ per bucket, tax drag.

**Out:** `MarketModel`. The household's Context is then frozen.

### Step 6: `strategies/` and `finishers/`
Each script is about 50–150 lines. It defines **targets / objectives / variants** only; the shared `core/solver.py` builds and prices every book.

| Script | Kind | PIs | Needs |
|---|---|---|---|
| `a1_cvar_options.py` | optimizer | 0–5 (Minimal change, Low-cost partial, Balanced, Growth, Defensive) | `a1_grid` |
| `benchmark_60_40.py` | benchmark | 0–1 | buyable US equity + bond sleeves |
| `benchmark_equal_weight.py` | benchmark | 0–1 (1/N) | ≥ 1 buyable non-cash sleeve |
| `benchmark_target_date.py` | benchmark | 0–1 | a target-date fund with a vintage year |
| `a3_hrp.py` | allocator | 0–3 (λ 5 / 25 / 100) | Σ of buyable funds |
| `a3_erc.py` | allocator | 0–3 (λ 5 / 25 / 100) | Σ of buyable funds |
| `a5_glide_path.py` | allocator | 0–4 (S25→30%, S25→40%, S15→30%, S15→40%) | growth + defensive sleeves |
| `a4_tips_floor.py` | allocator | 0–2 (floor 100% / 80%) | TIPS fund, TIPS real yield, an essential gap |
| `staged_transition.py` | plan | 0–5 (one per A1 option worth staging) | `a1_grid`, `TaxModel.bracket_room` |
| `a6_goals_dp.py` | goals_dp | 1 + policy map | `a1_grid` frontier, cash-flow profile |

| Finisher | Role |
|---|---|
| `finishers/relax_round.py` | **default**: rounds to real trades ($250 minimum) and re-solves the same LP |
| `finishers/milp_finish.py` | alternative: whole-holding MILP with ticket charges |

The finisher is chosen per run (`finisher="relax_round" | "milp" | None`); the two are never applied to the same book.

### Step 7: `output_validation`
**In:** all candidates.

**Does:**
1. **`check_book`** on every final book. The invariants:
   - self-financing per bucket;
   - book = CI + cash for taxes − tax − cost;
   - locked and unsellable lots untouched;
   - buys only from the shortlist;
   - caps, floor and max-tax respected.
2. **Risk rule:** mark `feasible` and the reason (D5).
3. **Safe placement** into real accounts (D6).
4. **Kind-aware de-duplication** against the CI and earlier candidates.
5. **Write** the PI JSON + actions + extras.
6. **Round trip:** each exported PI goes back through step 1 (schema, rules, position gap).
7. **Run manifest.**

**Out:**

| File | Contents |
|---|---|
| `pis/` | the PI files |
| `candidates.csv` | one row per candidate |
| `run.json` | the run manifest |
| `assumptions_log.json` | assumptions used |
| `synthetic_used.json` | SYNTHETIC values used |
| `sources_log.csv` | relative paths only |

---

## 6. Interfaces for the team's engines
| Interface | Today (default) | Later | Contract test |
|---|---|---|---|
| `TaxModel` | M4 + state rules | the tax team's engine | the same 20 sale lists must give the same exact tax and coefficients that make the loop converge |
| `CostModel` | COSTS_V2 | the transition team's engine | per-dollar and fixed charges reproduce v4.2's costs |
| Simulation | none (out of scope) | simulation team | reads PI JSON + `policy_map.v1.json` (year × wealth grid → equity share) |
| Back-test | none | back-test team | reads PI JSON |

---

## 7. Mathematics
### Step 1: lots
For lot *l*:
- **gain fraction** g_l = (value_l − basis_l) / value_l;
- **term** = long if held more than 1 year, otherwise short;
- **taxable on sale** = 1 only in the taxable bucket.

**Deposit return (D9), for the next 12 months:** with maturity in τ_m years (0 ≤ τ_m ≤ 1),

  r_dep = rate · τ_m + r_FDIC(term) · (1 − τ_m)

A savings account has τ_m = 1. Its volatility is 0.

### Step 2: returns
- **Monthly total return:** r_t = (P_t + D_t) / P_{t−1} − 1.
- **Weekly returns:** the same on Friday closes.
- **Jump repair:** a fund-month more than the threshold away from its sleeve median is replaced by that median.

### Step 3: tax and cost
- **Exact tax:** Tax(sells) = T(base income + realised gains) − T(base income), using federal and state brackets, preferential rates and NIIT.
- **Linear bound used in the LP:**

  t ≥ τ_st·x + τ_lt·y + z  and  t ≥ τ_lt·(x + y) + z

  where x = Σ_short g_l s_l, y = Σ_long g_l s_l, and z = annuity gain × (ordinary rate + 10% under 59½).
- **Trading cost:** Σ (half spread + exit fee) on sells + Σ half spread on buys + tickets.
- **Tax drag of a fund:** drag = Σ_k yield_k · τ_k, summed over the character types k (interest, qualified dividend, capital-gain distribution, …).

### Step 4: screening score (lower = better)
  score = ER·(2 if low-cost objective) + drag·(2 if tax-efficiency objective) + 0.10·σ (if capital-preservation objective)

Correlation clusters: complete linkage at ρ ≥ threshold, keeping the best score in each cluster.

### Step 5: market model
- **Ledoit–Wolf (constant correlation):**

  Σ̂ = δ·F + (1 − δ)·S

  where S is the sample covariance, F the constant-correlation target, and δ the optimal shrinkage. Annualised ×12.
- **Black–Litterman:**
  - **prior:** λ = MRP / (wᵀΣw), π = λΣw;
  - **views** (P, Q): bonds = 5-year Treasury − bill; TIPS = real 5-year + breakeven − bill; US equity = dividend yield + real earnings growth + breakeven − bill; international − US;
  - **view uncertainty:** Ω_ii = ((1 − c_i) / c_i) · τ · p_iᵀΣp_i, with τ = 0.05;
  - **posterior:** μ_ex = [(τΣ)⁻¹ + PᵀΩ⁻¹P]⁻¹ · [(τΣ)⁻¹π + PᵀΩ⁻¹Q], and μ = r_f + μ_ex.
- **Scenarios:**
  1. de-mean the monthly history and re-centre it on μ;
  2. draw 12-month paths with a stationary bootstrap (mean block 12 months);
  3. compound: R_i = Π_{h=1}^{12} (1 + X_{idx(i,h)}) − 1.
- **After-tax terms:**
  - μ_after(taxable) = μ − ER − fee − drag; μ_after(deferred, free) = μ − ER − fee;
  - κ = 1 (taxable), 1 − τ_ret (deferred), 1 (tax-free).

### Step 6: core LP (shared)
**Variables:** sells s_l ≥ 0, buys b_c ≥ 0; the new book is v = held − A·s + b.

**Scenario after-tax wealth:** W_i = Σ_c κ_c v_c (1 + R_ic − ER_c − fee_c − drag_c).

**CVaR (Rockafellar–Uryasev):**
- CVaR₉₅ = ζ + Σ_i u_i / (0.05·N), with u_i ≥ W₀ − W_i − ζ and u_i ≥ 0;
- **constraint:** CVaR₉₅ ≤ L·W₀.

**Volatility direction:**
- the weekly volatility of the book, written as a second-order cone ‖A v‖₂, must be ≤ k·σ_CI;
- k = 1 for "same" and 0.90 for "less"; there is no limit for "more".

**Other constraints:**
- self-financing per bucket;
- s ≤ value;
- locked lots s = 0;
- buy caps, stock and crypto caps;
- turnover ≤ m · non-cash value;
- reserve ≥ near-term liquidity need;
- t ≤ max tax this year.

**Optimise mode:** max H·E[gain] − γ·CVaR − t − cost.

**Tracking mode:** min Σ_g |v_g − w_g·V| + λ·(t + cost) − 0.001·H·E[gain].

**Exact-tax loop:**
1. Solve the LP.
2. Price the exact tax: T* = TaxModel.price(sells).
3. If |T* − t| > max($50, 1%·T*), set τ_eff = T* / realised gain and re-solve. Repeat up to 4 times.

**Each strategy:**
- **A1:**
  - solve the grid γ ∈ {0.5, 1, 2, 4, 8} × m ∈ {0, 0.25, 0.5, 1};
  - keep books with CVaR ≤ L that are Pareto-non-dominated on (return ↑, CVaR ↓, one-time cost ↓);
  - remove duplicates (L1 ≤ 1%);
  - keep those that beat the CI's gain ("less" clients: also those with lower CVaR);
  - label: argmax return = Growth, argmin CVaR = Defensive, cheapest taxed = Low-cost partial, minimum turnover = Minimal change, nearest to the normalised centre = Balanced.
- **Benchmarks:** tracking with λ = 0.1 to targets {equity 0.6, bond 0.4} (60/40); 1/n_s on each non-cash sleeve (1/N); 1.0 on the target-date fund whose vintage is closest to the retirement year.
- **A3 HRP:**
  1. distance d_ij = √((1 − ρ_ij)/2), single linkage, quasi-diagonal order;
  2. recursive bisection with α = 1 − V_a / (V_a + V_b), where V = w_ivpᵀ Σ w_ivp;
  3. sum fund weights per sleeve and track with λ ∈ {5, 25, 100}.
- **A3 ERC:** min ½xᵀΣx − (1/n)Σ log x_i, then w = x / Σx (equal risk contributions w_i(Σw)_i). Summed per sleeve and tracked with λ ∈ {5, 25, 100}.
- **A5:**
  - e = e_R if retired;
  - e = e₀ if more than S years from retirement;
  - otherwise e = e_R + (e₀ − e_R)·(years left)/S;
  - sleeves within growth and within defensive are weighted by world market size;
  - tracked with λ = 25.
- **A4:**
  - yearly gap = max(ess·need − guaranteed_t, 0);
  - PV = Σ_t gap_t / (1 + r_real)^t;
  - constraint: TIPS holdings ≥ f·PV (f ∈ {1, 0.8}, capped at 95% of tradable value), solved with the A1 objective at γ = 2, m = 1.
- **Staged:**
  - bracket room R = max G such that MTR(base + G) ≤ MTR(base) + 0.005;
  - year 1: tax-free and forced sales, then long-term gain lots in increasing tax per dollar, until R is used;
  - year 2: the rest (short-term treated as long-term);
  - PV = t₁ + t₂ / (1 + r_f); kept when the single-year tax − PV ≥ $100.
- **A6:**
  - recursion: V_T(w) = 1 and V_t(w) = max_k (1/N) Σ_i V_{t+1}((w − c_t)(1 + r_{k,i})), with 0 if w < c_t, on 300 wealth points;
  - Day 0: k* = argmax_k E[V₁((W₀ − cost_k − c₀)(1 + r_k))];
  - policy map: share_t(w) = equity share of book k*_t(w).
- **Relax-and-round:**
  - each holding becomes all, none or part, using the $250 minimum and whole-contract rules;
  - with s_l fixed (all or none) and buys below $250 set to 0, the same LP is re-solved and re-priced.
- **MILP:**
  - binaries per holding (sell all / sell part) and per buy;
  - Σs ≥ V·z_all; Σs ≥ 250·z_part; b ≥ 250·u;
  - tickets enter the objective; HiGHS, 30 s limit, 0.5% gap.

### Step 7: checks
- **De-duplication:** two books are the same when Σ|v − v′| / Σv ≤ 1% (staged plans are never compared with their parent).
- **Risk rule:**
  - worst weekly drawdown ≤ L;
  - volatility direction: a paired bootstrap of the same weeks (1,000 resamples, 95% interval) on σ_cand − σ_CI;
  - "less": the interval lies below 0; "same": the interval is not wholly above 0.
- **Placement:** for each account a, the buys placed in a must equal the sale proceeds of a minus its share of tax and cost, plus its own cash. Cash never crosses between accounts.
- **Break-even:** one-time cost ÷ (E[gain] − E[gain_CI]).

---

## 8. Build order (when approved)
| Step | Work | Effort |
|---|---|---|
| 0 | baseline v4.2 on 11 households | ½ day |
| 1 | skeleton + contracts | ½ day |
| 2 | steps 1–5 | 2 days |
| 3 | core solver, `a1_grid`, risk rule, check_book, placement | 1½ days |
| 4 | the 10 strategy scripts + 2 finishers | 2 days |
| 5 | step 7 output and round trip | 1 day |
| 6 | tests, regression, docs | 1 day |
| | **Total** | **about 8 working days** |

**Regression check:** against v4.2, metrics within 1 bp and tax within $1.

**Expected differences from v4.2** (each measured and reported):
- the deposit fix;
- safe placement (export only).
