# Phase 0 report: the v4.3 baseline (15 Nov 2026)

**What:** Step 4 v4.3 run on M0–M3 only (no advisor PI, every strategy optengine ports switched on), frozen as plain files
in `tests/reference/<variant>/<household>/` by `tools/make_v43_reference.py`. optengine's regression tests read these files
and never import v4.3 (owner decision O1).

## Households
- **11 generator  households:** `generator_V2_2.py --headless --batch 11 --seed 4300 --n-pi 1 --stress no`
  (seeds 4300–4310; the PI files are ignored);
- **P22:** a batch household where both staging strategies trigger;
- **FIX_4302:** a SYNTHETIC test fixture made from GEN_4302 (`tests/fixtures/FIX_4302_locked_annuity/README.md`):
  - one account is held away (locked lots);
  - the annuity's exit schedule is removed, with its dates kept, so the D108 catalogue default applies.

  No generated CI has a locked account or an annuity with missing terms.

**Variants:**

| Variant | Deposits | Finisher | Runs |
|---|---|---|---|
| `main` | v4.3 `deposit_rate` / `cd_maturity` **off** (the phase-2 gate: steps 1–5 identical *before* D9) | relax_round plugin | 13 |
| `deposits` | v4.3's own deposit method **on** (D9 is measured against both) | relax_round plugin | 4: GEN_4300 and GEN_4307 (a CD maturing within 12 months), GEN_4302 and GEN_4309 (annuities) |
| `milp` | off | MILP finish (v4.3 `relax_and_round` inside it), relax_round plugin off | 4: GEN_4300, GEN_4302, GEN_4309, GEN_4310 |

GEN_4308 has no candidate in any variant (see below), so the `deposits` and `milp` runs use GEN_4309 in its place.

