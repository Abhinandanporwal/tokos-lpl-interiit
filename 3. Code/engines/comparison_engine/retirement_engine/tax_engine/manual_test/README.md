# Manual test kit: test the whole tax engine yourself

You change the inputs, work the answer out **by hand**, type it in as a **lock**, and the kit tells you which parts of the engine agree with you and which do not. All figures here are synthetic.

**What "locks" means here:** a lock is a value YOU expect, typed into `locks.json`. The kit compares every locked value with what the engine produced, stage by stage. A stage with locks that all match is `[OK]` (that part works). A stage with a locked value that differs is `[DIFF]` (that part disagrees with your hand work: either the engine or your arithmetic is wrong). A stage with no locks is `[UNLOCKED]`: its values are shown so you can check them by hand. The kit never fills locks from engine output, because that would only copy the engine's answer.

## Quick start (run from the `annual_tax_engine` folder)
```
python -B tools/manual_check.py A_events            # the events-only case (your working copy)
python -B tools/manual_check.py B_persona_ci        # the persona + CI snapshot + events case
python -B tools/manual_check.py A_events --brief    # just the stage statuses
python -B tools/manual_check.py --list-stages       # what each stage is and how to check it by hand
```
Both cases start fully locked with the author's hand-worked numbers. **Case B should print `DIFF 0`. Case A prints exactly ONE `[DIFF]`** (stage 3, sale `S3:BBB-2`, `wash_status`): a known engine limitation, not a mistake in the kit or your setup. All its numbers, including the tax, match. See `FINDINGS.md`.

## Folders
| Folder | Use |
|---|---|
| `manual_test/my_cases/` | **YOUR working copies. Edit these.** |
| `manual_test/cases/` | Pristine originals. The test suite checks them; do not edit them |
| `python -B tools/manual_check.py --reset A_events --yes` | Throw away your edits and restore a working copy from the pristine one (without `--yes` it refuses to overwrite) |

Each case folder holds: `case.json` (the inputs you edit), `locks.json` (the answers you expect), `WORKSHEET.md` (the hand arithmetic for the unedited case, step by step). Case B also has `persona.json` and `ci.json` (the client snapshot).

## The two cases
- **A_events** (single filer, 2026): three opening lots; a multi-lot sale with a selling cost (FIFO); a loss sale with a partial wash sale; a sale from the replacement lot (holding period carried over); a cash dividend (qualified + ordinary); an annuity withdrawal (income first); an IRA withdrawal with after-tax basis (Form 8606). Tax by hand: 15,887.80.
- **B_persona_ci** (single filer): a client persona and a CI snapshot dated 2026-11-07 (two lots in a brokerage account), then three events after that date: a loss sale with a wash sale against the lot bought 26 days earlier, a sale of the replacement lot, a dividend. Tax by hand: 20,144.00.

## The workflow for your own test
1. Copy-edit `my_cases/<case>/case.json` (see "What you can edit").
2. **Work the new answer out by hand.** Use `WORKSHEET.md` as a template (same order as the stages) and the cheat sheet below. Write every step down.
3. Type your numbers into `my_cases/<case>/locks.json` (only the values you worked out; leave the others out or `null`).
4. Run `python -B tools/manual_check.py <case>` and read the stage list.
5. If a stage shows `[DIFF]`, look at the **FIRST DIFFERENCE** line: later stages may differ only because of it. Re-check your arithmetic against the rule text first; if you are sure, you have found an engine problem (tell the team with the case folder).
6. `[BLOCKED]` means the engine refused or stopped before that stage, so it has no values. If the refusal is what you expected, lock it in the `outcome` stage (status and issue codes) and the refusal counts as a working part. **Remove your locks from the stages the refusal blocks**: a lock in a blocked stage cannot be checked, is counted as a difference and gives exit code 1.

Switches: `--only tax,netting` checks just those stages; `--skip sales` switches a stage off; `--brief`; `--json` also prints the raw engine result. Exit codes: 0 all good, 1 a DIFF, 2 the case or locks file is wrong (the message says what), 3 no lock was checked ("NOTHING VERIFIED").

### Lock file rules
- Values are text or numbers; numbers compare by value (15887.8 equals 15887.80).
- `null` (or leaving a field out) = not locked. The text `"NULL"` = the value must be empty. A list such as `["insufficient_units"]` is compared as a set.
- An unknown stage name or field name is an error, so a typo cannot silently pass.
- A row you locked that is missing from the output is a `[DIFF]`.

## What you can edit
**Case A (`case.json`)**: opening lots (units, basis, acquisition date, ticker); any event; every household number. Rules:
- Every account an event uses must be in `household.coverage.accounts` (add new accounts there) and its owner in `owners`, or the run is blocked.
- A sale cannot sell more units than the lots hold (the whole batch is then refused, which is a good thing to lock as an expected refusal).
- `niit` is what YOU declare, not derived from income: if you raise income above 200,000 set `niit` to `applies` with your own `magi` and `investment_income`.
- If you add a December sale at a loss, widen `household.wash_status.coverage_end` to 30 days into the next January, or the calculator returns `needs_input`.
- Event ids must be unique. Dates are `YYYY-MM-DD`. Money and units can be text such as `"18000"` or plain JSON numbers such as `18000` or `18000.50` (the kit reads them as exact decimals; both forms give identical results).

