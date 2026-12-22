# Cost data and 2026 tax integration

The engine now reads **data** from `annual_tax/COSTS` and `ASSET_DATA`. It does not import their builders or any archived cost engine. It preserves those source folders. Both releases' manifests are checked for the files actually consumed: the cost rules, cost products, observation/source registers, asset product catalogue, SEC fund metadata and annuity facts. Hashes and a cost snapshot identity travel with results. The large historical price tables are not scanned on each calculation.

## Public use

```python
from annual_tax import AnnualTaxEngine

engine = AnnualTaxEngine  # 2026 law only
snapshot = engine.calculate(persona, portfolio)
costed = engine.calculate(persona, portfolio, cost_facts=cost_facts)
paired = engine.calculate_portfolio_scenario_v1(
    persona, portfolio, annual_facts, cost_facts, cost_case='base')
```

The module-level `calculate` accepts the same optional `cost_facts` keyword. Existing Persona and CI input formats are unchanged. Without a sidecar, `portfolio_costs` reports exact product matches, asset metadata, available cost parameters and an indicative current advisory expense. It does not assume that holdings are sold, accounts close, or a snapshot value is an annual billing average.

The CLI accepts `--cost-facts costs.json`. Add `--annual-facts annual.json --cost-case base` to pair those costs with established annual federal facts. `--summary` retains the cost result. For example:

```powershell
python -m annual_tax --persona persona.json --portfolio ci.json --cost-facts costs.json --summary
python -m annual_tax --persona persona.json --portfolio ci.json --cost-facts costs.json --annual-facts annual.json --cost-case base --summary
```

Use the existing [annual federal contract](../team2/annual_federal_facts.md) for `annual.json`. A synthetic, reproducible example is `python -B examples/costs_2026_demo.py`.

## Which year is used

2026 tax law and the **2026-11-13 cost release** apply to every event year. The historical event date is retained. Each consumed cost observation retains its document year, source URL, disclosed-maximum/rate/assumption status and quoted locator. The stock spread's older SEC study is visibly an older-source class proxy; it is not described as a 2026 observation. Current cost tables are one snapshot rather than a historical fee database.

For SEC fund metadata, select the latest effective record no later than the cost-release date. Its source date is retained. Expired waivers do not supply a net expense ratio; use the gross ratio where available. A partial management-fee-only figure is not treated as the full expense ratio. If the source data provide no value, preserve the gap or the release's explicitly flagged exclusion. Tax parameters continue to follow [2026 selection and prior-data fallback](../team2/policy_selection_2026.md).

## Cost sidecar: `portfolio_cost_facts`

Required root keys: `schema_version` = `portfolio_cost_facts`, `event_year` (integer), `complete` (boolean or null), `trades`, `recurring`, `account_events`, `exit_events` (arrays). Empty arrays assert no events of that kind only within the caller's stated scope. `complete: true` is an attestation, not independently verified evidence. Optional root fields: `advisory_case`, `tax_reconciliation`, `benefit_before_costs`, `break_even_inputs`.

All rows carry a unique `id`, `account_id` in the CI and a nonempty `source_id`. Monetary values and fractions accept Decimal/integer values in Python or exact decimal strings; JSON numbers are parsed exactly by the CLI. Binary floats, boolean money and nonfinite values are rejected. Calculations use unrounded Decimal arithmetic; inputs that exceed exact monetary precision are rejected. Display/break-even ratios use precision 40 and may be repeating decimals.

### Trades

Required fields:

| Field | Meaning |
|---|---|
| `id`, `account_id`, `source_id` | Event, account and evidence identities |
| `date` | Canonical ISO date in `event_year` |
| `holding_id` | Existing holding for a sale; may be null for a new purchase |
| `product_id` | Exact cost/asset catalogue identifier; no name-based guessing |
| `side` | `buy` or `sell` |
| `notional` | Positive value of this trade leg, before the separately modeled fees |
| `route` | `sam`, `sam_transfer`, `mwp`, `brokerage`, `crypto`, `plan` |
| `quote_basis` | `midpoint` adds half the full spread; `execution` reports it as already reflected; `unknown` blocks the total |
| `commission_included` | True means the commission is already reflected in the modeled cash path; it is displayed but not subtracted again. Null blocks a definitive modeled total. |
| `erisa` | True/false/null; a zero SAM ETF ticket cannot be established for an unknown ERISA status |
| `load_class` | True/false/null for client share-class/CDSC applicability |

Optional: `commission_override` (client fee), `front_load_fraction` for purchases, `redemption_fraction` for sales, `capital_event_id`, `tax_cost_convention`, `tax_eligible`, `asset_class`. An explicit commission override does not make an ineligible product eligible for SAM. Brokerage purchase charges need client terms; the supplied sale proxies are not silently used for a purchase.

