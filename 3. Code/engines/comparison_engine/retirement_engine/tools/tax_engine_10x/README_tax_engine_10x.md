# tax_engine_10x

An exact fast path for the tax calls of the retirement projection. It is not a new tax model and not a new language: it is the same calculation, in the same Python and the same exact `Decimal` arithmetic, without the repeated work around it. Every case, household and client in this folder is synthetic.

**Result in one line:** the same answers as the latest stack on every check we ran, about **6x to 8x faster per tax call** and about **1.9x faster for a whole projection**. It is not 10x per call: state tax and the adapter still run on the original code (see "Why not 10x").

## What it is built on (corrected 1 Dec 2026)

- Baseline: `retirement_engine`, the latest retirement engine, with the tax engine it embeds. `comparison_engine` embeds the same copy (0 files differ). That embedded tax engine is `tax_engine` plus a small edit that accepts CI schema 0.1.1 (two lines in `engine.py`, one in `realizations.py`).
- `tax_engine` (two-life annuity payments from IRS Publication 939 Table VI) is newer than  but is not embedded in the stack yet.  changes `annuity.py` and `rule_cache.py` only. Both were merged into the baseline and the checks were run again (folder `results/with_tax_engine_V12_files/`): same result.
- An earlier version of this folder (first commit of this branch) was built on `retirement_engine` / `comparison_engine` with `tax_engine` and said  was the latest. That was wrong: it was checked against an out-of-date local copy of the repository. This version replaces it.
- This folder holds only what changes: 1 new file and 3 changed files (`changed_files/`, `patch/`). Nothing else is copied, so there is no second copy of the tax data.

## How it gets faster

