# Artifact field map

Which artifact supplies which value on `/analysis`.

Every path below was checked against a real run (`r_b4ffd91b6bb7cb0c`,
engine `integrated-1.2.0`, lane `live`) with `.run-tools/verify_map.py`. Paths
are marked:

- **USED** — the adapter reads it today, confirmed present in the run.
- **AVAILABLE** — present in the artifacts, the adapter does *not* read it.
- **ABSENT** — the field exists in the contract but this run left it null.
- **UNSURE** — flagged, not yet resolved. Do not build on these.

Re-run the check against any run with:

```bash
python -I ../.run-tools/verify_map.py <dir-with-the-7-artifacts>
```

`.run-tools` sits at the Desktop root, beside the two project folders, not
inside either. It does not read `input/persona.json`, so the persona paths
below are not covered by it.

To check the pages themselves against the stored runs:

```bash
node ../.run-tools/verify_analysis.mjs          # the whole matrix
node ../.run-tools/verify_analysis.mjs r_xxx    # one run
```

## The join

Rows do not share an id space:

| file | ids |
|---|---|
| `comparison.json` → `scorecard[]` | `CI00`, `D01`..`D05` |
| `candidates.json` | `CI00`, `C00`..`C10` |
| `projection.json` → `by_candidate` | `CI00`, `C00`..`C10`, `PI00` |
| `portfolios.json` | `C00`..`C10` (no `CI00`) |

A `D` id appears in no other file, so a scorecard row reaches its candidate by
**normalised label**. On this run `D03` "A5 glide S15 to 30%" is candidate
`C09`, which is also `is_chosen`. An unmatched row gets no figures rather than
a neighbour's.

## Precedence

`comparison.json` → `scorecard[].figures.*` wins. The other files are
fallbacks for runs whose rows carry no `figures`.

**One hard exception.** `figures.retirement.success_probability` (0.59 here)
and `projection.by_candidate[id].p_success` (0.46 here) are *different
measures*. Never mix them, and never pair one's value with the other's error
bar — see the defect note at the bottom.

## Header

| field | path | status |
|---|---|---|
| portfolio value | `candidates.json` → `CI00.metrics.portfolio_value` | USED |
| — alternative | `decision.json` → `final_portfolio.total_value` | AVAILABLE |
| spending a year | `comparison.json` → `scorecard[CI00].figures.retirement.yearly_amount.middle` | USED |
| tested window | `comparison.json` → `provenance.backtest_window` | USED |
| run id, engine, lane | `manifest.json` → `run_id`, `engine`, `lane` | USED |

## Verdict

The **decider** leads:

| field | path |
|---|---|
| verdict | `comparison.json` → `decision.verdict` (`"keep"`) |
| reason | `comparison.json` → `decision.reason` |
| confidence | `comparison.json` → `decision.confidence` (`"LOW"`) |
| winner | `comparison.json` → `decision.winner_label` |

The **optimiser's own answer** is a different thing and differs on this run —
`decision.json` → `verdict` (`"full"`), `target_label` (`"A5 glide S15 to
30%"`). Show it as what the optimiser recommended, never as the headline.

`decision.json` also carries `recommended_*` mirrors of the decider's fields
(`recommended_verdict`, `recommended_confidence`, `recommended_reason`), which
agree with `comparison.decision`. Either source works; the adapter uses
`comparison`.

## 01 Wealth

| field | path | status |
|---|---|---|
| fan | `figures.retirement.wealth_fan_after_tax` → `{ages, lowest_tenth, middle, highest_tenth}` | USED — 66 ages |
| pre-tax fan | `figures.retirement.wealth_fan` | AVAILABLE |
| wealth at last age | `figures.retirement.wealth_at_last_age_after_tax` | USED — stated field preferred over the fan's last point (they agree on every row of this run) |
| `wealth_end` | `figures.retirement.wealth_end` | ABSENT — derived from the fan |
| vs staying | `scorecard[].wealth_vs_current_median` | ABSENT — now read from `criteria[crit="wealth"].d`, the engine's paired median difference. Subtracting fan ends is a last resort only |

Fallback (only when no fan): `projection.json` →
`by_candidate[id].wealth_p10 / wealth_median / wealth_p90`.

