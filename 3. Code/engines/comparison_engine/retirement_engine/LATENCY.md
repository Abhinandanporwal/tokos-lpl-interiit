# Latency

Measured 2026-11-19 by `tools/measure.py`. Machine: Windows-11-10.0.26300-SP0, Python 3.14.7. Rerun the script to refresh this file; it measures, it never estimates. Worst cases (many events, many records, every state): `LATENCY_STRESS.md`, from `tools/stress_latency.py`.

## The tax engine, one yearly call (milliseconds)

Over the 108 runs of `TAX_ENGINE_CHECK.md` (54 personas, two situations; each call is a different household).

| Part | average | median | 95th percentile | slowest | fastest |
|---|---|---|---|---|---|
| Federal return (108 calls) | 29.5 | 35.7 | 52.5 | 57.4 | 0.4 |
| State tax (asked on every call) (108 calls) | 0.4 | 0.3 | 0.4 | 14.3 | 0.1 |
| Both, including the adapter (108 calls) | 30.0 | 36.1 | 52.9 | 57.8 | 0.6 |

Starting the tax engine once (loading its rules): 0.44, 0.49, 0.43 seconds.

## The retirement engine, one full run to age 100 on the fixed-rate path (seconds)

| Test case | Years projected | Whole run | Tax engine calls | Time inside the tax engine | Average per call (ms) | Slowest call (ms) | Repeat requests answered from memory |
|---|---|---|---|---|---|---|---|
| case_1_single_retiree | 22 | 9.2 | 196 | 8.4 | 43.03 | 55.4 | 22 |
| case_2_working_couple | 60 | 11.8 | 247 | 10.9 | 44.33 | 60.39 | 25 |
| case_3_early_retired_couple_with_annuity | 39 | 4.2 | 126 | 3.7 | 29.46 | 41.46 | 22 |

## What this means for many simulated paths

The tax engine answers about 33 calls a second on this machine (average call 30 ms). The most calls per projected year in the runs above is 8.9. A projection of 40 years therefore needs about 356 tax calls per path, or about 10.7 seconds of tax time per path. At 1,000 paths that is about 178 minutes if nothing is shared between paths (repeat requests are answered from memory only inside one run).
This is arithmetic on the measurements above, not a measurement of a 1,000-path run.
