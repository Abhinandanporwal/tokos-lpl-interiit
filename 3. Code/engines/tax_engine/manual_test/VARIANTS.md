# Hand-worked variants

Each variant is an edit to a case plus the answer worked out by hand (arithmetic shown). The numbers were worked before the engine was run. The engine agreed with all of them except one wash-sale label in the unedited Case A and the chain in A-7 (a known engine limitation, see `FINDINGS.md`). Apply an edit in your `my_cases` copy, type the expected values into `locks.json`, run the kit. (`tests/test_team3_manual_kit.py` runs each variant automatically on a temporary copy.)

Reminder of the unedited Case A: income events add 6,550 (dividends 400 + 150, annuity 2,000, IRA 4,000); lots left AAA-2 50 units / 4,000, BBB-2 10 units / 800; short +1,990, long +5,780; tax 15,887.80. See `cases/A_events/WORKSHEET.md`.

## Case A

### A-1: no wash sale (delete events P1 and S3)
Without the re-buy, S2's loss stays whole. Short +1,990 (S1 AAA-2). Long = 6,980 (S1 AAA-1) - 1,800 (S2) = **5,180**. Total 7,170; preferential gain 5,180; ordinary gain 1,990. S2: gain -1,800, disallowed 0, adjusted -1,800, status `final_no_wash`.
AGI = 106,550 + 7,170 = **113,720**; taxable = 113,720 - 16,100 = **97,620**; preferential = 400 + 5,180 = **5,580**; ordinary = 97,620 - 5,580 = **92,040**.
Ordinary tax = 1,240 + 4,560 + 22% x 41,640 (9,160.80) = 14,960.80. Preferential tax = 15% x 5,580 = **837.00**. Sum 15,797.80. All-ordinary: 5,800 + 22% x (97,620 - 50,400 = 47,220) = 5,800 + 10,388.40 = 16,188.40. Lower = **15,797.80**. Lots left: AAA-2 50 / 4,000 only.

### A-2: low income, the 0% zone (household `noncapital_income` 30000)
Income = 30,000 + 6,550 = 36,550; AGI = 36,550 + 7,770 = **44,320**; taxable = **28,220**; preferential 6,180; ordinary = 22,040.
Ordinary tax = 1,240 + 12% x (22,040 - 12,400 = 9,640) = 1,240 + 1,156.80 = 2,396.80. Preferential: ordinary 22,040 is below 49,450, and 49,450 - 22,040 = 27,410 is more than 6,180, so all of it is at 0%: tax 0. All-ordinary: 1,240 + 12% x (28,220 - 12,400 = 15,820) = 1,240 + 1,898.40 = 3,138.40. Lower = **2,396.80**.

### A-3: a prior short-term carryover (household `prior_carryovers.short` 5000)
Short net = -5,000 + 1,990 = **-3,010**; long 5,780; total **2,770**; preferential gain = smaller of 5,780 and 2,770 = **2,770**; ordinary gain 0; loss deduction 0; carryovers 0 and 0 (the long gain absorbs the short loss).
AGI = 106,550 + 2,770 = **109,320**; taxable = **93,220**; preferential = 400 + 2,770 = **3,170**; ordinary = **90,050**.
Ordinary tax = 5,800 + 22% x (90,050 - 50,400 = 39,650) = 5,800 + 8,723 = 14,523.00. Preferential = 15% x 3,170 = 475.50. Sum 14,998.50. All-ordinary: 5,800 + 22% x 42,820 (9,420.40) = 15,220.40. Lower = **14,998.50**.

### A-4: a net loss over 3,000 (event S1 `gross_proceeds` 3000)
Net proceeds = 3,000 - 30 = 2,970 = 19.80 per unit. AAA-1: 100 x 19.80 = 1,980; gain 1,980 - 5,000 = **-3,020** (long). AAA-2: 50 x 19.80 = 990; gain 990 - 4,000 = **-3,010** (short). No AAA was bought in the window, so no wash sale (`final_no_wash`).
Short net = -3,010. Long net = -3,020 - 900 - 300 = **-4,220**. Total = **-7,230**. Preferential gain 0, ordinary gain 0. Loss deduction = smaller of 3,000 and 7,230 = **3,000**.
Carryover: short = 3,010 - 3,000 - 0 = **10**; long = 4,220 - 0 - 0 = **4,220** (total 4,230 = 7,230 - 3,000).
AGI = 106,550 - 3,000 = **103,550**; taxable = 103,550 - 16,100 = **87,450**; preferential = qualified 400 only (no preferential gain); ordinary = **87,050**.
Ordinary tax = 5,800 + 22% x (87,050 - 50,400 = 36,650) = 5,800 + 8,063 = 13,863.00. Preferential = 15% x 400 = 60.00. Sum 13,923.00. All-ordinary: 5,800 + 22% x 37,050 (8,151) = 13,951.00. Lower = **13,923.00**.

### A-5: net investment income tax (household `noncapital_income` 200000; `niit` = applies, magi 214320, investment_income 8000)
Income = 206,550; AGI = 206,550 + 7,770 = **214,320**; taxable = **198,220**; preferential 6,180; ordinary = **192,040**.
Ordinary tax = 1,240 + 4,560 + 12,166 (22% x 55,300) + 24% x (192,040 - 105,700 = 86,340) (20,721.60) = **38,687.60**. Preferential = 15% x 6,180 = **927.00**. Sum 39,614.60. All-ordinary: 17,966 + 24% x (198,220 - 105,700 = 92,520) (22,204.80) = 40,170.80. Lower = **39,614.60**.
NIIT = 3.8% x the smaller of 8,000 and (214,320 - 200,000 = 14,320) = 3.8% x 8,000 = **304.00**. Total = 39,614.60 + 304.00 = **39,918.60**.
(The 8,000 and 214,320 are what you declared; the engine does not derive them from the events.)