**Case B**:
- In `case.json`: the events (all dated AFTER 2026-11-07, the snapshot date, or the run is blocked), the attestations.
- In `ci.json`: a lot's `basis_total`, `acquisition_date` (not after 2026-11-07), `how_acquired`, and the ticker in `product_ref`. **Do not change units or market values** unless you also keep the sums equal: lots add up to the holding, holdings to the account `value`, accounts to `total_value`, and that equals the persona's `wealth.investable_wealth`; otherwise validation refuses the file (stage 1 shows it).
- In `persona.json`: `household.primary.earned_income.annual_gross` (the income the bridge uses). Keep filing status `single` unless you also add a spouse.
- Event `owner_id` is `primary`, `account_id` is `A_NEW`, `asset_id` is the ticker you set (`AAA`).

## Cheat sheet for working answers by hand (2026, single filer)
- **Sale:** FIFO takes the oldest acquisition date first. Net proceeds = gross - selling cost, shared across lots by units. Lot basis taken = lot basis x units taken / lot units. Gain = net proceeds - basis. Long term if held MORE than one year.
- **Wash sale** (loss only): same asset bought from 30 days before to 30 days after the sale (inclusive), in any of your accounts. Disallowed = loss x (replacement units / units sold, at most 1). Adjusted gain = gain + disallowed. The disallowed amount is added to the replacement lot's basis, and that lot takes over the start date of the shares sold when all its units replace them. A loss that only appears after such an adjustment is checked again for its own wash sale.
- **Netting:** short net = short gains - short losses - old short carryover; long net likewise. Total = short + long. Preferential gain = the smaller of long net and total, not below 0. Loss deduction = smaller of 3,000 and the net loss. Unused loss carries over: short carry = short loss - deduction used - long gain (not below 0); long carry = long loss - short gain - the part of the deduction not used against short loss (not below 0).
- **Tax:** AGI = household income + event income + net capital gain (or minus the allowed loss up to 3,000). Taxable = AGI - 16,100. Preferential part = smaller of taxable and (qualified dividends + preferential gain); ordinary part = taxable - preferential.
  Ordinary tax brackets (single): 10% up to 12,400; 12% to 50,400; 22% to 105,700; 24% to 201,775; 32% to 256,225; 35% to 640,600; 37% above. Preferential part: 0% while total taxable (ordinary + preferential) is within 49,450, 15% up to 545,500, 20% above; the preferential income sits on top of the ordinary part. Regular tax = the lower of (ordinary tax + preferential tax) and (tax on all taxable income at ordinary rates).
  Total = regular tax + other taxes - credits used + NIIT (3.8% x the smaller of your declared investment income and (declared MAGI - 200,000), not below 0).
- **IRA (Form 8606):** line 9 = year-end value + withdrawals + conversions; ratio = basis / line 9 (3 decimals); tax-free = amounts x ratio; basis left = basis - tax-free.
- **Annuity withdrawal (before payments start):** income = contract value - investment; taxable = the smaller of the amount received and that income.

## Where a correct hand answer will differ from the engine BY DESIGN
- The 10% early-withdrawal tax on IRA and annuity amounts is **not computed** (the base is listed, not taxed).
- NIIT follows the `niit` attestation you type, not your income.
- A return-of-capital part of a distribution makes that record unsupported (amount null), so household income becomes unknown and the result is `needs_input`.
- A wash-sale replacement lot that is only **partly** matched (or has several loss sources) has no holding period in the engine; selling from it blocks the tax figure (`term_not_established`). By hand you would still get a term.
- Dividends of unknown character are treated as ordinary: type them as ordinary in the event if you do not know.
- Specific lot selection, average cost, gifts and inheritances, stock splits, options and short sales are refused.
- On the persona path, events dated on or before the snapshot are blocked; persona dividend/interest streams and pension/annuity streams need the declarations described in `docs/team3/PERSONA_CI_BRIDGE.md`.
- The result is always `provisional`: the engine never calls its number a filed-return total.

## Which part is which (so a `[DIFF]` points somewhere)
| Stage | Part of the engine | Code |
|---|---|---|
| 1 input check | persona/CI validation and the bridge gates | `inputs.py`, `new_ci.py`, `persona_ci_bridge.py` |
| 2-3 lots, sales, wash sales | lot ledger | `lot_ledger.py`, `wash_sales.py`, `transactions.py` |
| 4-5 income, account states | dividends, IRA, annuity | `distributions.py`, `retirement.py`, `annuity.py` |
| 6 remaining lots | ledger output | `transactions.py` |
| 7 facts to the calculator | translation and gates | `event_adapter.py` |
| 8-9 netting, tax | federal calculator | `capital_tax.py`, `federal_return.py`, `annual_federal.py` |
| 10 outcome | status and issue codes | all of the above |

## Hand-worked variants and what manual testing has found
`manual_test/VARIANTS.md` lists 13 edits with the arithmetic and answers already worked out (a low-income case in the 0% zone, a carryover, a loss over 3,000, NIIT, a refusal, return of capital, a partly matched replacement lot, a wash-sale chain, and four for case B). The test suite runs each of them through the kit.

**Found by this kit (`FINDINGS.md`):** (1) a known wash-sale limitation that is NOT fixed (Case A's one `[DIFF]`; an attempted fix was rejected after a fuzz showed it would make about 10% of dense random batches fail to settle); (2) a real defect that WAS fixed: selling out a position after pro-rata partial sales was refused because of rounding dust.
