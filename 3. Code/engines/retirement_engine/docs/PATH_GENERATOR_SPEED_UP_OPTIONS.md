# Speeding up the simulation: options and measurements (19 Nov 2026)

Question from the project owner: 2,226 paths (the count the path-count study asks for) must not take about 20 s per 1,000 paths; is a stored bank of 10,000 pre-generated paths a good idea?
Source: a sub-agent (Sonnet, high effort) measured this on the team laptop (8 physical / 16 logical cores, already about 50% busy with other jobs, so every timing is pessimistic) in a scratch copy; **nothing in the generator or the engine was changed**, and I have NOT re-run its measurements. Items marked ESTIMATE were not measured.

## 1. Where the generator's time goes (60-year horizon, 200 paths, one process: 4.2 s = 21 ms a path)
| Stage | Share |
|---|---|
| `np.interp` (normal score to Student-t shock, 11 classes) | 49% |
| Daily GARCH/GJR/EGARCH recursion (252 steps x 61 blocks) | 26% |
| Output as a list of dicts | 9% |
| PCG64 normals (per-path loop) | 7% |
| Contract check of the scenario set | 4.5% |
| Copula matrix product and clip | 3% |
| Monthly map, slow components, caps, exp, setup | about 2% |

The single-stock layer is negligible (0.035 s for 3 tickers). The list-of-dicts output takes about 1.3 GB of memory at 2,226 paths (167 MB as an array).

## 2. Speed-ups that keep the statistics (prototype differs from the original by at most 7e-15; path p is the same whatever the chunking)
| Step (cumulative, 200 paths, one process) | ms per path | Factor |
|---|---|---|
| Original | 24.4 | 1.0 |
| Restructured recursion + array output (no list of dicts, no contract check) | 18.1 | 1.35 |
| + direct index on the uniform grid instead of `np.interp` | 8.2 | 3.0 |
| + 8 worker processes (same per-path streams) | 2.4 | about 10 |

At 2,226 paths: about 54 s today, 5.4 s (warm) to 7.3 s (cold) with all three plus 8 workers. float32 is NOT safe (error 7e-7 on 60-year growth). Changes that would alter the output (not prototyped): simulating months instead of 21 daily steps (ESTIMATE about 20x faster but loses volatility clustering), a coarser interpolation grid, the t copula (about 2x slower in the original).

## 3. The idea of a stored bank of 10,000 paths
Verdict: **it works, but it is unnecessary once the generator is fast.** It saves about 5 s of a 2,226-path request, which is about 0.1% of a real-tax run.
- Store the zero-mean log shocks (11 classes), not returns: 1,000 paths x 900 months = 39.6 MB (float32) or 79.2 MB (float64); 10,000 paths ESTIMATE 396 MB or 792 MB; compression gains only 4 to 6%. Reading 1,000 paths takes 0.02 to 0.04 s (memmap); turning logs into returns 0.11 s.
- The extension property is kept (a 721-month slice of a 900-month bank equals a fresh run to 5.8e-15). No bias if the first N paths are used without selection; all clients then share the same sampling noise (the same as one seed for every comparison, RE-16), so one unlucky bank affects all clients equally.
- Still request-specific: the inflation calendar or the client's rate, single-stock shocks (seeded by seed, path, ticker; about 0.4 s), the horizon slice; `volatility_scale` and the return table can be applied at read time.
- A different bank is needed after any change to the copula, copula_df, dependence_weight, caps, variance_ceiling, monthly_adjustment, slow_component, the seed, the calibration or the code.
- **Not good for:** horizons beyond 900 months; a precision of +/-1 point or tighter (8,904 to 9,604 paths, +/-0.5 point needs 35,000 or more; the bank barely covers or does not cover it); any non-default setting; the t copula; stale data after a recalibration.

