# optengine 1.1: known flaws, limits and open items (internal; 16 Nov 2026)

Status words: **open** (not fixed), **by design** (decided, documented), **fixed** (kept here so nobody re-opens it), **unverified**
(suspected, never reproduced). Every item cites CHANGES.md, the place where the decision or the evidence lives.

## A. The independent audit (16 Nov 2026)
Four audit-and-fix passes ran on 16 Nov (Sonnet agents, one area each, every suspicion confirmed with a script before a fix, a regression
test per fix). Full tables: `tests/_strat/audit_core.md`, `audit_strategies.md`, `audit_intake.md`, `audit_outputs.md`.

| Area | Findings | Fixed | Owner decisions applied | Still open (here, not repeated elsewhere) |
|---|---|---|---|---|
| Core solver | 14 + S18 (5 High) | 11 | Q-A..Q-E | C12: the exact-tax loop may double-count annuity ordinary income (no fixture has `annuity_gain_fraction` > 0); two Low items |
| Strategies | 18 (1 High) | 7 + S18 | Q-S1..Q-S3, G2b | S14: `max_options` caps only the "Balanced" label; S16: `need_profile` crashes if the horizon is before today's age (not reachable from the generator, caught by the engine) |
| Intake / data | 21 (1 Critical: local tax) | 12 | Q1..Q8 | I16: two pre-tax-deferral definitions in the code; I17: the FDIC series rows are assumed present; I19: a stated gross expense ratio 0.0 with a null net still reads as missing; Q5: the 65+ age mechanism exists (`age_basis: year_end`) but no state rule file sets it |
| Outputs / tests / docs | 20 (1 High: wash flag) | 15 | Q-O1..Q-O4 | shipped `test_invariants` imports `tools/robustness.py` and can only skip in a copy without it; turnover differs by $41-83 on 2 staged-plan rows |

**Not covered by any audit:** a full `run_cli` on HSA, 529, equity-compensation, held-away or restricted households and on a surrendered
annuity needing a new taxable account (writer paths read only); schema validity of new stock / crypto / TIPS / REIT / deposit-sweep holdings in
every account type (the sleeve rule was round-tripped on one fixture fund); the MILP finisher end to end with an A4 floor or whole contracts;
married filing separately with joint-owned income; inherited IRA 10-year rule, equity compensation, 529 / ABLE / UTMA, 457(b), HSA tax rules;
staged plans on households with no taxable pot, a surrendered annuity or a refund (the short-settlement drop path is read-checked only).

**Verification after the audit fixes:** see CONTEXT.md (the full gate run: unit tests, v4.3 gates, generator batch). The v4.3 gate is
EXPECTED to differ on tracking / settlement-heavy households now (hard liquidity reserve, no implied taxable sales, tax floored at 0,
local-tax fix, wash sale across accounts, after-tax need); each difference is a decision row in CHANGES.md.

## B. Open
| # | Flaw / limit | Effect | Where |
|---|---|---|---|
| B1 | Data licences unconfirmed: `optengine/data/reference/` (9 MB) holds public third-party tables copied from the team packages | cannot be redistributed until someone confirms the licences | docs/SHIPPING.md |
| B2 | The generator coupon text for individual Treasuries is "0.041%" (probably meant 4.1%) | cosmetic in the CI; the engine does not use it | generator V2.3 (teammate) |
| B3 | 7 of 78 sweep shapes could not be generated (test mutators: no account to retype, or a schema-invalid combination). By shape, both seeds failed for **HSA** and **529**, so those two account types were never run end to end; one of two failed for restricted scope, 403(b) and equity compensation | HSA and 529 accounts are untested; the others have one run each | tools/robustness.py, sweep results (internal) |
| B4 | The sweep covers 71 households, not hundreds of seeds | rare shapes may still crash or be mis-priced | CHANGES.md 5b |
| B5 | Long tail: the slowest households take 15-43 minutes | runtime, not correctness | LATENCY.md |
| B6 | Every figure is nominal; there are no inflation-adjusted figures | the organisers asked for real vs nominal labels: all are labelled nominal | candidates_legend.csv |
| B7 | The testbench still drives v4.3 on generator V2.2 (persona schema 0.6.0); it cannot read V2.3's 0.9.0 personas | the team app does not show optengine results | ORGANIZE_MANIFEST (7th pass) |
| B8 | The shipped copy cannot run without the five FINAL data packages next to it; tests skip or fail without them | a judge needs the packages | docs/SHIPPING.md |

## C. By design (owner decisions; changing them changes results)
| # | Item | Decision |
|---|---|---|
| C1 | Wash-sale flag is holding-level (the CI schema has no lot-level flag) | kept as built; reason in `assumptions_log.json` |
| C2 | Step-12 fund pricing (C2 switch tax) ignores the wash-sale rule that M3 applies | kept as v4.3, flagged (CHANGES.md issues table) |
| C3 | A6 goals DP leaves out pre-retirement contributions (O5) | kept as v4.3, noted in A6's output |
| C4 | (superseded, owner Q-C 16 Nov) the settlement no longer trims a held taxable position, other than the cash sweep or a deposit; a taxable shortfall is flagged `short` and re-solved with a reserve | `audit_core.md` |
| C5 | When buys are split over several accounts, the extra SAM tickets are not priced in the book | flagged on the PI (P3) |
| C6 | 57 of 210 grid books in the old test set reported "exact-tax loop did not converge in 4 iterations" | same as v4.3, flagged per book |
| C7 | A5 and the target-date benchmark differ from v4.3 on some households (G2, G3) | on by default, off in the parity gate |
| C8 | Under-100k Arkansas tax table is not modelled; the 100k-and-over schedule is used for everyone (A1) | owner chose A |
| C9 | The deposit variant of the parity gate is measured, not matched (Q1: deposits move like cash) | documented |

## D. Fixed (do not re-open)
v4.3 LP burnt taxable cash in tracking mode (T1, T2); phantom buys of non-buyable funds (T1 family); solver chain went on after a proven
infeasible, once returning a $1.08M-wrong book (S6); A4 floor broken by settlement (F1); caps broken by settlement (C1); half split
ignored outside cash and took refunds back (Q3); cash crossing pots (P4, OQ1); deposits costed like securities (Q1); ticker-less
Treasuries crashed intake (X5a); `KeyError: CASH_SWEEP` (X5b); duplicate lot ids crashed pricing (X5c); a crash left no `run.json` (X5d);
A6 day-0 book broke the single-stock cap (X1); exact tax above `max_tax_this_year` (X4); tax variable above its bound (X3, T2).

## E. Not checked at all
Linux / macOS; Python other than 3.13; hundreds of generator seeds; a household of more than a few hundred lots; the engine
against real (non-synthetic) data; the optional MILP finisher on the sweep (only the 4-household MILP gate); idle-machine timings.
