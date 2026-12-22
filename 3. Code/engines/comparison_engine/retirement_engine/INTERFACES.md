# INTERFACES: how the parts talk to each other

Written 15 Nov 2026, **rewritten 16 Nov 2026 to match the code** (`retirement/engine.py`, `retirement/tax_real.py`, `retirement/price_models.py`). Sections 1, 4 and 5 describe what is built. Section 2 (the price model) is built only as a fixed-rate placeholder; its full format, taken from what the engine reads, is in `PRICE_MODEL_SPEC.md`. Rule IDs point to `ASSUMPTIONS.md`.

## 1. The one public call

```python
import retirement
result = retirement.project(persona, portfolio, settings=None, scenario_set=None, check_inputs=True)
```

- `persona`: a persona record, schema 0.12.0. `portfolio`: a CI-shaped record, schema 0.1.0. Both are validated against the supplied schemas and the CI rules unless `check_inputs` is false.
- `settings`: overrides for `config/settings.json`. Any key can be passed per run.

| Setting | Meaning | Default |
|---|---|---|
| `last_age` | the primary person's age at which the projection ends (RE-72) | 100 |
| `inflation_case` | `path_a` (the team's inflation path, RE-100) or a constant comparison case (`constant_market_2_23`, `constant_low`, `constant_high`), from `config/inflation.json` | `path_a` |
| `tax_thresholds` | `indexed_with_inflation` or `frozen_2026` (RE-101, O-36) | `indexed_with_inflation` |
| `return_table` | which fixed-rate table the placeholder price model uses: `borrowed_long_run` or `ten_year_window` (RE-95) | `borrowed_long_run` |
| `withdrawal_plan` | `ordered` (pools one after another) or `proportional` (RE-40, RE-48) | `ordered` |
| `pool_order` | the order of the pools; changeable | excluded, taxable, non-qualified annuity, tax-deferred, Roth |
| `rebalancing` | an object (RE-141 to RE-151, `REBALANCING_PLAN.md`); a partial override keeps the other values; the old value "none" still means off. Keys: `enabled` (main switch), `calendar_months` (check every N months, null = no calendar), `band_relative` (share of a class's own target weight, null = off), `band_absolute` (points as a share, null = off), `bands_return_to` (only `target`), `targets` (null = starting class weights, or {class: share} summing to 1), `min_trade` (`share_of_portfolio`, `max_cost_share_of_trade`; null = off), `via_cash_flows` (steer withdrawals, contributions and surplus toward the weights, no sale), `account_order` (`tax_advantaged_first`, `taxable_first`, `proportional`), `lot_order` (`oldest_first`, `highest_basis_first`), `trade_costs` (table `case` favours/base/against and the assumed spread floors) | off; stored values 3 months and 10% (RE-143) |
| `withdrawal_lot_order` | lots a withdrawal sells first: `oldest_first` or `highest_basis_first` (RE-146) | `oldest_first` |
| `withdrawal_timing` | only `start_of_year` is built (RE-73) | `start_of_year` |
| `subtract_fund_fee_from_borrowed_average` | RE-52 | true |
| `state_tax_missing` (local only: NOT in the pushed branch, a teammate handles it, RE-154) | `flag` (continue with federal tax only, flagged) or `stop` (the run stops with the tax engine's reason): state tax is meant to be mandatory (RE-130) | `flag` |
| `tax_part` | `real` (the tax engine); `none` switches tax off for closed-form tests only (RE-93) | `real` |

- **Optional monthly returns (RE-144).** A scenario set may also carry `class_return_monthly[path][year][month][class]` (month 0 = January, same classes and the same real-return meaning as `class_return`). When present it is authoritative: the twelve months of a year must compound to `class_return` within 1e-6 or the run stops; if `class_return` is missing it is derived. Inflation stays yearly. The engine uses the monthly array only when rebalancing is on; otherwise one yearly step as before. Without a monthly array a yearly return is split evenly into twelve months. `comparison_key` hashes the monthly array when present. `price_models.fixed_rate(..., monthly=True)` builds one for tests.
- **Rebalancing output:** every yearly row has `rebalance_events`, `rebalance_traded`, `rebalance_costs`, `rebalance_gain_short`, `rebalance_gain_long`, `rebalance_drift_end`; the summary has a `rebalancing` block; `run_record.rebalancing` holds the rule. The `comparison_key` names the price paths only, so it is the same with and without rebalancing: compare `run_record.rebalancing` too.
- `scenario_set`: a price model's output (section 2). **To compare portfolios, make one set and pass it to every call**; that guarantees the same market paths (RE-16). If it is left out the engine builds the fixed-rate placeholder.

Returned `status` values: `ok`; `invalid_input` with `problems`; `needs_input` with `missing` (the field paths); `stopped` with `reason` (for example a scenario set that is too short, or a refusal by the tax engine).

## 2. Price model -> engine: the scenario set

Full format, units, conventions and a sketch: **`PRICE_MODEL_SPEC.md` section 2**. In one line: for every path and year, one real total return per asset class and one inflation rate, plus a few labels (`model`, `paths`, `years`, `seed`, `income_yield`, `excluded_wealth_class`, `fees_already_in_returns`, `notes`). The engine maps classes to holdings itself, so one set serves any portfolio.

## 3. The withdrawal plan

Built inside the engine (`_withdrawal_groups`, `_draw`, `_take_from_account`), not as a separate module. It sees balances, ages, contract dates and the year's facts; it never sees prices, returns or the path number (RE-27, RE-38). Design and rules: `WITHDRAWAL_PLAN.md`. The yearly amount is after tax (RE-84).

## 4. Engine -> tax engine, and back

`retirement/tax_real.py` makes one call per projected year (more while the withdrawal is solved, because the tax depends on the withdrawal and the withdrawal on the tax; repeated requests are answered from memory inside one run). It uses the tax engine in `tax_engine/` (branch tax_person2) and **never gives it our persona record**: the persona is first converted from 0.12.0 to 0.9.0 by `retirement/persona_converter.py`, a temporary file (RE-86).

**Sent each year** (facts the retirement engine created itself):

| Group | Facts |
|---|---|
| Household | year, filing status, state, each person's age (the tax engine's own bridge derives the aged and senior amounts from the converted persona) |
| Income | wages (a self-employed person's gross earned income is also sent as net profit for the self-employment tax) less pre-tax plan contributions; interest; ordinary and qualified dividends; other persona income (taxable part); tax-deferred and Roth withdrawals (taxable part); annuity income (taxable part); excluded-wealth withdrawals as ordinary income; Social Security received |
| Gains | realised short-term and long-term gain or loss from the lots sold, plus fund capital-gain payments, as two events dated 1 July |
| Early withdrawals | one record per account drawn before 59 and a half, with the owner's birth date, no exception claimed |
| Carried in | unused capital losses from the last year |

**Stated to the tax engine on our authority** (RE-87): the year's records are complete; no wash sale; no credits and no other taxes; the standard deduction (never itemized); the net investment income tax computed by the engine on interest and ordinary dividends.

**Returned and used:** federal tax (and its early-withdrawal part and its self-employment part), state tax (empty with a reason when the engine refuses, never zero), unused capital losses, and notes that are copied into the result's flags. A federal refusal stops the run.

The tax engine's own coverage on our data, and its speed, are measured in `TAX_ENGINE_CHECK.md` and `LATENCY.md` (rewritten by `tools/measure.py`).

## 5. The result

| Part | Content |
|---|---|
| `status` | section 1 |
| `path` | one row per path and year. Ages; `phase`; wages; contributions; Social Security; other income; annuity income; required distribution; `target_amount_after_tax`; one-off needs; `withdrawn_from_portfolio_gross`; `tax_on_withdrawal`; `withdrawn_from_portfolio_net`; amount by pool; surplus reinvested; shortfall; income in taxable accounts; realised gains; costs; federal, early-withdrawal, self-employment, state and total tax; `net_spendable_after_tax`; balance of each pool; `wealth_end`; a `nominal` block in that year's dollars; `flags` |
| `summary` | `how_to_read_this` (says whether the figures come from one path or many); share of paths with money left at every age; depletion age by path; share of paths with any shortfall; spreads (lowest tenth, middle, highest tenth, average, by interpolation) of wealth at the last age, lifetime tax, lifetime costs and years of shortfall; values at the persona's `checkpoint_ages` |
| `checks` | the persona's income need and its basis against the first withdrawal year's gross and net figures; the legacy goal |
| `run_record` | persona and portfolio hashes; `comparison_key` (a hash of the scenario set: two results are comparable only if it matches); the settings used; the price model's name; every flag; the tax engine's latency for the run; the tax-table rows the retirement engine itself read |

All money is in 2026 dollars unless it sits under `nominal`.

## 6. What a caller must not assume

- A result made with tax switched off (`tax_part` = `none`) is a test, not a result.
- With one path (the placeholder) the "spread" figures are the same single number; `how_to_read_this` says so.
- Two results are comparable only if their `comparison_key` matches.
- A null is "not computed", never zero. A null state tax means the tax engine refused; the year's total is then federal only.
- Every result carries flags; none may be dropped when results are shown.
