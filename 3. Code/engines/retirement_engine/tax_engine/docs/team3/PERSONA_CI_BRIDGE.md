# Persona + CI bridge (Person 3)

Code: `annual_tax/persona_ci_bridge.py`. Tests: `tests/test_team3_persona_ci_bridge.py` (27). Entry points: `build_from_persona_ci(persona, ci, events, run_context, attestations, policy)` and `run_persona_ci(persona, ci, events, run_context, attestations, engine)`.

Flow: `inputs.validate` (stop if not structurally valid) -> opening lots + household facts -> `event_adapter.run_annual_federal`. The bridge translates and gates. It does not change `calculate`.

## Income path rule (T3-8)
The CI supplies STATE (lots). The caller's events supply ALL investment and account income and every sale. Nothing is read from CI income shares, yields, RMD or Roth counters; the CI's reported Roth distributions are not used (an info issue says so). This chosen default is what makes household income disjoint from the events. Persona lines the engine's own income ledger can state (earned income, pension, part-time) are used. Persona interest or dividend streams are used only if the caller says `persona_investment_streams`: `covered_by_events` (leave them out) or `use_persona` (include them); if such streams exist and the caller says nothing, the run is blocked.

## What it builds
| From | To |
|---|---|
| CI `taxable_brokerage` accounts (in scope or held away), known units and basis | opening lots (`owner_id` = CI owner label, `account_id`, `asset_id`, exact decimals) |
| Persona filing status, `persona_id`, tax-input carryovers and above-the-line adjustments | filing status, scope id, prior carryovers, adjustments |
| Persona income ledger (from the existing engine) | `noncapital_income`, `qualified_dividends` |
| Return owners and CI accounts | coverage owners and accounts |
Everything else comes from the caller's `attestations`: `coverage` (complete, income_sources, source_id), `wash_status` (coverage_start, coverage_end, source_id), `income` (scope_supported, source_id), `deduction`, `tax_computation`, `niit`, `credits`, `other_taxes`. The bridge never sets a completeness flag or source id. A missing attestation is a blocking issue that names it (`attestation_missing`).

## Carryovers and overlap guards
- A persona capital-loss carryover (short or long) is passed to the calculator as `prior_carryovers`, and does not make the persona's income look unresolved (income is assembled with those two known fields set aside). An unknown carryover stays null and blocks the income. NOL and suspended passive losses are still refused. Hand-worked check: 5000 short-term carryover plus a 10000 long-term sale gives 21404.
- Persona dividend or interest streams with `use_persona` and dividend or interest events: blocked (counted twice). Use `covered_by_events` instead.
- A persona pension, annuity, trust or other stream plus retirement-account events (IRA, Roth, annuity) for the same owner: blocked unless the caller attests `persona_retirement_streams_disjoint_from_events: true` (they are different receipts). This mirrors the existing engine's overlap rule.
- Wash sales match across owners and accounts: a re-buy by the spouse or the joint owner in any account replaces a loss sale by the primary owner (tested).

## Rules the caller must follow
- Event `owner_id` is the CI owner label (`primary`, `spouse`, `joint`), `account_id` is the CI account id, and `asset_id` must equal `asset_id_for(holding)`: ticker, else cusip, else catalog id. A holding with none of these has its lots left out.
- Every event must be dated AFTER the snapshot's valuation date (the lots already include earlier events). The CI lots are as of that date, so a snapshot dated late in the year does not represent earlier events; `coverage.complete` must be attested only if that is true.
- `run_context` is the full TEAM-V1 context (`context_for_engine`), and its `event_year` must equal the CI `tax_year`.

## Gates (blocking, no calculation)
Invalid persona or CI; unsupported filing status; event year mismatch; event on or before the snapshot; spouse or joint brokerage account on a separate return; unknown or above-zero NOL or suspended passive loss; persona investment streams undeclared; any missing attestation; an event that uses an owner, account and asset whose lot could not be used.
Not blocking but reported: lots without units, basis, date or asset identity (left out, never valued at market); UTMA and equity-compensation accounts; accounts of owners not on the return; persona income that cannot be stated (household income then stays null); a snapshot dated after the start of the year.

## Not done
- Retirement, Roth and annuity events come only from the caller's events; CI facts for those accounts are not used.
- Deductions, NIIT inputs, credits and other taxes are not derived from the persona (the persona deduction method is not mapped).
- Lots held by `utma_ugma`, `equity_compensation` and trusts are not mapped.
- `held_away` lots are used for tax (still the owner's); `restricted` accounts are not.
