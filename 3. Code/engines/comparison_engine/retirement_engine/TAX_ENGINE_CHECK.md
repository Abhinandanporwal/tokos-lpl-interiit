# Does the tax engine work on all the supplied personas?

Measured 2026-11-19 by `tools/measure.py` on the 54 persona records in `inputs/PERSONAS_FINAL` (schema 0.12.0, converted to 0.9.0 for the engine), each in two situations (108 runs). Tax engine: branch tax_person2, commit b897b4f. Sample investment income in every run, from the real payment data: a 300,000 holding of VTI and a 150,000 holding of BND for a year, plus a 6,000 long-term gain. The retired situation adds Social Security from the persona and a 40,000 taxable IRA withdrawal at the age of 70. **This checks that the engine accepts the data and what it refuses; it does not check that the figures are right.**

## Result

| | Runs | Share |
|---|---|---|
| Federal tax computed | 108 of 108 | 100% |
| Federal tax refused | 0 | 0% |
| State tax computed (of the runs with federal tax) | 48 of 108 | 44% |
| State tax left empty | 60 | 56% |

- retired, primary person aged 70: state tax computed in 16 of 54 runs.
- working, as of the valuation date: state tax computed in 32 of 54 runs.

## Why state tax was left empty

| Reason given by the tax engine | Runs |
|---|---|
| age65_or_blind_allowance_unavailable | 36 |
| state_builds_its_own_tax_base_no_federal_starting_figure:own_tax_base | 18 |
| standard_deduction_amount_unavailable | 6 |

## States affected (runs with an empty state tax)

| State | Working | Retired at 70 |
|---|---|---|
| AL | 1 | 1 |
| AR | 1 | 1 |
| AZ | 1 | 1 |
| CA | 1 | 2 |
| CO | 1 | 1 |
| CT | 0 | 1 |
| DC | 0 | 1 |
| GA | 0 | 1 |
| HI | 0 | 1 |
| IA | 0 | 1 |
| ID | 0 | 1 |
| KY | 0 | 1 |
| LA | 1 | 1 |
| MA | 2 | 2 |
| MD | 0 | 1 |
| ME | 1 | 1 |
| MI | 1 | 1 |
| MN | 1 | 1 |
| MO | 0 | 1 |
| MS | 1 | 1 |
| NC | 1 | 1 |
| NJ | 2 | 2 |
| NY | 0 | 2 |
| OH | 1 | 2 |
| OK | 0 | 1 |
| OR | 1 | 1 |
| PA | 2 | 2 |
| SC | 1 | 1 |
| UT | 1 | 1 |
| VA | 0 | 1 |
| VT | 0 | 1 |
| WI | 1 | 1 |

The state figure, where computed, is before the state's own additions and subtractions (retirement income, Social Security), which the tax engine says it cannot derive. See `ASSUMPTIONS.md` RE-88.
