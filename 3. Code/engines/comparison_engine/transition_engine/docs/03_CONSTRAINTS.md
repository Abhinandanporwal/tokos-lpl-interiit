# CONSTRAINTS: what the engine must always obey

Hard constraints cannot be traded against cost. The solver and the evaluator both enforce them; a plan that breaks one is invalid, not just expensive. `[R]` = a rule written in the data folders, `[L]` = tax or product law implemented from the tax data, `[M]` = my modelling rule.

## 1. Feasibility (what can be traded and moved)
1. **Scope:** only `in_scope` accounts are transitioned. `held_away` and `restricted` accounts (529, ABLE, UTMA/UGMA, inherited IRA and inherited Roth IRA, equity compensation) are counted in the total but never touched. [R: CI_SCHEMA section 8]
2. **Not transitionable:** annuitised contracts, income annuities (no cash value), deferred income annuities before their income start (no withdrawals, no cash surrender value), anything with `liquidity.sellable = false`, or a lock-up end date after the valuation date. [R]
3. **Wrappers are not fungible** (see ASSUMPTIONS section 4). A flow between buckets is allowed only by its legal route, each with its own tax and fees. [L]
4. **Annuity moves:** a non-qualified annuity moves to another annuity by 1035 exchange; a qualified annuity moves by trustee-to-trustee transfer. A PI that needs the money in a different wrapper must pay the surrender and tax of a withdrawal instead. [L]
5. **Rollover from an employer plan** requires a separation date in the CI (`retirement.separation_date`) or a plan that permits in-service distributions; otherwise no rollover. [R: CI schema facts; L]
6. **Early distribution:** pre-tax or Roth-earnings money taken out as a distribution before 59½ carries the 10% additional tax (25% for a SIMPLE IRA in its first two years) unless an exception is stated in the persona. [L: RET-03]
7. **Required minimum distribution** is taken first for owners at or past the required-distribution age; it cannot be converted or rolled over. [L: RET-02]
8. **Contribution limits:** moving money from a taxable account into an IRA or Roth is a contribution, not a transfer; it is bounded by the 2026 limits and the persona's contributions already made, and is off by default. [L: RET-01]
9. **Program minimum:** assets moved into SAM below $10,000 are flagged. [R: I02]
10. **ERISA accounts:** the $0 ETF transaction charge applies to non-ERISA SAM accounts; an ETF in an ERISA plan account may pay $9. [R: COSTS_V2 section 7]

## 2. The PI must be reached (hard)
11. After the plan, post-transition weights equal the PI weights within a tolerance (CONFIGURABLE, default set from trade-size and fee rounding, never wider than a stated percentage of post-cost value). A plan that "keeps everything" fails this constraint unless the PI equals the CI.
12. Value is conserved: sales proceeds − all costs paid from proceeds + outside cash used = purchases + cash left, to the cent. Every dollar of cost appears in the ledger exactly once.
13. The plan may not create a holding the PI does not contain, except cash needed to hold unsettled proceeds and a residual below the stated minimum trade size.
14. Per-account weights respect the PI's account placement when the PI gives one (D11).

## 3. Costs
15. Charge half of a full spread per leg; both legs pay. [R]
16. Never deduct a fund expense ratio. [R]
17. Count a recurring cost only if the holding's return series is gross of it. [R: guard I03]
18. A cost rule with status `no_source_not_charged` is not charged and is **flagged** in the output. [R]
19. Use today's costs for the transition; no stress widening of spreads. [R]
20. Units: cost tables are percent, schemas are decimals; one conversion function, tested. [M]

## 4. Output
21. Every output number is in an itemised ledger line with the rule ID it came from (`T02`, `X05`, tax component) and its basis (observation ID, `USER DECISION`, or `ASSUMPTION`), so the advisor can trace it. [R: ORGANISERS Q&A 50]
22. The post-transition record validates against `ci.schema.json` and passes `ci/validators/rules.py`, including lots with correct basis and dates. [M]
23. Low/base/high results are shown together and a flip flag says whether the choice of plan changes across the band. [R]
24. The embedded gain left behind (deferred tax) is reported next to the tax paid today, so a plan that "saves" tax by not selling is not mistaken for a free one. [M]
25. No guarantees, no opaque scores; costs and taxes are shown gross and net. [R: ORGANISERS Q&A 50]

## 5. Determinism and reproducibility
26. Same CI, PI, persona, cost-table hash, tax-parameter hash and seed give a byte-identical result. [R: CI architecture]
27. All randomness (test generators only) is seeded and the seed is recorded. [M]


## ENFORCEMENT STATUS (14 Nov 2026, v0.1): which constraints the code actually enforces
`E` = enforced in code and covered by a test; `P` = partly; `N` = NOT enforced yet (a stated target, not a guarantee). The wording above says "must obey": this table says what is true today.

