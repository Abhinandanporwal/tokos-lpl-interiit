# Alternative minimum tax — 2026

Short answer to "is the AMT data in the database?": **the parameters are, AMTI is not.**

## What the tables hold for 2026

Complete, and internally consistent. The exemption, the phase-out threshold and
the phase-out rate reproduce the separately published complete-phase-out amount
**exactly** for every statutory category — which is the strongest available
check that the 2026 set is right:

| Category | Exemption | Threshold | Rate | Computed complete phase-out | Published |
|---|---|---|---|---|---|
| Unmarried (incl. head of household) | 90,100 | 500,000 | 50% | 680,200 | **680,200** |
| Joint / surviving spouse | 140,200 | 1,000,000 | 50% | 1,280,400 | **1,280,400** |
| Married filing separately | 70,100 | 500,000 | 50% | 640,200 | **640,200** |
| Estate or trust | 31,400 | 104,800 | 50% | 167,600 | **167,600** |

Plus `amt_28pct_breakpoint` 244,500 (`all`), and the kiddie-tax AMT exemption
earned-income addition of 9,750.

**The 50% phase-out rate is new for 2026.** Every earlier year in the tables
carries 25%. `L-B0007-V00020` records the effective date — *"shall apply to
taxable years beginning after December 31, 2025"*, section 70107(d) — which is
what changed it. An engine that reused the 25% it would find in any other year
would compute the wrong exemption for every taxpayer in the phase-out range.

## What the tables do not hold — and so must be caller input

### 1. AMTI itself — the real gap

Form 6251 Part I adjustments and preferences are **almost entirely absent**. A
search of every table finds exactly one: the specified private activity bond
interest preference (`L-B0027-V00024`), as undated rule text. There is nothing
for incentive stock option exercise spreads, depletion, intangible drilling
costs, the AMT net operating loss, or the itemized-deduction add-backs.

So **the caller supplies AMTI and attests it is complete** (`amti_complete`).
Without that attestation the calculation returns `needs_input` with
`amti_preferences_and_adjustments_not_established`. This is not pedantry: an
AMTI short of its preferences understates the tax silently, and the AMT exists
precisely to catch the preferences.

This matches how NIIT already works here — the caller establishes MAGI and net
investment income, and the engine applies the threshold and rate.

### 2. The 26% and 28% rates for 2026

The newest records are the 2025 `amt_rate_first_tier` and `amt_rate_second_tier`.
They are the standing statutory rates under section 55(b)(1), carried forward
under the repository's latest-earlier convention and **reported on every result**
in `policy_fallback_facts` with `status='prior_value_not_verified_for_target_year'`.
They are not presented as verified 2026 law.

### 3. The married-filing-separately 28% breakpoint

The 2026 table states one breakpoint for all filers. Section 55(b)(1)(A) halves
it on a separate return, and the 2025 rows in the same table show the
relationship directly: 239,100 for all others against 119,550 for married filing
separately. The halving is therefore **derived**, and declared as ASSUMPTIONS
AMT-3.

### 4. Head of household and qualifying surviving spouse

The 2026 rows carry amounts for `single`, `mfj`, `mfs` and `estate` only. Under
section 55(d)(1) a head of household is an unmarried individual other than a
surviving spouse, and a qualifying surviving spouse is in the joint category.
The 2020 rows in the same table name the categories in words — *"unmarried
individuals incl. head of household"* and *"joint returns or surviving
spouses"*. The mapping is applied on that basis and reported as
`exemption_category` on every result. See ASSUMPTIONS AMT-2.

### 5. Out of scope entirely

- **AMT foreign tax credit.** A supplied amount is refused, not ignored.
- **Minimum tax credit** (Form 8801). Rule text exists for its limitation and
  scope (`L-B0005-V00012`, `L-B0427-V00001/2/3`), but no mechanics.
- **State alternative minimum taxes.** Connecticut's rule text is present
  (`L-B0269-V00010`) and several states' AMT parameters sit in `state_facts.csv`
  under topic ST-10; none is applied.

## The calculation

```
exemption          = max(0, base − rate × max(0, AMTI − threshold))
taxable_excess     = max(0, AMTI − exemption)
tentative_minimum  = 26% × min(excess, breakpoint) + 28% × max(0, excess − breakpoint)
alternative_min_tax = max(0, tentative_minimum − regular_tax_for_comparison)
```

The last line is never negative: a tentative minimum tax below the regular tax
means no AMT, not a refund of regular tax.

## Worked examples

| Case | Exemption | Taxable excess | Tentative minimum | AMT |
|---|---|---|---|---|
| Single, AMTI 300,000, regular tax 50,000 | 90,100 | 209,900 | 54,574 | **4,574** |
| Single, AMTI 700,000, regular tax 150,000 | **0** (past 680,200) | 700,000 | 191,110 | **41,110** |
| Joint, AMTI 1,200,000 | 40,200 | 1,159,800 | 319,854 | — |

The second: `244,500 × 26% + 455,500 × 28% = 63,570 + 127,540 = 191,110`.
The third: exemption `140,200 − 50% × 200,000 = 40,200`.

## Using it

```python
engine.calculate_alternative_minimum_tax_v1({
    'schema_version': 'alternative_minimum_tax_facts_v1',
    'tax_year': 2026,
    'filing_status': 'single',
    'alternative_minimum_taxable_income': '300000',   # caller-built, see above
    'regular_tax_for_comparison': '50000',
    'amti_complete': True,
    'amt_foreign_tax_credit': None,
})
```

`alternative_minimum_tax` belongs in the annual federal facts under
**`other_taxes.pre_credit`** — *not* `post_credit_excluding_niit`.

The alternative minimum tax is Schedule 2 Part I, carried to Form 1040 line 17
and added to the regular tax at line 18, **before** the nonrefundable credits at
lines 19-21. So credits do reduce it. That is the opposite of the §72(t)
additional tax and the self-employment tax, which are Schedule 2 Part II at line
23 and are added after credits.

`federal_return.calculate_federal_bounded` follows the same order:

    federal_total = (regular_tax + pre_credit) - credits_used + niit + post_credit

Putting the AMT in `post_credit` would shield it from credits the taxpayer is
entitled to use against it, and overstate the return.
`annual_return.calculate_annual_return_v1` places it correctly and does the
two-pass computation the AMT needs, since the AMT is measured against a regular
tax that is not known until the return has been computed once.
