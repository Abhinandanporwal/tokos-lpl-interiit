# How to use and test Person 1's part

All paths are inside `annual_tax_engine/`. Everything here is SYNTHETIC test data. Commit state: see `docs/team3/RELEASE_NOTE.md`.

## 1. Run all the tests

```
python -B -m unittest discover -s tests -p "test_team1_*.py"          # 164 tests (3 expected failures = a documented known limitation), about 7 seconds
python -B -m unittest tests.test_account_events                        # the 13 existing tests (untouched file)
python -B -m unittest tests.test_team1_integration -v                  # just the A+B+C year, with names
python -B -m unittest tests.test_team1_asset_data_mapping -v           # real rows of the updated asset data (skipped if the data folder is absent)
```

Expected: `OK` and no skipped tests (the real-rule-table tests are skipped only if `TAX_DATA_STANDARD` is missing).

## 2. Try it by hand (no coding)

```
python -B tests/fixtures/team1/demo_run.py                  # prints a readable summary of the example year
python -B tests/fixtures/team1/demo_run.py --raw            # same run as full JSON
python -B tests/fixtures/team1/demo_run.py --no-rules       # run without the rule tables
python -B tests/fixtures/team1/demo_run.py my_year.json     # your own file
```

Copy `tests/fixtures/team1/demo_year.json` to `my_year.json` and change things. Things to try, with what you should see:

| Change (each was run and checked) | Expected |
|---|---|
| Sale `S1` `gross_proceeds` `540` to `700` | Gain 100, `not_applicable_no_loss` |
| Delete purchase `P1` and dividend `D1` | S1 loss 60 fully allowed (`final_no_wash`): nothing bought within 30 days |
| Change `P1` date to `2026-05-10` | Outside the window; only the reinvested dividend counts: disallowed 3, adjusted -57 |
| Sale `S1` `units` to `104` (only 103 X units exist on that date) | `insufficient_units`: status `invalid`, whole batch refused, opening lots returned unchanged |
| Write `"gross_proceeds": 540.5` as a bare JSON number | Works through the demo (read as exact Decimal): gain -59.5. In Python code a float is refused |
| Add `"lot_selection": "L1"` to a sale | Refused (`specific_identification_not_supported`, status `unsupported`) |
| Run `demo_run.py --no-rules` | S1 becomes `pending` (2 pending windows), retirement and annuity amounts `null`, finality `provisional` |
| Add a second sale of X on `2026-03-01` (copy S1, new `event_id`, `units` 20, `gross_proceeds` 200; only 43 X units remain after S1, so 60 would be rejected) | Runs in input order after S1 (gain 0); info issue `same_day_input_order`. When two same-day sales use different lots, swapping them in the list swaps their gains (shown in `test_same_day_sales_without_sequence_run_in_input_order`) |
| Break the file on purpose (a float typed in code, a misspelt field, sell too many units) | `status: invalid` and one issue that says why, which event (`event_id`, `event_type`, index) and which field (`events/1/gross_proceeds`) |
| Add a `distribution` event whose components include `return_of_capital` | `unsupported` record with amount `null` (ROC is written off), the rest of the year still runs |
| IRA event with `"has_current_year_nondeductible_contribution": true` | `unsupported` record (special computation not implemented) |
| Same flag as `"yes"` | `invalid_event` (must be true or false) |

How to read the result:

- `status`: `processed` (ran), `invalid` (bad input, nothing posted), `needs_input` (a needed fact is missing, e.g. a lot's basis), `unsupported`.
- `finality`: `final` means no pending wash sale and nothing unresolved. `provisional` means at least one result is not settled. A rule dated 2025 is treated as current for 2026 (T1-26), so it does not cause `provisional`.
- Sales: `gain` is the raw gain, `adjusted_gain` is after wash-sale disallowance. **Person 2 should use `adjusted_gain`.**
- `amount: null` means "could not be computed". It is never zero.
- `account_states` are the figures to carry into next year (IRA basis, annuity investment).

## 3. Use it from code

```python
import json
from decimal import Decimal
from annual_tax.transactions import process_events
from annual_tax.policy import Policy

doc = json.loads(open('my_year.json').read, parse_float=Decimal)      # never plain floats
result = process_events(doc['opening_state'], doc['events'], doc['run_context'], Policy('TAX_DATA_STANDARD'))
print(result.status, result.finality)
```

The full input and output contract is `docs/team1/event_mapping.md`.

## 4. Re-run the deeper checks (optional)

- Speed: `python -B tests/fixtures/team1/team1_profile.py 2000` (2,000 events took about 0.4 s here).
- The exact-fraction cross-checks were throw-away scripts, not in the repo and now deleted. Those recalculations were done before the manual-testing round: they did not cover wash-sale chains or same-day pro-rata sell-outs, and the scripts no longer exist. `manual_test/` is the hand-checking kit (see `manual_test/README.md`).

## 5. Where each kind of problem shows up

| Symptom | Look at |
|---|---|
| A sale number looks wrong | `realized_sales[].lot_allocations` (which lots, how much basis) |
| A loss was disallowed | `wash_sale_links` on the allocation and the `issues` list |
| A retirement or annuity amount is `null` | `issues` (code says why) |
| Whole batch refused | `issues[0].code` (list in `event_mapping.md`) |