| # | Status | Where / note |
|---|---|---|
| 1 scope | E | `model.build` (held_away/restricted out of base); `test_scope_rules` |
| 2 not transitionable | E | annuitised/income annuity, unsellable, locked -> out of base; scope test. Deferred-income annuity before income start: N |
| 3 wrappers not fungible | P | no cross-wrapper flow exists except annuity exit, so nothing illegal can be produced, but wrapper moves are not offered |
| 4 annuity 1035 / transfer | P | 1035 exchange is a move (D59); a surrender branch (full surrender, proceeds to a taxable / pre-tax account) is priced by `annuity=` / `annuity_branches` (D68) |
| 5 rollover needs a separation date | E | employer plan without a separation date is out of base (`test_employer_plan_without_separation_date...`); with a date it is treated as an in-kind SAM account (no X-row liquidation route) |
| 6 early-distribution 10% | P | applied to non-qualified annuity gain below 59.5; no 25% SIMPLE rule; no exceptions |
| 7 RMD first | P | see the later row |
| 8 contribution limits | N | taxable -> IRA flows are not generated at all |
| 9 program minimum $10,000 | N | not flagged |
| 10 ERISA $9 ETF charge | N | the table's $0/$9 per product is used for every account |
| 11 PI reached | E | within tolerance max(2 bp, $100); `checks.pi_reached`; tests |
| 12 value conserved | E | `checks.conservation_ok`; plus `outside_cash_within_tax_paid` (added after a loophole was found) |
| 13 no unwanted holdings | E | non-PI products must be sold completely; checked in the evaluator |
| 14 placement | n/a | weights-only PI: placement free (D41) |
| 15 half spread, both legs | E | unit tests |
| 16 no expense ratio | E | never charged |
| 17 recurring only if gross | n/a | no recurring costs in the minimum |
| 18 unsourced costs flagged | P | crypto / assumed-spread / assumed-fund-charge flags; dealer mark-up on bonds and back-end load: not flagged yet (no such holdings are produced) |
| 19 today's costs | E | |
| 20 units | E | `costs.py`; unit tests |
| 21 ledger lines with rule id and basis | E | |
| 22 post-transition record validates | N | the record is not produced yet |
| 23 favours/base/against + flip | E | `bands`, `band_min_cost.regret_usd`; tests under favours and against |
| 24 embedded gain reported | E | `carried_forward` |
| 25 no guarantees / opaque scores | E | by construction |
| 26 determinism | P | `test_determinism`; cost-table and tax-parameter hashes are not yet written into the output |
| 27 seeded randomness | E | `tests/gen.py` |


## UPDATE 14 Nov (later): enforcement changes after the moves were built
| # | Now | Note |
|---|---|---|
| 2 | E | deferred-income annuities and annuitised contracts are refused as exchange sources; unmodelled otherwise |
| 4 annuity 1035 | E (exchange) | 1035 exchange into a catalogue annuity with explicit refusals; trustee-to-trustee for qualified annuities is the same move |
| 5 rollover needs a separation date | E | a `rollover` move is refused without one; a plan is out of the base unless rolled over |
| 7 RMD first | Y | RMDs are computed and taken first (D66); a conversion works on the balance after the RMD; not modelled: inherited IRAs, joint-life table, QCDs, still-working plan exception (flagged) |
| 22 post-transition record validates | E | `record=True`; validated against `ci.schema.json` and `rules.check` in tests (30 random cases + hand cases) and in the batch |

| wash-sale premise (no sell-and-rebuy) | Y | binary per product with loss lots (D64); evaluator check `no_loss_sale_with_rebuy` |
| no outside cash | Y | `use_outside_cash_for_tax=False`; evaluator check `tax_funded_by_the_portfolio` (D63) |
| intake: an illegal CI is rejected, never priced (R1) | Y | `intake.py`; `prep.error.intake_errors` |
| one contract, one action (R7) | Y | `blocked_annuities`; refused with the reason |
| unknown never zero: incomplete exit terms, `annuitised` null, bonus recapture, rider (R2, R3, R5) | Y | defaults + bands + flags (D80, D81, D84) |
| the record never carries the transition's distributions (R8) | Y | `distributions_taken_this_year` untouched; `transition_events` for audit only |
| a trade charge applies to a real trade only (no phantom $0 buy that burns spare cash) | Y | `solve.py` rows `b >= min_trade*z`, `sells >= min_trade*y`; polish LP (D96) |
| every infeasible claim of the solver is re-checked without presolve | Y | `_mp` in `solve.py` (D96) |
| one call's MILP time is capped | Y | `Config.time_budget` (D97) |
| tests do not rely on hand-written CIs as evidence | Y | generator-driven properties, D94 |
