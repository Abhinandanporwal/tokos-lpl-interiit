# optengine interfaces (for the tax, transition-cost, simulation and back-test teams)

optengine takes a client persona and a current investment (CI), builds proposed investments (PIs) per strategy, and writes
them in the CI schema. This page says what each team can plug in or read, exactly as built, and what the engine guarantees.
All clients, personas, accounts and lots it runs on are **synthetic**.

```
persona.json + CI.json
  -> step 1 intake -> step 3 TaxModel + CostModel -> step 4 shortlist -> step 5 market model
  -> core (LP / tracking / MILP solver, exact-tax loop, A1 grid) -> 11 strategies -> step 7 (check book, place, write PIs, round trip)
  -> out/  pis/*.json  pis/*_actions.json  candidates.csv  run.json  ...
```

## 1. What you can replace

| Team | Replaces | How | Contract |
|---|---|---|---|
| Tax | `TaxModel` (`optengine/interfaces/tax.py`) | `Engine(data_root, tax=<model>)` | section 2 |
| Transition cost | `CostModel` (`optengine/interfaces/costs.py`) | `Engine(data_root, costs=<model>)` | section 3 |
| Simulation | nothing: it **reads** the PIs | `pis/<label>.json` (CI schema) + `pis/<label>_actions.json` | section 5 |
| Back-test | nothing: it **runs** the engine | `python -m optengine` or `Engine.run_all`, seeds and data hashes in `run.json` | section 6 |

A model passed to `Engine(tax=..., costs=...)` is **one client's model** (it is built from that household's lots and
profile, as `DefaultTaxModel` is). Build one per client and make an `Engine` per client, or build the model from the
persona and CI you are about to pass to `prepare`. Step 3 checks the model has every method and raises `TypeError` naming
the missing one; it does not check the numbers. `tests/test_contracts.py` runs the checks below on the built-in models and
shows a foreign model (a flat-rate stub) replacing the pricing.

## 2. TaxModel

`TaxModel` is a `typing.Protocol` (`runtime_checkable`). Money is US dollars, rates are fractions (0.15, not 15), and one
model describes one household in one tax year. The **core owns the exact-tax loop**: the LP uses a linear bound (from
`linearise` and `marginal_rates`), the core then prices the book's own trades with `price`, tightens the bound and
re-solves until the two agree or the iteration limit is reached. The model never loops.

| Method | Returns | Contract |
|---|---|---|
| `marginal_rates()` | dict of floats | the marginal tax per extra dollar of each income type: `ordinary`, `treasury`, `qualified`, `lt_gain`, `st_gain`, `muni` (steps 4-5 and the core read them). `lt_gain <= st_gain`; every value in [0, 1); identical on every call |
| `retirement_rate()` | float | tax rate on a dollar withdrawn in retirement, in [0, 1) |
| `price(sells, base=None, wash_sale=None, terms=None)` | dict | exact tax of a trade list: `tax(base + realised gains) - tax(base)`; see below |
| `agi()` | float | adjusted gross income of the household today |
| `base_income()` | dict | the income components `price` starts from (copy, never the model's own state) |
| `retirement_need_tax()` | float | tax a retiree pays on the spending need; step 3 subtracts it from the need |
| `federal_bracket_rate()` | float | the federal ordinary bracket rate on the next dollar, in [0, 1) |
| `linearise(lots, sells=None)` | DataFrame indexed like `lots` | columns `gain` (taxable gain per dollar sold: gain fraction x taxable-on-sale, a loss on a lot bought within 30 days counts 0), `short` (bool, short-term lot), `ordinary` (annuity gain per dollar x its ordinary + early-withdrawal rate, >= 0) |
| `bracket_room(extra_gain_base, tol, *, base=None, cap=None)` | float | largest extra long-term gain G in [0, cap] whose marginal rate stays within `tol` of today's, on `base` plus `extra_gain_base`; non-decreasing in `tol`; 0 when `cap` is 0 |
| `drag(yield_split)` | float | yearly tax drag (fraction of value) of a yield split `{qualified, nonqual_div, interest, treasury_interest, tax_exempt, lt_dist, st_dist}` |

**`price` arguments.** `sells` is `{lot_id: dollars sold}` (dollars, not units); only lots in taxable accounts and
non-qualified annuities realise tax. `base` replaces the income the gains are added to (the staged plan prices year 2 on a
changed base). `wash_sale` `None` = the configured rule (`tax.wash_sale_exact`), `False` = ignore the rule (step 4 prices
fund switches that way). `terms` is `{lot_id: "long" | "short"}`, overriding a lot's holding period (a year-2 sale a year
later): it can only lower the tax of a short-term gain.

**`price` result** (what the core and the staged strategies read; extra keys are kept in `_actions.json`):

