> **Update 2 Dec 2026 (back-test  / retirement  / comparison): the default trigger is now SR-2 (a 3-point band on asset groups, looked at every 6 months); see `REBALANCING_SHARED_SR2.md` of the retirement engine and `REBALANCING_ADOPTED_RULE_SR2.md`. This file describes SR-1, still available by settings (`calendar_months` 3, `band_relative` 0.10, `band_group_absolute` null); everything after the trigger is unchanged.**

# Rebalancing: the team's shared rule SR-1

One rule for the back-test and the retirement projection, so their numbers can be read side by side and the comparison engine never sees a gap that is only a difference in rebalancing. Adopted 30 Nov 2026 (back-test decision B55, retirement RE-165).

**It is one file:** `btengine/shared_rebalance.py` (back-test engine, 0.5.0) and `retirement/shared_rebalance.py` (retirement engine) are the same file. Each engine checks its fingerprint (`shared_rebalance.sha256`) in its tests. Change it in both, or in neither. The comparison engine  sends the same settings to both engines.

## 1. The rule in one paragraph

Every 3 months the household's asset-class mix is compared with its starting mix. If any asset class is more than 10% of its own target away (a 30% target: outside 27% to 33%), every class is traded back to its target. Trades happen inside each account (money never moves between accounts), in IRAs and Roths first so no tax is paid where possible, and in taxable accounts only for what is left, selling the lots with the least tax first. Tiny trades are skipped. Every trade pays its cost from the cost table.

## 2. The rules, one by one (defaults; every value is a setting with the same name in both engines)

