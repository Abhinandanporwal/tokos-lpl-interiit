# 21 Nov 2026 (round M-069): rows added to the final tax table

Rows added: 32 (ids E034370 to E034401). Nothing superseded. Every other row is byte for byte the table of tax_engine_V7.

- AL: 22 rows (federal_income_tax_deduction, standard_deduction_chart_agi_step, standard_deduction_chart_filing_status_qss, standard_deduction_chart_flat_up_to_agi, standard_deduction_chart_floor, standard_deduction_chart_maximum, standard_deduction_chart_reduction_per_step)
- MN: 8 rows (public_pension_subtraction_covered_service, public_pension_subtraction_reduction_rate, public_pension_subtraction_reduction_starts_above_agi, public_pension_subtraction_reduction_step)
- UT: 1 rows (retirement_credit_birth_year_not_after)
- VT: 1 rows (military_retirement_exemption_phaseout_width)

MANIFEST.csv keeps its 18 rows; the row of tax/ENGINE/current_values.csv has the new size and sha256; this note is not listed in it.
