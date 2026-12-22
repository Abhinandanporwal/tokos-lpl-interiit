# Benchmark (Person 3)

Tool: `python -B tools/benchmark_tax_engine.py [--workload small|medium|large|all] [--repeats N] [--memory] [--out PATH]` (`--out` never replaces an existing file). Test: `tests/test_team3_benchmark.py` (3; it checks determinism and the correctness checksums, never timings).

## What is measured
Cold engine start (first construction in the process, includes loading the policy); then on a reused engine: run-context check, event processing (lot ledger, wash sales, term, distributions), annual federal calculation (including building the facts), and serialization. Median and 95th percentile over the repeats. Every repeat must give the same correctness checksum or the run stops (a faster wrong answer is not a result).
Workloads are generated deterministically: a few assets with one large opening lot each, then a repeating pattern of sale, purchase and dividend, so wash-sale windows are exercised: small = 3 assets, 30 events; medium = 20 assets, 600 events; large = 60 assets, 3000 events.

## Machine
CPython 3.14.7, Windows 11, 20 logical CPUs, one run of 3 repeats per workload on 14 Nov 2026. Timings are for this machine and these workloads only. No performance budget is set (the workflow says to set one after measuring, with the team).

## Finding and fix
First measurement: event processing was the bottleneck and grew faster than the number of events (3 ms per event at 30 events, 6.7 ms at 600). A profile showed 99% of the time inside `Policy.find`, a full scan of the policy rows, called three times for every sale to fetch the same holding-period rules. Fix: `annual_tax/rule_cache.py` remembers each distinct lookup for ONE batch only (never on the provider, never across calls, copies handed out). The provider still does not cache, as its author intended. Results are unchanged: the correctness checksums and results are identical before and after on all three workloads, and all earlier tests pass.

| Workload | Events | Event processing before (median ms) | after | Total after (median ms) |
|---|---|---|---|---|
| small | 30 | 96.4 | 31.1 | 32.0 |
| medium | 600 | 3101.4 | 40.7 | 51.6 |
| large | 3000 | 8709.0 | 77.3 | 135.1 |

After the fix, the large workload splits roughly: ledger 77 ms, federal calculation 26 ms, serialization 29 ms. Cold engine start is about 450 ms (policy loading).

## Remaining bottlenecks (not changed here)
- A batch still pays about 30 ms, which is a handful of full-table `Policy.find` scans (one per distinct rule, about 8 ms each). An index in the policy loader would remove it; that file is Person 2's.
- Cold engine start (about 450 ms, policy and bundle loading): Person 2 and Person 3.
- Federal calculation and serialization grow with the number of capital events; neither is a concern at these sizes.

## Checksums
`small` `006475d2aa91b67f`, `medium` `38275074cf103bdf`, `large` `38ff3e0b9a3f4bad`. They cover status, tax, counts of sales, income records and lots, and the short and long net gains.
