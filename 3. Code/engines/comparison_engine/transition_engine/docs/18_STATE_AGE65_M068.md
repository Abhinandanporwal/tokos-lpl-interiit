# 18. Age-65 rules of PA, AL, AR, LA, RI, HI and the Vermont Social Security worksheet (21 Nov 2026; D162, D163)

The user, 21 Nov 2026: "solve as many [leftovers] as possible". The state data files are the tax engine 's copies:
- **PA and AL** have no age-65 or blindness allowance (kind `none_by_law`; rows E034353 and E034354, derived from the official 2025 PA-40 and Alabama Form 40 booklets). Before, the model flagged `state_age65_allowance_not_in_the_data` for them.
- **AR** gives a credit of 29 per taxpayer aged 65 or older (row E000131, the 2025 figure; kind `credit_per_person`, flagged with its tax year); it is not given when the retirement-income exclusion of the household is positive (`state_senior_credit_not_given_with_a_retirement_exemption`). The float port takes the exclusion through the new argument `retirement_claimed` of `StateRules.tax`.
- `state_retirement_rules_2026.json` has the new kind `employer_plan`; this engine does not use it (the baseline types persona pensions only).

Hand check: Arkansas, single, 80,000 of income: 29.00 less at age 70 than at 50. Tests: `tests/test_state_age65_m068.py`.

D163 (same day, same files as the tax engine): **LA and RI** `none_by_law` (rows E034355, E034356); **HI** an additional exemption of 1,144 per person aged 65 or older (row E034357, kind `age_amount`, the same code path as Montana); **Vermont** Social Security: the Schedule IN-112 worksheet (rows E034358 to E034369) as the new action `worksheet_vt`; `retirement_exclusion.vermont` is the float port of the tax engine's `ss_worksheets.vermont`. `state_social_security_rules_2026.json` is now copied too. Tests: `tests/test_state_age65_m068.py` (class HawaiiLouisianaRhodeIslandVermont) and the two older tests that pinned the old lists.

Not changed: Alabama is still taxed on the federal AGI without its federal-income-tax deduction and its sliding standard deduction (the own-tax-base approximation, flagged); Rhode Island's Social Security rule and Vermont's pension exemption are not modelled.
