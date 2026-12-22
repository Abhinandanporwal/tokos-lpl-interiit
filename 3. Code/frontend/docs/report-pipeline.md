# How the report is built from the artifacts

The client-facing report is the **five-sheet investor proposal** at
`/client-proposal/?run=<id>`. It is not a separate document format: it is a
React route that reads the same run artifacts the dashboard reads, laid out as
five fixed 816×1056 sheets (US Letter at 96 dpi) and printed by the browser's
own Save-as-PDF.

Everything below was checked against run `r_b4ffd91b6bb7cb0c` on
2026-12-03. Nothing here is inferred from the type definitions.

```
engine run ──► 8 JSON artifacts ──► fetch ──► contract types ──► 5 sheets ──► print
                                              (proposal-contract.ts)
```

## Which artifacts the report reads

The report reads **three**, not the seven the dashboard uses:

| artifact | required | what it supplies |
|---|---|---|
| `comparison.json` | **yes** | the scorecard, every figure, the verdict |
| `decision.json` | no | `final_portfolio` only |
| `persona.json` | no | the client: age, filing status, state, goals, risk limits |

If `comparison.json` fails to load the report refuses to render. The other two
degrade to "not available" rather than being invented.

**`persona.json` is an eighth artifact** that does not appear in
[artifact-field-map.md](artifact-field-map.md) — that map covers the dashboard,
which never reads it. It is served by the API and present on this run.

## The gate before anything renders

```ts
const contractShaped = (cmp.scorecard ?? []).some((s) => !!s.kind);
```

The report keys **every figure** off `scorecard[].kind` (`current` /
`advisor` / `optimiser`). A run whose rows lack `kind` would render five sheets
of "not available" — honest, useless, and easily mistaken for engine failure.
So it stops and says the run predates the format, linking to `/proposal/`, the
older route that reads the earlier shape.

This is why two proposal routes exist. `/proposal` reads runs written before
3 Dec 2026; `/client-proposal` reads the current shape (optimiser V24,
retirement V27, comparison V33).

## Row selection

Three rows are pulled by `kind`, not by id:

```ts
const cur = byKind(cmp, "current");
const adv = byKind(cmp, "advisor");
const opt = byKind(cmp, "optimiser");
const threeWay = !!opt;
```

`threeWay` drives the layout: with no optimiser row the sheets render two
columns instead of three. The dashboard's label-based join is not needed here,
because the report never reaches into `candidates.json` or `projection.json`.

## The five sheets

| # | title | principal sources |
|---|---|---|
| 1 | Client profile: current investments (CI) | `persona.household`, `persona.risk`, `decision.final_portfolio.accounts[]`, `cmp.decision` |
| 2 | Transition costs and tax impact | `figures.day0`, `figures.tax.day0_tax`, `criterion(row,"tax_costs")`, `figures.placement_gap_usd` |
| 3 | Retirement income sustainability | `figures.retirement` — fan, `success_by_age`, `cashflow_by_age` |
| 4 | Historical back-test | `figures.backtest` — `charts`, `max_drawdown`, `stress` |
| 5 | Final recommendation | `cmp.decision`, `cmp.settings`, `cmp.provenance`, `cmp.rebalancing_rule`, `persona.valuation_date` |

Sheet 1's opening paragraph — age, filing status, state, retirement age,
Social Security steps, tolerable loss — is entirely `persona.json`. Without it
that paragraph becomes a single honest clause rather than five invented ones.

## The one rule the whole document hangs on

From `proposal-contract.ts`:

> A value the run did not produce says so. Never 0, never an em-dash the
> reader mistakes for a minus sign.

Implemented as a single constant and a set of formatters nothing bypasses:

```ts
export const MISSING = "not available";
export const has = (v: Num): v is number => ...
export function money(v: Num, opts) { if (!has(v)) return MISSING; ... }
export function pct(v: Num, dp = 1)  { if (!has(v)) return MISSING; ... }
```

Every figure on all five sheets goes through `money`, `pct`, `pts`, `age` or
`text`. That is what makes "not available" appear rather than `$0`, and it is
the same discipline as the dashboard's `num()` returning `null` for `tier: 9`.

## Sentences are chosen, never written

The prose is templates whose **wording is selected by the engine's own
verdicts** — `better` / `same` / `worse` from `criteria[]`, `keep` / `switch`
from `decision.verdict`, and `groupTone()` which collapses several criteria
into one of three tones. No sentence is composed for a client, and no adjective
appears that the engine did not license.

## `settings` is preferred over `provenance`

```ts
/* Preferred over `provenance`, which predates it and whose `backtest_window`
   is an OBJECT {start, end, months} -- handing that to React threw
   "Objects are not valid as a React child" and took the whole page down. */
```

Both blocks exist in `comparison.json` and carry overlapping fields with
*different shapes*. Sheet 5 reads `cmp.settings` first.

Note this is also where the dashboard and the report disagree: `settings.seeds_run`
says `1`, while `provenance.seeds` lists **three** seeds with three verdicts.
The dashboard trusts `provenance`; the report reads `settings`. See the UNSURE
section of [artifact-field-map.md](artifact-field-map.md) — this is unresolved,
and it means the two documents can describe the same run differently.

## What is missing on this run

Verified by rendering, not by reading code:

| sheet | missing | why |
|---|---|---|
| 3 — Retirement | 7 values | `wealth_fan` (gross, pre-tax) is `null`; `essential_spending_met` is `null`; the "chance the need is fully met" scenario fields are not emitted |
| 5 — Recommendation | 1 value | `cmp.rebalancing_rule` is not emitted |
| 1, 2, 4 | none | fully populated |

No `null`, `undefined` or `NaN` appears anywhere in the rendered document, and
there are no page errors.

## Producing a PDF

Open `/client-proposal/?run=<id>` and print (`Ctrl+P`) → Save as PDF. The sheet
size, page breaks and print colours are fixed in the route's `<Style>` block,
so the PDF matches the screen. There is no server-side renderer and no
Markdown step — the "report" is HTML sized to paper.

## Checking a run before you send it

```bash
python -I .run-tools/verify_map.py <dir-with-the-artifacts>
```

That reports which paths are present. For the report specifically, the two
things to confirm are that `scorecard[].kind` exists on at least one row, and
that `persona.json` is being served — without the first the report refuses to
render, and without the second sheet 1 loses its entire profile paragraph.
