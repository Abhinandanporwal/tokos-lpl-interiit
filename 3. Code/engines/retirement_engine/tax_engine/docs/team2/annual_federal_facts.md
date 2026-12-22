# Annual federal facts v1

`AnnualTaxEngine(law_year=2026).calculate_annual_federal_v1(facts)` is a separate Python entry point. The public engine accepts only 2026 law. Obtain the selected identity with `engine.policy.selected_federal_bundle.identity`. The historic event year remains independent of the law year; no inflation or dollar normalization is inferred. A prior-year value used for a missing 2026 parameter is identified in `policy_fallback_facts` as not verified for 2026; see [2026 policy selection](policy_selection_2026.md).

The result is **provisional**, not a filed return. The adapter accepts already-adjusted amounts and explicit caller attestations; it cannot verify that sources are authentic or complete, calculate wash sales, decide eligibility, calculate all credits or other taxes, implement special-gain worksheets or certify final 2026 filing tables. `federal_total` is always null. `bounded_federal_tax`, capital carryovers and inner results are provisional diagnostics. An incomplete input gives `needs_input` and no diagnostic total. Malformed structures, conflicting policy identities, invalid money, unsupported characters and duplicate or out-of-scope events raise `ValueError`.

## Input

All listed object keys are required and unknown keys are rejected. Exact money is an integer, `Decimal`, or decimal string; binary floats and nonfinite values are rejected. Except where noted, amounts must be nonnegative. A nullable missing amount or source is `null`, not zero. `source_id` is a nonempty caller-supplied record identifier; it is recorded, not independently verified. Calendar dates use `YYYY-MM-DD`.

| Object | Fields and meaning |
|---|---|
| Top level | `schema_version` is `annual_federal_facts`; `event_year`, `selected_policy_id`, `return_scope_id`, `filing_status` (`single`, `mfj`, `mfs`, `hoh`, `qss`) are explicit. |
| `coverage` | `start_date` and `end_date` span the full event year; `owners`, `accounts` and `income_sources` are nonempty unique lists; `complete` explicitly attests coverage, including relevant held-away accounts and external income; `source_id` identifies the attestation. |
| `wash_status` | `final` and `pending` must attest final adjustments and no pending windows; `coverage_start`/`coverage_end` describe replacement-purchase record coverage; `source_id` identifies the review. Conservatively, coverage must span the selected policy's wash window on **both sides of every capital event**, including into adjacent years. This check does not determine whether a wash sale occurred. |
| `capital_events` | List of already-adjusted events with `event_id`, `scope_id`, `owner_id`, `account_id`, `date`, `character` (`short_term`, general `long_term`, or `section_1256_gain`), signed `adjusted_gain`, and `source_id`. Owners and accounts must occur in coverage. `section_1256_gain` accepts only a nonnegative, already-recognized gain whose 60/40 treatment is established; hedges, straddle elections, mark-to-market determination and section 1256 loss carryback elections are not calculated. Other special-rate characters and unadjusted sales are unsupported. Empty events require explicit complete coverage. |
| `prior_carryovers` | Positive `short` and `long` losses and `source_id`, with return ownership already established. |
| `income` | Signed `noncapital_income` is all established income other than capital events, before the separate nonnegative `adjustments`; nonnegative `qualified_dividends` are included **once** in noncapital income. `scope_supported` attests eligible income characters and `source_id` identifies the record. Capital gain and loss are calculated by the adapter and must not already be in noncapital income. Optional `reit_199a` is described below. |
| `deduction` | `method` is `basic_standard`, `standard_detailed`, or `itemized`; `eligible` is an attestation; `itemized_amount` is an already eligible amount or null for standard methods; `source_id` identifies the review. Basic standard excludes age/blind/dependent additions. `standard_detailed` additionally requires `standard_details`: `dependent` (taxpayer or joint spouse may be claimed), `earned_income` (exact amount or null), `eligible_age_blind_count` (already established eligible conditions), and `spouse_itemizes` (explicit for married filing separately). |
| `tax_computation` | `rate_schedule_applicable` and `worksheet_applicable` are explicit attestations, with `source_id`; applicability of final filing tables and rounding is not verified by this adapter. |
| `niit` | `applicability` is `applies`, `not_applicable`, or `unknown`; `magi` and `investment_income` are separately established NIIT-specific bases (null if not applicable); `source_id` identifies the evidence. |
| `credits` | `nonrefundable_eligible` is the already eligible and limited pre-credit-tax offset; `source_id` identifies the review. Refundable credits and payments are excluded. |
| `other_taxes` | `pre_credit`, `post_credit_excluding_niit`, `complete`, `source_id`. Amounts are already established with proper timing and must not include separately computed NIIT. |

