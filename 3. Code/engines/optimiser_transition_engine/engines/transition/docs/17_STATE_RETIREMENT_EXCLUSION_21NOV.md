# 17. The state's exclusion of pension and retirement income, and the Connecticut / Minnesota / Colorado worksheets (21 Nov 2026; D161)

The user, 21 Nov 2026: "Decide whether to model pension and retirement-income exclusions next... do this.. and update them" (projection, back-test and transition engines). The advisor reviewed the plan before it was built.

## What changed
1. **`src/transition/retirement_exclusion.py`** (new): the float port of the tax engine 's `retirement_exclusion.py` and `ss_worksheets.py`. It reads `reference/state/state_retirement_rules_2026.json`, a COPY of the tax engine 's compiled file (every figure a final-data row; the file lists in `unsupported_by_table` the figures that only the optimiser states).
2. **`taxmodel.py`**: `Baseline` has `ages` and `ret_streams`. The baseline builder types the persona's `retirement.other_income` pensions (by `sponsor_type`) by owner (an annuity stream is NOT typed: it is not told apart from a commercial annuity, which IL, MS and PA tax); `tax` computes the exclusion on the AGI and subtracts it, together with the Social Security the state does not tax, from the state base, the old-model fallback and the local-tax base. The result carries `state_retirement` (amount, status). A flag `state_retirement_exclusion:<ST>...` names what is not modelled for the state.
3. **`statetax.ss_subtraction`** gets the worksheet inputs (`benefits`, `provisional`, `first_base`, `ages`) and three new actions: `worksheet_ct`, `worksheet_mn`, `colorado_age_rule` (the compiled Social Security file is the tax engine 's copy). Without `ages` the count `n65` decides: each counted filer is taken as 65, the others as an unknown age below the limits (so Colorado's 55-to-64 rule needs `ages`).
4. **`state_senior_rules_2026.json`** (the tax engine  copy): Massachusetts has separate amounts, 1,700 per person aged 65 or older and 2,200 per blind person (the existing `separate_amounts` kind). Hand check: single, 143,000 of income: (143,000 - 4,400 - 1,700) x 5% = 6,845.00 (age 70) against 6,930.00 (age 50).

## Hand-worked checks (the same as in the tax engine's tests)
New York 20,000 per person from 59.5 (30,000 of private pension -> 20,000); Georgia 35,000 at 62 to 64 and 65,000 from 65; South Carolina 3,000 / 10,000; Connecticut worksheet (AGI 110,000, benefits 30,000, taxable 25,500, provisional income 99,500: line A 30,000, B 74,500, D 7,500, F 18,000); Minnesota (AGI 100,000: 4 steps, 40 percent: 15,300); Colorado 55 to 64 above the limit: the cap 20,000. Illinois, age 70, a private pension of 20,000: the state base falls from 16,075 (20,000 - 2,925 - 1,000) to 0, the tax by 795.71.

## What is not fixed
- Only the persona's own `other_income` pensions are typed. The income that the transition's events create (conversions, distributions, annuity gains) is NOT given the exclusion: where a state exempts it the state tax is overstated.
- Federal tax, the own-tax-base states and the age-65 gaps are unchanged: AL AR MA MS NJ PA are still approximated by the federal AGI (flagged `state_own_tax_base_approximated_by_federal_agi`).
- Minnesota's student loan add-back and Tier 1 railroad amount are taken as zero; a Colorado couple of mixed age groups is not split.
- Not modelled: the credits of OH OR UT VT, the Minnesota elderly credit, and the Vermont and Minnesota public-pension rules; the state's `not_modelled` text is in the flag.
- The three data files are copies: `tests/test_state_retirement_exclusion.py` compares them with the tax engine's when it is next to this engine.
