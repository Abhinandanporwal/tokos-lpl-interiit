# 22. Round M-072 (23 Nov 2026): the pension statement per stream (D168)

The state rules of the transition engine are a float port of the tax engine's.
- **Vermont / Minnesota statement per stream** (D168): a government pension that the client says earned no Social Security credit (persona 0.14.0 `covered_by_social_security` false) is a stream of its own,
  `government_pension:service_without_social_security`; the retirement-exclusion layers that need the statement read only such streams, the layers that do not need it read every government pension.
  Round M-071 switched the statement on for ALL the household's government pensions when any one was flagged (an overstatement when only one of several qualified). A household with no flagged pension, or with every
  government pension flagged, gives the M-071 figures.  Tests: `tests/test_state_m072_streams.py`.
- **Federal enhanced deduction for seniors and tax-exempt interest** (D169): the transition model had neither. The senior deduction (6,000 per person aged 65 or over, each reduced by 6 percent of the AGI above 75,000, 150,000 joint;
  none married separate) is taken from our final data rows (`reference/tax_params_2026_senior.csv`); a valid Social Security number is taken as given. The persona's federal tax-exempt interest counts in the provisional income of
  the Social Security formula, and (Utah) in the phase-outs of its Social Security and retirement credits; the senior deduction raises the Utah qualified-exempt limit. Tests: `tests/test_senior_deduction_m072.py`.
- **Typed slopes** (D170): the weights search prices a pre-tax distribution with local slopes of the exact function; the slopes now see the distribution as `ira` income (D166), as the exact price of the chosen plan already did
  (`marginal_rates3/4(..., typed_ira=)`). In a state that excludes IRA distributions the slope of ordinary income falls, so the search no longer shuns a distribution the state would not tax. Tests: `tests/test_typed_slopes_m072.py`.
