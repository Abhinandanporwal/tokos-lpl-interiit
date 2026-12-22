# Latency, worst-case stress test of the tax engine

Measured 2026-11-17 by `tools/stress_latency.py`. Machine: see `LATENCY.md`. Every figure is the time of one yearly tax call through this project's adapter, federal and state together (state tax is asked on every call); each case is run 5 times after a warm-up, mean and slowest shown, milliseconds. Extra records are injected into the facts the adapter builds. It measures; it never estimates.

## Starting the engine

Creating the adapter and loading the tax rules: 1.29 seconds (first time in the process; later ones are faster).

## 1. Many realised-gain events in one year (married couple, Illinois, wages 250,000)

| Events | Mean (ms) | Slowest (ms) | Federal part (ms) | State part (ms) |
|---|---|---|---|---|
| 0 | 0.5 | 0.6 | 0.4 | 0.1 |
| 100 | 1.5 | 1.6 | 1.3 | 0.1 |
| 500 | 5.8 | 5.9 | 5.3 | 0.1 |
| 2000 | 22.0 | 22.3 | 20.1 | 0.1 |
| 5000 | 83.8 | 202.4 | 79.4 | 0.1 |

## 2. Many early-distribution records in one year (same household)

| Records | Mean (ms) | Slowest (ms) |
|---|---|---|
| 0 | 0.5 | 0.5 |
| 10 | 71.8 | 74.4 |
| 100 | 728.4 | 740.1 |
| 500 | 3663.8 | 3682.0 |
| 2000 | 14535.3 | 14695.9 |

## 3. Every state and DC, state tax asked on every call (single filer, wages 120,000 and gains)

Two filers: aged 37 and aged 78 (the aged filer is slow, see section 5). 'Result' is the status the tax engine gave for the state.

| State | Age 37: total ms | state ms | result | Age 78: total ms | state ms | result |
|---|---|---|---|---|---|---|
| AL | 0.3 | 0.01 | unsupported | 25.8 | 0.02 | unsupported |
| AK | 0.4 | 0.04 | complete | 21.5 | 0.08 | complete |
| AZ | 0.4 | 0.07 | provisional | 19.8 | 0.11 | unsupported |
| AR | 0.4 | 0.01 | unsupported | 20.7 | 0.03 | unsupported |
| CA | 0.4 | 0.07 | provisional | 19.9 | 0.11 | unsupported |
| CO | 0.4 | 0.07 | provisional | 18.7 | 0.11 | unsupported |
| CT | 0.4 | 0.07 | provisional | 23.9 | 0.12 | unsupported |
| DE | 0.4 | 0.08 | provisional | 20.2 | 0.12 | unsupported |
| DC | 0.4 | 0.08 | provisional | 19.7 | 0.12 | unsupported |
| FL | 0.4 | 0.05 | provisional | 26.2 | 0.10 | provisional |
| GA | 0.4 | 0.07 | provisional | 18.4 | 0.12 | unsupported |
| HI | 0.5 | 0.08 | provisional | 20.1 | 0.12 | unsupported |
| ID | 0.4 | 0.08 | provisional | 19.6 | 0.12 | unsupported |
| IL | 0.4 | 0.08 | provisional | 20.2 | 0.14 | provisional |
| IN | 0.4 | 0.08 | provisional | 19.2 | 0.15 | provisional |
| IA | 0.4 | 0.08 | provisional | 19.6 | 0.13 | unsupported |
| KS | 0.5 | 0.08 | provisional | 20.4 | 0.15 | provisional |
| KY | 0.4 | 0.07 | provisional | 20.5 | 0.14 | unsupported |
| LA | 0.4 | 0.08 | provisional | 24.5 | 0.14 | unsupported |
| ME | 0.4 | 0.08 | provisional | 20.0 | 0.15 | unsupported |
| MD | 0.4 | 0.08 | provisional | 18.8 | 0.14 | unsupported |
| MA | 0.4 | 0.02 | unsupported | 23.3 | 0.06 | unsupported |
| MI | 0.8 | 0.11 | unsupported | 28.0 | 0.17 | unsupported |
| MN | 0.6 | 0.11 | provisional | 74.4 | 0.26 | unsupported |
| MS | 0.8 | 0.04 | unsupported | 22.8 | 0.07 | unsupported |
| MO | 0.5 | 0.08 | provisional | 73.5 | 0.29 | unsupported |
| MT | 0.9 | 0.16 | provisional | 53.7 | 0.26 | unsupported |
| NE | 0.9 | 0.17 | provisional | 57.9 | 0.28 | unsupported |
| NV | 0.7 | 0.10 | provisional | 28.0 | 0.16 | provisional |
| NH | 0.6 | 0.07 | provisional | 27.1 | 0.16 | provisional |
| NJ | 0.5 | 0.03 | unsupported | 26.7 | 0.09 | unsupported |
| NM | 0.6 | 0.11 | provisional | 20.3 | 0.18 | unsupported |
| NY | 0.6 | 0.12 | provisional | 30.9 | 0.22 | unsupported |
| NC | 0.6 | 0.10 | provisional | 25.4 | 0.20 | unsupported |
| ND | 0.6 | 0.11 | provisional | 31.1 | 0.19 | unsupported |
| OH | 0.6 | 0.11 | provisional | 23.3 | 0.20 | unsupported |
| OK | 0.9 | 0.18 | provisional | 23.6 | 0.21 | unsupported |
| OR | 0.6 | 0.12 | provisional | 24.2 | 0.20 | unsupported |
| PA | 0.5 | 0.03 | unsupported | 32.7 | 0.12 | unsupported |
| RI | 0.6 | 0.11 | provisional | 27.4 | 0.20 | unsupported |
| SC | 1.5 | 0.27 | provisional | 30.9 | 0.26 | unsupported |
| SD | 0.6 | 0.09 | complete | 42.7 | 0.26 | complete |
| TN | 0.6 | 0.08 | provisional | 39.9 | 0.21 | provisional |
| TX | 0.8 | 0.11 | provisional | 31.9 | 0.23 | provisional |
| UT | 0.6 | 0.11 | unsupported | 37.2 | 0.25 | unsupported |
| VT | 0.6 | 0.12 | provisional | 56.1 | 0.32 | unsupported |
| VA | 1.0 | 0.21 | provisional | 39.0 | 0.26 | unsupported |
| WA | 1.2 | 0.25 | complete | 26.0 | 0.19 | complete |
| WV | 0.7 | 0.15 | provisional | 71.0 | 0.46 | unsupported |
| WI | 0.6 | 0.12 | provisional | 22.8 | 0.24 | unsupported |
| WY | 0.5 | 0.08 | provisional | 25.0 | 0.20 | provisional |

