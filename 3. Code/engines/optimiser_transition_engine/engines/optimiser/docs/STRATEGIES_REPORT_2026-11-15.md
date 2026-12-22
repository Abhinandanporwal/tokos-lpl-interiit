# Strategies in Step 4 v4.2: inputs, data, mathematics, outputs (15 Nov 2026)

Source: `Step4_M0_M8/lpl_step4` (`m3_optimizer.py`, `allocators.py`, `m3_plugins/*`, `m2_inputs.py`, `m1_screening.py`, `config.py`).
Every number below (grids, λ values, limits) is the current `config.py` value.

---

## 0. The shared foundation (what every strategy stands on)
All strategies are built and priced by the same machinery, so read this part first.

### 0.1 Inputs
| Input | From | Used for |
|---|---|---|
| **Persona** (schema 0.6.0) | client file | age and retirement age, horizon, income need, Social Security and other income, loss limit `L` (max tolerable loss), risk direction (less / same / more), experience, exclusions, objectives, liquidity needs, cash available for taxes, max tax this year, filing status and state |
| **CI** (CI schema 0.1.0) | client file | every account (bucket: taxable / tax-deferred / tax-free / non-qualified annuity), every holding and **every tax lot** (value, basis, acquisition date → short/long term, gain fraction), exit and surrender charges, locked / held-away accounts |
| **Market data** | `ASSET_DATA` | monthly prices and distributions (10-year window 2016-11 to 2026-10), weekly total returns (risk rule), Treasury 3-month and 5-year yields, TIPS 5-year real yield, 5-year breakeven inflation, fund metadata (expense ratios, names, sleeves) |
| **Costs** | `COSTS` | half bid-ask spread per product, SAM ticket charge, advisory fee rule A01 (1.00% on moved assets), account-closure fees, exit charges |
| **Tax** | `TAX_DATA_STANDARD/tables` + state rules | federal and state brackets, capital-gain rates, local tax (M4 tax calculator) |
| **Synthetic values** | `synthetic_data.json` | gap-fillers, each labelled: market risk premium, Black-Litterman view confidences, real earnings growth, cash proxy, essential spending share when missing, … |

### 0.2 The steps before any strategy
1. **M0 intake:** validates the persona and CI (schema, `rules.py`) and builds the **lot table** (one row per tax lot: instrument, bucket, value, basis, gain fraction, term, exit fee, locked, sellable).
2. **M4 tax:** base-year income; marginal rates (short-term gain, long-term gain, ordinary income); retirement tax rate `τ_ret`.
3. **M1 screening:** every product goes through 11 steps:
   - **Data hygiene, history and costs:** data hygiene; at least the minimum history; expense ratio under the cap; liquidity; tax drag at this household's rates.
   - **Persona gates:** exclusions; risk tolerance (allowed groups and a volatility cap); experience gates; liquidity objective.
   - **Ranking:** correlation clusters keep the best member; a **shortlist** keeps the best `keep_per_sleeve` funds per **sleeve** (asset class such as us_large_blend, us_aggregate, tips, cash…). Step 12 then picks within each sleeve, considering incumbent holdings.

   The score (lower is better) is expense ratio × (2 if low cost is an objective) + tax drag × (2 if tax efficiency is an objective) + 0.10 × volatility (if capital preservation is an objective).
4. **M2 market inputs:** the return and risk model.
   - **Covariance:** Ledoit–Wolf constant-correlation shrinkage of monthly returns, ×12 per year: Σ.
   - **Expected returns (Black–Litterman):**
     - market (prior) weights `w` come from class sizes (`reference/market_weights.json`);
     - risk aversion λ = market risk premium ÷ (wᵀΣw), and the implied excess returns are π = λΣw;
     - four views: US bonds = 5-year Treasury − bill; TIPS = 5-year real yield + 5-year breakeven − bill; US equity = dividend yield + real earnings growth (SYNTHETIC) + breakeven − bill; international − US (SYNTHETIC);
     - Ω_i = (1−c_i)/c_i · τ · p_iᵀΣp_i, with τ = 0.05;
     - posterior μ_excess = [(τΣ)⁻¹ + PᵀΩ⁻¹P]⁻¹[(τΣ)⁻¹π + PᵀΩ⁻¹Q], and μ = r_f + μ_excess.
   - **Scenarios:** **one-year return scenarios** from a stationary block bootstrap of the de-meaned monthly history, re-centred on μ. There are 2,000 scenarios for optimising and 10,000 for evaluating.
   - **After-tax returns:**
     - by bucket: μ_after(taxable) = μ − expense ratio − advisory fee − tax drag, and μ_after(deferred / free) = μ − expense ratio − fee;
     - **κ** (after-tax value of $1) = 1 in taxable, 1 − τ_ret in tax-deferred, 1 in tax-free.
