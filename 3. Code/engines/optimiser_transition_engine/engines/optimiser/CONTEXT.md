# optengine 1.1: context for the team (internal; read this first)

All clients, personas, accounts and lots are synthetic (generated). Nothing here is tax, legal or investment advice.

## What it is
A stand-alone Python library: for one client (persona schema 0.9.0 + current investment, CI schema 0.1.0, to the tax lot) it builds
proposed investments (PIs) per strategy, net of tax, exit charges, costs and fees, and marks each PI feasible or not, with the reason.
Step 4 of the LPL "Advisor Investment Transition" problem. No simulation, no ranking, no winner: those belong to the teams that read
the PIs (`docs/INTERFACES.md`). It runs on the team's FINAL data packages only and never imports the older engine (v4.3).

## State (16 Nov 2026)
- Phases 0-6 built. Version 1.1.0. Strategies (11): A1 CVaR options, benchmarks 60/40 / target-date / equal weight, A3 HRP + ERC,
  A5 glide path, A4 TIPS floor, staged half split, staged bracket-filling, A6 goals DP; plus the CI itself ("retain"). Two finishers:
  relax-and-round (default) and MILP.
- Checks (all passing at 18:10 on 16 Nov): unit tests 11/11, 7/7, 9/9, 13/13, 10/10, 8/8 (phases 1-5 + V1.1 data), the new Phase 6
  tests (steps 8/8, strategies 9/9, contracts 9/9, invariants 6/6); the v4.3 parity gate (v4.3's settlement swapped in, test only):
  grid 13/13, strategies 12/12 households, MILP 4/4; generator V2.3 robustness sweep: 71 households generated, 71 ran to the end,
  69 clean (the other 2 are the duplicate-lot-id inputs, rejected cleanly by intake as designed).
- **17 Nov, after the audit round:** every audit fix and owner decision is in CHANGES.md (section "Audit round"); the full gate run (unit tests, v4.3 gates,
  generator batch) was started after the last edit, so the numbers above predate it and the v4.3 gates are EXPECTED to differ on some
  households by design (hard reserve, no implied taxable sales, tax floored at 0, local-tax fix, wash sale across accounts).
- An independent audit of the whole engine (four areas: core, strategies, intake/data, outputs) ran on 16 Nov; reports in `tests/_strat/audit_*.md`, summary in FLAWS.md. Test counts above predate it (the four `test_audit_*.py` files are new).

## Layout
`optengine/` library (steps s1-s5 + s7, `core/` solver and settlement, `strategies/`, `finishers/`, `output/` PI writer, `interfaces/`
TaxModel and CostModel, `lib/` ported intake / screening / market / tax code, `data/` compiled state rules + SYNTHETIC values),
`tools/` (parity gates, robustness sweep, run_all_gates), `tests/`, `docs/`, `CHANGES.md` (every owner decision and fix),
`README.md`, `ASSUMPTIONS.md` (what the engine assumes), `DECISIONS.md` (who decided what, beyond CHANGES.md), `LATENCY.md`, `FLAWS.md`.

## Decisions that shape results (details: CHANGES.md)
D4 A1 grid memoised; D6/P3/P4/OQ1 safe placement per account and pot; D9 deposits as their own instrument, moving like cash (Q1);
C1 settlement inside the caps; F1 outflows respect the A4 floor and liquidity reserve; T1/T2 exact tracking-mode tax branches
(no cash burnt through the LP); S6 a proven infeasible LP is final (no looser solver); G1 account-capability table; G2 one checked
sleeve table; G3 target-date by name and vintage; X1-X6 fixes from the generator sweep. A5 and the target-date benchmark differ
from v4.3 by design (G2, G3: off in the parity gate).

## How to work on it
- Run: `python -m optengine <persona> <ci> <out>`; all checks: `python tools/run_all_gates.py` (RAM-safe, one pass/fail table).
- Needs the five FINAL data packages next to this folder (ASSET, COSTS, TAX, PERSONAS, CI); tests skip or fail without them.
- Test households: generator V2.3 (`Strategy/generator/V2_3/`), data through a folder of links named `generator_data_root/`.
- Rules: no assumptions (ask, with options and a recommendation); gap-fillers labelled SYNTHETIC; log every decision in CHANGES.md;
  data-parameter changes (tax rates, thresholds, costs) only with the owner's approval; keep the code general (no household-specific
  logic); nothing shippable may identify the team, the institute or a person (anonymity.md); no absolute paths in outputs.
- Machine notes: about 1.15 GB of RAM per household; more than ~8 parallel jobs on a 16 GB laptop-class machine risks running out of memory.