**Saved per run:**
- M0 lot table, accounts, cash flows and household profile;
- M4 base income and rates;
- M1 shortlist, universe, screening log, funnel, criteria and step 12;
- M2 μ, Σ, Black–Litterman terms, κ, drag, and both scenario sets (NPY + SHA-256);
- the full γ × m grid (every point's status, book, tax, cost and solver info);
- every candidate's book, sells, buys, tax, cost, evaluation, flags and plugin log;
- `candidates.csv`: the CI first, then every candidate, with all scalar evaluation fields (incl. P(loss > L)) and **v4.3's own
  D1 risk-rule verdict** (`meets_risk_rule`, `meets_risk_cap`, `risk_rule_note`, weekly volatility and worst fall);
- the weekly return table the risk rule uses;
- the exact config, the solver versions and the timings.

**Settings:**

| Setting | Value |
|---|---|
| Scenario seed | 20261110 (v4.3 `seed`) |
| Python | 3.13.17 |
| cvxpy | 1.9.3 |
| HiGHS | 1.16.0 |
| Clarabel | 0.11.1 |
| SCS | 3.3.1 |
| Size | 184 MB, mostly the scenario arrays (kept out of share zips) |

## Coverage (main; "Candidates" excludes the CI row)
| Household | Lots | Taxable gain $ | Deposits | CD ≤ 12 m | Annuity lots | Assumed exit | Locked lots | Candidates | Half-split | Bracket staged | A6 | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| FIX_4302 | 14 | 76,520 | 1 | 0 | 1 | **1** | **4** | 10 | 0 | 0 | 1 | 181 |
| GEN_4300 | 21 | 71,513 | 2 | **1** | 0 | 0 | 0 | 20 | 1 | 0 | 1 | 283 |
| GEN_4301 | 13 | 16,320 | 1 | 0 | 0 | 0 | 0 | 15 | 0 | 0 | 1 | 65 |
| GEN_4302 | 14 | 76,520 | 1 | 0 | 1 | 0 | 0 | 10 | 0 | 0 | 1 | 45 |
| GEN_4303 | 8 | 7,686 | 1 | 0 | 0 | 0 | 0 | 18 | 1 | 0 | 1 | 30 |
| GEN_4304 | 10 | 88,903 | 1 | 0 | 0 | 0 | 0 | 20 | 1 | 0 | 1 | 66 |
| GEN_4305 | 7 | 23,699 | 1 | 0 | 0 | 0 | 0 | 18 | 1 | 0 | 1 | 78 |
| GEN_4306 | 10 | 2,764 | 1 | 0 | 0 | 0 | 0 | 14 | 0 | 0 | 1 | 233 |
| GEN_4307 | 11 | 45,005 | 2 | **1** | 0 | 0 | 0 | 16 | 1 | 0 | 1 | 71 |
| GEN_4308 | 11 | 203,716 | 1 | 0 | 1 | 0 | 0 | **0** | 0 | 0 | 0 | 583 |
| GEN_4309 | 10 | 33,094 | 1 | 0 | 1 | 0 | 0 | 16 | 0 | 0 | 1 | 118 |
| GEN_4310 | 23 | 65,088 | 1 | 0 | 0 | 0 | 0 | 20 | 0 | **4** | 1 | 137 |
| P22 | 18 | 280,181 | 1 | 0 | 0 | 0 | 0 | 15 | 1 | **2** | 1 | 532 |

**Candidates by family (main):**

| Family | Count |
|---|---|
| A3 HRP | 31 |
| A5 glide | 31 |
| A3 ERC | 28 |
| 1/N | 12 |
| 60/40 | 12 |
| A6 | 12 |
| Defensive | 10 |
| Growth | 10 |
| Balanced | 9 |
| A4 100% | 7 |
| A4 80% | 7 |
| Minimal change | 6 |
| Staged 2-year (half-split) | 6 |
| Staged 2y (bracket room) | 6 |
| Low-cost partial | 5 |
| Target-date | **0** |

**Variants vs main:**

| Variant | Household | Main | Variant |
|---|---|---|---|
| `deposits` | GEN_4302 | 10 candidates | 14 candidates |
| `milp` | GEN_4310 | 20 candidates | 21 candidates |

**Reproducibility (the noise floor of the 1 bp / $1 gate).** The whole baseline was run twice. Every candidate in both runs
agrees to **0.0 bp** on return, CVaR95 and VaR95 and to **$0** on tax and cost, in all three variants, MILP included (its
30 s limit was never reached). Any gap optengine shows is therefore a real difference, not run-to-run noise.

**Risk-rule verdicts (main).** 146 of the 192 candidates pass v4.3's D1 rule. Each failure keeps v4.3's reason, for example:
- "worst back-test fall 11.4% > tolerable loss 8%";
- "less: vol difference interval [+0.39%, +1.60%] not wholly below 0".

The CI itself fails at least one part of the rule in 6 of the 13 households (FIX_4302, GEN_4300, GEN_4302, GEN_4305,
GEN_4307, P22). These
are the reference for `core/risk_rule.py` (phase 3) and the `feasible` mark (phase 5).

**Not covered by any household (left to unit tests):**
- unsellable lots (exit basis "not surrenderable" / "unknown");
- a buildable target-date fund, so the target-date benchmark is only ever regressed as `skipped`;
- a non-qualified annuity surrender.

## Finding: GEN_4308 has no candidate at all
- **Every grid point and every tracking target is infeasible,** and v4.3 returns the CI alone.
- **The CI itself is within the loss limit:** CVaR 7.7% against L = 17%.
- **Cause, confirmed by a re-run without the tax cap:**
  - AWK, a single stock, is $489K, 27% of the book;
  - the 5% per-stock and 20% all-stock caps force its sale: in every cheap no-cap option AWK sits exactly at the cap
    ($90,945, 5.0% of the book), which costs at least **$39,284** of tax;
  - the persona's `max_tax_this_year` is **$34,600**;
  - with the cap removed, v4.3 finds 23 candidates, the cheapest paying $39,284.
- **Owner question** (below), not a porting issue. optengine will report `infeasible` with that reason (rule 5) instead of a
  silent empty list.

## v4.3 issues found
These are logged in `CHANGES.md`:
1. A6 adds health costs despite S9 (no effect in tests: generator  sets health costs to 0).
2. A6 leaves out pre-retirement contributions.
3. An annuity priced by the default keeps a "lot not sold" flag that contradicts its `sellable` mark.
4. Cosmetic: the no-PI identity check is not in the critical list. No practical effect: `rules.py` rejects a persona-id
   mismatch first.

## Where v4.3 is imported
Only `tools/make_v43_reference.py` imports v4.3. It sits in the optengine folder as a test harness that freezes v4.3's results
into `tests/reference/`. The `optengine` package and its tests never import it (O1). It can move out of the folder if the owner
prefers.

## Questions for the owner
1. **GEN_4308-type conflicts** (the stock caps force more tax than `max_tax_this_year`). The choice is what optengine
   returns:
   - **(a)** `infeasible` with the reason, as v4.3 does (**recommended for **, since it matches the regression);
   - **(b)** the stock caps limit only buys and increases, so a held concentrated stock may stay above 5%;
   - **(c)** `max_tax_this_year` becomes soft, with a penalty.
2. **A6 and contributions.** Should A6's yearly spending add pre-retirement contributions as M6 does?
   - **Yes:** closer to M6, a part of the P3 gap;
   - **No:** exact v4.3 parity (**recommended for **, flagged in A6's notes; change in).

## Owner answers (15 Nov 2026)
Both recommendations accepted: GEN_4308-type conflicts return `infeasible` with the reason (O4); A6 keeps v4.3's spending without contributions for, flagged (O5).