### A-6: selling more than you hold (event S1 `units` 250)
AAA holds 100 + 100 = 200 units, so selling 250 is impossible. The whole batch is refused. Lock the `outcome` stage: status `needs_input`, ledger status `invalid`, blocking issue `ledger_not_processed`, ledger issue `insufficient_units`. Stages 3 to 9 show `[BLOCKED]`; that refusal counts as working.

### A-7: a chained wash sale (add this event) - KNOWN ENGINE DIFFERENCE
```
{"event_id": "P2", "event_type": "purchase", "owner_id": "me", "account_id": "brk", "asset_id": "BBB",
 "effective_date": "2026-12-10", "lot_id": "BBB-3", "units": "10", "gross_amount": "600"}
```
S3's loss (-300 on 20 units) only exists because S2's disallowed 900 went into BBB-2's basis. P2 is 9 days after S3, so 10 of the 20 units sold are replaced: by hand, disallowed = 300 x 10 / 20 = **150**, adjusted **-150**, status `final_adjusted`. BBB-3 basis = 600 + 150 = **750**, start date 2025-01-10. Long net = 6,980 - 900 - 150 = **5,930**; total **7,920**.
Check: opening basis 19,000 + purchases 2,100 - basis sold 16,600 + loss moved into lots 1,050 = 5,550 = AAA-2 4,000 + BBB-2 800 + BBB-3 750.
**What the engine does today:** disallows nothing for S3 (loss -300 allowed in full), BBB-3 basis 600. The kit shows `[DIFF]` in stages 3, 6 and 8. This is the documented limitation in `FINDINGS.md` (tax understated in such a chain), not a mistake in your hand work.

### A-8: a return-of-capital part (add this event)
```
{"event_id": "D2", "event_type": "distribution", "owner_id": "me", "account_id": "brk", "asset_id": "AAA",
 "effective_date": "2026-11-10", "tax_bucket": "taxable", "components": [{"character": "return_of_capital", "amount": "100"}]}
```
The engine does not model return of capital (no history of when it is paid). That record has no character: stage 4 shows it as `D2:no_character` with `inclusion_status unsupported` and reason `character_not_modelled`. Household income then cannot be stated, so `noncapital_income` is empty (never zero), the outcome is `needs_input` and stage 9 is `[BLOCKED]`. Lock: the income row, `tax_facts` income `noncapital_income` = `NULL`, outcome status `needs_input`.

### A-9: re-buy more units than you sold (event P1 `units` 80, `gross_amount` 4000)
80 units re-bought against 60 sold: the whole loss is replaced, so S2: disallowed = 1,800 x (the smaller of 1 and 80/60) = **1,800**, adjusted **0**, status `final_adjusted`. Only 60 of the 80 units replace the sold shares, so the new lot has a mixed holding period; the engine does not state a holding period for it, so selling from it (S3) blocks the tax figure (`term_not_established`; stages 7 to 9 `[BLOCKED]`). By hand you could still reason about it; the engine refuses by design. Lock: S2's disallowed and adjusted values, and outcome status `needs_input` with blocking issue `term_not_established`; leave stages 7 to 9 unlocked.

## Case B

### B-1: the second sale loses money (event B2 `gross_proceeds` 20000)
B2 gain = 20,000 - 24,000 = **-4,000**. Long net = -10,000 - 4,000 = **-14,000**; deduction 3,000. Carryover long = 14,000 - 3,000 = **11,000**. AGI is the same 134,250 - 3,000 = 131,250, so the tax is the same **20,144** (the extra loss only increases the carryover).

### B-2: lower earned income (persona `earned_income.annual_gross` 40000)
Income = 40,000 + 1,250 = **41,250**; AGI = 41,250 - 3,000 = **38,250**; taxable = **22,150**; preferential = 1,000; ordinary = **21,150**.
Ordinary tax = 1,240 + 12% x (21,150 - 12,400 = 8,750) = 1,240 + 1,050 = **2,290.00**. Preferential: 49,450 - 21,150 = 28,300 is more than 1,000, so all at 0%. All-ordinary on 22,150: 1,240 + 12% x 9,750 = 2,410. Lower = **2,290.00**.

### B-3: an event before the snapshot (event B1 `effective_date` 2026-11-05)
The snapshot is dated 2026-11-07, so the lots already include anything before it; the engine blocks the run to avoid counting it twice. Lock `inputs` (structurally valid true, blocking issue `event_not_after_snapshot`) and `outcome` (status `needs_input`). Stages 7 to 9 are `[BLOCKED]`.

### B-4: replacement lot bought outside the window (in `ci.json`, set the second lot's `acquisition_date` to 2026-09-15)
L2 bought 66 days before B1: outside 2026-10-21 to 2026-12-20, so no wash sale. B1: loss -20,000 fully allowed (`final_no_wash`). L2 keeps basis 50,000 and the start date 2026-09-15. B2 (20 units): basis 50,000 x 20/50 = **20,000**; gain 30,000 - 20,000 = **+10,000**; held 2026-09-15 to 2026-12-10 = **short term**.
Short net = **+10,000**; long net = **-20,000**; total **-10,000**; preferential gain 0; deduction 3,000. Carryover: short = 0 - 3,000 - 0 = 0; long = 20,000 - 10,000 (short gain) - 3,000 = **7,000** (total 7,000 = 10,000 - 3,000).
AGI = 134,250 - 3,000 = 131,250: same as the unedited case, so the tax is again **20,144**. Lots left: L2 30 units / 30,000.
