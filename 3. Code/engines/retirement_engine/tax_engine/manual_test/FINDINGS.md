# What manual testing has found (14 Nov 2026)

Two things were found by working answers out by hand and by a throwaway property fuzz. One is a **known limitation that is NOT fixed**. One was a real defect that **is fixed** (small change, easy to revert).

## 1. KNOWN LIMITATION, not fixed: a loss created by an earlier wash-sale adjustment is not checked for its own wash sale
**Where you see it:** the shipped Case A shows exactly one `[DIFF]`: stage 3, sale `S3:BBB-2`, `wash_status`. Your hand label is `final_no_wash` (a loss that was checked and has no replacement); the engine says `not_applicable_no_loss`. Every number, including the final tax (15,887.80), still matches.

**Why:** S3 sells 20 units of lot BBB-2. BBB-2 is a wash-sale replacement lot for the loss on S2, so 900 of that loss moved into BBB-2's basis. Only with that extra basis does S3 show a loss (-300). The ledger analyses wash sales once, on the first pass, using the raw basis, where S3 was a gain. So S3 is never checked for its own wash sale.

**Consequence (variant A-7):** add a re-buy of 10 BBB nine days after S3. By hand, half of S3's loss is disallowed (300 x 10 / 20 = 150). The engine disallows nothing, so the loss is fully allowed and **tax is understated** in that kind of chain. It needs three events in a row (loss, partial re-buy, sale of the re-bought lot at a loss, re-buy again), so it is uncommon, but it is a wrong number.

**A fix was tried and rejected:** repeat the analysis until the matches stop changing. A throwaway fuzz of 3,000 dense random batches showed about 10% never settle (the disallowed amounts keep growing round after round), because a lot that replaces one sale may itself have been sold earlier, so changing its basis changes that earlier sale's loss. The original code processed all of those batches; the "fix" would have turned them into whole-batch refusals. Reverted. A correct fix needs a chronological, incremental design and its own review (the supplied design notes in `ASSUMPTIONS.md` T1-11 and T1-16 describe the current matching rules).

**What protects you meanwhile:** `tests/test_team1_wash_chain.py` states the hand answer and is marked expected-failure (3 tests), so the suite documents the gap and will flag it the day it is fixed. The kit reports the difference (variant A-7).

**Options:** (a) leave it documented (current state); (b) have a reviewer design the incremental fix.

## 2. FIXED: selling out a position after pro-rata partial sales was refused
**Found by:** a 6,000-case property fuzz (1 in 6,000 dense batches).
**Symptom:** two lots bought on the same day (say 7 and 22 units), sold in several steps (10, then 10, then 9), and the last sale takes exactly what is left: the whole batch was refused with `insufficient_units`.
**Cause:** the same-day pro-rata split (T1-4) of 10 units across 7 and 22 is not a finite decimal, so the remaining units added up to the exact remainder only to about 1e-57, and the exact comparison saw the last sale as fractionally too big.
**Fix** (`annual_tax/lot_ledger.py`, three lines, ASSUMPTIONS T1-29): a sale within 1e-40 units of everything held sells everything. Selling genuinely more is still refused; a real remainder (even 1 unit) is kept.
**Hand check:** lots 7 (basis 70) and 22 (basis 220), same date, 10 per unit. Selling all 29 units in any steps uses 29 x 10 = **290** of basis and leaves **no lot**. `tests/test_team1_sellout_dust.py` checks four step plans; breaking the fix makes them fail. The same fuzz now gives 0 problems in 8,000 batches (units and basis conserved, loss disallowance between 0 and the loss, results identical when repeated).
**To revert:** remove the `UNIT_DUST` lines in `select_fifo` and the four tests.

## Notes on how these were checked
- Expected values for the kit cases and variants were worked by hand before the engine was run on them. All numbers agreed except the S3 label above, which led to finding 1.
- The earlier exact-fraction recalculations (8,000 wash-sale cases, 8,072 IRA/annuity cases) pre-date this round; they did not cover chained wash sales or same-day pro-rata sell-outs.
