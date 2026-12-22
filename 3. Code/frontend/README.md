# Transition Engine — web

Static frontend for the tax-aware portfolio transition engine.

## What this is, and is not

It **displays**. It does not compute. Every number is produced by the Python
engine and formatted here. There is no arithmetic on money in this codebase,
and there never should be.

## Stack

- **Next.js 15** with `output: "export"` — builds to a plain `out/` folder
- **React 19**, everything `"use client"`; no server components, no API routes
- **Tailwind v4** for layout and shell; plain CSS for charts and dense tables
- **TypeScript**, strict
- **No chart library** — charts are hand-written inline SVG
- **No state library** — three endpoints and a poll

## Run it

```bash
npm install
npm run dev        # http://localhost:3000
npm run build      # -> ./out
npm run typecheck
```

In development, point the frontend at the Python API:

```bash
cp .env.local.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
```

In production `NEXT_PUBLIC_API_URL` is left empty — FastAPI serves `out/` from
its own origin, so requests are same-origin and no CORS is needed:

```python
app.mount("/", StaticFiles(directory="web/out", html=True), name="web")
```

## The rules that matter

**1. Money is a string.** The engine computes with `Decimal` at precision 60.
Converting to a JavaScript float at the boundary reintroduces exactly the error
the engine exists to avoid. Values stay strings; `src/lib/format.ts` converts to
a number only at the moment of display.

**2. `value: null` means "could not be computed". It is never zero.** It renders
as an em dash with its caveat on hover — see `<Amount>` in `components/Tile.tsx`.

**3. The engine emits reason codes, not sentences.** `{code, params}` arrives from
Python; the English lives here. Copy changes must not require a backend deploy.

**4. Run ids are query params.** `/analysis/?run=abc`, never `/analysis/abc` —
static export cannot build a route for an id that does not exist yet.

**5. Status colours are reserved.** Green/amber/red mean pass, warning, failure.
They are never reused as a series colour, and they always ship with an icon and
a word, never colour alone.

**6. Don't swap a series colour without re-validating it.** The palette in
`src/styles/tokens.css` passed colour-vision, lightness, chroma and contrast
checks. Green `#008300` against orange `#eb6834` fails CVD separation — that
combination was tested and rejected.

## Layout

```
src/
  app/            routes — one folder per screen, all "use client"
    globals.css   Tailwind import + base type and numerals
    steps.ts      the four-step definition used by the sidebar
  components/
    Shell.tsx     dark sidebar, stepper, main column
    Tile.tsx      bento grid, tiles, stat, <Amount>
  lib/
    types.ts      shapes from the engine
    format.ts     money / pct / pts formatting, null handling
    api.ts        derive · analyse · run, plus the candidate stream poll
  styles/
    tokens.css    design tokens — a theme swap is this file and nothing else
```

## Three backend speeds

The screens map onto three different compute costs. Keep them separate; the
first two must stay instant.

| Call | Cost | Used by |
| --- | --- | --- |
| `derive` | <50 ms | the live panel on the client screen |
| `analyse` | seconds | portfolio analysis, no optimiser |
| `runs` | ~70 s | the full pipeline, polled |
