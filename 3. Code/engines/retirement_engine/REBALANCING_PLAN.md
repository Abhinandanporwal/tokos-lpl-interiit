# REBALANCING_PLAN: what exists, what to build, how to test (package D, item 1)

Written 18 Nov 2026. **Status: BUILT on 18 Nov 2026 (RE-152).** Sections 3 and 8 are superseded in part by section 9 and by `INTERFACES.md`: the settings are an object, `bands_return_to` is only `target`, and the `comparison_key` is NOT changed by the rule (it names the price paths; the rule is in `run_record.rebalancing`). Open for the user: give the price-model people the monthly array shape; research items are in `DECISIONS_FOR_RESEARCH.md`. Background: `ASSUMPTIONS.md` RE-30, RE-106, O-40; `WORKLOADS.md` package D.

## 1. What exists today

- `config/settings.json` has `"rebalancing": "none"`. No other value is accepted or read; there is no rebalancing code.
- Holdings keep their own growth, so weights drift toward whatever has the higher return. On the fixed-return table this flatters wealth and risk at 100 (RE-106).
- The yearly loop in `retirement/engine.py` (`_run_path`) runs in this order: contributions and income, withdrawals at the start of the year (`_draw`, RE-73), reinvest any forced surplus, **markets** (each holding grows by its class return less its expense ratio), advisory and plan fees, **one tax call** for the year (`tax_call(f)`), pay tax on the other income, write the row.
- Facts for the tax call accumulate in `f` (`short_term_gain`, `long_term_gain`, `early_withdrawal_base`, and so on). Anything that sells a taxable lot adds to `f` before the tax call, so a rebalancing sale is taxed in the year it happens with no new tax-engine call.
- Lot handling already exists in `_take_from_account`: oldest lot first, basis scaled by the part sold, long or short term from the acquisition date, flags for unknown basis or date. `_add_to_account` already creates a new lot (basis = amount, acquired = 1 January).
- The portfolio records (persona 0.12.0, CI 0.1.0) carry **no target weights** and no rebalancing rule. Schema changes are not allowed for now (WORKLOADS D), so both live in settings.

## 2. What rebalancing means here

Selling what has grown and buying what has lagged so the dollar weights return to the target. The rule sees only the calendar and the current weights; never a price forecast (RE-27, RE-106). It reports facts: trades, gains, costs, drift. It never says rebalancing is better.

## 3. The four rules