## 4. The real bottleneck is the engine's tax calculation, not the generator
- **MEASURED by the sub-agent:** about 93% of a real-tax path (31 of 33 s profiled) is in `tax_engine/annual_tax/policy.py`, `Policy.find`, a full linear scan of all fact rows (65 million dictionary lookups). Patched in memory only (an index by filter key; same rows, same order): one path 16.45 s to 1.59 s (0.7 s of it start-up), about 0.24 s per path over 100 paths (about 50x per path); the path rows and summary were identical on the same set. About 15 lines of change; **the tax code is the tax team's: it needs their agreement** (a comment there says rows may be mutated by tests, so the index must be reset in that case).
- A process pool across paths: 8 processes x 20 paths on the patched engine, 160 paths in 8.9 s, 4.4x over one process.
- ESTIMATE: sequential stopping (add batches of 250 paths or more until the 95% interval half-width is 2 points or less) needs 1.0 to 2.5 times fewer paths than the fixed 2,226 (878 for the safest case); small optimism from checking repeatedly.
- ESTIMATE: a control variate (all paths with tax off, real tax on a random subsample; p = p_none + mean of the difference) gains an amount that depends on how often tax flips an outcome: measure that first.
- ESTIMATE: antithetic or stratified sampling gains about 1.1 to 1.5x, breaks path independence (the interval formula changes): low priority.
- MEASURED: caching tax calls across paths gives no gain (keys are rounded to cents; 15.9 s a path on a random unpatched run).

## 5. Recommended plan (the owner decides)
1. Index `Policy.find` in the tax engine (about 10x on the engine, identical output; needs the tax owner's agreement).
2. A process pool over paths (8 workers, each its own generator and engine, same SeedSequence streams).
3. Switch the generator to the array version (replace `np.interp` by a direct grid index, restructure the recursion, array output, no list of dicts); the engine needs yearly sets: compound 12 months with `np.prod`.
4. Skip the bank; add sequential stopping later if needed.

Expected time for 2,226 paths on this 16-core laptop:
| Case | Today | After the plan |
|---|---|---|
| Tax off | about 2 min (generator about 54 s + engine about 67 s) | about 20 to 25 s (ESTIMATE) |
| Real tax | 7.7 to 9.8 h in one process; about 1.8 to 2.2 h on 8 workers (ESTIMATE) | about 2 min on 8 workers (extrapolated from the 160-path run) |

## 6. Measured by me, generator alone, 7 test cases (19 Nov 2026, 2,226 paths per request, seed 1, last age 100, one request, warm disk cache, nothing else running)
Original = `generate_monthly` + contract check + single-stock layer of the  folder, one process. Optimised = the sub-agent's prototype (Gaussian copula only), 1 process and 8 workers (cold pool). Bank = a stored bank of 10,000 paths x 900 months x 11 classes (float64, 792 MB, built in 29.4 s on 8 workers), first 2,226 paths sliced, `exp` to the 13 class returns ("array"), plus conversion to the engine's list-of-dicts format and the calendar inflation ("engine format"); single stocks are computed per request.
| Case | Months | Original (s) | Optimised 1 proc | Optimised 8 workers | Bank, array | Bank, engine format + stocks | Original / bank (engine format) |
|---|---|---|---|---|---|---|---|
| case 1 | 265 | 16.0 | 6.7 | 3.3 | 0.10 | 0.95 | 17x |
| case 2 | 721 | 42.2 | 17.9 | 6.4 | 0.25 | 2.50 | 17x |
| case 3 | 469 | 26.8 | 11.8 | 4.7 | 0.18 | 1.64 | 16x |
| case 4 | 541 | 31.1 | 13.5 | 5.2 | 0.20 | 1.89 + 0.51 stocks | 13x |
| case 5 | 313 | 18.6 | 7.9 | 3.7 | 0.13 | 1.13 + 0.43 stocks | 12x |
| case 6 | 265 | 15.4 | 6.8 | 3.3 | 0.11 | 0.95 | 16x |
| case 7 | 529 | 29.8 | 13.2 | 5.1 | 0.19 | 1.79 | 17x |
The bank slice equals the original generator's output to 2.7e-15 (20 paths x 265 months). About 90% of the bank's engine-format time is the conversion to a list of dicts: an engine that reads arrays would take the "array" column. Not measured: a cold disk read, a client's own inflation rate, the t copula, horizons beyond 900 months, bank rebuild after a recalibration.
