# Back-test engine V3: the state Social Security rule comes from the data (RE-161; 21 Nov 2026)

V3 = V2 (back-test 0.4.0, commit 8dacf81 of the branch `backtest-engine`) with ONE change in the tax adapter `btengine/tax_v2.py`. `ENGINE_VERSION` still says 0.4.0; the result says which rule it used (see "How to tell").

## What changed
The adapter gives the state calculator the federal AGI (which contains the Social Security that the federal return taxes) and the subtractions it computed itself. V2 subtracted the federally taxed Social Security in EVERY state, including the states that tax part or all of it.
V3 subtracts it only where the project's data says so, with the same decision function as the retirement engine V6 (`btengine/state_social_security.py`, a byte for byte copy of `retirement_engine/retirement/state_social_security.py`; a test compares them when both folders are present). The rule is read from the tax engine's own copy of the final tax table (`<tax engine>/TAX_DATA_FINAL/tax/ENGINE/current_values.csv`) and the engine's state record:

| What the data says | What the back-test does |
|---|---|
| exempt (34 states: 33 in the table, Kansas from the tax engine's state record; ND NE WV MO are new since the rows of 20 Nov) | subtracts the federally taxed part (as V2) |
| no individual income tax (9 states including WA) | nothing to subtract |
| taxed as the federal return does (MT) | subtracts nothing |
| New Mexico: exempt if federal AGI is at or below the limit of the filing status | subtracts when the year's AGI is at or below the limit (the AGI of the same run, before and with the portfolio events: a portfolio event that lifts AGI over the limit costs the exemption, and the incremental tax shows it) |
| Colorado: exempt for ages 65 and over | subtracts when every filer is counted as 65 or over |
| CT, MN: a phase-out worksheet | subtracts nothing, flagged |
| UT, RI, VT: nothing in the data | subtracts nothing, flagged |

The baseline of the back-test knows how many filers are 65 or older, not their ages: each of them counts as 65. The back-test works in today's dollars with the 2026 law, so no price-level scaling applies.
`BT_STATE_SOCIAL_SECURITY=always` gives V2's behaviour back exactly (environment variable, read when `btengine.tax_v2` is imported); the default is `data`. If the final table is not in the tax engine's folder the engine reports "tax engine v2 failed to load" and the run falls back to the transition engine's tax model, flagged, as for an absent tax engine: a missing table is never read as "no rule".

## Which tax engine it needs (read this before you run it)
V3 reads the rule from the final tax table of the tax engine that `BT_TAX_ENGINE` points at, so it needs **`tax_engine_V4` or newer** (the table of 20 Nov 2026, row E034314 onward); that is what it was tested with. Pointed at an older tax engine (V1 to V3, or the copy inside `comparison_engine_V1` to `V4`) the table lacks the rows of ND NE WV MO WA MT NM CO CT MN: those ten states then come back `not_in_data`, nothing is subtracted in them (in ND NE WV MO that is worse than V2) and the run still says mode `data`; the per-state outcome counts in the report (`not_in_data`) show it. A tax engine without `TAX_DATA_FINAL` makes the run fall back to the transition engine's tax model, flagged. A guard that refuses an old table (for example when row E034314 is absent) is not built: it would need a new test round.

## How to tell
The back-test's own result carries `tax_source.state_social_security` (from `tax_v2.source_report`; seen in the unit test, not in a campaign output: the comparison engine's `comparison.json` does not surface it). It holds the mode, the rule in words and, per state and filing status, how many calculations ended in which outcome (`subtracted`, `taxed_as_federal`, `agi_above_limit`, `age_condition_not_met`, `conditional_not_modelled`, `not_in_data`, `no_tax`, `nothing_taxed_federally`; `always` in V2 mode). Every household calculation of `household_tax` also returns `state_ss_outcome`.

## How it was tested (Param, 21 Nov 2026)
- The back-test suite of each folder as committed on the branch `backtest_engine_versions`, with a copy of the tax engine of retirement V6 in place (`BT_TAX_ENGINE` set, so the tax-provider tests run; job 809792): V1 45 tests, V2 46, V3 56 (10 new, in `tests/test_state_ss.py`), all pass. Skipped: 2 in V1 (the optimiser team's generator is not set up; a V1-era tax check that looks for the old `tax_person2` folder), 1 in V2 (the generator one) and 2 in V3 (the same one, and the test that compares the module with the retirement engine's, which needs the retirement engine next to the back-test: it runs and passes inside the comparison bundle, job 809790, 56 tests with 1 skipped). The new tests cover: the exempting state gives V2's tax exactly; Montana taxes it (state tax higher than V2's); New Mexico below and above the limit; Connecticut flagged; Colorado with 0, 1 and 2 filers aged 65 or over; the report; a missing table raises; the module equals the retirement engine's.
- Campaign of the comparison bundle (`comparison_engine_V5`, 35 clients x 3 arms, job on 4 CPU nodes, 5 minutes): with `BT_STATE_SOCIAL_SECURITY=always` the back-test numbers of V3 equal V2's for every candidate of every client (end value after tax and cumulative tax identical), so the switch is V2 exactly; the projection numbers are identical with the switch either way (the rule touches only the back-test). The recommendation and the confidence grade of no client changed.

## Effect on results
Small in this set of clients, for three reasons: most clients are in states where V2 and V3 agree (exempting states, no tax), the back-test uses today's household every year, so a client who does not receive Social Security today has none in the back-test, and the clients of states that V3 now leaves unsubtracted are few. The clients whose back-test changed: Minnesota (head of household, 62): end value after tax -0.09% (current and advisor portfolios) and -0.24% (optimiser portfolio), cumulative tax -0.07%; Vermont couple: end value -0.02% to -0.18%, cumulative tax -0.22% to -0.35%. In MN, CT, RI, UT and VT, where V3 subtracts nothing and the real state rule may exempt Social Security below an income limit, the back-test tax is on the high side for moderate incomes; V2 was on the low side for high incomes there.

## What is not changed
- A household with a member aged 65 or more in AZ KY MT OH SC WV is still refused by the tax engine's state calculator in this adapter: `household_tax` does not pass the age/blind split that the retirement engine V6 passes (RE-160), so these states fall back to the transition engine's state model, flagged in `state_tax_by_fallback_model`. The Social Security rule does not apply to that fallback. A V4 could pass `age65_count` and `blind_count` (0) in the state facts.
- CT HI LA NC NY RI seniors are refused by the calculator for a missing allowance in the tax engine's records (request to the tax team in `tax_engine_V4/docs/`); same fallback.
- The label "tax-engine-v2-latest commit 56fcc06" in the report is a constant of the adapter, not a measurement of the tax engine folder it found.
