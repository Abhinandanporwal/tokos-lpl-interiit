# Case B: hand worksheet (worked by hand, before the engine was run on this case)

Single filer, 2026, persona + CI snapshot dated 2026-11-07. Policy values are the same as in Case A (single: 10% to 12,400; 12% to 50,400; 22% to 105,700; 24% to 201,775; standard deduction 16,100; 0% gains rate up to taxable 49,450, 15% above; loss limit 3,000).

## Stage 1: inputs
The persona and CI are well formed (the sums tie: two lots 100,000 + 50,000 = holding 150,000 = account 150,000 = total_value = persona investable wealth), so the structure is valid and nothing blocks the run.

## Stage 2: opening lots (from the CI snapshot, taxable brokerage account A_NEW, ticker AAA)
| Lot | Units | Basis | Acquired |
|---|---|---|---|
| A_NEW_H1_L1 | 100 | 100,000 | 2020-01-02 |
| A_NEW_H1_L2 | 50 | 50,000 | 2026-10-25 |

## Stage 3: sales
**B1, 2026-11-20: sell 100 AAA for 80,000.**
- FIFO takes the oldest lot, L1 (100 units): basis 100,000; net proceeds 80,000 (no fee); gain 80,000 - 100,000 = **-20,000**. Acquired 2020-01-02: **long term**.
- Loss, so look 30 days either side: 2026-10-21 to 2026-12-20. L2 was bought 2026-10-25, 26 days before the sale: inside the window, so it is a replacement.
- Replacement units 50 of 100 sold. Disallowed = 20,000 x 50 / 100 = **10,000**. Adjusted loss = -20,000 + 10,000 = **-10,000**.
- L2 basis becomes 50,000 + 10,000 = **60,000** (1,200 per unit). All 50 units of L2 are replacement for shares first held 2020-01-02, so L2 takes that start date: **2020-01-02**.

**B2, 2026-12-10: sell 20 AAA for 30,000.**
- Only L2 is left (50 units, basis 60,000). Basis of 20 units = 60,000 x 20 / 50 = **24,000**. Gain = 30,000 - 24,000 = **+6,000**.
- L2 starts 2020-01-02, so **long term**. A gain: no wash sale.

## Stage 4: income records
B3: qualified dividend 1,000 and ordinary dividend 250 (cash).

## Stage 5: remaining lots
L1 sold out. L2: 50 - 20 = **30 units**, basis 60,000 - 24,000 = **36,000**, start date 2020-01-02.

## Stage 6: what is sent to the tax calculator
- Persona earned income (primary) = 133,000. Plus events income = 1,000 + 250 = 1,250. Total = **134,250**. Qualified dividends = **1,000**. Adjustments 0 (persona above-the-line adjustments are 0). Carryovers in: 0 and 0.
- Capital events: B1 / L1 long -10,000; B2 / L2 long +6,000.

## Stage 7: netting
- Short net = 0. Long net = -10,000 + 6,000 = **-4,000**. Net capital = **-4,000**. Preferential gain = max(0, smaller of long and total) = 0. Ordinary gain = 0.
- Loss deduction = smaller of the limit 3,000 and the net loss 4,000 = **3,000**.
- Carryover to next year: the loss not used = 4,000 - 3,000 = **1,000**, all long term (short 0).

## Stage 8: tax
- AGI = 134,250 - 0 - 3,000 (the allowed capital loss) = **131,250**.
- Taxable income = 131,250 - 16,100 = **115,150**.
- Preferential income = smaller of taxable (115,150) and qualified 1,000 + preferential gain 0 = **1,000**. Ordinary taxable = 115,150 - 1,000 = **114,150**.
- Ordinary tax on 114,150: 10% x 12,400 = 1,240.00; 12% x 38,000 = 4,560.00; 22% x 55,300 (105,700 - 50,400) = 12,166.00; 24% x 8,450 (114,150 - 105,700) = 2,028.00. Sum = 1,240 + 4,560 + 12,166 + 2,028 = **19,994.00**.
- Preferential tax: ordinary income is far above 49,450, so all 1,000 is at 15% = **150.00**.
- Regular tax = smaller of (19,994 + 150 = 20,144) and (all 115,150 as ordinary: 17,966 + 24% x 9,450 = 17,966 + 2,268 = 20,234) = **20,144.00**.
- NIIT attested not applicable (MAGI 131,250 is below 200,000) = 0. Credits 0, other taxes 0.
- **Total = 20,144.00.**

## Where a correct hand answer differs from the engine by design
- Events must be dated after 2026-11-07 (the snapshot date), or the run is blocked.
- NIIT follows the attestation you type, not your income.
- A persona dividend or interest stream, or an extra pension/annuity stream, needs a declaration (see the guide).