`sam_transfer` applies to a current sell leg: favours/base use the SAM ticket, against **replaces** that ticket with the source's brokerage commission stress case. The brokerage minimum is capped at the source's principal cap, including for a small trade. Both legs of a transition must be supplied and each incurs its own costs.

An asset outside the 775-product price catalogue may carry an explicit `asset_class` of `stock`, `individual_bond`, `etf`, `mutual_fund` or `crypto_spot`. Only the corresponding class rules apply, with a visible classification/assumption flag. This cannot bypass an excluded or duplicate catalogue product. It does not supply missing prices, fund terms or tax character. An ETF without its own spread uses the release's assumed band; a direct bond's unavailable dealer spread is flagged rather than invented.

### Recurring costs

Required fields: `id`, `account_id`, `source_id`, `side` (`current` or `proposed`), `program` (`sam`, `mwp`, `lpl_brokerage`, `outside`, `plan`), `average_value`, `fee_assessment_value`, `year_fraction` (0 to 1), and `conventions` with exactly `advisory`, `account`, `annuity` (`gross`, `net`, `unknown` each).

`average_value` is the established billing exposure for an annualized estimate; `fee_assessment_value` separately determines account-size eligibility. `year_fraction` explicitly requests linear proration for this model, not a claim about actual quarterly/annual billing. Supply one annual exposure per account and side, not duplicate full-year rows. Current advisory rates come from the CI, respecting unknown markers. Proposed SAM/MWP advisory rates use their separate band; the combined favours/base/against scenarios hold this advisory band at base unless `advisory_case` is explicitly supplied. MWP adds its manager-fee band. SAM IRA and small-account fees stack as directed by the data release; the against-case alternative threshold is respected. General SAM minimum eligibility is flagged.

Current recurring charges are costs of **staying**; proposed recurring charges plus transition one-offs are costs of **switching**. Each case exposes `cost_by_alternative` and `incremental_switch_cost = switch_total - stay_recurring`. When both recurring alternatives are supplied, `modeled_cost_total` is null to prevent summing mutually exclusive bills. `known_modeled_cost` is only a subtotal of known line items across the submitted scope. Every exposure and benefit must refer to the same modeled period; the engine does not extrapolate an investment horizon.

Optional overrides: `advisory_fraction`, `account_fee` (annual dollars), `annuity_fraction`. Otherwise annuity annual charges use the CI's established contract facts. Outside-custodian and plan fees require client disclosure. Every recurring cost is charged only when its convention is `gross`; `net` prevents a second subtraction and `unknown` blocks a total.

Optional `fund_exposures`: array of `{product_id, average_value, return_basis}`. `return_basis` is `own_history`, `net_proxy` or `gross_proxy`. Fund costs are not charged to the supplied fund's own history or to a net proxy. A gross proxy incurs the selected net/full gross expense ratio once; 12b-1 is not added again. Product-level exposures should describe the actual billed holdings; the engine does not infer them from market value or prove the caller's exposure reconciliation.

### Account actions and contractual exits

`account_events` require `id`, `account_id`, `source_id`, `date`, `kind` (`close`, `transfer_full`, `roth_conversion`), optionally `fee_override`. A closure plus a full transfer on the same account is refused to avoid duplicate termination charges. A Roth conversion fee requires a retirement account and does not establish conversion-tax eligibility. Nonretirement closure without a full transfer needs an actual fee; C04 is not silently treated as a generic closing charge. LPL charges used for an outside firm are labeled proxies.

`exit_events` require `id`, `account_id`, `holding_id`, `source_id`, `date`, `action` (`sale` or `withdrawal`), `amount`, `charge_base`, `free_remaining`, `market_value_adjustment`. The charge base and unused free allowance must be established in dollars; a printed free-withdrawal percentage does not establish the remaining entitlement. The CI `exit_terms` supply action applicability, anchor, schedule and end date. Schedule year is counted by anniversaries as specified in CI. At the exact end date, optional `end_date_is_first_free_day` must resolve the contract's inclusivity, otherwise that boundary is unknown. A positive MVA is a cost and a negative MVA is a credit. Missing MVA terms stay unknown.

Annuity terms from the asset data are product terms, not proof of a client's contract. Their raw facts are loaded for availability and source integrity, but complex prose is not parsed into a guessed client surrender schedule. Unknown bonus recapture, forfeited guarantees and distribution tax remain flagged/outside this calculation.

### Sensitivity and break-even inputs

`benefit_before_costs`, when supplied, gives an explicitly established switch-versus-stay benefit before these modeled costs. Subtract each case's **incremental switch cost** and flag whether the sign changes across cases. Staying and switching recurring costs are not added to one another. Without that benefit or with incomplete cost totals, the verdict-change flag is null. Cases are bounds, not likelihoods.

