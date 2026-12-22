# Annual tax engine  — current-only source layout

 applies the shared RMD-1 start-age rule by each account owner's date of birth and adds an `rmd_rule` record beside each owner's RMD result. The data-backed divisor tables and joint-life treatment are unchanged. If the owner's date of birth is missing, the prior data row remains the start-age fallback.

Engine 0.3.0 accepts only Persona 0.9.0 and the current nested CI0.1.0 at `CI_PI/ci/schema/ci.schema.json` with its `CI_SCHEMA.md`. No legacy input adapter, old schema lookup, alternate checkout or absolute-path rescue exists. If a required current source is absent, execution fails explicitly. The CI contract gained required fields on 15 Nov 2026 without changing its `0.1.0` version string: a CI record written before that date passes every version check and then fails schema validation on the fields it lacks.

Start with **[RESUME.md](RESUME.md)** for all current context, interfaces, independent work packages, verification commands and the shared merge/handoff log. **[TO_DO.md](TO_DO.md)** is the short task index.

The public engine applies **2026 law only**, including to historical backtest events. The event year and law year remain separate. If a parameter is absent from the 2026 bundle, the engine may use the latest matching value in its registered older bundles, currently the 2025 bundle. These carried-forward values are flagged in `policy_fallback_facts` and are not verified 2026 law. If no matching data exists, the fact remains unavailable. Legacy-source records retain their source years and evidence labels; see [2026 policy selection](docs/team2/policy_selection_2026.md).

Requires Python3.11+ and installed jsonschema4.26.0. No internet/package download was used. Run from the project root:

```powershell
python tools/run_tests.py
python tools/run_updated_ci_cases.py
python tools/run_scenario_matrix.py
python -m annual_tax --persona examples/ci010/02/persona.json --portfolio examples/ci010/02/ci.json --summary --output outputs/current_roth_summary.json
python tools/generate_reports.py
```

Inputs use JSON numbers in USD, decimal-fraction rates and ISO dates. Output Decimal amounts serialize as strings; missing/unsupported amounts are null. Never use a previous stringified output as an input record. Full output retains trace; `--summary` provides compact status/amounts.

Public snapshot API: `AnnualTaxEngine.calculate(persona, ci, scenario_id=None)`. The 2026 snapshot path does not produce a complete annual return. For established annual facts, use `AnnualTaxEngine(law_year=2026).calculate_annual_federal_v1(facts)`; see [annual-facts v1](docs/team2/annual_federal_facts.md). Bounded Illinois resident and standard-deduction diagnostics are exposed as `calculate_illinois_resident` and `calculate_standard_deduction`. All new numerical annual outputs are provisional and require caller-established eligibility, completeness and independent review. Source/test fixtures are self-contained in tests/fixtures.

### Full annual assembly and the component taxes

`calculate_annual_return_v1(facts)` assembles a complete annual federal tax from
established facts: regular tax, alternative minimum tax, NIIT, self-employment
tax, the section 72(t) additional tax and the SEPP modification recapture. It
places each on the correct side of the nonrefundable credits — the alternative
minimum tax is Schedule 2 Part I and credits reduce it; the others are Part II
and they do not — and it adds one half of the self-employment tax to adjusted
gross income before any of them. One unresolved component makes the total null
rather than reading that component as zero. See [annual assembly](docs/ANNUAL_RETURN.md),
and `python -B examples/annual_return_2026_demo.py` for a worked end-to-end run.

Each component is also callable on its own:

| Method | Covers | Notes |
|---|---|---|
| `calculate_self_employment_tax` | Schedule SE Part I | [docs](docs/SELF_EMPLOYMENT.md). Returns the tax and its deductible half together; applying one without the other overstates the return. |
| `calculate_alternative_minimum_tax` | Section 55 | [docs](docs/AMT.md). Parameters are sourced for 2026; AMTI is not, and must be supplied and attested. |
| `calculate_early_distribution_additional_tax` | Section 72(t) | [docs](docs/EARLY_DISTRIBUTION.md). Non-qualified annuities are refused: section 72(q) is not in the supplied tables. |
| `calculate_sepp_recapture_tax` | Section 72(t)(4) | [docs](docs/SEPP_RECAPTURE.md). The recapture is computed; the statutory interest is not sourced and is named rather than omitted. |
| `calculate_state_resident`, `state_coverage` | Residence-state income tax, 50 states and DC | [docs](docs/STATE_TAX.md). |

Every rate and threshold is read from `TAX_DATA_STANDARD/tables/` by fact ID.
Each jurisdiction's state starting point and base rule come from topic ST-13 of
the frozen `TAX_DATA_FINAL` package (version stamp 2026-11-15), applied by
`tools/apply_base_rules.py`; see [STATE_TAX.md](docs/STATE_TAX.md). A
parameter the tables do not carry is refused or disclosed, never invented; the
gaps are registered in [LIMITATIONS.md](docs/LIMITATIONS.md) and the conventions
in the repository's `ASSUMPTIONS.md`.

The snapshot result and summary expose `expense_ratio_diagnostic`. It multiplies each supplied holding's current market value by its net expense ratio, using the gross ratio only when net is unavailable and identifying that fallback. It reports the individual figures, an indicative annualized portfolio expense and a value-weighted ratio; a missing ratio on a positive-value holding leaves the total and blended rate unknown. A snapshot is not an annual average, so these are illustrations, not actual expenses. Fund NAV or returns may already reflect operating expenses: the diagnostic does not subtract them again from returns, tax, basis or proceeds. Historical performance, fee changes and separately paid fees remain deferred. See [expense ratio diagnostic](docs/EXPENSE_RATIO.md).

The engine also reads the **cost data** at `annual_tax/COSTS` and asset metadata at `ASSET_DATA`, which is gitignored and must be provisioned locally; the cost/asset catalogue does not load without it. `calculate(..., cost_facts=...)` calculates explicit trades, recurring fees, account actions and client-contract exits in the release's three sensitivity cases. `calculate_portfolio_scenario_v1(persona, portfolio, annual_facts, cost_facts)` pairs a selected case with annual federal diagnostics and reconciles established eligible sale fees once. The CLI accepts `--cost-facts` and optional `--annual-facts`. These remain scoped estimates: unknown client facts and unsupported taxes are explicit. See [cost/tax integration and input contract](docs/costs/PORTFOLIO_COSTS_2026.md). Run `python -B examples/costs_2026_demo.py` for a synthetic worked example.

The implementation supports specified numerical components and correct refusals; full annual tax remains incomplete. Read RESUME sections3–5 before claiming coverage. Latest actual verification is in outputs/test_results.json and outputs/source_integrity.json; do not substitute a historical pass count.
