# Cost-data and asset-data integration — 2026

## Delivered

The tax engine now reads the supplied **cost DATA**, not another cost engine. New `annual_tax/cost_catalog.py` reads `annual_tax/COSTS` and `ASSET_DATA`; new `annual_tax/portfolio_costs.py` implements the supported cost rules. No data-build script, archived engine or downloaded source program is executed. Supplied data files were not edited. No dependency was added.

`AnnualTaxEngine.calculate(..., cost_facts=...)` and the module-level `calculate` expose the new cost result. Without cost facts, snapshot output includes available exact product matches, asset/cost metadata and an indicative current advisory amount. With `portfolio_cost_facts`, the engine calculates favours/base/against cases over explicit trades, recurring exposures, account actions and client-contract exits. The full API/CLI contract and all 36 cost-rule dispositions are in [PORTFOLIO_COSTS_2026.md](docs/costs/PORTFOLIO_COSTS_2026.md).

2026 remains the only public tax-law year; event years remain independent. The current 2026 cost release is applied to historical actions, and older-source studies and assumptions retain their provenance. Fund metadata uses the latest eligible effective record at the release date; expired waivers are excluded. Existing explicit tax-policy fallback handling remains in place. Unsupported data remain gaps, not invented fees or taxes.

## Calculations implemented

- Per-leg SAM and MWP tickets, brokerage sale proxies/stress replacement, ERISA zero-ticket safeguard, half of the full bid/ask spread per leg, client fee overrides, client loads/redemption charges and crypto exchange proxies.
- Exact 775-product cost/asset matching, excluded/nontradable/duplicate-product safeguards, and explicitly caller-classified assets outside that catalogue, including the T05 individual-bond rule. A sale's cost product must agree with its holding's type and identifier.
- Current-side and proposed-side advisory/account costs, the separate advisory sensitivity band, MWP manager fees, IRA/small-account stacking, assessment-balance thresholds, program minimum flag, annuity charges and gross/net recurring guards.
- Fund expense ratios once for an explicit gross proxy; no added expense-ratio charge on own fund history or a net proxy, no added 12b-1 charge, and no use of a partial management fee as a complete expense ratio.
- Explicit closing/full-transfer/conversion costs; duplicate closure protection; client-specific exit schedules, remaining free entitlement and signed MVA. Complex asset-data annuity prose is exposed as candidate product terms, not silently converted into a client's contract.
- Conditional sensitivity-sign flags and break-even fee/commission ratios when the caller supplies the necessary benefit/advantage inputs. These are bounds and algebraic diagnostics, not a recommendation.
- Stay and switch recurring bills are kept as alternatives. Switch total includes transition one-offs and proposed recurring costs; incremental cost subtracts the stay-side recurring bill. A joint all-lines total is unavailable when both recurring alternatives are supplied.

## Cost-to-tax integration

`calculate_portfolio_scenario` pairs one cost case with the existing annual-facts federal path. Eligible selling fees can reduce an established short/long gain once, with a unique linked event, matching account/owner/date/scope, execution-price convention, explicit eligibility and explicit after-fee wash/NIIT reconciliation. Already-net events are left unchanged; inferred spreads do not become a second deduction from execution proceeds. Automatic fee adjustments are limited to directly identified primary/spouse taxable accounts; joint/trust/other allocations need an approved attribution contract. Original inputs are copied, not mutated.

The legal amount-realized and purchase-basis distinctions are supported by [IRS Publication 550](https://www.irs.gov/publications/p550) and [Publication 551](https://www.irs.gov/publications/p551). Purchase-lot basis changes still require the lot-ledger integration; this release does not silently rewrite snapshot basis. Advisory, account and surrender costs are not converted into blanket tax deductions.

## Verified numerical examples

| Scenario | Hand calculation / expected result |
|---|---|
| $10,000 AAPL sell in SAM, $10,000 IVV buy, base midpoint prices | $7 + $10,000 × 0.11% / 2 + $0 + $10,000 × 0.01% / 2 = **$13** |
| Same transfer-route stress case | Sale ticket is replaced: $150 + $9 spread + $9 buy ticket + $0.75 spread = **$168.75** |
| $20,000 proposed SAM IRA, full year, base | $200 advisory + $60 IRA + $40 small-account = **$300** |
| MWP $100,000, base | 1% advisory + 0.6% manager, no separate account fee = **$1,600** |
| Two $10,000 crypto legs, base | 2 × $10,000 × 0.1% = **$20**; unsourced market spread is flagged |
| $10,000 IVV gross proxy | $10,000 × 0.0003 = **$3**; own-history charge = **$0** |
| Client exit: $20,000 base, $5,000 unused free allowance, 1% charge, $100 MVA credit | ($20,000 − $5,000) × 1% − $100 = **$50** |
| Eligible $7 fee on $5,000 short-term gain, $50,000 other income, 2026 single basic standard deduction | Provisional federal diagnostic changes **$4,420 → $4,419.16**. Already-net gain is not reduced again. |

Run `python -B examples/costs_2026_demo.py`. The generated, explicitly synthetic `outputs/cost_and_tax_2026_demo.json` records 2010 events using 2026 law, a $7 modeled incremental sale cost and the $4,419.16 federal diagnostic. The complete all-cost/all-tax total remains null.

## Limitations still visible

The source data exclude or do not establish some bond/crypto spreads, CDSC, plan/outside-firm fees, regulatory levies, market impact, guarantees and client-contract terms. Their omissions remain visible, and a modeled sum is not described as proof that omitted fees are zero. Actual billing schedules and performance paths are not inferred from a snapshot; annualized proration is an explicit model input.

The broader tax engine still lacks a complete annual return and some special-asset, account-distribution, deduction/credit, state/local and other-tax calculations. Asset catalogue metadata and historical distributions do not prove actual receipts or tax eligibility. Historical payment character is an event fact and is not overwritten with a current-year percentage. This integration therefore does **not** make every cost and tax computable for every portfolio. Independent tax review, complete annual ledger integration and installable data packaging remain necessary; a full all-cost/all-tax total is deliberately unavailable.

## Files and validation

New implementation: `annual_tax/cost_catalog.py`, `annual_tax/portfolio_costs.py`; new data adapter: `docs/costs/parameters_2026.json` (non-tabular threshold interpretations sourced to the supplied observations). Modified: `annual_tax/engine.py`, `annual_tax/reporting.py`, `annual_tax/__main__.py`. New tests: `tests/test_portfolio_costs.py`, `tests/test_cost_tax_scenario.py`, `tests/test_cost_cli.py`. New guide and example: `docs/costs/PORTFOLIO_COSTS_2026.md`, `examples/costs_2026_demo.py`; updated README, limitations, deferred-integration guidance and RESUME handoff.

Baseline full suite: **307 passed**. Targeted new suites: **28 passed**, including CLI/API integration, no mutation, source integrity, unknowns, expired waivers, fee stacking, data units, stay/switch separation, current contract account names and exact arithmetic refusal. Final `python -B -m unittest discover -s tests`: **335 passed in 92.626 seconds**, zero failures or errors. `pip check` found no broken requirements; the project AST check parsed 66 engine/test/tool Python files (excluding supplied cost builders). All 1,549 supplied tax/Persona/CI files match their existing manifest. The consumed cost/asset tables match their own release manifests. The synthetic demo was rerun on the final implementation and produced the expected $7 cost and $4,419.16 provisional federal diagnostic.
