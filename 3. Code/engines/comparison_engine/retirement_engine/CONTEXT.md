# CONTEXT: retirement projection engine (hand-over for the team)

Written 16 Nov 2026, updated 19 Nov 2026. Read this first; every decision and its reason is in `ASSUMPTIONS.md` (rule IDs such as RE-84 or O-36 point there). Nothing here uses a personal name or absolute path.

## 1. What this is

An **independent retirement projection engine**. Give it one persona (schema 0.12.0) and one CI-shaped portfolio (schema 0.1.0); it projects the household year by year to a last age (default 100) and reports facts: yearly after-tax withdrawals, tax, costs, balances by account type, shortfalls, depletion age, wealth at the last age.

- It is built to be **called by the comparison engine**: once for the current portfolio and once for each proposed portfolio, all with the **same scenario set** so the market paths match.
- It **never says which portfolio is better.** It reports facts only.
- Tax law is the **current 2026 rules every year** (developers' answer: use current rules for a stated tax year, do not predict future law; RE-112).

## 2. Status in one paragraph

Built and tested: the projection engine, the withdrawal plan, the link to the real tax engine, the team's inflation path, seven test portfolios, 63 passing tests, latency and coverage measurement, and **rebalancing** (off by default, every trigger and threshold a setting: `REBALANCING_PLAN.md`, RE-141 to RE-152). **Not built: the price model** ("model for simulating future prices", Monte Carlo is only its baseline). Today every asset class earns one fixed return a year, so **"wealth at the last age" is conditional on that assumption, not a forecast**; the engine says so in `summary.how_to_read_this`.

## 3. Run it

From the project folder (Python 3, `jsonschema` installed):

```
python -B run_case.py test_cases/case_1_single_retiree
python -B run_case.py test_cases/case_2_working_couple --last-age 95 --plan proportional
python -B run_case.py test_cases/case_5_rich_single_concentrated_stocks --thresholds frozen_2026
python -B -m unittest discover -s tests      # 63 tests, about 85 seconds
python -B tools/measure.py                   # rewrites LATENCY.md and TAX_ENGINE_CHECK.md
python tools/build_edge_cases.py             # rebuilds and validates test cases 4 to 7
```

From code:

```python
import retirement
res = retirement.project(persona, portfolio, settings=None, scenario_set=None)
# res["status"]: ok | invalid_input | needs_input | stopped
```

Full call format: `INTERFACES.md`. Settings live in `config/settings.json` and can be overridden per call.

## 4. How it works (architecture)

```
persona + portfolio ──> engine.project() ──> result (path rows, summary, checks, run_record)
                           │   ▲
   scenario set ───────────┘   │ yearly facts in, tax out
   (price model output)        └── tax_real.py ──> persona_converter.py (TEMPORARY 0.12.0 -> 0.9.0) ──> tax_engine/
```

- **Price model -> engine:** a "scenario set": for every path and year, one real total return per asset class and one inflation rate, plus labels, and **optionally** the same returns by month (`class_return_monthly[path][year][month][class]`, RE-144), which rebalancing uses; monthly is authoritative when present. Format and what the model must do: `PRICE_MODEL_SPEC.md`. The only model today is `retirement/price_models.py: fixed_rate` (one path).
- **Withdrawal plan** (inside `retirement/engine.py`): static, never reacts to prices. The yearly amount is `withdrawal_rate` x wealth, **after tax**, fixed in the first withdrawal year and kept at the same buying power. Order of pools (changeable): excluded wealth, taxable, non-qualified annuity, tax-deferred, Roth. Required distributions and annuity payments count inside the amount; Social Security and pensions come on top. Explained in `WITHDRAWAL_PLAN.md` and `WITHDRAWAL_PLAN_EXPLAINED.md`.
- **Tax:** only the real tax engine is used (no simplified tax). The engine sends it yearly facts it created itself; it never sends our persona record. Results are provisional by the tax engine's own definition.
- **Money is in 2026 dollars** unless a field sits under `nominal`.
- **Excluded wealth** (money outside the portfolio file): spendable, grows like cash, taxed in full as ordinary income, flagged as assumed (RE-4, RE-5).

## 5. Files

| Path | What it is |
|---|---|
| `retirement/engine.py` | the projection, withdrawal plan, summary, checks |
| `retirement/tax_real.py` | adapter to the tax engine (federal and state, cached, latency recorded) |
| `retirement/persona_converter.py` | **TEMPORARY** 0.12.0 to 0.9.0 persona converter. Delete when the tax engine reads 0.12.0 |
| `retirement/price_models.py` | inflation series, the fixed-rate placeholder (also monthly), and the check of a monthly array |
| `retirement/rebalance.py` | rebalancing: when to look, bands, the trade planner (tax-advantaged accounts first by default), steering by cash flows |
| `retirement/trade_costs.py` | the explicit cost of one trade from `inputs/COSTS_V2`, with assumed floors |
| `retirement/taxdata.py` | required-distribution factors, early-withdrawal age and rate (no tax computed) |
| `config/` | `settings.json`, `inflation.json`, `fixed_rates.json` |
| `inputs/` | persona, CI, tax data, cost data, asset data, inflation path (equal to the team repo's `main` packages) |
| `tax_engine/` | read-only copy of the tax engine (see section 8) |
| `test_cases/` | seven persona + portfolio pairs (made-up numbers); `test_cases/README.md` explains each |
| `tests/test_engine.py`, `tests/test_rebalancing.py` | 37 and 26 tests, closed-form or hand-worked where possible |
| `tools/` | `measure.py`, `stress_latency.py`, `build_edge_cases.py`, `check_names.py`, `sample_yields.py` |
| `REBALANCING_PLAN.md`, `DECISIONS_FOR_RESEARCH.md`, `WORKLOADS.md` | rebalancing design and status; the list of choices to be decided by measurement; the four work packages |
| `run_case.py` | command-line runner |
| `ASSUMPTIONS.md` | **every decision, who made it, and what is still open** |
| `PLAN.md`, `PLAN_SHORT.md` | full and short plan |
| `INTERFACES.md`, `PRICE_MODEL_SPEC.md` | how parts talk; what the price model must supply |
| `PRICE_MODEL.md`, `PRICE_MODEL_BASELINE.md` | price-model framework and the baseline Monte Carlo design |
| `INFLATION_REVIEW.md` | review of the team's inflation path |
| `RESEARCH_PAPERS_REPORT.md` | report only; no paper has been chosen or implemented |
| `LATENCY.md`, `TAX_ENGINE_CHECK.md` | measured speed and coverage of the tax engine |

## 6. Standing decisions (the short list)

2026 tax law every year. `withdrawal_rate` drives withdrawals; the amount is after tax. Static withdrawal plan, no price triggers. One-off needs from `liquidity.needs` are followed; `life_events` ignored. No drop after a spouse dies. Withdrawals at the start of the year. **Rebalancing is built and OFF by default (RE-152)**: the user's test setting is a check every 3 months and a 10% band relative to each class's own target weight, back to target when triggered, tax-advantaged accounts first, oldest lot first, trading cost always charged (RE-143 to RE-151); the user's research list is `DECISIONS_FOR_RESEARCH.md`. Last age 100 (changeable). Account order kept as proposed, to be confirmed. Annuity payments stay constant nominal unless the contract has a cost-of-living rule (O-33). Inflation: the team's Path A (start 3.93% settling to 2.40% a year; `INFLATION_REVIEW.md`); **a client's own `profile.client_inflation_rate` overrides it and stays constant every year (RE-114).** Monte Carlo is only the baseline of the price model. No research paper is implemented.

## 7. Open decisions (owner: the project lead unless stated)

- **RE-168** (V16, default) every class's average from the paths: cash + beta x the US market premium on the generator's own risk, anchored on RE-36a (US market 6.92%) and RE-36e (cash 1.96%); tables `equilibrium` (default), `borrowed_long_run` (**RE-36**, the old one figure per class, 0 for gold and crypto, **O-16**) or `ten_year_window`.
- **O-36** tax thresholds: **a major decision, pending** (RE-140); default `indexed_with_inflation`, `frozen_2026` kept as a sensitivity (provisional, RE-112).
- Agree the monthly return array shape with the price-model people (RE-144); the choices in `DECISIONS_FOR_RESEARCH.md` (band size, check interval, account and lot order, trading-cost case) are decided by measurement on many paths.
- **O-12** number of simulated paths: the tax engine takes about 25 to 35 ms per call, so 1,000 paths over 40 years is about 3 hours without caching or approximation.
- Account order (RE-40); **O-22** distinctive ideas; **O-23** research papers; **O-34/O-35** whether the price model supplies income yields and a bill-rate path. Stressed inflation path: deferred.

## 8. Tax engine notes

- Used: branch `tax_person2` (**declared final by the project lead**), commit b897b4f (15 Nov 2026), on persona schema 0.9.0. **This project never changed the tax engine.** Its own test folder: 1,201 pass; the failures are the missing `ASSET_DATA_V2` folder (not in the repository by design), 13 cost-package files named by a manifest but absent from `annual_tax/COSTS_V2`, and one collection error. The input data in `INPUTS_DATAS` is identical to the data inside the tax engine (no extra laws); this project's `inputs/` is newer (adds the required-distribution tables).
- Coverage on our data (`TAX_ENGINE_CHECK.md`): federal 108 of 108 runs; state 48 of 108. Known refusals: age-65 allowance missing; Alabama, Arkansas, Massachusetts, Mississippi, New Jersey and Pennsylvania build their own tax base; Michigan, Utah and California standard deduction missing. A refused state tax is shown as missing, never as zero.
- Self-employment tax is wired in (this project's adapter, RE-113; gross earned income is taken as net profit). Not wired in: the collectibles rate (low priority), inherited-IRA rules, Roth conversion five-year clocks.

## 9. What remains

1. **Price model** (baseline Monte Carlo per `PRICE_MODEL_BASELINE.md`, calibration, yields, gold and crypto); then many-path results and a speed plan.
2. **Rebalancing results on many paths** (the rebalancing mechanics are built; comparing its settings needs the price model and many paths, and is listed in `DECISIONS_FOR_RESEARCH.md`).
3. Tax gaps above, handled by the tax team: the collectibles rate (a cap of 28% on long-term gain, RE-135), Additional Medicare tax in the annual total, a faster policy lookup; state tax for the states the tax engine refuses. Dropped for now: bank-certificate penalty (no data, RE-136), inherited-IRA rules (RE-127). Roth five-year clocks are not in our data (RE-137).
4. Never-run account types: UTMA, equity compensation, SIMPLE, 403(b), 457(b); variable, indexed and immediate annuities. The 54 personas have no real CI records, only three made-up originals and four edge cases.
5. Replace the converter when the tax engine reads 0.12.0.

## 10. Rules for working on this

- Write every decision into `ASSUMPTIONS.md` the same turn, with a tag: `[User]`, `[Me]` or `[Open]`.
- No hard-coded or absolute paths; everything lives in the working folder.
- Never present a fixed-return result as a forecast; never drop a flag when showing a result.
- Two results are comparable only if their `run_record.comparison_key` matches.
- **Before pushing** (the folder is not yet a git repository): leave out `research_papers/` (copyright notice) and `inputs/ASSET_DATA_V2/`; keep usernames out of paths and messages. Commit name and rules: as the project lead decides.
