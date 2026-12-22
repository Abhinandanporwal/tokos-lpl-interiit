# TEAM-V1 contract (Person 3)

Code: `annual_tax/team_contracts.py`. Tests: `tests/test_team3_contracts.py` (27) and the `RunContextTests` in `tests/test_team3_event_adapter.py` (4). Interface version: `team-v1`. This is an internal seam; the public `AnnualTaxEngine.calculate(...)` signature is unchanged.

## Shapes
`RunContext` (event_year, law_year, dollar_basis, policy_id, supported_scope, interface_version), `Event`, `LotState`, `CharacterizedIncome`, `EventBatchResult`, `TaxComponent` (scope, status, amount, issues, policy_id), `TaxResult` (status, total, scope, components, health, issues), and the `PolicyProvider` protocol (`find(**filters)`). They are `TypedDict`s, so they document the shape; the checks below enforce it.

`make_run_context(event_year, policy_id, ...)` builds the full context in one place.

## Checks (return issue lists, never raise)
- `validate_run_context(ctx)`: integer years, non-empty dollar basis and policy id, a non-empty list of unique scopes, and the exact interface version.
- `validate_event_batch(batch)`: every part of the event result present, a known event interface version (`team1-v1.2`), a known status and finality. The real ledger output passes.

## Aggregation rule (`aggregate_tax`)
- Total exists only when every requested scope has exactly one component with a usable amount and a status of complete or provisional.
- Otherwise total is null, the status is at least `needs_input` (or `unsupported` if a scope is), and every supplied component is still returned.
- Status is `complete` only when all requested components are complete; a provisional component gives a provisional total.
- Null is never zero. Floats, booleans and junk amounts are refused. Sums are exact decimals.
- Health is returned beside the total and never added to it.
- A federal-only component never satisfies a request for federal + state.

## Orchestration (`run_pipeline`)
Takes the event stage and the tax stage as parameters (so stand-ins can be used in tests), checks the context, runs events, checks the result, calls the calculator only if the result is usable, aggregates, and reports `final` only when the event result is final, no wash window is pending and the aggregate is complete. A scope outside `supported_scope` is `unsupported`.

`component_from_annual_federal(result)` maps Person 2's annual federal result into a federal component (their `federal_total` is null by design, so the bounded figure is used with their status, which stays provisional).

## What this does not do
- The tests with stand-ins prove wiring and finality only, not tax correctness.
- State, local and health calculators do not exist yet, so a real run requests `federal` only.
- `event_adapter.run_annual_federal` and the persona/CI bridge now take the full `RunContext` (built by `context_for_engine`, which uses `make_run_context` here).
