# Case A: hand worksheet (worked by hand, before the engine was run on this case)

Single filer, 2026. Every number below was worked out with plain arithmetic from the inputs in `case.json` and the policy values. The engine was not used to get them. They are what `locks.json` contains.

Policy values used (from `docs/team2/federal_2026_p2_06.json`, single): brackets 10% to 12,400; 12% to 50,400; 22% to 105,700; 24% to 201,775. Standard deduction 16,100. Long-term / qualified rate 0% up to taxable 49,450 and 15% up to 545,500. Capital loss limit 3,000. Wash-sale window 30 days each side.

## Stage 1: opening lots
| Lot | Units | Basis | Per unit | Acquired |
|---|---|---|---|---|
| AAA-1 | 100 | 5,000 | 50 | 2023-03-15 |
| AAA-2 | 100 | 8,000 | 80 | 2026-02-10 |
| BBB-1 | 60 | 6,000 | 100 | 2025-01-10 |

## Stage 2: sales (FIFO = oldest acquisition date first)

**S1, 2026-06-01: sell 150 AAA for 18,000, selling cost 30.**
- Net proceeds = 18,000 - 30 = 17,970, which is 17,970 / 150 = 119.80 per unit sold.
- FIFO: all 100 units of AAA-1 (oldest), then 50 units of AAA-2.
- AAA-1 part: units 100; basis 5,000; net proceeds 100 x 119.80 = 11,980; gain 11,980 - 5,000 = **6,980**. Held 2023-03-15 to 2026-06-01, more than a year: **long term**.
- AAA-2 part: units 50; basis 50 x 80 = 4,000; net proceeds 50 x 119.80 = 5,990; gain 5,990 - 4,000 = **1,990**. Held 2026-02-10 to 2026-06-01, under a year: **short term**.
- Check: 6,980 + 1,990 = 8,970 = 17,970 - (5,000 + 4,000). Gains, so no wash sale.

**S2, 2026-09-10: sell all 60 BBB for 4,200.**
- Basis 6,000; net proceeds 4,200; gain 4,200 - 6,000 = **-1,800**. Held since 2025-01-10: **long term**.
- A loss, so check the window 2026-08-11 to 2026-10-10 for BBB purchases. P1 on 2026-09-25 (15 days after) bought 30 BBB: inside the window.
- Replacement units 30 of 60 sold. Disallowed = 1,800 x 30 / 60 = **900**. Adjusted loss = -1,800 + 900 = **-900**.
- The 900 is added to the replacement lot: BBB-2 basis = 1,500 + 900 = **2,400** (80 per unit).
- Holding period: all 30 units of BBB-2 replace the sold shares, so BBB-2 takes over the sold shares' start date, **2025-01-10** (it is not treated as bought on 2026-09-25).

**S3, 2026-12-01: sell 20 of BBB-2 for 1,300.**
- Basis = 2,400 x 20 / 30 = **1,600**; gain = 1,300 - 1,600 = **-300**.
- Term: BBB-2's start date is 2025-01-10, so **long term**.
- Wash check, window 2026-11-01 to 2026-12-31: no BBB purchase there (P1 was 67 days before). No wash. Adjusted loss -300.

## Stage 3: income records
- D1 qualified dividend 400; D1 ordinary dividend 150 (cash, no reinvestment).
- N1 annuity withdrawal 2,000, income first: income in contract = 15,000 - 12,000 = 3,000. Received 2,000 is less than 3,000, so all 2,000 is taxable. Investment in contract stays 12,000.
- I1 IRA withdrawal 5,000 (Form 8606): line 9 = year-end value + distributions + conversions = 45,000 + 5,000 + 0 = 50,000. Ratio = 10,000 / 50,000 = 0.200. Tax-free part = 5,000 x 0.200 = 1,000. Taxable = 5,000 - 1,000 = **4,000**. IRA basis left = 10,000 - 1,000 = **9,000**.
- Income added by events = 400 + 150 + 2,000 + 4,000 = **6,550**. The 10% early-withdrawal tax is NOT computed by this engine.

## Stage 4: remaining lots
AAA-1 sold out. AAA-2: 100 - 50 = **50 units**, basis 8,000 - 4,000 = **4,000**. BBB-1 sold out. BBB-2: 30 - 20 = **10 units**, basis 2,400 - 1,600 = **800**, start date 2025-01-10.

## Stage 5: what is sent to the tax calculator
- Household income 100,000 + events 6,550 = **106,550** (qualified dividends are part of this). Qualified dividends = **400**. Adjustments 0. Carryovers 0 and 0.
- Capital events (one per sold lot, wash-adjusted): AAA-1 long +6,980; AAA-2 short +1,990; BBB-1 long -900; BBB-2 long -300.

## Stage 6: netting
- Short net = +1,990. Long net = 6,980 - 900 - 300 = **5,780**. Net capital = 1,990 + 5,780 = **7,770**.
- Preferential gain = the smaller of long net (5,780) and total (7,770) = **5,780**. Ordinary gain = 7,770 - 5,780 = **1,990**.
- Net is a gain, so loss deduction = 0 and carryovers 0 and 0.

## Stage 7: tax
- AGI = 106,550 - 0 + 7,770 = **114,320**.
- Taxable income = 114,320 - 16,100 = **98,220**.
- Preferential income = qualified 400 + preferential gain 5,780 = **6,180**. Ordinary taxable = 98,220 - 6,180 = **92,040**.
- Ordinary tax on 92,040: 10% x 12,400 = 1,240.00; 12% x (50,400 - 12,400 = 38,000) = 4,560.00; 22% x (92,040 - 50,400 = 41,640) = 9,160.80. Sum = **14,960.80**.
- Preferential tax: the zero zone is up to 49,450 but ordinary income is already 92,040, so none is at 0%; all 6,180 is at 15% = **927.00**.
- Regular tax = the smaller of (14,960.80 + 927.00 = 15,887.80) and (all 98,220 taxed as ordinary: 5,800 + 22% x 47,820 = 5,800 + 10,520.40 = 16,320.40) = **15,887.80**.
- NIIT: attested not applicable (MAGI 114,320 is below 200,000) = 0. Credits 0, other taxes 0.
- **Total = 15,887.80.**

## Where a correct hand answer differs from the engine by design
- The 10% early-withdrawal tax on the IRA and annuity amounts is not computed (the engine lists the base but does not tax it).
- NIIT follows the household `niit` attestation you type, not your income. If you change income above 200,000, change the attestation too.
