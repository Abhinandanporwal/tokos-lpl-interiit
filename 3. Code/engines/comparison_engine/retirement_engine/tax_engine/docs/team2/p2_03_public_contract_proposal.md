# Proposed annual federal input contract (review only)

**Status update:** The user approved development. A separate bounded, provisional Python entry point now exists; see [annual_federal_facts.md](annual_federal_facts.md). It does not yet meet the final-return acceptance test below. The rest of this document preserves the original proposal.

This proposal is not implemented or accepted by the current public API. It does not amend supplied Persona or CI schemas. The current snapshot contract cannot prove a complete annual return. A versioned API or adapter decision is required before enabling a positive public federal total.

## Proposed interface

Add a versioned annual-return input alongside the existing Persona and CI inputs. Preserve the existing `calculate(persona, portfolio, scenario_id)` behavior and output for old callers; a separate versioned entry point or an explicitly reviewed optional argument could accept `annual_federal_facts`. The precise entry point and serialization schema must be agreed before implementation. The new input must not override unknown fields or establish completeness by merely supplying an empty list.

## Required meanings

| Field | Required meaning |
|---|---|
| `event_year`, `selected_policy_id`, `return_scope_id` | Explicit scenario year, independently selected law snapshot, and taxpayer/household scope. A historic event year must not select historic law automatically. |
| `coverage` | Explicit account/owner/income-source/date coverage and provenance; completion attestation includes held-away accounts and external income. Missing sources are unknown. |
| `capital_events` and `wash_status` | Source-linked, uniquely identified adjusted sales and distributions with dates, scope, signed amount and character; replacement windows and cross-account purchases are complete before a final capital result. Distinguish special-rate categories. |
| `prior_carryovers` | Known short/long loss balances and ownership attribution; unknown is not zero. |
| `income` and `adjustments` | Complete annual source amounts and character, allocated to the return, and independently established adjustments. AGI must incorporate capital netting once. |
| `deduction` | Explicit method/election and established eligibility; basic/additional/dependent standard deduction facts or substantiated, eligible itemized total; QBI and other deductions separately supported. |
| `tax_computation` | Applicability of ordinary, QDCG, special-rate or other worksheet; the official law-year tax table and rounding method where required. Do not accept an asserted zero in place of unknown. |
| `niit` | Explicit applicability plus NIIT-specific MAGI and net investment income with source/deduction allocation; neither should be replaced by generic AGI or market value. |
| `credits` | Source-specific eligibility, allowable amounts, order and limitations. Refundable credits and payments stay separate from income-tax liability. |
| `other_taxes` | Explicit applicability and established bases or separately calculated amounts for AMT, additional Medicare, self-employment, retirement-account taxes and other required federal taxes. NIIT must not be counted twice. |
| `provenance` and `finality` | For each input, a source identifier, coverage period, known/unknown/not-applicable state and review status; a finality claim is rejected when any dependency is unresolved. |

The bounded helper in `annual_tax/federal_return.py` is a calculation seam only. It accepts already-established aggregates and caller assertions; it is not a validation schema and does not compute eligibility for the facts above. A real adapter must validate the input against a reviewed, versioned contract and produce established facts from the appropriate stages. Positive federal totals require all applicable calculations, official final-year filing instructions and an independent review. Where any requirement is unavailable, preserve `federal_total = null` with traceable reasons.

## Proposed acceptance tests

1. Existing `calculate` callers keep the same signature and current incomplete-snapshot behavior.
2. An explicit complete annual fixture with independently verified official tax-table/worksheet, credits, NIIT, other taxes and source coverage produces a hand-checked liability and trace.
3. The same fixture with an unknown event, unclosed wash window, unknown NIIT MAGI, unresolved credit or missing other-tax applicability cannot produce a final liability.
4. An old event year with a current selected law bundle uses the selected law without changing event dates or silently restating dollars.
5. Credits, additional taxes and refundable payments retain their correct ordering and cannot be double counted.
