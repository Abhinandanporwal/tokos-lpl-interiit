# Architecture — transition-engine-web

The frontend for the tax-aware portfolio transition engine. It **displays**;
it does not compute.

`README.md` covers the stack and how to run it. This file covers the shape:
what the boundaries are, why the data takes the route it does, and which rules
are load-bearing rather than stylistic.

---

## 1. The one rule

**Money arrives as a string and stays one.**

The Python engine computes in `Decimal`. Turning that into a JavaScript float
at the boundary silently reintroduces the exact error the engine exists to
avoid. So every exact quantity crosses as a decimal **string**, is converted to
a number only at the moment of display, and is never arithmetic'd in the
browser.

The corollary matters as much: a `Quantity` is

```ts
{ value: string | null, basis?, tier?, caveat?, source_ref? }
```

and **`value: null` means "could not be computed" — never zero.** `tier: 9`
means "not computed". `num()` in `lib/dash.ts` is the single place a Quantity
is unwrapped, so a null cannot silently become `0` on a page. Several pages
carry their own `pcOrGap`-style helper for the same reason: *0% is a real
return, and a reader cannot tell the two apart.*

If you add a figure, the question is not "what do I show when it's missing" —
it is "does the helper already say *not available* for me".

---

## 2. Deployment shape

```
next build  ->  out/            a plain folder, no Node in production
                  |
                  v
          FastAPI StaticFiles   mounted at "/" by transition-api
                  |
            same origin  ->  fetch("/v1/...") needs no CORS, no base URL
```

- `output: "export"` — there is no server, no API routes, no server components
  (except two thin wrappers, `app/page.tsx` and `app/analysis/page.tsx`, that
  exist only to export `metadata`).
- `trailingSlash: true` — `/analysis/` maps to `analysis/index.html`, which is
  what FastAPI's `html=True` mount serves.
- `images.unoptimized` — required with a static export; nothing is there to
  optimise them.
- `NEXT_PUBLIC_API_URL` is empty in production and points at the Python server
  during `next dev` on :3000.

---

## 3. The journey

```
  /                 landing                       components/Landing.tsx
  |
  /client/          1 · persona      ─┐
  /portfolio/       2 · current inv.  │  session memory only
  /proposals/       3 · proposed     ─┘
  |
  [ POST /v1/runs ] ──> RunOverlay ──> poll until complete
  |
  /analysis/        4 · the dashboard            components/dash/AnalysisPage
  |
  ├── /proposal/           advisor-facing detail, reads artifacts directly
  └── /client-proposal/    the investor document (5 pages, its own contract)
```

`app/steps.ts` is the single definition of the four-step rail; `Shell.tsx`
renders it.

### Why there are two proposal pages

`/analysis` is an **advisor** screen — it carries `standard_errors` and
`conservation_gap_usd`, and "Download the report" used to be `window.print()`
on it. That produced eight A4 pages against a five-page limit, with no
retirement or back-test figures, and printed `plan.json` — which belongs to the
*optimiser's* pick and need not be the portfolio the decision engine actually
chose.

`/client-proposal` is a separate document for a different reader: it takes the
winner from `comparison.json` and the retirement figures from
`projection.json`. Its contract is `lib/proposal-contract.ts` — which is
`PROPOSAL_FIELDS.md` written down as types, **every field optional**, so a run
that predates a field renders the page rather than crashing it.

---

## 4. State: three stores, session-scoped

| Store | Holds | File |
|---|---|---|
| persona draft | the form's flat, all-strings answers | `lib/store.ts` |
| current investment | flattened `accounts[]` + untouched `extra` | `lib/ci-store.ts` |
| proposals | the advisor's proposed portfolios | `lib/pi-store.ts` |

There is **no state library** — three endpoints and a poll do not need one.

`lib/mem.ts` is the substrate: in-memory slots backed by `sessionStorage`.
Deliberately not `localStorage` — a demo should start clean, and it still does
when the tab closes. The `sessionStorage` backing (WEB-50) exists because a
stray F5 used to lose a half-entered client with no warning.

**The shape-change hazard is handled there, not at call sites.** A CI saved
before `exposure_class` existed would be refused by today's validator; `mem.ts`
is where that is absorbed rather than letting it surface as a crash.

The flat form shape → nested schema shape conversion happens in exactly one
place per store (`toPersonaJson` and friends), so no form field ever has to
know about JSON pointers.

`ci-store.ts` keeps the ~208 schema fields it does not display in `extra`, so
an uploaded CI **round-trips without loss**.

---

## 5. The API client (`lib/api.ts`)

The entire server surface, typed, in one file. Three lanes, all the same shape
— POST returns an id immediately, then poll:

```ts
startRun / getRun / cancelRun / getArtifact / pollRun
startProjection / getProjection / getProjectionResult / pollProjection
startBacktest / getBacktest / pollBacktest
```

One error envelope: `{error:{code, message, params}}` → `ApiError`. **We branch
on `code` and write the sentence ourselves.** The engine emits reason codes;
this codebase owns every word a user reads. That is why `lib/labels.ts` exists.

---

## 6. The adapter layer (`lib/adapt.ts`) — the important one

The analysis page is written against `Comparison` and `DecisionDoc`
(`lib/dash.ts`). **The engine does not emit those.** It emits seven artifacts,
and roughly half of what the page needs lives under a different name, in a
different file, or — for the wealth fan and the back-test series — nowhere at
all.