**Do not trust that fallback on this run.** `CI00.wealth_median` is `"0.00"`
and `wealth_p90` is `"68774453.13"` against a $940K portfolio. The fan is the
reliable source; the projection's wealth scalars are degenerate here.

## 02 Money lasts

| field | path | status |
|---|---|---|
| curve and gauges | `figures.retirement.success_by_age` | USED — 8 checkpoints (70,75,…,105) |
| headline | `figures.retirement.success_probability` | USED — 0.59 |
| stderr | `figures.retirement.success_probability_stderr` | ABSENT — nothing shown; the projection's stderr belongs to a different measure |
| depletion age | `figures.retirement.if_it_runs_out_age.middle` | USED — 106 |
| cashflow band | `figures.retirement.cashflow_by_age` | USED — note it is **under `retirement`**, not at `figures` top level |
| unfunded share | `figures.retirement.unfunded_share` | AVAILABLE |
| need covered | `figures.retirement.need_covered_share`, `.essential_spending_met` | AVAILABLE |
| withdrawal sources | `figures.retirement.withdrawals_by_pool_median` | AVAILABLE |
| paths, last age | `figures.retirement.paths`, `.last_age` | USED |

Fallback: `projection.json` → `p_success`, `money_left_curve`,
`depletion_age_median`. Different measure — use only when the row has no
`figures` at all.

## 03 Holdings and costs

| field | path | status |
|---|---|---|
| allocation bars | `figures.backtest.allocation_start` | USED — 8 sleeves |
| day-one cost | `figures.day0.amount` | USED — per row (`CI00` 0.0, `D01` 15713.48) |
| itemisation | `figures.day0.by_category` | ABSENT — `{}` on every row |
| itemisation fallback | `plan.json` → `ledger[]` summed by `category` | USED |

The ledger reconciles exactly: `spread 1.69 + trade_charge 186.00 +
tax_federal_ordinary −35.49 + tax_state −9.43 = 142.77`, equal to
`decision.json` → `cost_to_switch.value` `"142.77"`. `checkCost()` asserts
this. **It describes the chosen candidate (`C09`) only** — do not attach it to
another row.

**Granularity trap.** The fallback `candidates.json` → `[id].allocation` is
three coarse sleeves (`Cash`, `Equity`, `Bonds`), while
`figures.backtest.allocation_start` is eight fine ones. Falling back silently
changes what the chart means.

## 04 Back-test

| field | path | status |
|---|---|---|
| series | `figures.backtest.charts` → `{months, growth_of_1.gross, underwater, rolling_12m_return, rolling_12m_volatility}` | USED — 116 months |
| window | `figures.backtest.window` | USED |
| max drawdown | `figures.backtest.max_drawdown` | USED — the `cvar95_loss_1y` fallback was removed, being a different statistic |
| start / end value | `figures.backtest.start_value`, `.end_value_after_tax` | AVAILABLE |
| growth after fees | `figures.backtest.cagr_net_fees` | AVAILABLE |
| drags | `figures.backtest.fees_paid`, `.fee_and_cost_drag`, `.tax_drag` | AVAILABLE |
| locked holdings | `figures.backtest.locked_share`, `.locked_frees_on` | AVAILABLE |
| stress windows | `figures.backtest.stress` | AVAILABLE — under `backtest`, not `figures` top level |

`candidates.json` → `metrics.volatility` is **ABSENT** on this run; there is no
volatility fallback.

## 05 Drivers

| field | path | status |
|---|---|---|
| comparison table | `scorecard[].criteria[]` → `{crit, status, a, b, d, se}` | USED — `a` is this row, `b` is current |
| | empty on `CI00` by design (it is the baseline) | |
| horizon bars | `candidates.json` → `metrics.advantage_5y / _10y / _20y` | USED |
| break-even age | `scorecard[].break_even_age` | ABSENT (key present, value null) — the page says "not computed", never "does not pay back" |
| break-even years | `scorecard[].break_even_years` | ABSENT; fallback `metrics.break_even_years` also ABSENT |
| break-even chart | `scorecard[].wealth_difference_by_age` | **ABSENT — no fallback exists.** Needs an engine request; nothing else carries a per-age difference series |
| win share | `scorecard[].win_share` | ABSENT |
| horizon comparison | `candidates.json` → `metrics.advantage_5y / _10y / _20y` | USED — this panel shows these and the paired difference at the last age. The old three-bar split (day-one cost, tax change, "growth and everything else") was arithmetic done here, not a figure any artifact states, and the third bar was defined as whatever the other two left over |
| per-criterion detail | `scorecard[].rows[]` | AVAILABLE — the same comparison with `difference` as a Quantity and `standard_error` beside it. Carried through the adapter; not yet rendered |