| # | Rule | Setting (default) |
|---|---|---|
| S1 | **When it looks:** at the end of month 3, 6, 9 … counted from the first simulated or projected month | `calendar_months` (3); `null` = watch every month |
| S2 | **When it trades:** only if some asset class is more than 10% of its own target weight off. With both bands off, every calendar date trades | `band_relative` (0.10), `band_absolute` (none, in percentage points) |
| S3 | **What it balances:** asset classes (the CI's `exposure_class`) across the household's tradable accounts together, not single holdings. When it trades, every class goes back to its target | `bands_return_to` ("target") |
| S4 | **Targets:** the day-0 class mix of the tradable accounts, unless given | `targets` (none) |
| S5 | **Tradable accounts:** in-scope accounts of kind taxable, tax-deferred (IRA, 401(k)) or Roth. Never: held-away or restricted accounts, annuities, inherited IRAs, health and education accounts. A holding the engine cannot trade (no price series, exit charges, a fixed credited rate) stays out of the targets | none |
| S6 | **Where the trades happen:** inside each account; in each account the sells equal the buys plus the trading costs. Tax-advantaged accounts first, taxable accounts only for what they cannot fix. Inside a class, trades are shared over its holdings in proportion to their value | `account_order` ("tax_advantaged_first"; or "taxable_first", "proportional") |
| S7 | **Which lots (taxable accounts):** highest basis per dollar first: losses first, then the smallest gains; unknown basis last. A lot held 12 months or more is long-term | `lot_order` ("highest_basis_first"; or "oldest_first") |
| S8 | **Small trades:** a leg under 0.5% of the tradable value, or costing more than 1% of itself, is skipped (flagged: a small drift is left) | `min_trade` ({0.005, 0.01}) |
| S9 | **Cost of one leg:** the product's LPL SAM trade charge + (half its full bid-ask spread + its exchange fee per leg) × amount, from `COST_TABLE_BY_PRODUCT.csv`. Funds at net asset value: no spread. Bank deposits and CDs: free. A published 0.00% ETF spread: floored at 0.01% (full). No row or no spread: 0.05% (full), no trade charge. A cost the record states for a holding comes first | `trade_costs` ({table, "base", floors}); the back-test's cost band re-runs it in the "favours" and "against" cases |
| S10 | **Order in a month:** market move and distributions → annuity charges → advisory fee → **rebalance** → yearly tax (back-test) / withdrawals and tax (projection) | none |
| S11 | **Off:** `"none"` or `{"enabled": false}` leaves the portfolio to drift | `enabled` (true) |
| S12 | **Cash flows:** the projection can also steer withdrawals to overweight classes and contributions to underweight ones (off by default). The back-test has no cash flows | `via_cash_flows` (false) |

## 3. Pseudocode (the shared file, in short)

```
targets = day-0 value of each class over tradable accounts / their total
each month k = 1, 2,...:
    (market, distributions, charges, fee)
    if k % calendar_months == 0 and some class |weight - target| > band_relative x target:
        D[class] = target x total - value                     # + buy, - sell
        for group in (tax-advantaged accounts, taxable accounts):     # account_order
            for each account (by id), up to 3 passes:
                move = min(what it can sell of overweight classes, what it can buy of underweight classes)
                sell overweight classes pro rata, buy underweight classes pro rata (inside the class, by holding value)
        drop legs under 0.5% of the total or costing > 1% of themselves; rescale each account so sells = buys
        costs = sum of leg costs; buys scaled by (moved - costs) / moved
        sells in taxable accounts: highest-basis lots first, gains into the year's tax
```

## 4. What changed for each engine

| | Before 30 Nov | Now (SR-1) |
|---|---|---|
| Back-test | Default `annual`: each **holding** back to its day-0 weight **inside each account**, every 12 months; least-tax lots; no minimum trade; ETFs at 0.00% spread cost nothing | Default `shared` (SR-1). `annual`, `quarterly`, `threshold` stay available as the older rules (and say so on the result) |
| Retirement projection | Off by default; when on (the comparison engine set yearly): asset classes across accounts, IRAs first, **oldest lots first**, held-away accounts traded unless the comparison engine's guard (D-025) stopped it; exchange fee not charged; bank deposits charged the 0.05% floor | On by default (SR-1); least-tax lots; held-away never traded by the engine itself; exchange fee charged; bank deposits and CDs free |
| Comparison engine | Projection: yearly calendar; back-test: annual per holding | Both: SR-1 with the same settings (`settings["rebalancing"]` overrides both alike); the report names the rule |

## 5. Rebalanced against left to drift

Every full back-test also runs the same portfolio with no trades ("drift") and shows both side by side, then the difference (`full_period.rebalancing_effect`): growth before and after fees and tax, end values, volatility, worst fall, trade costs, tax, how far the mix wanders, how often rebalancing came out ahead over every start month, and both paths inside the 2018, 2020 and 2022 shocks. On the sample clients SR-1 made fewer trades than the old yearly rule where the mix stayed inside the band, and paid less tax and trading cost (e.g. one client: 49 trades, $391 costs, $36.8k tax against 78 trades, $826, $42.6k), with the same control of risk. Over 2016–2026 rebalancing usually ended slightly behind drift (stocks grew into a larger share) with a smaller worst fall; this is a property of that decade, not a rule.

## 6. Limits of the rule (both engines alike)

- Classes, not holdings: two funds in the same class (or several single stocks, all `individual_stock`) can drift against each other without a trade. A concentrated stock is a concentration question, not a rebalancing one.
- The back-test's `simple` format has no `exposure_class`; it can be given per holding, otherwise the class is the transition engine's default for the product's data folder (ETFs and funds default to `us_total_mid_small`), flagged. The optimiser's PI records carry the class.
- No glide path: targets stay at the day-0 mix (a `targets` setting can set others).
- Wash sales and trading costs as a reduction of the gain are not modelled (as before).
- The per-trade charges are those of one LPL programme (SAM), applied to every trade, including inside retirement accounts (an assumption, as before).

## 7. Where to look

- Rule: `shared_rebalance.py` (both engines). Back-test adapter: `btengine/sim.py` (`_sr_view`, `sr_leg_cost`, the "shared rule" block). Retirement adapter: `retirement/rebalance.py`, `retirement/trade_costs.py`.
- Tests: back-test `tests/test_sr1.py` (9 tests: money stays inside accounts, IRAs first, held-away untouched, mix back inside the band, gross = after-fee trades, off = drift, cost rule, settings); retirement `tests/test_rebalancing.py` (29 tests, 3 new for).
- Decisions: back-test B55 (`docs/DECISIONS.md`); retirement RE-165 (`REBALANCING_PLAN.md`).