| Key | Type | Meaning |
|---|---|---|
| `tax_increase` | dict | `total_tax` (required) and the federal / state / NIIT parts; the engine's number for the book |
| `realised_st`, `realised_lt` | float | short- / long-term gain realised; the loop's effective rate is `total_tax / (st + lt)` |
| `annuity_ordinary`, `annuity_72q` | float | annuity gain taxed as ordinary income, and the 10 % additional tax on it |
| `base_tax`, `after_tax` | dict | tax before and after; `after_tax.total_tax - base_tax.total_tax + annuity_72q = tax_increase.total_tax` |
| `lots` | list | per lot sold: `lot_id`, `sold`, `realised_gain`, `term`, `taxable` |

**What the engine relies on** (tested in `tests/test_contracts.py`): the same sale list gives the same tax on every call and
in any order (to floating point); selling nothing costs nothing; `terms` never raises the tax of a short-term gain;
`linearise` is repeatable and its `short` column equals `term == "short"`; the exact tax of a converged book is `price` of
its own `sells`.

## 3. CostModel

| Method | Returns | Contract |
|---|---|---|
| `per_dollar(instrument)` | float >= 0 | spread / transaction cost per dollar traded (a cash sweep or a bank deposit: 0) |
| `ticket(instrument)` | float >= 0 | fixed charge for one trade in a holding (a fund or stock ticket; 0 for cash) |
| `exit_fee(lot)` | float >= 0 | per-dollar exit charge of selling a lot (surrender or early-withdrawal penalty) |
| `closure_fee(account=None)` | float >= 0 | fixed fee for closing an account that is emptied |
| `advisory_fee_new()` | float in [0, 0.05) | yearly advisory fee of the new account, fraction of value |
| `fee_ci(lots, accounts)` | dict | the CI's yearly fees (fund expense ratios, advisory, plan fees) |
| `plan_fee(account)` | float or None | yearly plan fee of a workplace account, None when unknown |

Charges are non-negative and repeatable; selling more never costs less. Missing products are reported in the model's
`flags`, never silently zero.

## 4. Config and switches

`optengine/config.py` holds one nested config (`DEFAULT_CONFIG`); override any key with dotted names:
`Engine(data_root, config={"strategies.a3_hrp.on": False, "core.max_single_stock": 0.04})`, or a JSON file through
`python -m optengine ... --config overrides.json`. Other flags: `--overwrite` (reuse a non-empty output folder; removes only the
engine's own files: `run.json`, `candidates*.csv`, `assumptions_log.json`, `synthetic_used.json`, `sources_log.csv`, `pis/*.json`;
without it a non-empty folder is refused) and `--reproducible` (no `created` in `run.json`). Groups: `run` (seed, tax year), `intake`, `market_data`, `tax`, `costs`,
`screening`, `market_model`, `core` (caps, CVaR, `account_types`, risk rule), `strategies.<name>` (`on`, lambdas, grids),
`finishers` (`default`, `relax_round`, `milp`). `core.account_types` says, per CI account type, whether it can hold funds
and whether it has a plan menu; a type missing from it is treated as fund-capable and flagged on the PI.

Strategies: `python -m optengine --list` (name, kind, what it needs). `strategies.<name>.on = false` switches one off. A
finisher is chosen per run (`--finisher relax_round | milp | None`). A strategy is one module
(`docs/HOW_TO_ADD_A_STRATEGY.md`).

## 5. What the engine writes (read by the simulation team)

One run writes into `out/`:

| File | Content |
|---|---|
| `pis/<label>.json` | a PI in **CI schema 0.1.0**: the new book, account by account, lot by lot; passes the schema and `rules.py`. `CI_retain.json` is the CI unchanged |
| `pis/<label>_actions.json` | the trade list and everything behind the book (below) |
| `pis/<label>_extras.json` | only for plans and A6: the staged plan or the goals policy map |
| `candidates.csv` + `candidates_legend.csv` | one row per book (and one per strategy that made none, with its reason); the legend gives each column's basis (nominal / real, net / gross) and definition |
| `run.json` | the manifest: `engine_version`, `inputs` (relative name + sha256), `data_bundle` (every data file read + sha256), `config`, `seeds`, `solvers` (versions), `timings`, `strategies` (`name`, `status`, `reason`, `n_candidates`, `n_pis`, `seconds`), `finisher`, `created` (omitted with `--reproducible`) |
| `assumptions_log.json`, `synthetic_used.json`, `sources_log.csv` | what the writer assumed, every SYNTHETIC value used, and the sha256 of every file read |