| Rule | When it trades | What it trades |
|---|---|---|
| `none` | never (today's behaviour, stays the default, results must stay identical) | nothing |
| `annual` | every 1 January, after the year's withdrawals and before the market return | sells overweight classes, buys underweight classes, back to target |
| `bands` | on 1 January only if some class is off target by more than the band (default: 5 percentage points absolute, or 25% of its target, whichever is hit first; both configurable) | the same full trade back to target (variant: only back to the band edge, set by `bands_return_to`) |
| `via_withdrawals` | never sells for rebalancing; steers cash flows instead | withdrawals are taken from the overweight classes first; contributions and forced-surplus reinvestment go to the underweight classes. Costs no tax beyond the withdrawal itself. Cannot fix a drift larger than the cash flow |

## 4. Design

**Where it runs.** New module `retirement/rebalance.py`, called from `_run_path` right after withdrawals and surplus reinvestment and before the markets block. Weights are therefore those at the start of the year after the withdrawal. For `via_withdrawals` the module supplies the holding order to `_draw` and `_add_to_account` instead.

**What is rebalanced.** Only accounts the plan can trade: `_drawable`-style rule, minus annuities and restricted accounts, inherited accounts, health/education accounts (never touched, RE-26, RE-42). Excluded wealth is outside the portfolio and is never traded.

**Weights are by asset class (the 14 classes), at household level.** A class's weight is its value over the value of all tradable accounts.

**Where the trades go (tax-aware, RE-106).**
1. Trade inside tax-deferred and Roth accounts first: sells there realise nothing. Within one account, sell overweight classes and buy underweight classes, each only up to what that account holds or can absorb.
2. Any deviation left over is traded in taxable accounts: sells realise gains through the existing lot logic (oldest lot first); buys open a new lot (basis = price paid, acquired 1 January).
3. Money moves only inside an account; nothing moves between accounts (that would be a withdrawal and contribution). Buying a class an account does not already hold is not done (no new funds are invented): the leftover is reported as unreachable drift.
4. Sales and purchases inside one account net to zero, so no cash leaves the portfolio. Costs are the only leak.

**Gains and tax.** Taxable sales add to `f["short_term_gain"]` or `f["long_term_gain"]`. The year's single tax call then includes them. The tax on them is paid the same way as other-income tax today (RE-96: other income first, then the portfolio). No change to the withdrawal solver; no extra tax calls, so latency is unchanged. Separate row fields report how many gains came from rebalancing. Wash-sale rules are not applied (flagged).

**Trading costs.** From `inputs/COSTS_V2`: commission rule for brokerage trades and ETF spreads, both only partly collected. Setting `trade_cost_rate` (default `0`, flagged as "assumed, not collected" in every result that trades). Costs are taken from the account traded in, like fees (`tax_treatment=False`).

**Target weights (O-40).** Default: the class weights of the tradable portfolio at the valuation date. Optional override: `settings["rebalancing_targets"]` = `{class: weight}`, validated to sum to 1. A proposed portfolio's own target is passed by the caller in settings, not in the records. New contributions and surplus follow the current weights unless `via_withdrawals`.

**Comparison key.** The rule and its parameters go into the run record and the `comparison_key`, so two results with different rebalancing rules can never be mistaken for a clean comparison of portfolios.

**Outputs added to each yearly row:** `rebalanced` (yes or no), `rebalance_traded` (dollars sold), `rebalance_gain_short`, `rebalance_gain_long`, `rebalance_costs`, `max_class_drift` before and after, `unreachable_drift`. Run record: totals over the run, the rule used, and the standing disclosure (tax on gains, costs, giving up part of long trends, whipsaw; it controls risk and does not reliably raise return).

## 5. Build steps

1. Refactor `_take_from_account`: pull the lot-selling loop out into `_sell_holding(acc, holding, amount, ctx, tax_treatment)` so rebalancing and withdrawals share it. All 38 current tests must pass unchanged.
2. `rebalance.py`: weights, targets, drift, and the trade planner (tax-advantaged first, taxable last, per-account netting).
3. Wire `annual` and `bands` into `_run_path`; add row fields, flags, run-record and comparison-key entries; settings validation (`rebalancing` in `none|annual|bands|via_withdrawals`).
4. `via_withdrawals`: overweight-first draw order and underweight-first reinvestment.
5. Tests (section 6).
6. Docs: `ASSUMPTIONS.md` same day, `INTERFACES.md` (settings), `README.md`, `LATENCY.md` re-run with `tools/measure.py`, and `WORKLOADS.md` D item 1 ticked.

## 6. Tests (hand-worked, in `tests/test_engine.py`)

- **Default unchanged:** `none` reproduces every current test result exactly.
- **Conservation:** total value before trades = after trades + costs, to the cent; per-account net trade = 0.
- **Hand case:** taxable account 100,000 at 60/40, drifted to 70,000/30,000 after a year; target 60/40: sell 10,000 of stocks, buy 10,000 of bonds; with lot basis 6,000 on the stock sold, the gain is 4,000, long term, and it appears in the tax call.
- **Tax-advantaged first:** the same drift with an IRA holding both classes: no gain is realised, taxable account untouched.
- **Idempotence:** a second rebalancing straight after the first trades nothing.
- **Bands:** drift inside the band: no trade; drift beyond it: full trade; the band-edge variant stops at the edge.
- **`via_withdrawals`:** withdrawals come from the overweight class; no sale beyond the withdrawal; weights move toward target by exactly the cash flow.
- **Unreachable drift:** a class the accounts do not hold is flagged, not invented.
- **Bounds:** zero-volatility path, identical returns for all classes: rebalancing changes nothing.
- **Comparison key:** differs when the rule differs; identical when only the portfolio differs.
- **Name check:** `python -I tools/check_names.py` before any push.

## 7. Decisions needed (suggestion first)

1. **Level of weights (O-40):** household level across accounts with tax-advantaged first (suggested), or each account to its own starting mix (simpler, no cross-account effect, higher tax in taxable accounts).
2. **Target source:** starting weights by default, optional override in settings (suggested), or a target stated in the portfolio record (needs a schema change, not allowed now).
3. **Band defaults:** 5 points absolute or 25% relative, full return to target (suggested).
4. **Trading cost default:** 0, flagged "assumed" (suggested), or a stated rate from `COSTS_V2` once the commission and spread data are complete.
5. **Where the rule lives:** settings per run, passed by the comparison engine (suggested), since the persona and CI schemas are frozen.
6. **Package B needed?** No for the build; yes for meaningful results, because with fixed returns every class grows steadily and drift is mechanical. Tests use fixed returns; real comparisons need the many-path price model.

## 8. Revision 18 Nov 2026 (the user's requests): independent switches, calendar and bands together, trading cost always on

Replaces the single `rebalancing` value of section 3 by a small group of settings that can each be turned on, off or changed without touching the others. Nothing is built yet.

```
"rebalancing": {
  "enabled": true,                  // false = no rebalancing at all (today's behaviour)
  "calendar_months": 3,             // check every N months; null = no calendar check
  "band_relative": 0.10,            // trade only if a class is more than 10% (of its own target weight) off; null = bands off
  "band_absolute": null,            // optional, in percentage points; null = off
  "bands_return_to": "target",      // "target" or "band_edge"
  "min_trade": null,                // ignore trades smaller than this (dollars or share of portfolio); null = off
  "via_cash_flows": false,          // steer withdrawals, contributions, surplus toward underweight classes (no sales)
  "account_order": "tax_advantaged_first",
  "trade_costs": "table"            // trading cost always charged; "table" = from COSTS_V2, or a flat rate
}
```

How the switches combine (all four cases must work, tested):

| calendar_months | band_relative | Behaviour |
|---|---|---|
| set | set | **Check every N months; trade only if a class is outside its band** (the user's "every 3 months and 10%") |
| set | null | Trade back to target at every calendar date, whatever the drift |
| null | set | Watch the bands at every engine step; trade when breached |
| null | null | Nothing triggers; same as `enabled: false` (reported) |

The values 3 months and 10% are today's defaults only; every value is read from settings, so the comparison engine can change them per run, or later make them dynamic.

**Time step.** The engine's year is one step and the price model hands over yearly returns (RE-15). A quarterly check needs sub-year weights. Plan: the engine gets a `steps_per_year` (4 for quarterly, 12 for monthly). Until the price model supplies sub-yearly returns, each yearly return is split into equal geometric sub-period returns (labelled approximation: no swings inside the year, so a band is reached only by steady drift). When the scenario set carries an optional sub-yearly return array, the engine uses it. That extension of the scenario-set contract needs the other packages told before it is relied on.

**Holding dates matter once trades are frequent.** Every rebalancing purchase becomes a lot dated on the trade date; selling it again within a year is a short-term gain. So lots get real trade dates (not 1 January), and the report shows short-term and long-term gains from rebalancing separately.

**Why trades in tax-deferred and Roth accounts come first (answer to the user's question).** Selling and buying inside a traditional IRA is not a withdrawal: nothing is taxed then, and the later tax on the whole withdrawal is the same dollars whether the IRA holds stocks or bonds. Inside a taxable account, a sale realises a gain this year. So the order is about *when* tax is triggered, not whether the IRA tax disappears (it does not). A side effect: which account absorbs the trades changes later growth in that account and so later tax, and the engine computes that. `account_order` can be `tax_advantaged_first` or `proportional` (each account trades its share; hits the taxable account harder).

**Trading cost, always on.** `inputs/COSTS_V2` holds, per product, a per-trade charge (examples: $7 stock, $9 ETF, $50 fixed income) and a full bid-ask spread (stocks 0.01 / 0.11 / 0.18 percent for favours / base / against; ETFs about 0.01 to 0.03 percent). Per its own note, both legs pay, half the full spread each side. The engine charges, per rebalancing trade: the per-trade charge (waived for products or programmes that state none) plus half the spread times the amount, from the base column by default. Where the table has no value (bonds: not collected), it uses a stated floor and flags "assumed".

**How to choose the thresholds (no source in our data; general practice, not a finding).**
- Relative bands scale with the position: a 10% band on a 60% class is 54% to 66%; on a 5% class it is 4.5% to 5.5%, which trips often. The usual answer is `min_trade` (skip trades below a size) or an absolute band alongside.
- Daily checking with a tight band trades often: more costs, more short-term gains. Monthly is the smallest check interval I would allow by default; daily is allowed but flagged.
- The best way to set them from data is to measure: with many paths (package B), the comparison engine sweeps the band and calendar values and shows, for each, the number of trades, costs, tax from rebalancing, drift, and the spread of ending wealth. The engine only reports; the team picks.

**Questions put to the user (section 7 decisions 1 to 5 stay open too):**
1. "Every 3 months + 10%": check quarterly and trade only if outside the band (suggested), or trade every quarter always and also when a band is hit between quarters?
2. Does the 10% mean 10% of the target weight (60% target: 54 to 66), as assumed?
3. Return fully to target when triggered (suggested) or only to the band edge? Add a minimum trade size?
4. Accept the approximation (yearly return split into quarters) until sub-yearly returns exist, and tell the price-model people about an optional sub-yearly array?
5. Account order: tax-advantaged first (suggested) or proportional?
6. Sell the oldest lot first (RE-28, suggested) or the highest-basis lot first (lower gains, a different rule)?
7. Trading cost from the table, base column, with half spread per leg and a stated floor where missing?

## 9. Decisions of 18 Nov 2026 (the user's answers) and what they change

**Decided by the user:**
- D1: check every 3 months, trade only if outside the band (calendar check with a tolerance).
- D2: the band is relative to the class's own target weight: 10% of a 60% target is 6 points (54 to 66).
- D3: when triggered, trade fully back to target.
- D4: the price model will supply **monthly** returns. The engine therefore reads monthly class returns (12 steps per year) and no yearly-to-quarterly split is needed. The scenario-set contract gets an optional monthly array (`class_return_monthly[path][year][month][class]`); the user informs the other packages. The yearly array stays valid (the engine then uses one step per year, or the equal split for tests). Tax stays annual: gains from trades inside the year are added up and go to the single yearly tax call.
- D5: default `tax_advantaged_first`; other orders must stay selectable for later comparison (`taxable_first`, `proportional`).
- D6: oldest lot first stays the default; highest-basis-first is an option. Our tax engine does not choose lots: our engine works out each sale's gain from its own lot list and sends the gains, so a lot rule is ours to set. As the user notes, selling the highest-basis lots now leaves low-basis lots for later, so the gain is deferred, not removed; any gain is the time value and the later tax year, so it is a research item (R-8).
- D7: trading cost from `COSTS_V2`; where it has no figure a floor is used (below). All such choices are in `DECISIONS_FOR_RESEARCH.md`.
- A `min_trade` is wanted; the value is recommended below.

**Settings (supersedes the block in section 8):**
```
"rebalancing": {
  "enabled": true,  "calendar_months": 3,  "band_relative": 0.10,  "band_absolute": null,
  "bands_return_to": "target",
  "min_trade": {"share_of_portfolio": 0.005, "max_cost_share_of_trade": 0.01},   // null = off
  "via_cash_flows": false,
  "account_order": "tax_advantaged_first",        // | taxable_first | proportional
  "lot_order": "oldest_first",                    // | highest_basis_first   (rebalancing sales)
  "trade_costs": {"source": "table", "case": "base", "floor_full_spread_percent": {"etf_rounded_zero": 0.01, "no_data": 0.05}}
}
"withdrawal_lot_order": "oldest_first"            // | highest_basis_first   (separate on purpose, R-9)
```

**Recommended `min_trade` (my rule of thumb, not sourced; goes into R-6):** skip a trade if it is smaller than **0.5% of the tradable portfolio** or if its explicit cost (per-trade charge plus half spread) is more than **1% of the trade**. With a $9 ETF charge the second rule gives a floor of about $900; with $7 per stock about $700; with $50 per fixed-income trade about $5,000. Both limits are settings. Skipped trades leave a small drift that is reported, and the class is traded the next time it is outside the band.

**What a "floor" means here.** The cost table does not always have a usable spread: ETF pages show 0.00% when the true value is below 0.005% and cannot be zero (the cost note, point 6); bond spreads were not collected. A floor is a stated minimum figure used instead of zero or of nothing. Proposed, **assumed and flagged on every result that trades**: full spread 0.01% for an ETF shown as 0.00%, and 0.05% for any product with no spread at all. Half of the full spread is charged on each leg. They are our assumptions until the data exists (R-11).

**Why a check at every 3 months and a 10% band is the usual practice (stated carefully):** from general knowledge, not from our data: advisers, robo-advisers and many funds review on a calendar and trade only beyond a tolerance, because that keeps risk near target without trading every wiggle; the tolerance is commonly given as a rule such as 5 percentage points or 25% of the target, whichever is reached first, sometimes both. I have no source in our data for any of it, so the 3 months and 10% are the user's test values (R-2, R-3).

**Pros and cons of the band types (general reasoning):**
- *Absolute* (for example 5 points): simple, same for every class. Too loose for a small class (a 5% class would have to double or vanish before it trips), a little tight for a very large one.
- *Relative* (for example 10% of target): scales with each class. Trips often for a small class, which means small, costly trades; a minimum trade size handles that.
- *Both, whichever comes first* (the 5/25 idea): catches both cases, more settings to choose.
- *Calendar only*: predictable, trades even when nothing has moved. *Bands only*: trades only on need, but needs watching every step.

**Build order is unchanged (section 5), with these additions:** (a) engine accepts the monthly return array and runs `steps_per_year` = 12 inside each year; (b) trade-date lots and trade-cost lookup (`COSTS_V2` by product, with a coverage check: how many holdings in the CI records have a cost row); (c) `lot_order` options; (d) `account_order` options; (e) `min_trade`; (f) everything read from settings, every value changeable per run, rule and values in the run record and the comparison key.

**Still open before building:** the monthly array's exact shape needs to be agreed with the price-model people (suggested: `class_return_monthly[path][year][month][class]` next to the yearly array, same labels).

## 10. V14 (30 Nov 2026): the shared rule SR-1 (RE-165)

The rule built in sections 8 and 9 is now the team's shared rule, SR-1, used by the back-test engine as well (`REBALANCING_SHARED_SR1.md`). The code of the rule moved
to `retirement/shared_rebalance.py`, the same file as the back-test's `btengine/shared_rebalance.py`; `rebalance.py` keeps `config`, `targets`, `run_step`,
`sell_split`, `buy_split` and delegates. What changed: ON by default (3 months, 10% of a class's own target); lots highest basis first; held-away accounts never
traded; the exchange fee per leg is charged and bank deposits and CDs trade free. `tests/test_rebalancing.py` checks the defaults, the fingerprint of the shared
file, that held-away money is untouched, and the new cost terms (29 tests).

