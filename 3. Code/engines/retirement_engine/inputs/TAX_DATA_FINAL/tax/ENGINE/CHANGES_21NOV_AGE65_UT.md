# 21 Nov 2026: age-65 allowance and Utah Social Security rows in the final tax table

Rows added: 11 (ids E034342 to E034352). Nothing superseded. Every other row is byte for byte the table of 20 Nov 2026 (tax_engine_V4).

- CT, NC, NY: the income tax has no age-65 or blindness allowance (param age65_or_blind_allowance_in_income_tax = none_by_law). NC states it in words (2025 D-401 instructions); CT and NY are derived from the absence of any age item in the whole 2025 booklet.
- UT: the Social Security benefits credit (4.5 percent, reduced by 2.5 percent of income above 54,000 / 90,000 / 45,000); treatment code conditional_not_modelled (a credit, not a subtraction), figures as rows.

Still without a statement (the official sites refused automated access on 21 Nov 2026): HI, LA, RI age-65 allowance; RI and VT Social Security rule; MI and UT personal allowances.
MANIFEST.csv keeps its 18 rows; the row of tax/ENGINE/current_values.csv has the new size and sha256; this note is not listed in it.