`_actions.json` keys: `label`, `strategy`, `kind`, `parent`, `sells_by_lot`, `buys_by_pot`, `buys_by_account`,
`moved_between_accounts`, `lineage`, `tax` (`exact_tax` floored at 0, `tax_raw` unfloored, `cash_for_taxes_used`, `detail`, `iterations`, `loop_converged`),
`cost` (`total`, `by_pot`, `closed_accounts`), `recipe`, `solver`, `flags` (`candidate`, `check_book`, `placement`, `writer`),
`risk_rule`, `roundtrip`, `placement_status`, `not_written_reason`, `wealth_check`, `synthetic`. `synthetic_used.json` also lists,
under `strategies`, the SYNTHETIC values a strategy used (per PI file id), e.g. the target-date equity glide of `growth_share`.

**Status codes.** A strategy is `ok` (at least one book), `skipped` (it does not apply, with its reason), `infeasible` (it
applies but no book meets the hard constraints, with its reason) or `failed` (an error; the trace is in `reason`, never
folders). A written PI has `placement_status` `ok`; one that cannot be written has `needs_new_taxable_account`,
`placement_infeasible`, `no_fund_capable_account`, `no_exposure_class` or `wealth_check_failed`, with its row and actions kept.

**The PI round-trip contract.** Every written PI is read back through step 1 (schema, `rules.py`, intake checks) and its
positions are compared with the book: `roundtrip.max_gap_pot` and `max_gap_account` (largest dollar difference per
instrument x tax pot, and x real account) must be <= $1; the record's total must equal the CI's plus outside cash used, less
tax and cost (`wealth_check`). Held-away and restricted accounts are never changed.

**Basis labels.** Every figure is **nominal**; return, CVaR, VaR and probability columns are **net** (after tax, cost, fees
and tax drag); `exp_return_1y_nominal_gross` is before them, weighted like the net return (after-tax value: tax-deferred dollars at kappa), so gross >= net. There are no inflation-adjusted figures.

## 6. Python contracts (for the back-test team and for strategy authors)

`Engine(data_root, tax=None, costs=None, config=None, full_config=None)`:

| Call | Returns |
|---|---|
| `prepare(persona, ci)` | a frozen `Context` (profile, lot book, market data, models, universe, market model, config, input hashes); persona / CI as paths or dicts, never mutated |
| `run(ctx, name, finisher="default")` | one `StrategyResult` |
| `run_all(ctx, finisher="default")` | `RunResult(results, pis, manifest, baseline, notes)`; `baseline` is the CI ("CI (retain)", kind `retain`), always present |
| `validate(ctx, run)` | the run with step 7 applied (`pis`) |
| `run_cli(persona, ci, out, data_root, ...)` | writes the files above; **always writes `run.json`**, also when a step fails |

`StrategyResult(strategy, status, reason, candidates, pis, notes, seconds)`. `Candidate` is frozen: `label`, `strategy`,
`kind` (`retain | optimizer | benchmark | allocator | plan | goals_dp`), `positions` (Series by (instrument, tax pot)),
`sells` ({lot_id: dollars}), `buys` ({(instrument, pot): dollars}), `tax`, `cost`, `cash_for_taxes_used`, `metrics`
(`expected_after_tax_return`, `CVaR95_pct`, `VaR95_pct`, `prob_loss_gt_L`, `meets_risk_limit`, `turnover`, `break_even_years`),
`recipe`, `solver` (status, solver name, iterations, converged flag, gap), `flags`, `extras`, `parent`. Candidates are
built from copies: the memoised A1 grid, shared by A1, the staged plans and A6, is never mutated.

## 7. What the engine guarantees

- Every book passes `check_book`: total = CI + outside cash for taxes - tax - cost; position = held - sold + bought for every
  (instrument, pot); every pot pays its own fixed charges; locked and unsellable lots untouched; per-fund, single-stock,
  all-stock and crypto caps; the A4 floor; `max_tax_this_year` on the **exact** tax. A violation becomes a flag, never a
  silent change. The exact tax is floored at 0 (`tax_raw` keeps the TaxModel's number; a net refund is flagged, not credited);
  the liquidity reserve is hard for new money (soft only down to the CI's own level when the CI is below the need; a shortfall
  is flagged); the settlement never sells a held taxable position other than the cash sweep or a deposit (a shortfall is
  flagged `short`).
- The CVaR limit is hard for the optimiser; a book that breaks it on the 10,000 evaluation scenarios carries a flag.
- A run is reproducible: seeds, solver versions and the sha256 of every input and data file are in `run.json`.
- No absolute path and no personal identifier is written anywhere. All data is synthetic.
- optengine reads the team data packages; it imports no other Step 4 package. Where the data does not fill a gap it uses a
  value labelled SYNTHETIC (`optengine/data/synthetic_data.json`) and lists it in `synthetic_used.json`.