All of that reconciliation lives here and only here. Teaching every panel to
read raw artifacts would bind the page to the engine's current field names and
make the next rename a twelve-place edit instead of a one-place one.

Three rules it keeps:

1. **Nothing is invented.** A figure with no source comes back `null`, and the
   page renders null as "not available" rather than `$0`.
2. **Nothing is borrowed.** If a scorecard row cannot be matched to its
   candidate, its figures are `null` — never the neighbouring row's.
3. **Every gap is reported.** `adapt()` returns an `AdaptReport` alongside the
   data, so a run can be checked *before* a demo rather than during one.

`docs/artifact-field-map.md` is the companion: every path checked against a
real run and marked **USED / AVAILABLE / ABSENT / UNSURE**. Do not build on
UNSURE.

---

## 7. Components

| Component | Role |
|---|---|
| `Shell.tsx` | nav, step rail, and **`BRAND`** — the single source of truth for the product name |
| `intake.tsx` | the step-page design system (hero, panels, sticky aside, action bar) |
| `Editorial.tsx` | dense form primitives — underline inputs, segmented controls |
| `RunOverlay.tsx` | the loading sequence, **driven entirely by server state** |
| `dash/AnalysisPage.tsx` | the twelve-panel analysis screen |
| `dash/Chart.tsx`, `Compare`, `Lasts`, `Backtest` | hand-written inline SVG |

**`RunOverlay` is worth reading.** The reference design it came from drives
seven stages from a 1,500 ms timer with the log lines and numbers written into
the file. Nothing here does: the clock is `state.elapsed_s`, "stage N of 3" is
the first non-terminal entry of `state.pipeline`, and the log is the server's.
If the server has nothing to say, the overlay says nothing — it never invents
progress.

No chart library. The charts are inline SVG because the data has rules
(nullable quantities, tiers, comparison keys) that a generic library would
flatten.

---

## 8. Styling

```
styles/tokens.css     the design system — swap a theme by replacing values here
styles/landing.css    the landing page
styles/dashboard.css  dense tables and charts
app/globals.css       Tailwind + @theme bridge exposing tokens as utilities
```

Tailwind v4 for layout and shell; plain CSS where density matters. The tokens
file carries its own constraints as comments — the categorical series colours
were validated for colour-vision deficiency, lightness band, chroma floor and
contrast, and **green `#008300` against orange `#eb6834` fails CVD separation**,
so do not substitute a series colour without re-running that check.

`.num` is tabular monospace everywhere: in a financial product the figures are
the typography that matters.

Print is a first-class target — the PDF is the browser's own, so there is no
second copy of the layout to keep in step. `@media print` in `globals.css`
drops the nav, un-inverts dark bands (toner), and keeps chart colours.

---

## 9. Things that will bite

- **The product name can drift again.** `Shell.tsx` exports `BRAND = "Tokos"`
  (τόκος, Greek for interest) and exists *specifically* to stop the name being
  spelled differently in four files. The earlier name, Waypoint, is now gone
  from every route title and every line of prose, but route metadata is a
  server component and cannot import a client module's constant, so the four
  `title:` strings still spell it by hand. If the name changes again, grep the
  whole tree rather than trusting `BRAND`. Two deliberate survivors: the
  `.wp-*` CSS classes and the `WP Sans/Body/Serif` font families, which are
  internal identifiers with no reader-facing text, and `.claude/launch.json`,
  which names the mock-up folder as it actually sits on disk.
- **Three persona schema versions are in play.** `docs/PERSONA_FIELDS.md`
  documents **0.9.0**; `normalise/persona.py` builds a **0.13.0**-shaped
  record; and it stamps `schema_version: "0.12.0"` because the 2026-11-15
  engine packages pin `const: "0.12.0"` and 0.13.0 is additive. Treat the doc
  as indicative and the server as authoritative.
- **Every page is `"use client"`.** The three server components exist only to
  export `metadata`; the real tree is a client component beneath them (see
  `app/page.tsx` → `components/Landing.tsx`).
- **Session-scoped means session-scoped.** A typed URL or new tab starts empty
  and the gate on `/portfolio` sends you back to step 1. That is intended.
- **A run id is enough.** `/client-proposal` reads `persona.json` and `ci.json`
  back from the run, so the document is reproducible from an id alone rather
  than from whichever browser happened to create it.

---

## 10. Map

```
src/app/
  page.tsx              landing (metadata wrapper -> components/Landing)
  client/               1 · persona
  portfolio/            2 · current investment
  proposals/            3 · proposed
  analysis/             4 · dashboard (-> components/dash/AnalysisPage)
  proposal/             advisor detail view
  client-proposal/      the investor document
  steps.ts              the four-step rail, defined once
  layout.tsx, globals.css
src/components/         Shell, intake, Editorial, RunOverlay, dash/*, charts
src/lib/
  api.ts                the whole server surface, typed
  types.ts              engine-shaped types + the money rule
  adapt.ts              artifacts -> the dashboard's contract
  dash.ts               the dashboard's contract
  proposal-contract.ts  PROPOSAL_FIELDS.md as types, all optional
  store/ci-store/pi-store/mem   session state
  labels.ts             reason code -> the sentence a user reads
  state-tax.ts          generated; see tools/gen_state_tax.py
docs/
  PERSONA_FIELDS.md     the persona contract (schema 0.9.0 — see §9)
  artifact-field-map.md which artifact supplies which value, verified
```

See also: `../transition-api/ARCHITECTURE.md` for the server that produces
every number on these screens.
