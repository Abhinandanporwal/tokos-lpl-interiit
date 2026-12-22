# Person 1's part in plain words

13 Nov 2026, updated 14 Nov. Not all work is committed yet (see `docs/team3/RELEASE_NOTE.md`). Details live in the other files in this folder.

## What this part does

Person 1 keeps a **diary of what happened to the investments in a year** and turns it into facts the tax step can use. It does not calculate tax. Person 2 does that.

You give it: the lots held at the start (a lot is one batch of shares bought on one day) plus a list of events (buy, sell, dividend, IRA withdrawal, annuity withdrawal). You get back: the gain or loss on each sale, the income, the lots left, and a few numbers to carry into next year.

## What each part did

| Part | In simple terms | Files |
|---|---|---|
| **A. Buying and selling** | Records each purchase as a lot with its cost. When you sell, it uses the **oldest shares first (FIFO)** and works out the gain: sale money minus fees minus what those shares cost. Nothing is ever lost or invented: units and dollars before and after always add up. Bad input (selling more than you own, the same event twice, misspelt fields) is refused instead of guessed. | `lot_ledger.py`, `transactions.py` |
| **B. Long/short term, dividends, wash sales** | Says whether each sold lot was held long enough to be long-term. Turns dividends and interest into income records, and creates a new lot when a dividend is reinvested. **Wash sale**: if you sell at a loss and buy the same thing back within 30 days before or after, the tax rule says that loss does not count yet. The loss is added to the cost of the new shares instead, so you get it later. | `wash_sales.py`, `distributions.py`, `lot_ledger.py` |
| **C. Retirement and annuities** | **IRA withdrawals**: if some of the IRA was already taxed (basis), part of each withdrawal is tax-free, split by a fixed formula (Form 8606). **Roth**: takes the taxable part you report. **Annuities**: money taken out before payments start counts as profit first; surrender, tax-free swaps between contracts, and monthly annuity payments with a tax-free share (single-life annuities only) handled. | `retirement.py`, `annuity.py` |
| **Integration** | One test runs a whole year through A, B and C together and checks every number by hand, including that a broken event does not disturb the others. | `tests/test_team1_integration.py` |

## Rules we chose together

FIFO is the lot method. Lots bought on the same day are sold in proportion. Return of capital is written off (no back-test history of when companies paid it). No specific-lot picking. No gifts or inheritance. No stock splits. Anything the data cannot support is marked `unsupported` and the rest of the year still runs.

## How well is it tested

164 Person 1 tests run (3 are expected failures that document a known limitation; the whole project suite is 600 at the last count), including a test with the real rule tables. Wash sales and the whole ledger also matched a separate exact-fraction calculation on 8,000 random cases. IRA and annuity arithmetic matched another on 8,072 random cases. Those recalculations were done before the manual-testing round: they did not cover wash-sale chains or same-day pro-rata sell-outs, and the scripts no longer exist. Deliberately breaking the code makes the tests fail. **But all checking so far was by me and an AI advisor, not by a second person.**

## What is still open (all written off to the handoff file, to be handled later)

| # | What | Who |
|---|---|---|
| 1 | No independent human review of the arithmetic and sources | Team lead names a reviewer |
| 2 | Connected on 14 Nov: `annual_tax/event_adapter.py` and `annual_tax/persona_ci_bridge.py` call `process_events` (see `docs/team3/`). Still open: carrying IRA and annuity state into a next year | Person 3 |
| 3 | How `pending`, `unsupported` and `null` amounts are consumed (a null is never zero) | Persons 2 and 3 |
| 4 | Roth and retirement income can be counted twice if both the CI snapshot path and these events are used: one path per account | Person 3 |
| 5 | The 5 legacy CI files have no accounts and cannot be loaded | Person 3 |
| 6 | Someone must carry IRA basis and annuity state into the next year | Persons 2 and 3 |
| 7 | Table V values, Form 8606 line 9 and rounding need a check against the IRS sources | Reviewer |
| 8 | The full existing test suite has not been run | Person 3 |
| 9 | Commit and push of the integration work (you will do it at the end) | You |

## Added on 14 Nov: what hand-checking found
- **Known limitation, not fixed:** a loss that exists only because of an earlier wash-sale basis adjustment (selling the replacement lot) is not checked for its own wash sale. In such a chain the loss is fully allowed and tax is understated. An attempted fix was reverted because it made about 10% of dense random batches fail to settle. See `manual_test/FINDINGS.md`.
- **Fixed:** selling out a position in steps after same-day lots were sold pro rata was wrongly refused because of rounding dust (T1-29).

## What changed after the updated data arrived (13 Nov)

- **Return of capital** stays written off, at your request (there is no back-test history of when companies paid it). The rules do exist, and I had briefly built and tested it before you decided; that code is removed. The effect is that the cost of shares is not reduced after an ROC payment, so a later sale shows slightly too little gain. The data mapping drops the ROC part of a payment.
- **Stock splits** stay out: the new data lists split events, but there is no rule for them and the asset prices are already adjusted, so applying them would double count.
- **Qualified dividends**: the new data fills the qualified amount for 7,948 of 12,578 fund payments. The rest default to ordinary.
- `event_year` is not used by the ledger at all.

## Decisions you made (13 Nov)

- Same-day sales run in input order (T1-25).
- A single error rejects the whole batch, and the message now says why, which event and which field.
- Wash-sale default stays "events are complete", risk accepted (T1-10).
- Average-cost election, options and short sales, RMD, partial 1035 exchanges and employer-plan items are skipped. The 10% early-withdrawal tax is Person 2's.
- Dividend characters are taken as reported; with the updated asset data  the engine's mapping gives qualified, ordinary and long-term gain parts per fund payment (the return-of-capital part is dropped). Where  says the character is unknown (53% of fund payments) or for single stocks, the whole payment is treated as ordinary dividend (T1-27, T1-28).
- Conventions kept as they are; 2025-dated rules are treated as current for 2026 (T1-26).
- The old `P1_IMPLEMENTATION_REPORT.md` was deleted at your request.
- No repo changes for the cross-check scripts; they were throw-away and are now deleted (the handoff file says so).

Full list of what is not built: `SKIPPED_AND_DEFERRED.md`. The handoff for the team: `HANDOFF.md`.