`break_even_inputs` has exactly `annual_advantage_before_new_advisory`, `annual_advisory_billing_value`, `advantage_before_commission`, `commission_trade_value`. The advantages must already reflect all other applicable costs and taxes. Ratios are advantage divided by the corresponding billing/trade value; unknown or zero denominators yield null. Negative ratios mean the stated advantage cannot support a positive fee. The engine does not invent a performance advantage, horizon or recommendation.

## Tax integration and its limits

`calculate_portfolio_scenario` pairs one cost case with the annual-facts federal diagnostic. Every taxable sell action must link a unique existing `capital_event_id` with matching owner, account and date; the return scope must match the Persona. A linked event marked `tax_cost_convention: already_net` is not reduced again.

For `before_fees`, the caller must explicitly establish `tax_eligible: true`, execution-price proceeds, and `tax_reconciliation: {wash_after_costs: true, niit_bases_after_costs: true}`. The bridge then subtracts only eligible commission/redemption fees once from an established short/long gain, adds provenance, and recalculates the bounded federal result. It does not deduct a modeled half-spread from execution proceeds. It refuses unknown eligibility or fee amounts and fees exceeding proceeds in this supported scope.

Example: a $5,000 short-term gain on a $10,000 executed-price sale, $7 commission, $50,000 other income and 2026 single standard deduction gives $4,420 before the fee and $4,419.16 after it: taxable income falls from $38,900 to $38,893, within the 12% bracket. These are provisional rate-schedule diagnostics with explicitly supplied eligibility/other-tax facts. [IRS Publication 550, amount realized](https://www.irs.gov/publications/p550) supports reducing proceeds by eligible selling expenses; [IRS Publication 551](https://www.irs.gov/publications/p551) describes purchase costs included in basis. The current bridge does not create or mutate purchase lots: eligible purchase fees still require the lot-ledger integration before a later sale. It never turns advisory/account fees into a blanket income deduction.

**This does not complete every tax or cost on every portfolio.** The engine still cannot establish all annual income, qualified dividends, wash adjustments, account distributions, special assets, state/local taxes or a complete federal return from a snapshot. Historical payment character is an event fact, not a 2026 tax-law parameter: it cannot safely be replaced by a current fund percentage. The asset release itself has unknown tax character, proxies, excluded products and unresolved corporate actions. Its counts/metadata do not prove the investor received a payment or that it qualified. Those gaps retain their existing statuses; `complete_cost_and_tax_total` is null. Source-data exclusions for missing bond/crypto spreads, unreported CDSC, regulatory levies, market impact and unvalued guarantees remain visible in cost results. No tool can manufacture those facts from the available tables.

## Coverage of all 36 supplied cost rules

| Rules | Implementation / explicit limitation |
|---|---|
| A01, A02, A03 | Separate advisory band and MWP manager sensitivity, with explicit recurring exposures |
| A04 | OMP is not an accepted program; no substitute SAM calculation |
| T01–T05 | Product/class tickets; ERISA guard on zero ETF tickets; fixed-income class rule |
| T06 | MWP wrap ticket sensitivity; product eligibility still checked |
| X01, X02 | Brokerage/current sale proxy and stress replacement, with floor/principal cap |
| X03, X04 | Client load class for nontransferable fund sales; plan NAV redemption guarded |
| X05 | Client-specific schedule, remaining free amount and signed MVA; prose product terms do not prove client terms |
| X06 | Per-leg crypto exchange proxy; not confused with market spread |
| P01–P04 | Half full-spread per leg, assumption flags, no mutual-fund NAV spread |
| P05, P06 | Release-directed exclusions displayed; no fabricated dealer/crypto spread |
| F01 | No double charge on own history; full expense ratio once on an explicit gross proxy |
| F02 | Reported or client front loads; zero proposal-load assumption only on identified proposed products |
| F03 | Client redemption terms where supplied; unreported CDSC excluded and flagged |
| C01, C02 | SAM account fees, stacking, assessment-balance thresholds and stated alternative |
| C03–C05 | Explicit termination/full-transfer/conversion events; no duplicated closing fees |
| C06, C07 | Current brokerage/advisory charges with the same gross/net guard as proposed side |
| C08 | CI annuity charges and explicit gross/net convention; unknown client terms remain gaps |
| I01 | T+1 documented as a non-charge; no settlement-calendar/cash-reinvestment engine implemented |
| I02 | General minimum flag; not a claim of client eligibility approval |
| I03 | Recurring cost guard, and explicitly labeled bounds rather than likelihoods |

Run `python -B -m unittest tests.test_portfolio_costs tests.test_cost_tax_scenario tests.test_cost_cli -v` for the source-data, arithmetic, tax-fee and CLI regression cases.
