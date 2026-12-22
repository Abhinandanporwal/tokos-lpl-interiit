# Ledger-to-annual-federal adapter (Person 3)

Code: `annual_tax/event_adapter.py`. Tests: `tests/test_team3_event_adapter.py` (24) and `tests/test_team3_goldens.py` (3, running the 8 hand-worked cases in `tests/reference/goldens.json`). Try it: `python -B tools/run_event_adapter.py [file.json] [--raw]` (default file `tests/fixtures/team3/example_year.json`).

Flow: `process_events` (Person 1) -> `build_annual_facts` -> `AnnualTaxEngine.calculate_annual_federal_v1` (Person 2). The adapter only translates and gates. It does no tax arithmetic and changes neither side. No public signature changed.

## Public engine methods (versioned; `calculate(persona, portfolio)` is unchanged)
`AnnualTaxEngine.run_context_v1(event_year, **options)` builds the full run context. `calculate_events_annual_federal_v1(opening_state, events, run_context, household)` runs explicit events and household facts. `calculate_persona_ci_annual_federal_v1(persona, portfolio, events, run_context, attestations)` is the persona + CI + events path (see `PERSONA_CI_BRIDGE.md`). Both return plain JSON-safe dicts (money as exact decimal strings). Tests: `tests/test_team3_end_to_end.py` (12), including two full persona-to-tax cases worked by hand (22154 and 22364) that the engine reproduces.

## Run context (full TEAM-V1)
`run_annual_federal` and `run_persona_ci` now require the full run context from `docs/team3/CONTRACTS.md`: `event_year`, `law_year`, `dollar_basis`, `policy_id`, `supported_scope` (must include `federal`) and `interface_version` (`team-v1`). Build it with `context_for_engine(engine, event_year, **options)`: it fills the engine's policy identity and law year, so a caller cannot mismatch them. A short or wrong context (missing field, another policy id, another law year, no federal scope) returns `needs_input` with named issues and the ledger is not run. Extra keys such as the ledger's `wash_sale_coverage` pass through. Results now carry `contract_version`. `tools/run_event_adapter.py` completes a short `run_context` in the input file the same way.

## Input file
`opening_state`, `events`, `run_context` (needs integer `event_year`; optional `wash_sale_coverage`) as in `docs/team1/event_mapping.md`, plus `household`: the annual facts groups the events cannot supply:
`return_scope_id, filing_status, coverage, wash_status (coverage_start, coverage_end, source_id only), prior_carryovers, income, deduction, tax_computation, niit, credits, other_taxes`, and `event_income_disjoint: true`.
- `income.noncapital_income` and `income.qualified_dividends` must EXCLUDE income the events produce. The adapter adds the event income. Without `event_income_disjoint: true` there is no total (duplicate guard).
- `coverage` and the wash coverage dates are the caller's assertions. The adapter never invents them.
- `selected_policy_id` is filled from the engine, so a caller cannot mismatch it.

- `niit.magi` and `niit.investment_income` are passed through unchanged and must INCLUDE the income and gains the events produce (the opposite convention to `income`). The adapter warns (`niit_inputs_must_include_event_income`) whenever NIIT applies and events added income or gains.
- A December sale or capital gain distribution needs `wash_status.coverage_end` to reach 30 days into January, or the calculator returns `needs_input`.
- Sales come from taxable lots only (IRA/Roth purchases create no lot). A lot supplied in the opening state for a retirement account would be taxed as a capital sale, so keep retirement accounts out of the opening lots.

## What is mapped
| Ledger output | Annual fact |
|---|---|
| each lot allocation of a sale (term, `adjusted_gain`) | one `capital_event` `sale:lot` (short_term / long_term) |
| capital_gain_distribution | a long_term capital event |
| qualified_dividend | added to `noncapital_income` AND to `qualified_dividends` (qualified dividends are part of AGI) |
| ordinary dividend/interest, REIT, Treasury interest, IRA/annuity taxable amounts | `noncapital_income` (uses `income_inclusion_amount`) |
| tax_exempt_interest | reported in `event_derived` only |
| finality / pending windows | `wash_status.final` / `.pending` |
| IRA/annuity `additional_tax_base` | listed in `event_derived.additional_tax_bases_not_computed` (not taxed here) |

## Gates (no annual calculation is attempted, `annual_federal` is null)
ledger status not `processed`; household groups missing or unknown; duplicate-income declaration missing; an event owner/account outside the declared coverage; a holding term not established; an unmapped income character; wash coverage dates missing. A null amount (for example an unsupported return-of-capital record) keeps the income null, and the calculator then returns `needs_input`. Items dated outside the event year are listed (`other_year_items_excluded`), not used. A calculator refusal is returned as `annual_calculator_refused`, never raised.

## Stale results
Each result carries `input_hash` and `policy_id`. `is_stale(result, opening_state, events, run_context, household, engine)` is true when any of the opening state, events, run context, household facts or policy has changed since the result was made. Callers must not reuse a stale result.

## Goldens
`tests/reference/goldens.json` holds 8 cases (two sales with a tax total, partial sale with fee, buy and sell with fees, loss over the limit, wash adjustment before carryover, December loss with a January re-buy, non-terminating gain, missing fact). Each stores its input, a hash of the input, the expected values, the hand arithmetic, the authority, assumptions and excluded components. The expected values were worked by hand, not by running the engine. `reviewer` and `verification_date` are empty until a second person signs. Using the raw instead of the wash-adjusted gain makes 5 tests fail (checked).

## Not built / still open
- Return of capital cash is not booked (ROC is written off, ASSUMPTIONS T1-6).
- NIIT `investment_income`, credits, deductions, other taxes and carryovers are caller inputs; the adapter does not derive them from events.
- No state, local or health scope. `federal_total` stays null because Person 2's result is provisional by design.
- IRA/annuity state is returned in `carry_out` but not fed into a next year.
- The backtest adapter (many strategies, many years) is not built.
- Golden G1 reuses Person 2's own hand-worked tax figure; G2 to G8 check the capital slice only (no tax total). A second person has not reviewed any golden.