## Synthetic example

```python
from annual_tax.engine import AnnualTaxEngine

engine = AnnualTaxEngine
facts = {
    'schema_version': 'annual_federal_facts',
    'event_year': 2010,
    'selected_policy_id': engine.policy.selected_federal_bundle.identity,
    'return_scope_id': 'return-a', 'filing_status': 'single',
    'coverage': {'start_date': '2010-01-01', 'end_date': '2010-12-31',
                 'owners': ['owner-a'], 'accounts': ['account-a'],
                 'income_sources': ['earnings', 'capital'], 'complete': True,
                 'source_id': 'coverage-record'},
    'wash_status': {'final': True, 'pending': False,
                    'coverage_start': '2010-05-02', 'coverage_end': '2010-07-31',
                    'source_id': 'wash-record'},
    'capital_events': [
        {'event_id': 'a', 'scope_id': 'return-a', 'owner_id': 'owner-a',
         'account_id': 'account-a', 'date': '2010-06-01', 'character': 'short_term',
         'adjusted_gain': '-5000', 'source_id': 'sale-a'},
        {'event_id': 'b', 'scope_id': 'return-a', 'owner_id': 'owner-a',
         'account_id': 'account-a', 'date': '2010-07-01', 'character': 'long_term',
         'adjusted_gain': '1000', 'source_id': 'sale-b'},
    ],
    'prior_carryovers': {'short': '0', 'long': '0', 'source_id': 'prior-return'},
    'income': {'noncapital_income': '136000', 'adjustments': '0',
               'qualified_dividends': '0', 'scope_supported': True, 'source_id': 'income-record'},
    'deduction': {'method': 'basic_standard', 'eligible': True,
                  'itemized_amount': None, 'source_id': 'deduction-record'},
    'tax_computation': {'rate_schedule_applicable': True, 'worksheet_applicable': True,
                        'source_id': 'worksheet-record'},
    'niit': {'applicability': 'applies', 'magi': '210000',
             'investment_income': '20000', 'source_id': 'niit-record'},
    'credits': {'nonrefundable_eligible': '200', 'source_id': 'credit-record'},
    'other_taxes': {'pre_credit': '100', 'post_credit_excluding_niit': '1000',
                    'complete': True, 'source_id': 'tax-record'},
}
result = engine.calculate_annual_federal_v1(facts)
```

The example's unrounded bounded arithmetic is 21,934; `status` is `provisional` and `federal_total` remains null. The $100 other pre-credit tax, $200 credit and $1,000 other tax are synthetic, already-established inputs. The returned `provenance` lists caller source IDs; `policy_source_authorities` lists authorities in the selected bundle, not independent endorsement of the input.

To include qualified REIT dividends in the limited Section 199A calculation, include them once in `noncapital_income` and add `income['reit_199a'] = {'qualified_dividends': '10000', 'prior_reit_ptp_loss': '0', 'eligibility_established': True, 'other_qbi_absent': True, 'source_id': 'reit-record'}`. These must be established eligible REIT dividends, not qualified dividend income or capital gain distributions. The helper applies the selected policy rate and taxable-income limit; other qualified business income, PTP income, cooperative rules and eligibility determinations are unsupported. A missing `reit_199a` preserves compatibility but the result explicitly says that QBI was not evaluated. A supplied null or unresolved prior loss blocks the diagnostic rather than assuming zero. See [IRC 199A](https://uscode.house.gov/us/usc/t26/s199A/) and [IRS Form 8995 instructions](https://www.irs.gov/instructions/i8995).

The bundle cites [IRS Revenue Procedure 2025-32](https://www.irs.gov/irb/2025-45_IRB), [IRS Publication 505 (2026)](https://www.irs.gov/publications/p505), and [IRC 1091](https://uscode.house.gov/us/usc/t26/s1091/). The IRS [2026 Publication 1040 tax table](https://www.irs.gov/pub/irs-dft/p1040--dft.pdf) was labelled draft when checked; it is not used as a final filing table.