State tax computed: **43 of 51 for the aged-37 filer, 12 of 51 for the aged-78 filer.** Not computed (aged 37): AL, AR, MA, MI, MS, NJ, PA, UT.
Slowest state part: WV, 0.46 ms. The state calculation itself is fast everywhere; total time is the federal part.
Mean total over the 51: aged 37 0.6 ms, aged 78 29.7 ms.


## 4. Absolute worst case I could build

Married couple aged 76 and 75 in WV, wages 250,000, self-employment profit 150,000, Social Security 60,000, IRA withdrawals, carried losses, **5,000 gain events and 500 early-distribution records in one year**.

| Mean (ms) | Slowest (ms) | Federal part (ms) | State part (ms) |
|---|---|---|---|
| 5635.3 | 6341.5 | 5628.9 | 0.2 |

## 5. Where the time goes (found with a profiler; the tax engine was not changed)

- **A filer aged 65 or over costs about 20 ms per call; under 65 about 0.5 ms.** Almost all of it is `senior_deduction` calling `policy.find`, which scans all 34,313 policy rows with a list comprehension for every lookup (about 8 ms per lookup, four lookups a call).
- **Each early-distribution record costs about 7.5 ms** for the same reason (three `find` calls per record).
- Test in memory only, with `find` replaced by a lookup table built once (same results to the cent): aged-78 call 20.95 ms -> 0.62 ms; 100 early records 734 ms -> 5 ms.
- State tax costs 0.1 to 0.2 ms; it is never the slow part.

## Reading this

A normal projected year in this project sends two gain events and no early records, so section 1 and 2's first rows are the realistic case; the rest is a stress test of the tax engine itself. A projection of 40 years takes about 9 tax calls per year while the after-tax withdrawal is solved (`LATENCY.md`), so multiply the mean of the realistic row by about 360 for the tax time of one path.

Total time of this test: 235 seconds.
