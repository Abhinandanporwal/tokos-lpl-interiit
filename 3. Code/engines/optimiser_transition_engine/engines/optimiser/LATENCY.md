# optengine 1.1: latency and memory (measured 16 Nov 2026, a laptop-class machine)

A laptop-class machine; each household in its own process, single-threaded BLAS,
6-10 households in parallel (so these are loaded numbers: a lone run is faster).

## One household, whole run (`python -m optengine`, every strategy + step 7 PIs), 71 generator V2.3 households
| | seconds |
|---|---|
| median | 397 (6.6 min) |
| 90th percentile | 900 (15 min) |
| slowest | 2,580 (43 min) |

Peak memory per household: about 1.15 GB (range 1.11-1.15 GB).

## Where the time goes (median per household)
| Part | seconds |
|---|---|
| Step 2 market data (scenarios, covariance) | 54 (p90 60) |
| A1 CVaR grid + options | 8 (p90 28) |
| A3 HRP / ERC | 12 / 11 (p90 29) |
| A5 glide path | 14 (p90 43) |
| A6 goals DP | 11 (p90 40) |
| Benchmarks (3) | 4 each (p90 14) |
| A4 TIPS floor | 6 (p90 76, max 240) |
| Staged plans | < 1 (they reuse the A1 grid) |
| Step 7 PIs + round trip (about 20 PIs) | 28 (p90 146, max 182) |

The A1 grid (20 solves) is shared by A1, the staged plans and A6; it is solved once per client. Strategy times above are what each
strategy adds on top. The long tail (15-43 min) was not profiled. Likely causes (a guess): many accounts or tax lots, since the exact-tax loop prices the
sale list through the TaxModel on every iteration, and the three-branch tracking solve (T2) runs three LPs per tracking solve.

## Gates and suites
| Run | Wall time |
|---|---|
| Unit test files (10 + 4 new), in parallel | about 10 min |
| v4.3 parity gate, main variant (12 households, 8 jobs) | about 25-30 min |
| v4.3 parity gate, MILP variant (4 households) | about 15 min |
| Generator sweep, 71 households, 8-10 jobs | about 60-70 min |

## What speeds it up
- More parallel households (each is single-threaded): near-linear up to about 8 on 16 GB.
- `--strategies a1_cvar_options,...` to run only some strategies; `--finisher none` skips the rounding step.
- For comparison, the reference v4.3 engine took about 340 s for one test household (GEN_4300, steps M0-M3 only, no PI writer); the
  two were not timed on the same machine load, so treat this as a rough order of magnitude only.

Not measured: a single household alone on an idle machine; cold-start import time; Linux / macOS.