Fallback for criteria: union of `better_on[]` / `worse_on[]` across rows gives
direction only, every magnitude null.

**Tax and costs over the plan** comes from
`figures.retirement.lifetime_tax_and_costs_median`, with
`lifetime_tax_federal_median`, `lifetime_tax_state_median` and
`lifetime_costs_median` beside it. See UNSURE below.

## 06 Final portfolio

| field | path | status |
|---|---|---|
| holdings, trades | `plan.json` → `holdings[]`, `trades[]` | USED — keep `trades[].lot`; which lot is sold decides the gain |
| sleeves before / after | `candidates.json` → `CI00.allocation`, `[is_chosen].allocation` | USED |
| ready-made equivalent | `decision.json` → `final_portfolio.{accounts, trades, sleeves_before, sleeves_after, total_value}` | AVAILABLE — the adapter rebuilds this from `plan.json` instead |
| per-candidate holdings | `portfolios.json` → `{C00..C10}.holdings[]` | **AVAILABLE, not read at all** |

`portfolios.json` holds the full holdings list for **every** candidate, keyed
`C00`..`C10`. `plan.json` holds them for the chosen one only. So this is the
source for showing holdings of a row the client did not pick — the adapter
fetches the file and ignores it.

## Provenance footer

`comparison.json` → `provenance`: `engine`, `tax_provider`, `tax_by_engine` /
`tax_by_fallback`, `paths` (100), `last_age` (105), `seeds[]`, `seed_rule`.

`seeds` is the verdict, not a footnote:

```
20261120 → switch (Benchmark 1/N)
20261121 → keep   (Current (CI))
20261122 → keep   (Current (CI))
```

under `seed_rule`: *"a move is recommended only when every seed picks the same
winner; otherwise the current portfolio is kept."*

---

## persona.json — the eighth artifact

Served from the run's `input/` directory by the same route
(`ARTIFACTS` allowlist plus `ELSEWHERE` in `transition-api/app/routes/runs.py`),
so it is addressable by run id alone. The dashboard fetches it with the other
seven and it is what makes the client's own facts reproducible from a run id
rather than from whichever browser created the run.

| field | path | status |
|---|---|---|
| age at the run's own date | `household.primary.date_of_birth` at `valuation_date` | USED — `ageAt()`, never the wall clock |
| retirement age | `household.primary.retirement_age` | USED — float here, int for the spouse |
| filing status, state | `household.filing_status`, `household.state` | USED |
| loss limit | `risk.max_tolerable_loss` | USED — fraction; also the limit the worst-fall row is measured against |
| risk direction | `risk.change_vs_current` | USED |
| valuation date, tax year | `valuation_date`, `tax_year` | USED — the Basis note in the footer |

The session draft (`lib/store.ts`, sessionStorage) remains a fallback for runs
served without a persona, and only that.

## Shape hazards found while wiring this up

Each of these is a real run, not a hypothetical.

| hazard | run | what it did |
|---|---|---|
| **3 to 7 scorecard rows** — `current` + 0..n `advisor` + 0..6 `optimiser` | `r_b4ffd91b6bb7cb0c` (6), `r_a0be556b5cd74662` (7) | taking the first row of each kind dropped three scored candidates silently. Resolved by `decision.winner_id`, with a selector and a list of what is not charted |
| **no advisor row at all** | `r_a606626daa2599f8` | nothing is proposed when no `proposals.json` was uploaded (WEB-20) |
| **`scorecard[].id` absent** | `r_sample_contract` | three rows keyed `undefined`; the adapter now falls back to a positional id, never matched against another file |
| **fan with `ages` and `middle: null`** | `r_sample_contract` | `.map` of null took the whole page down with a client-side exception |
| **`criteria: []`** | all three `no_suitable_candidate` runs | a scored mode publishes criteria under the deciding mode, not in `per_pi` |
| **`figures.suitability` null on every row** | every run | the hero's risk pills and `fits()` were dead; the worst fall now falls back to `backtest.max_drawdown` against `persona.risk.max_tolerable_loss` |
| **`backtest.volatility` null on every row** | every run | derived from `charts.growth_of_1.net_fees` via `lib/series.ts`, shared with the investor proposal |
| **`wealth_fan` (gross) null on every row** | every run | the Before-tax toggle emptied the section; it is disabled with a reason |
| **`day0.by_category` `{}` on every row** | every run | the ledger fills it for the chosen candidate only, so the page printed "Nothing is bought or sold · $0" beside a $15,713 cost |
| **`final_portfolio.accounts[]` has only `label, owner, value_before`** | every run | `owner` was being written into `tax_bucket` (so the sub-label matched nothing) and `value_after` defaulted to `value_before` (so "After" was a copy of "Today") |
| **`complete` does not imply all artifacts** | `r_a015701620fc53dd` (no comparison), five runs with no `plan.json` | 404 `artifact missing`, not 409 |