5. **Risk rule D1** (feasibility of every candidate): on weekly back-test returns:
   - **worst fall ≤ L;**
   - **volatility direction vs the CI,** by a paired bootstrap with a 95% interval: "less" means the volatility difference is wholly below 0; "same" means it is not wholly above 0; "more" has no direction test.

### 0.3 The core optimiser (one linear programme, shared by most strategies)
**Variables:**
- `s_l ≥ 0`: dollars sold from tax lot *l*;
- `b_c ≥ 0`: dollars bought of instrument × bucket *c*;
- the new book is v = held − A·s + b (A maps lots to columns).

**Constraints, all candidates:**
- `s_l ≤ value_l`; locked lots and unsellable lots have `s = 0`.
- **Self-financing in every bucket:** sales = buys + trading costs (+ the tax, paid from the taxable bucket; the persona's cash for taxes pays first).
- **Linear tax bound:** t ≥ τ_st·x + τ_lt·y + z and t ≥ τ_lt(x + y) + z, where x and y are the short- and long-term gains sold (gain fraction × s; a wash-sale loss counts 0) and z is the non-qualified annuity gain at the ordinary rate plus 10% under 59½. Optionally t ≤ max tax this year.
- **Trading costs:** half spread + exit fee per dollar on sells, half spread on buys. Mutual funds, cash and 401(k) exchanges cost 0.
- **Limits:**
  - buys ≤ 40% of value per fund;
  - single stock ≤ 5% each and ≤ 20% for all stocks together;
  - crypto ≤ 5%;
  - **turnover:** non-cash sales ≤ `m` × non-cash value.
- **Liquidity reserve:** if a need falls within 3 years, reserve-sleeve funds ≥ the need.
- **Risk:**
  - **CVaR₉₅ ≤ L × W₀** (Rockafellar–Uryasev: CVaR = ζ + Σuᵢ / ((1−α)N), uᵢ ≥ lossᵢ − ζ, lossᵢ = W₀ − Wᵢ, Wᵢ = scenario-i after-tax wealth in a year, net of new advisory fees);
  - **volatility direction** (v4 S2): weekly volatility of the book ≤ k × the CI's (a second-order cone, k = 1 for "same" and 0.90 for "less"; none for "more"). This constraint is not used in tracking mode.

**Objective, optimise mode (A1):**
```
maximise   H · E[after-tax 1-year gain]  −  γ · CVaR₉₅  −  tax  −  trading cost        (H = years to horizon)
```
**Objective, tracking mode (benchmarks, A3, A5, PI-tracking):**
```
minimise   Σ_groups | holdings_g − w_g · total |  +  λ · (tax + trading cost)  −  0.001 · H · E[gain]
```
This is the L1 distance in dollars to target weights by sleeve (or by fund). λ trades accuracy against tax and cost: a holding is kept only when λ × its tax+cost per dollar exceeds the benefit of moving it.

**Exact tax (M4 re-pricing loop):**
1. After each solve, M4 prices the actual sale list exactly (brackets, state, NIIT, …).
2. If the exact and linear tax differ by more than max($50, 1%), the LP is re-solved with the effective rate τ_eff = exact tax ÷ realised gain.
3. This repeats up to 4 times.

**Finishing (v4):**
- **Book settlement:** book = CI + cash for taxes − tax − cost.
- **Account-closure fees:** $125 per account emptied.

**Evaluation (`evaluate`), on the 10,000 scenarios:**
- expected after-tax return and 1-year gain;
- CVaR₉₅ and VaR₉₅ as a share of W₀;
- P(loss > L);
- meets L (yes/no);
- one-time tax + cost;
- **break-even years** = one-time cost ÷ (the candidate's expected 1-year gain − the CI's).

**What a candidate (one PI) is:**
- **book:** final positions by instrument × bucket;
- **trade list:** sells by lot, buys by instrument × bucket;
- **costs:** exact tax and trading cost;
- **evaluation** (as above), flags and solver info.

M5–M7 then simulate and judge it, and the testbench exports it as a CI-schema PI.

**Duplicate removal:** a candidate within 1% (L1 of value) of the CI or of an earlier candidate is dropped.

---

## 1. A1: CVaR options (the main optimiser)
| | |
|---|---|
| **Idea** | Find the best trade-off between expected after-tax return, tail risk (CVaR) and the one-time cost of moving, under every constraint, then offer a few labelled options. |
| **Inputs** | everything in §0 (persona, CI lots, shortlist, M2 scenarios, M4 tax, costs) |
| **Mathematics** | The optimise-mode LP of §0.3, solved on a **grid of γ × m**: γ (CVaR penalty) ∈ {0.5, 1, 2, 4, 8} × m (turnover cap) ∈ {0, 0.25, 0.5, 1}. That is 20 solves, each with the exact-tax loop. |
| **How the PIs are chosen** | **Filter:** keep grid books that meet CVaR ≤ L.<br>**Pareto filter** on three objectives: return ↑, CVaR ↓, one-time cost ↓.<br>**Dedupe** books within 1%.<br>**Keep** books whose expected 1-year gain beats the CI's. A "less" client also keeps books with lower CVaR.<br>**Label up to 5:**<br>• **Growth**: highest expected return<br>• **Defensive**: lowest CVaR<br>• **Low-cost partial**: cheapest one-time cost among options that pay tax<br>• **Minimal change**: lowest turnover<br>• **Balanced**: closest to the middle of return, CVaR and turnover (normalised) |
| **Output** | **0–5 PIs** (Minimal change, Low-cost partial, Balanced, Growth, Defensive), each a full book + trade list + exact tax + cost + evaluation. |
| **Data** | all of §0 |
| **Strengths / issues** | **Strengths:** the most-used winner in tests, and the only strategy that optimises tax and cost together.<br>**Issues:**<br>• slowest: ~250 s of a ~300 s run;<br>• some grid points are not optimal at low L;<br>• it optimises a **1-year** objective scaled by H, not the full plan (M6 judges the plan). |

## 2. Benchmarks: 60/40, 1/N, target-date
| | |
|---|---|
| **Idea** | Simple, well-known reference portfolios, reached with real tax and costs. They show whether the optimiser beats naive allocations. |
| **Inputs** | shortlist (which sleeves are buyable), persona birth year + retirement age (for the target-date vintage), CI lots, tax, costs |
| **Mathematics** | Tracking-mode LP (§0.3) with **λ = 0.1** (2% of the smallest λ), i.e. almost a full move to the target. Targets:<br>• **60/40**: 60% in the first buyable US equity sleeve (us_total_market, else us_large_blend, …), 40% in the first buyable US bond sleeve (us_aggregate, else …);<br>• **1/N**: equal weight across every buyable non-cash sleeve;<br>• **target-date**: 100% in the buyable target-date fund whose vintage year is closest to the retirement year. |
| **How the PIs are chosen** | One per benchmark whose target can be built. Skipped with a logged reason when there is no buyable equity or bond sleeve, or no target-date fund with a vintage year in the shortlist. |
| **Output** | **0–3 PIs** (Benchmark 60/40, Benchmark 1/N, Benchmark target-date), kind = *benchmark*. |
| **Data** | §0; sleeve classification from fund names (M1) |
| **Issues** | **No tail-risk limit:** tracking mode has no volatility cone, so 60/40 and 1/N are often **infeasible** under the risk rule (more volatile than the CI when "same" risk was asked).<br>**Target-date fund:** usually missing.<br>**Labelling:** these are references, not advice. |

## 3. A3 HRP: hierarchical risk parity
| | |
|---|---|
| **Idea** | Spread risk evenly using the correlation structure, with no expected-return estimates (robust to return errors). |
| **Inputs** | covariance Σ of the **buyable funds** (M2), shortlist sleeves, CI lots, tax, costs |
| **Mathematics** | López de Prado (2016):<br>1. distance d_ij = √((1−ρ_ij)/2);<br>2. single-linkage clustering, then quasi-diagonal ordering;<br>3. **recursive bisection**: split the ordered list in two; each half gets weight α = 1 − V_a/(V_a+V_b), with V the inverse-variance-weighted variance of the cluster;<br>4. repeat down to single funds.<br>Fund weights are then **summed per sleeve** into the target, and tracked with **λ ∈ {5, 25, 100}**. |
| **How the PIs are chosen** | One tracking solve per λ. A book within 1% of a smaller-λ book is dropped. |
| **Output** | **0–3 PIs**: A3 HRP (λ5), (λ25), (λ100). Small λ = closer to the target; large λ = fewer trades. |
| **Issues** | **Too defensive in every test:** weekly volatility 0.3–3%, 4–5 pts below the CI on average. Risk parity on the full shortlist piles into cash and short bonds (lowest volatility). That's why it's off by default. |

## 4. A3 ERC: equal risk contribution
| | |
|---|---|
| **Idea** | Each fund contributes the same share of total portfolio risk. |
| **Inputs** | as for HRP |
| **Mathematics** | Maillard–Roncalli–Teiletche: minimise ½ xᵀΣx − (1/n) Σ log xᵢ (convex; solved with Clarabel), then w = x/Σx. At the optimum, every wᵢ(Σw)ᵢ is equal. Summed per sleeve, then tracked with λ ∈ {5, 25, 100}. |
| **Output** | **0–3 PIs**: A3 ERC (λ5), (λ25), (λ100). |
| **Issues** | Same as HRP: too defensive, and it loses on success in tests. |

## 5. A5: glide path
| | |
|---|---|
| **Idea** | A target-date-style equity share that falls as retirement approaches. |
| **Inputs** | persona age and retirement age; the CI's equity share e₀; buyable sleeves; market class weights (`reference/market_weights.json`); CI lots, tax, costs |
| **Mathematics** | **Equity target today:**<br>• e = e_R if retired;<br>• e = e₀ if more than S years from retirement;<br>• otherwise e = e_R + (e₀ − e_R) × years_left / S.<br>**Variants:** S ∈ {25, 15} × e_R ∈ {30%, 40%}, i.e. 4 variants (S25→30%, S25→40%, S15→30%, S15→40%).<br>**Within growth and within defensive,** sleeves are weighted by world market size (renormalised).<br>**Tracked** with λ = 25 (the middle value). |
| **Output** | **0–4 PIs** (A5 glide S25 to 30%, …). Only today's book is the PI; the glide itself (future de-risking) is applied by M5/M6 policies in simulation. |
| **Data** | §0 + market weights |
| **Issues** | **Settings location:** the glide settings sit under M5 (`cfg["m5"]["glide"]`).<br>**Risk rule:** often blocked by the volatility direction, which is correct.<br>**A one-time target:** it is not a dynamic policy inside the optimiser. |

## 6. A4: TIPS floor (floor + upside)
| | |
|---|---|
| **Idea** | Lock in the essential spending not covered by Social Security with inflation-protected bonds (TIPS); invest the rest for growth. |
| **Inputs** | persona: income need, **essential spending share** (SYNTHETIC if missing), Social Security by claim age (both spouses), other income by start/end age, withdrawal start, horizon; the **TIPS 5-year real yield** (market data); buyable TIPS funds; CI lots, tax, costs |
| **Mathematics** | **Yearly gap:** gap_t = max(essential share × need − guaranteed income_t, 0) for each year from withdrawal start to the horizon.<br>**Floor:** PV = Σ gap_t / (1 + real yield)^t; the floor is TIPS holdings ≥ f × PV (capped at 95% of the tradable value).<br>**Solve:** the A1 objective at **γ = 2, m = 1** with that floor as an extra constraint. |
| **How the PIs are chosen** | **Two floors:** f ∈ {100%, 80%}.<br>**Skipped** (reason logged) when there is no TIPS real yield, no buyable TIPS fund, or Social Security already covers essential spending. |
| **Output** | **0–2 PIs**: A4 floor TIPS 100%, A4 floor TIPS 80%. |
| **Issues** | **Cuts growth hard:** 12% success against the CI's 38% in the end-to-end test.<br>**No annuity floor:** the  data has no annuity payout rates, so it can't be built.<br>**Synthetic input:** it depends on a SYNTHETIC essential share when the persona lacks one. |

## 7. Staged transition (2 tax years)
| | |
|---|---|
| **Idea** | Reach an A1 option's final book over **two tax years**. Year 1 realises gains only up to the room left in the client's current long-term-gain bracket; short-term lots wait a year and become long-term. Less tax overall. |
| **Inputs** | **A1's options** (their sale lists), the lot table, M4 (exact pricing, marginal rate at different gain levels), the risk-free rate (discounting) |
| **Mathematics** | **Bracket room:** R = the largest extra long-term gain G for which the marginal tax rate stays within 0.5 pt of today's (searched in $2,000 steps on top of what year 1 must realise anyway).<br>**Year 1:** tax-free sales (retirement accounts, losses), forced sales (exit charges, annuity gains, unsellable lots; A19), then long-term gain lots, **cheapest tax per dollar first**, until R is used.<br>**Year 2:** the rest; short-term lots treated as long-term.<br>**Comparison:** tax PV = t₁ + t₂ / (1 + r_f) against the single-year tax; saving = single − PV. |
| **How the PIs are chosen** | **Candidates:** A1 options that pay at least **$1,000** tax.<br>**Kept:** only if the saving is at least **$100**.<br>**Book:** the saving is added to the largest taxable buy, so the trade list and the book agree. |
| **Output** | **0–5 PIs** ("Staged 2y (Growth)", …): the **final** book plus a stage plan (year-1 and year-2 sale lists, year-1 and year-2 tax, saving). The interim book during year 1 is not modelled. |
| **Assumptions** | Year 2 is "flat": same prices, same other income, same tax rules, no loss carry-over (owner decision). |
| **Issues** | **Most tax-dependent strategy:** needs the real tax engine.<br>**Rarely triggers:** generated CIs carry small gains ("nothing to defer").<br>**Format:** the PI format has no field for the second step. |

## 8. A6: goals-based dynamic programming
| | |
|---|---|
| **Idea** | Choose, **each year and at each wealth level**, which portfolio maximises the **probability of funding spending every year to the horizon**. The Day-0 pick is the PI; the year-by-year choice is a **policy map**. |
| **Inputs** | **frontier:** non-dominated A1 grid books (return ↑, CVaR ↓) that meet L, plus the CI, thinned to **K = 15**; M2's scenarios (2,000 per portfolio); persona cash flows (need, Social Security and other income by age, health costs, liquidity lumps, client inflation, as in 's M6); M6's wealth measure; inflation **2.5% (SYNTHETIC)** |
| **Mathematics** | Das–Ostrov–Radhakrishnan–Srivastav (goals-based wealth management), Bellman recursion on a wealth grid of 300 points from 0 to 3 × today's wealth:<br>```V_T(w) = 1;   V_t(w) = max_k E[ V_{t+1}((w − c_t)(1 + r_k)) ]   (0 if w < c_t)```<br>• c_t = after-tax real spending to fund from the portfolio in year t;<br>• r_k = real one-year after-tax return of frontier book k (net of fees and tax drag, then deflated);<br>• the expectation averages over the scenarios, interpolated on the grid.<br>**Day 0:** each book's value is E[V₁((W₀ − one-time tax and cost − c₀)(1 + r_k))]; the PI is the argmax. |
| **How the PI is chosen** | One PI: the Day-0 argmax book (it can be the CI itself). |
| **Output** | **1 PI** ("A6 goals-DP"), plus:<br>• `growth_map`: equity share by year × wealth grid. M6 follows it path by path, rebalancing the growth/defensive split each year; the fund mix inside each stays the Day-0 book's.<br>• `policy_map`: the frontier books, their equity shares and the spending vector.<br>• the DP's own P(solvent) per book. |
| **Issues** | **Parity gap:** the DP's success estimate is optimistic and differs from M6's (for example 72% vs 38%), because the DP assumes independent yearly returns, fixed inflation and an average tax rate. M6's number is the score.<br>**Coupled to simulation:** it imports M6's wealth functions, and its map only matters if the simulator follows it. |

