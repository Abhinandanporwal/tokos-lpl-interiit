# Tax: where the back-test's figures come from (engine 0.4.0, 2026-11-20)

**Provider: the team's tax engine v2** (branch `tax-engine-latest`, folder `annual_tax_engine/`, commit 56fcc06), decision B52. It is the engine the retirement projection calls every projected year, so the back-test and the projection tax the same way. Every tax figure of a run comes from it: each simulated year's portfolio events, the end-of-window sale, the tax-deferred (IRA) withdrawal, and the marginal rate shown on the report. Each result says what computed its tax in `tax_source`.

## How the back-test calls v2
- Route B: the back-test states the year's facts and attests that they are complete (`calculate_annual_federal`, then `calculate_state_resident`). Taxable Social Security comes from v2's own `taxable_social_security`.
- Incremental tax = tax(household income + portfolio events) − tax(household income alone), for federal regular tax (with the 2025 law's senior deduction for age 65+), NIIT and residence-state tax. The carryover to next year, short and long separately, is v2's.
- Same inputs give the same answer, so answers are reused within a process (the household's own tax once per household; each distinct year once). About 1 ms a call. v2's own `fast_path` is switched on (it memoises v2's rule lookups; v2's test_fast_path_equivalence, and our 2,700-case sweep gave identical answers with and without it); without it a household aged 65+ took minutes per run, because the senior deduction rescans all 34,000 rows on every call.

## Where v2 cannot answer (said on every result)
| Gap | What answers instead | Where it shows |
|---|---|---|
| State tax for 55 of 204 state × filing-status cells: AL, AR, MA, MI, MS, NJ, PA, UT (all filing statuses; own income base or missing data), and married-separate or head-of-household in DC, DE, ID, MO, MT, NC, NM, OH, OR, RI, SC, VA. For households with someone aged 65+, 40 more cells where v2's data has no state age-65 allowance: AZ, CT, HI, KY, LA, NY, WV (every filing status), ME, MT, NC, OH, RI, SC (some) | The transition engine's state model for the state part; federal and NIIT stay v2's | `tax_source.state_tax_by_fallback_model` (state/filing status: reason); a tag on the report |
| The 10% additional tax on withdrawals before 59.5 | A flat 10% of the early amount (the same law, one line) | `tax_source.from_elsewhere` |
| A year v2 refuses (needs_input), or v2 absent | The transition engine's model for that whole year | `tax_source.calculations_by_fallback_model`, `whole_year_fallback_reasons`; provider says FALLBACK |

No case in the tests or the 20-client sample needed a whole-year fallback. In the sample, state tax came from the fallback model for HI and OH (65+ households), MA, MI, MS and PA.

## Not independent (stated by the back-test, as v2's interface asks)
- The household's income, deduction and Social Security benefit (one household record).
- NIIT bases (MAGI = AGI; investment income = dividends + interest + net gain ≥ 0).
- States are assumed to exempt Social Security; a married couple filing separately is assumed to have lived together.

## Is a run-time checker still needed? No.
The old check (B28) re-computed every tax year with `tax_person2` because the back-test's own tax model was the provider. Now v2 is the provider, and checking v2 against itself proves nothing. What remains, both optional:
- `settings.tax_fallback_check = True`: the fallback model against v2 on one run's tax years (how far the fallback could be where it is used).
- `python tools/audit_tax_sweep.py 900 7`: the same over random households in every state; `results/tax_audit_sweep.json`.

## The fallback model against v2: 900 random households in all 51 jurisdictions × 3 event sets (2,700 cases; like for like, without the senior deduction)
| Component | Checked | Within $1 | Largest difference |
|---|---|---|---|
| Federal regular tax | 2,700 | 2,700 | $0.01 |
| NIIT | 2,700 | 2,700 | $0.01 |
| Carryover to next year, short and long separately | 2,700 | 2,700 | $0.00 |
| State | 1,788 | 1,544 | $1,936 |

Where state differs, the fallback model is usually higher by tens of dollars (median by state: MD $16, ME $28, MN $43, WV $67, CA $110, VT $215 lower, SC $523). These are v2's final state data (19–20 Nov) against the transition engine's older state parameters (ND and WV rates changed; SC starting point, VT, IL exemption phase-out as found on 16 Nov). They matter only in the cells where the fallback is used, and are open question BQ7 for the transition engine.

The senior deduction (age 65+, up to $6,000 a person, phased out by income) is in v2 and therefore in every back-test figure now. It changes the tax of portfolio events for about 45% of households aged 65+ (405 of 900 in the sweep), by up to about $2,500 a year, in both directions (the phase-out raises the rate on extra income).

## History
- 16–18 Nov (engine 0.2–0.3.2): the transition engine's model was the provider and `tax_person2` (commit b897b4f) checked every full run (B28, B48). That check fixed the carryover split (B31) and found the state gaps above.
- 20 Nov (engine 0.4.0): v2 becomes the provider (B52); the run-time check is retired.
