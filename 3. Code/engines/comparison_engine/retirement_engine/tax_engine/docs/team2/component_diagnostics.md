# Scoped deduction and Illinois diagnostics

`AnnualTaxEngine(law_year=2026)` is the only public law-year selection for the annual federal, deduction, Illinois and snapshot methods. An event or scenario year is independent of law year. The `policy_fallback_facts` field identifies any prior-year values carried forward because a 2026 parameter is unavailable; those values are not certified 2026 law. See [policy selection](policy_selection_2026.md).

## Standard deduction

`engine.calculate_standard_deduction_v1(facts)` accepts exactly:

```python
facts = {
    'schema_version': 'standard_deduction_facts',
    'selected_policy_id': engine.policy.selected_federal_bundle.identity,
    'filing_status': 'single', 'dependent': True, 'earned_income': '2900',
    'eligible_age_blind_count': 1, 'spouse_itemizes': None,
    'eligibility_established': True, 'source_id': 'reviewed-taxpayer-facts',
}
```

Money is an exact decimal string, integer or Decimal. `dependent` means the taxpayer or joint spouse may be claimed; `earned_income` is the legally established amount for the dependent worksheet, not gross wages by assumption. `eligible_age_blind_count` counts only established eligible taxpayer/spouse conditions; it is not inferred from dates. For married filing separately, `spouse_itemizes` must be known; if true the standard deduction is zero. Inputs and eligibility are caller-attested; the result is provisional and excludes itemized and enhanced senior deductions. IRS sources: [2025 Publication 501](https://www.irs.gov/publications/p501) and [2026 Rev. Proc. 2025-32 section 4.14](https://www.irs.gov/irb/2025-45_IRB).

The annual federal v1 adapter also supports these facts under `deduction.method = 'standard_detailed'`; see [annual federal v1](annual_federal_facts.md).

## Illinois full-year resident

`engine.calculate_illinois_resident_v1(facts)` accepts exactly:

```python
facts = {
    'schema_version': 'illinois_resident_facts',
    'selected_policy_id': engine.policy.selected_federal_bundle.identity,
    'filing_status': 'mfj', 'federal_agi': '100000',
    'additions': '2000', 'subtractions': '10000',
    'eligible_exemptions': 2, 'additional_allowance': '1000',
    'allowed_nonrefundable_credits': '1000', 'full_year_resident': True,
    'eligibility_established': True, 'adjustments_complete': True,
    'credits_complete': True, 'source_id': 'reviewed-state-record',
}
```

The caller establishes state-specific additions and subtractions, eligible exemption count, added age/blind allowance, allowed nonrefundable credits and all coverage. The function applies the selected-year Illinois exemption, federal-AGI limit and rate; it returns an **unrounded provisional income-tax diagnostic**. It does not determine eligibility or tax paid to other states, complete Form IL-1040, nonresident/part-year allocation, withholding, refunds or non-income taxes. Unknown is not zero. For the synthetic 2026 example, base 92,000 less allowances 6,850 gives 85,150; 4.95% is 4,214.925; less the established 1,000 credit gives 3,214.925.

Sources: [Illinois Department of Revenue rate](https://tax.illinois.gov/localgovernments/income.html), [personal exemption](https://tax.illinois.gov/questionsandanswers/answer.851.html), and [IL-1040-X instructions](https://tax.illinois.gov/forms/incometax/currentyear/individual/il-1040-x-instr.html). The published 2025 form instructions do not establish a finalized 2026 return workflow; independent review and current-year form verification remain required.