### Artifact states the endpoint distinguishes

`lib/artifacts.ts` keeps these apart all the way to the screen; they used to
collapse into one `catch (() => null)`.

| server answer | state |
|---|---|
| 409 `run_not_complete` | `pending` — the only one worth polling |
| 404 `not_found` with `params.run_id` | `unknown-run` |
| 404 `not_found` with `params.name` | `missing` |
| 200 with the wrong shape | `invalid` |
| anything else | `failed` |

`portfolios.json` is fetched on demand when a holdings list is expanded,
joined `D0x → C0x` through the adapter's candidate match. It is the only
source for the holdings of a row the client did not pick.

---

## UNSURE — do not build on these

**1. `settings.seeds_run` contradicts `provenance.seeds`.**
`provenance.seeds` lists three seeds with three verdicts; `settings.seeds_run`
says `1` and `settings.seeds.basis` says `"a single simulation seed"`. The
adapter trusts `provenance`, which is why the page says the checks disagreed.
If `settings` is right, that sentence is wrong. Ask the engine team.
The page no longer resolves this quietly: both counts are stated in the
provenance panel and the disagreement is raised as a warning.

**2. ~~`lifetime_tax_and_costs_median` ≈ $8.39M~~ — RESOLVED, now rendered.**
The artifact states `lifetime_tax_federal_median 6,329,924` +
`lifetime_tax_state_median 1,937,522` = `8,267,446` of tax.
`projection.lifetime_tax_median` reaches `8,420,991` independently — within
0.3%, with basis `usd_2026`, so today's dollars not nominal. Over a 40→105
plan that is ~$127K a year on the income funding $326K a year of spending:
about a 28% average rate. `SHOW_LIFETIME_TAX` is now `true` and the panel
reads from federal+state, summed only when both are present.

Note `lifetime_tax_and_costs_median` (8,392,731) is a **different, larger**
figure and the two are not interchangeable. It is also not simply tax plus
`lifetime_costs_median` — federal + state + costs = 8,351,290, leaving about
41,440 unaccounted. Something else sits inside the combined number. Carried
through where the engine states it; never reconstructed.

**2b. Difference of medians vs paired median difference.**
For `D01` the fan ends 30,444 above current, but the engine's `wealth`
criterion reports `d ≈ -3.4e-13` and status `same`. These are different
statistics — the median of per-path differences is not the difference of
medians — and the engine computes the paired one ("paired median wealth" in
the version string). The adapter now uses the engine's `d`, so the headline
agrees with the criteria table. Whether a paired difference of ~0 across four
of five rows is itself expected is worth asking the engine team.

**3. `scorecard[].rows`** — an unexamined key on each scorecard row. Not read,
contents unknown.

**4. Statistical power.** `provenance.paths` is 100. Several criteria are
badged `better` on differences smaller than twice their own `se` (e.g.
`funded`: `d = 0.02`, `se = 0.0141`). The badges are the engine's call, but
they are weaker than they look.

---

## Known defect

`figures.retirement.success_probability_stderr` is **absent**, and the adapter
falls back to `projection.by_candidate[id].p_success_stderr` (`0.0498`). That
error bar belongs to the projection's `p_success` of **0.46**, not to the
displayed **0.59**. Pairing them attaches one measure's uncertainty to
another's point estimate.

A point estimate and its error bar must come from the same source. Where the
artifact states no stderr, show none.
