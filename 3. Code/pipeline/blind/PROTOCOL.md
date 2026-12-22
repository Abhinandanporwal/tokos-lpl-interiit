> Historical note (2 Dec 2026): this protocol and `blind_read.py` were written for optimiser V11 and comparison V27 (the B0 checker path defaults to comparison V27 and reports B0 as not run when it is absent; B2 reads the `us_large_cap` average). They were not updated for optimiser V23 / comparison V32.

# Blind test of the final stack (pipeline V2): pre-registered protocol

Written 30 Nov 2026, **before** any blind set exists or is run. The rules below are fixed now. Any change to an engine after a blind read makes a new version, which needs a NEW blind set (`make_blind_set.py` draws a fresh one in minutes). A set that has been read is spent.

## Why a new set is possible now
The three fresh sets of V1 (FR, GB, HC) were spent. Generator V2.5 makes new households from the real persona records (anchored, with noise), now including variable annuities. Its seed is drawn at random when the set is made and written into the set's manifest, so nobody chose it, and the set can be rebuilt exactly.

## The stack under test
- Generator V2.5 (households)
- Optimiser V11 (candidates)
- Selection: the `menu` rule (top 3 by advantage plus one risk anchor)
- Comparison V27 on three seeds (V21's decision logic unchanged; V22 corrected the back-test bands; V25 prices an advisor record through the transition gateway; V26 shows the income rider a switch gives up; V27 embeds retirement V22: the same answers, faster), with:
  - the end age set by "auto" (the later of 100 and the client's mortality horizon);
  - the per-fund beta layer;
  - annuities from synthetic package v2.1;
  - the median wealth criterion;
  - no weights.
- Three-seed delivery (`stable_decision.py`).

## Criteria (all must pass; each is checked by `blind_read.py`, nothing by hand)
| # | Criterion | Pass if |
|---|---|---|
| B0 | No impossible number | the comparison engine's `tools/sanity_check.py` finds no error in any result of the run (non-finite numbers, probabilities outside 0..1, negative wealth, a missing verdict, a switch to a portfolio failing a gate). Added 30 Nov 2026, before any blind set was read |
| B1 | Completeness | every client of the set has a delivered decision (no crash, no missing seed) |
| B2 | No implausible gain | for every delivered switch: median after-tax end-wealth gain ≤ moved dollars × ((1 + equity real return)^years to the last age − 1); equity real return = the projection's own `us_large_cap` average (RE-36), so the bound is the most the moved money could plausibly earn |
| B3 | Planted proposals | the generator's planted *should-lose* proposal (costliest funds, full turnover, extra fee) is never delivered |
| B4 | Suitability | no delivered switch fails a gate on any seed; no switch for a "less risk" client has a deeper worst fall than the current portfolio |
| B5 | Robustness | reported, not a pass/fail: the share of delivered switches graded HIGH (robust at two standard errors on all seeds) |

## Reading rule
`blind_read.py` writes `BLIND_READ.md` with every criterion, the clients behind each failure, and the set's manifest (seed, generator version, date). The result is reported as it comes out. A failure is disclosed, not fixed on the same set.