## 9. Relax-and-round (finisher, not a strategy)
| | |
|---|---|
| **Idea** | Turn an LP book with dust trades into real, executable trades without losing the option's character. |
| **Inputs** | the **top 3 A1 options** by expected return (their LP solutions), the lot table, minimum trade **$250** |
| **Mathematics** | (Moehle–Kochenderfer–Boyd–Ang 2021; Lobo–Fazel–Boyd 2007.)<br>**1. Round each holding:**<br>• whole contracts (annuities, CDs) and tiny holdings (≤ $500) are all-or-nothing (sell all if the LP sold half or more);<br>• a sale under $250 becomes no sale;<br>• a leftover under $250 becomes a full sale;<br>• buys under $250 are dropped;<br>• locked or unsellable holdings are kept.<br>**2. Fix** that pattern (equalities and bounds) and **re-solve the same LP.**<br>**3. Re-price** with M4.<br>**4. Check:** the risk direction is re-checked; if it breaks, the LP book is kept. |
| **Output** | **No new PIs:** it replaces the finished options' books, and drops an option that rounded back into the CI. |
| **Issues** | It applies only to A1's top 3, and is skipped when MILP is on. |

## 10. MILP finish (finisher, alternative)
| | |
|---|---|
| **Idea** | Whole-holding decisions solved exactly as a mixed-integer programme. |
| **Mathematics** | **Binaries** per holding: keep / sell part / sell all, plus a buy indicator per fund.<br>**Constraints:** minimum partial sale and buy of $250; whole contracts keep-or-sell-all; locked holdings stay.<br>**Objective:** SAM **ticket charges** go inside it (cost = spread + tickets).<br>**Settings:** optional cap on the number of funds; HiGHS solver, 30 s limit, 0.5% gap.<br>**Order:** run after the LP; if infeasible, or if it breaks the volatility direction (it can't take the cone), the LP book is kept. |
| **Output** | **No new PIs:** it finishes the A1 options and allocator candidates. |
| **Issues** | Slower, and can lose the option's character. Off by default; relax-and-round replaces it. |

## 11. PI-tracking (needs an advisor PI; not in a persona + CI engine)
| | |
|---|---|
| **Idea** | Reach the **advisor's proposed allocation** at the lowest tax and cost. |
| **Mathematics** | Tracking-mode LP with target = the advisor PI's weights by sleeve (annuities excluded), λ ∈ {5, 25, 100}. Books within 3% are merged. |
| **Output** | 0–3 PIs: PI-track (λ5/25/100). Skipped when there is no advisor PI. |

## 12. Advisor PI (needs an advisor PI; not in a persona + CI engine)
| | |
|---|---|
| **Idea** | The advisor's proposal exactly as given, priced: its sales are taxed exactly by M4 and costed, and the tax and cost are paid from its taxable buys. |
| **Output** | 1 PI ("Advisor PI"). |

---

## 13. Summary
| Strategy | PIs produced | Basis for multiple PIs | Mathematics | Key data beyond the core |
|---|---|---|---|---|
| A1 CVaR options | 0–5 | γ × m grid → Pareto (return, CVaR, cost) → 5 labels | scenario-CVaR LP + exact-tax loop | — |
| Benchmarks | 0–3 | one per benchmark (60/40, 1/N, target-date) | tracking LP, λ = 0.1 | target-date vintages |
| A3 HRP | 0–3 | λ ∈ {5, 25, 100} | hierarchical clustering + recursive bisection → tracking LP | Σ |
| A3 ERC | 0–3 | λ ∈ {5, 25, 100} | equal-risk-contribution convex programme → tracking LP | Σ |
| A5 glide | 0–4 | glide variants (S, e_R) | linear glide formula → tracking LP, λ = 25 | market weights |
| A4 TIPS floor | 0–2 | floor 100% / 80% | PV of essential gap at the TIPS real yield → A1 LP + floor | TIPS real yield, essential share |
| Staged 2-year | 0–5 | one per A1 option that pays ≥ $1,000 tax and saves ≥ $100 | bracket room + lot ordering + exact tax in 2 years | marginal-rate search (M4) |
| A6 goals-DP | 1 | one Day-0 book + policy map | Bellman DP on a wealth grid over the A1 frontier | cash-flow profile, inflation (SYNTHETIC) |
| Relax-and-round | 0 new | finishes A1's top 3 | round + re-solve LP | min trade $250 |
| MILP | 0 new | finishes A1 + allocators | mixed-integer LP with tickets | ticket charges |
| PI-tracking / Advisor PI | 0–3 / 1 | λ grid / as given | tracking LP / exact pricing | **the advisor PI** |

**Typical count:**
- after the global duplicate removal, a run produced **10–22 candidates** in the tests (default switches about 10–13, everything on about 16–22);
- every one is scored afterwards by M6 (P(success) on simulated paths), and M7 decides.

**What the optimiser alone cannot tell:**
- it optimises **one-year** after-tax return and tail risk (plus targets and floors);
- **whether a PI funds the client's whole retirement** is only known after simulation (M6) and the decision tests (M7);
- that's why a stand-alone Optimization Engine outputs *candidates with pre-simulation metrics*, not a winner.
