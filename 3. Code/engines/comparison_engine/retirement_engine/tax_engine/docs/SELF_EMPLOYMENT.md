# Self-employment tax — 2026 (Schedule SE Part I)

## How much it matters

For a self-employed taxpayer this tax is about the size of the income tax. At
$150,000 of net profit, single, 2026:

```
150,000 x 0.9235               = 138,525     net earnings
138,525 x 0.124                =  17,177.10  old-age portion
138,525 x 0.029                =   4,017.225 Medicare portion
                                 ----------
self-employment tax            =  21,194.325
half of it, deducted above the line = 10,597.1625
```

Against roughly $22,190 of income tax on the same profit. The engine was **not**
producing a wrong number — `federal.py` refuses with
`self_employment_gross_not_profit`, because a persona carries gross earned
income and gross is not profit — but that refusal is the single largest cause of
a null federal total across the persona set: **13 of 54 personas have a
self-employed primary**, the worst-covered work status.

## The data is the best-sourced unimplemented tax in the repository

All 2026 records, `filing_status=all`, `loop_verified:GOV`, **with no
carry-forward from an earlier year** — unlike the AMT, whose rates had to come
from 2025:

| Parameter | Value | Fact |
|---|---|---|
| `se_net_earnings_factor` | 0.9235 | `L-B0023-V00042` |
| `se_oasdi_rate` | 0.124 | `L-B0023-V00044` |
| `se_medicare_rate` | 0.029 | `L-B0023-V00046` |
| `se_tax_deduction_share` | 0.5 | `L-B0023-V00048` |
| `se_wage_base_oasdi` | 184,500 | `L-B0023-V00024` |
| `se_tax_rate_combined` | 0.153 | `L-B0023-V00035` (corroboration) |

The wage base is corroborated four ways, including a record at
`verification=OFFICIAL` noting it was re-read on 2026-11-07.

## What is absent, and is therefore refused

Nothing in any table for: the **$400 minimum net earnings threshold**, the
**church employee rules** and the $108.28 figure, the **optional farm and
non-farm methods**, **Schedule SE Part II**, or the **§1402 definition of net
earnings**. The repository records the gap itself — `law_index.csv` carries
`FICA-FED-IRC1402` with `sub_area=checklist_gap` and
`verification_status=MISSING_UNCONFIRMED`.

So each is a caller fact, and **only an explicit value proceeds**:

| Field | Only this proceeds | Otherwise |
|---|---|---|
| `profit_is_net_of_expenses` | `True` | `profit_not_established_as_net_of_expenses` |
| `net_earnings_meet_filing_threshold` | `True` | `net_earnings_filing_threshold_unresolved` |
| `church_employee_income` | `0` | `church_employee_income_unsupported_or_unresolved` |
| `optional_method_elected` | `"none"` | `optional_method_unsupported_or_unresolved` |
| `exempt_from_se_tax` | `False` | `self_employment_tax_exemption_unresolved` |

An unknown election is not "none", and an unknown exemption is not "no
exemption".

## Social Security wages are required, not defaulted

`social_security_wages_already_taxed` is current-year Social Security wages
across **every** employer. They consume the old-age base before self-employment
earnings reach it, so defaulting to zero would overstate the old-age component
by up to the whole base — **$22,878** at the 2026 figures. The persona's
`prior_year_fica_wages` is the wrong year and a single employer, so it cannot
stand in.

## The tax and its deduction travel together

One half of the tax is deductible above the line. Reporting the tax without the
deduction overstates the return — at $150,000 of profit, by **$2,543.32**, and
more at higher marginal rates. So both are returned in one object, with an
assumption on every result saying they must be applied together. A partial
implementation here genuinely is worse than none.

`calculate_annual_return_v1` handles this: it adds `deductible_half` to
`income.adjustments` and puts `self_employment_tax` in
`other_taxes.post_credit_excluding_niit`, where credits cannot reach it.

## Verified behaviour

| Case | Result |
|---|---|
| 150,000 profit | tax `21,194.325`, half `10,597.1625` |
| W-2 wages already at the base | old-age `0`, Medicare only |
| 400,000 profit | old-age capped at `22,878`, total `33,590.60` |
| A loss | `0`, `status='complete'` |

## Still outside this module

- The **Additional Medicare Tax** (0.9%). Its rate and thresholds *are* in the
  tables for 2026 (`L-B0023-V00050`, `L-B0023-V00056..60`), but it is computed
  on combined wages and self-employment income, so it belongs in its own module.
  Every result raises `additional_medicare_tax_not_included`.
- Schedule SE Part II and the optional methods.
- The 2026 section 6621 quarterly underpayment rates are in the tables
  (`L-B0278-V00001`..`V00004`, 7/6/7/7%), but nothing here charges interest.
- Feeding self-employment income to QBI: `reit_qbi.py` requires
  `other_qbi_absent is True`, so that path is deliberately not taken.
- Net investment income: self-employment income is not NII. It raises NIIT MAGI
  only, and the caller supplies MAGI directly.
