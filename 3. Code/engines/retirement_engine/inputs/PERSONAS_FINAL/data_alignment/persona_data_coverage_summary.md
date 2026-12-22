### Table A. State topics at the 54 personas' states (persona x topic cells)

A cell is the persona's state and a topic. `2026` = some 2026 value is held (from either source); `fallback` = only an older year is held; `none` = nothing held. `2026 from loop` = the loop (verified) holds a 2026 value; `2026 only from tax team` = only the tax team's (unverified) file does.

`none` does not always mean a gap: a state that has no such tax (for example no special investor surtax) also shows `none`, and the data cannot tell the two apart. For LOC-01 only the personas in the 13 trigger states of PARAMETERS.md Table 8 are counted (other states are assumed to have no local income tax).

| Topic | 2026 | of which 2026 from loop | of which 2026 only from tax team | fallback | none |
|---|---|---|---|---|---|
| ST-01 Individual income tax rate schedules (all filing statuses) | 54 | 27 | 27 | 0 | 0 |
| ST-02 Deductions, exemptions and credits that depend on income or age | 48 | 21 | 27 | 4 | 2 |
| ST-03 Capital gains, dividends and interest | 16 | 7 | 9 | 37 | 1 |
| ST-04 Municipal bond and U.S. obligation interest | 54 | 6 | 48 | 0 | 0 |
| ST-05 Pension, IRA/401(k), annuity, Roth conversion and early-distribution t | 25 | 8 | 17 | 29 | 0 |
| ST-06 Social Security benefit taxation by state | 21 | 4 | 17 | 31 | 2 |
| ST-07 Estate, inheritance, gift and succession taxes | 54 | 12 | 42 | 0 | 0 |
| ST-08 Property tax and real-estate transaction taxes | 37 | 33 | 4 | 17 | 0 |
| ST-09 Residency, domicile, part-year and cross-state rules | 19 | 10 | 9 | 35 | 0 |
| ST-10 Surtaxes and special taxes that hit investors | 7 | 7 | 0 | 39 | 8 |
| ST-11 State rules for 529, ABLE, HSA and annuity/insurance products | 11 | 11 | 0 | 34 | 9 |
| LOC-01 Local individual income taxes (resident and non-resident) | 8 | 2 | 6 | 4 | 3 |

### Table B. Persona x topic cells with no data at all

| Topic | Personas (state) |
|---|---|
| ST-02 | P22 (NV), P40 (WY) |
| ST-03 | P19 (GA) |
| ST-06 | P08 (MD), P21 (WA) |
| ST-10 | P02 (NC), P05 (PA), P13 (OH), P19 (GA), P37 (AL), P46 (PA), P53 (KS), P54 (OH) |
| ST-11 | P08 (MD), P15 (NH), P20 (TN), P21 (WA), P22 (NV), P27 (LA), P33 (SD), P36 (AK), P52 (TN) |
| LOC-01 | P26 (CO), P29 (KY), P37 (AL) |

### Table C. Local income-tax data for the personas that name a locality, and for personas in trigger states without one

| Persona | State | `local_jurisdiction` | Rows found (source, year: count) |
|---|---|---|---|
| P04 | OR | US-OR-MULTNOMAH | tax_team 2026: 18 |
| P05 | PA | US-PA-PHILADELPHIA | tax_team 2026: 24 |
| P11 | NY | US-NY-NYC | loop 2025: 70; tax_team 2025: 48 |
| P43 | NY | US-NY-NYC | loop 2025: 70; tax_team 2025: 48 |
| P46 | PA | US-PA-PHILADELPHIA | tax_team 2026: 24 |

| Trigger state | Personas there without a `local_jurisdiction` | LOC-01 rows held for the state (both tables) |
|---|---|---|
| AL | P37 | none |
| CO | P26 | none |
| DE | - | loop 2 |
| IN | P25 | loop 184, tax_team 9 |
| IA | P34 | loop 696 |
| KY | P29 | none |
| MD | P08 | loop 6, tax_team 46 |
| MI | P18 | loop 42 |
| MO | P24 | loop 2 |
| NY | - | loop 73, tax_team 48 |
| OH | P13, P54 | loop 813, tax_team 214 |
| OR | - | loop 4, tax_team 34 |
| PA | - | tax_team 24 |