| # | Change | Before | After |
|---|---|---|---|
| 1 | Look the rules up once | Every call searches the rule tables for brackets, standard deduction, capital-gain limits, NIIT and Social Security thresholds | Read once per (tax year, price level, filing status) from the engine's own policy, then reused |
| 2 | Skip the intermediate record | The adapter builds a nested facts record, the engine validates it, then reads it back | `retirement/fast_federal.py` takes the yearly figures directly (with the adapter's own cent rounding) and does the same arithmetic in the same order, under the same context (40 digits, Inexact trapped) |
| 3 | Skip an unread conversion | State tax converts its full result, including rule traces, to strings; the adapter reads only the status, the issues and the amount | `calculate_state_resident_raw` (new, in `engine.py`) and a `light` switch in `state_pipeline.py` leave the detail unconverted when called by the adapter. The engine's public functions are unchanged |
| 4 | Do not repeat set-up | Every 4-path task rebuilt the tax engine and the yearly rule tables | One engine and one set of rule tables per process (`_SHARED` in `tax_real.py`); per-run state (result cache, notes, counters) stays per run |

Anything the fast path does not cover goes to the original engine, which then answers or refuses exactly as before: married filing separately, self-employment (from 400 USD), early distributions, AMT, additional Medicare, SEPP, REIT, itemized deductions, a filer who can be claimed as a dependent, collectible or section 1256 events, unresolved eligibility, any amount the original would refuse, and any Decimal exception. The fast path never raises. `TAX10X_FAST=0` in the environment switches it off (the original engine only).

## Same results: three checks (details in `results/`)

Run on the baseline above (`results/equivalence`, `results/end_to_end`) and again with the two changed files of `tax_engine` merged in (`results/with_tax_engine_V12_files/`). Both gave the same numbers.

| Layer | What was compared | Result |
|---|---|---|
| 1. Real tax calls | 19,307 calls logged from the 7 test cases; the whole adapter result compared with `==` (fast path against the original call), plus the notes of the run | 0 different |
| 2. Random households | 56,000 random household-years across all filing statuses, price levels 1.0 to 3.7, years 2027 to 2095 (ages), and all 51 jurisdictions, crossing every threshold of the federal calculation; the exception is compared when the original refuses | 0 different |
| 3. Whole projection | 14 runs (7 cases, in 4-path tasks and in one call): every output row, the run flags and the number of tax calls, baseline against this one | 14 of 14 identical |

(In `results/end_to_end/` the two hashes are shortened to their first 20 hex digits.)

The check can fail: changing the NIIT rate by 1 percent, and the Social Security percentage from 85 to 84, on purpose gave 1,255 and 1,913 mismatches out of 5,159 fast-path calls (`results/equivalence/fuzz_break.json` holds the first; the second was run on the first version of this folder).

Fast-path share: 57 of the 19,307 real calls (0.3 percent) went to the original engine; in the fuzz about 36 percent do, by design (it forces married-filing-separately, self-employment and early distributions).

## Speed (three-way test: current, measure version, 10x)

Median of 3 fresh-process runs per case, versions rotated in order; 16 paths run as four-path tasks (as the comparison engine's harness runs them). A laptop-class machine. "Measure version" is change 4 alone.

| Case | Wall s: current / measure / 10x | Wall speedup (10x) | Median call ms: current / 10x | Per-call speedup |
|---|---|---|---|---|
| 1 single retiree | 7.35 / 6.73 / 4.10 | 1.79x | 0.831 / 0.142 | 5.9x |
| 2 working couple | 11.95 / 9.49 / 6.30 | 1.90x | 0.834 / 0.116 | 7.2x |
| 3 early-retired couple, annuity | 5.09 / 3.28 / 2.30 | 2.22x | 0.690 / 0.089 | 7.8x |
| 4 small early-retired couple | 6.11 / 4.14 / 3.17 | 1.92x | 0.697 / 0.097 | 7.2x |
| 5 rich single, concentrated stocks | 12.17 / 11.27 / 7.84 | 1.55x | 0.823 / 0.111 | 7.4x |
| 6 couple still working past 73 | 5.50 / 4.24 / 2.88 | 1.91x | 0.865 / 0.121 | 7.1x |
| 7 early-retired couple, crypto, gold | 11.12 / 7.39 / 5.32 | 2.09x | 0.803 / 0.136 | 5.9x |
| **Total** | **59.3 / 46.5 / 31.9** | **1.86x** (measure 1.27x) | | |

Time inside the tax calls: 33.2 s to 8.6 s (3.87x, which includes the one-off cold start of each process). Later tasks only (the steady state of a long run): 12.9 s to 5.3 s (2.43x). Raw results: `results/latency_3way/`.

## Why not 10x

A fast call takes about 0.09 to 0.14 ms: the federal part about 0.02 ms, state tax about 0.043 ms (about 0.028 ms of it the state calculation itself), the adapter's own work about 0.024 ms (measured on the first version of this folder). State tax is a rule-driven layer of about 1,800 lines for 51 jurisdictions and was not ported. Tax calls are about half of a run's time, so even a much faster tax call caps a whole run at about 2x unless the projection loop itself is also rewritten.

## How to apply it

From the folder that holds `retirement_engine` (a copy of `retirement_engine`, or the one inside `comparison_engine`):

```
patch -p1 < tax_engine_10x/patch/tax_engine_10x.patch
```

or copy the four files of `changed_files/` over the ones of the same path. The patch applies cleanly to the baseline and to the baseline with the two  files merged (tested). The tax engine is the tax team's code: two of the four files are inside it (`engine.py`, `state_pipeline.py`), so adopting this needs their agreement. Their defaults are unchanged: the new method is only called by the adapter, and `light` defaults to False.

## How to re-run the checks

`tools/` holds the scripts; each takes the engine folder, a test-case folder (`persona.json` and `ci.json`), a number of paths and an output file; read the first docstring of each. They write nothing outside the output path you give.

- `equiv_logged.py` (layer 1), `fuzz.py` (layer 2; add `break` for the on-purpose breakage), `e2e.py` (layer 3), `latency_test.py` (speed).

## Not covered

- State tax and the adapter are the original code (see above).
- 16 paths on 7 synthetic test cases, not a full comparison run with hundreds of paths.
- The comparison engine's own tests were not re-run with this engine.
- Anything pushed to the repository after the check of 1 Dec 2026 was not looked at.
