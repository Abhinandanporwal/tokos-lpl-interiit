# 21 Nov 2026 (round M-068): rows added to the final tax table

Rows added: 17 (ids E034353 to E034369). Nothing superseded. Every other row is byte for byte the table of tax_engine_V6.

- PA, AL, LA and RI: the income tax has no age-65 or blindness allowance (param age65_or_blind_allowance_in_income_tax = none_by_law): PA and AL derived from the official 2025 booklets, LA stated (the 2024 Act repealed the additional 1,000 deduction), RI derived from the absence of any age item (LA and RI from NBER copies of the booklets: the states' sites refuse automated access).
- HI: the additional exemption for age 65 or over is 1,144 per person (derived from the 2025 N-11 instructions, NBER copy).
- VT: the Social Security rule (Schedule IN-112 worksheet: exempt in full below an AGI of 55,000 / 70,000, to nothing at 65,000 / 80,000) as treatment code conditional_not_modelled plus rows (the engines model it as the action worksheet_vt).

- AL age65_or_blind_allowance_in_income_tax: If you check box 1, enter $1,500 on line 13.
- LA age65_or_blind_allowance_in_income_tax: Act 11 of the 2024 Third Extraordinary Legislative Session repealed the exemption for additional $1,000 deduction for pe
- RI age65_or_blind_allowance_in_income_tax: Line 6 - Exemptions: Complete RISchedule E ... Enter the number of Exemptions from RI Schedule E, line 5 in the box.
- HI age65_only_additional_exemption: Fill in the oval for 'Age 65 or over' if you are age 65 or over as of December 31 (line 6a)
- VT social_security_treatment: You can choose to exempt your taxable social security income OR the income you received from a contributory annuity, pen
- VT social_security_exemption_full_agi_below: is your AGI less than $55000?
- VT social_security_exemption_zero_agi_at: is your AGI less than $65000?
- VT social_security_exemption_full_agi_below: is your AGI less than $55000?
- VT social_security_exemption_zero_agi_at: is your AGI less than $65000?
- VT social_security_exemption_full_agi_below: is your AGI less than $55000?
- VT social_security_exemption_zero_agi_at: is your AGI less than $65000?
- VT social_security_exemption_full_agi_below: is your AGI less than $55000?
- VT social_security_exemption_zero_agi_at: is your AGI less than $65000?
- VT social_security_exemption_full_agi_below: is your AGI less than $70000?
- VT social_security_exemption_zero_agi_at: is your AGI less than $80000?
- VT social_security_exemption_phaseout_width: Divide Line 6 by $10,000.
MANIFEST.csv keeps its 18 rows; the row of tax/ENGINE/current_values.csv has the new size and sha256; this note is not listed in it.
