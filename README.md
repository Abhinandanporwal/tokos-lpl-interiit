# Tokos — source: frontend and backend

The advisor-facing application for the Inter IIT 2026–27 LPL Financial problem
statement, **tax-aware portfolio transition**: take a client's current
portfolio, compare it against one or more proposals after every cost that a
real switch incurs, and say whether moving is worth it.

**Live at [tokos-california.trade](https://tokos-california.trade).**
## 🥉 Achievement

**Bronze Medalist — Inter IIT Tech Meet 2026–27**

Awarded Bronze Medal for the LPL Financial problem statement, developing Tokos — a tax-aware portfolio transition platform.## 🥉 Achievement

**Bronze Medalist — Inter IIT Tech Meet 2026–27**

Awarded Bronze Medal for the LPL Financial problem statement, developing Tokos — a tax-aware portfolio transition platform.
```
frontend/   Next.js 15 — the advisor's four steps and the analysis dashboard
backend/    FastAPI    — normalises input, drives the engines, serves artifacts
runtime/    the engines, the pipeline and the asset data, as one archive
```

This branch is **the application on its own**, laid out the way the two
workstreams are split. It is a source branch, not a deployment: `main` carries
the same two trees as `web/` and `api/` alongside the engines, the research and
the Docker files.

The optimiser, the retirement projection, the back-test and the comparison
engine are a separate team's release, driven as subprocesses — never imported.
They are not our code, but they **are** in this branch, as a checksummed
archive under `runtime/`, so a clone has everything it needs. See
[Engines](#engines).

---

## Contents

- [What it does](#what-it-does)
- [Running it](#running-it)
- [Architecture](#architecture)
- [Engines](#engines)
- [The API](#the-api)
- [Artifacts](#artifacts)
- [Frontend](#frontend)
- [Configuration](#configuration)
- [What is not in here](#what-is-not-in-here)
- [Known gaps](#known-gaps)

---

## What it does

An advisor walks four steps. Each one produces a record; nothing is invented
between them.

| Step | Page | Produces |
|------|------|----------|
| 01 | `/client` | a **persona**: ages, retirement age, filing status, state, spending, risk limit |
| 02 | `/portfolio` | the **current investment (CI)**: accounts, holdings, lots, cost basis, exit terms |
| 03 | `/proposals` | one or more **proposed investments (PI)**, typed as full records |
| 04 | `/analysis` | the **verdict**, with every figure traceable to a run artifact |

The answer is one of three: **switch** to a named proposal, **keep** the
current portfolio, or **no suitable option**. A switch is recommended only
when a proposal is better on at least one measure and worse on none, and only
when all three simulation seeds agree. Disagreement is reported rather than
averaged away — a move has to be earned.

### The rule the whole app is built around

**A figure that the engine did not compute is never shown as a number.**

Not as zero, not as a dash that reads like zero, not as a plausible estimate.
Where a run carries no value the page says which figure is missing and why.
This is why the dashboard distinguishes "no capital gain" from "nothing held
in a taxable account, so no capital gain can arise", and why a tile that could
never be populated was removed rather than left showing `—`.

The engine envelope makes this checkable: every quantity arrives as
`{value, basis, tier, caveat, source_ref}`, and **`tier: 9` means "not
computed"** — never zero.

---

## Running it

In production there is no Node process: `next build` writes a static export and
FastAPI serves that folder from its own origin, so the browser needs neither
CORS nor an API base URL. One process, one port.

### Prerequisites

- **Node 22+** and **Python 3.12+** for the server
- **Python 3.13** for the engines, in a *second* virtualenv — they are pinned to
  the optimiser's numpy and scipy and the API is not. The two never share a
  process; the server only ever learns an engine's *location* and *interpreter*.

### Build and run

```bash
# 1. the frontend: a static export the backend will serve
cd frontend
npm ci
npm run build                      # writes ./out

# 2. the backend
cd ../backend
python -m venv .venv-api
.venv-api/bin/pip install -r requirements.txt

WEB_DIR=../frontend/out \
  .venv-api/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. Check `/v1/health` first — it reports which
engine is plugged into each lane and whether it is reachable.

### Developing the frontend

```bash
cd frontend
cp .env.local.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev                        # :3000, cross-origin, so DEV_CORS=1 on the server
```

`next dev` is cross-origin even though production is not, which is the only
reason `DEV_CORS` exists. Set it to `0` before deploying.

> Note: `NEXT_PUBLIC_*` is **inlined at build time**. Leave it empty for a
> production build or every request goes to whatever host did the build.

### Hosted

The deployed app is at **<https://tokos-california.trade>**.

It is the same single process described above — FastAPI serving the static
export and `/v1` from one origin — so the hosted site and a local run are the
same artifact, not two builds that can drift. Nothing about the deployment is
special-cased in the code; it is the environment that differs:

| | Local | Hosted |
|---|---|---|
| `DEV_CORS` | `1` | `0` — one origin, nothing to allow |
| `API_KEY` | unset (open) | **set** |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | empty — same-origin |

`NEXT_PUBLIC_*` is inlined at build time, so the hosted build is made with it
empty. A production build carrying a `localhost` value would send every request
from a visitor's browser to their own machine.

Treat the hosted instance as a demonstration, not a service: a run holds a
client's portfolio, the runs are a volume on the host, and `API_KEY` is the
only thing in front of `/v1`. Use the synthetic personas.

### Without the engines

The app still serves every page, the sample dashboard at `/analysis-example`
and every stored run. It cannot start a new analysis, and `/v1/health` says so
rather than failing quietly.

---

## Architecture

```
browser ──► FastAPI :8000 ──┬──► static export (frontend/out)
                            │
                            └──► /v1 ──► job store (one folder per run)
                                           │
                                           └── engine subprocesses
                                               (own interpreter, own cwd)
```

### Ports, not imports

`backend/app/ports.py` defines the protocols — `Optimiser`, `Projector`,
`Decider` — and `backend/app/adapters/` implements them. Nothing in the routes,
the job store or the frontend knows which engine answered.

That is what makes an engine swappable: a replacement can need a different
Python, a different numpy, a different solver, and none of it reaches the
server process. Engines are **spawned**, never imported.

### The lanes

| Lane | Answers | Runs |
|------|---------|------|
| **optimiser** | "what else could this client hold?" | minutes (median ~186 s, p90 ~511 s) |
| **projection** | "what becomes of each portfolio over their life?" | after the optimiser; the page renders before it finishes |
| **back-test** | "how would each have behaved through real history?" | its own lane, 1/3/5/10-year windows |
| **decision** | "which one, and how sure are we?" | last; waits for the projection of the same run |

A run is **a folder on disk**, not a database row: it outlives the server
process, survives a restart, and a demo ships as a folder with nothing to
restore. Progress is read from that folder, which is why a long run can be
watched from a page that was opened after it started.

### Only one backend

As of 4 December 2026 the **end-to-end pipeline is the only engine mode**.
`integrated` (this server's own shortlist) and `comparison` (its own seed fold)
are no longer selectable.

The reason is not tidiness. Both were switchable, and the delivered build and a
build from source were answering differently — the submitted artifact ran the
pipeline, source ran `integrated`, and nothing on screen said which. Half the
pipeline behind one port with this server's rule behind the other was never a
product anybody shipped.

Those two modules **are still imported**: `adapters/e2e.py` builds the
artifacts out of their translation helpers, and stage A and stage B run out of
their engine roots. They are the shared translation layer, not a rival backend.

`mock` remains selectable for frontend work with no engine installed, and
`/v1/health` reports it loudly — a placeholder that looks like a result is
worse than no result.

---

## Engines

Not in this repository. Point the server at an unpacked release:

| Variable | What it must contain |
|---|---|
| `SLOW_ENGINE_ROOT` | `optimiser_transition_engine` |
| `PROJECTION_ENGINE_ROOT` | `retirement_engine` |
| `COMPARISON_ENGINE_ROOT` | `comparison_engine/comparison_engine` |
| `BACKTEST_ENGINE_ROOT` | `comparison_engine` (the back-test ships inside it) |
| `PIPELINE_ROOT` | `end_to_end_pipeline` — **required**, it is the only backend |
| `OPTENGINE_DATA_ROOT` | the five asset packages, doubled layout (`ASSET_DATA_FINAL/ASSET_DATA_V2/`) |
| `SLOW_ENGINE_PYTHON` | the 3.13 interpreter with the engines' pins |

Release folders are named after the commit that built them
(`LPL_ENGINES_main_7c06241`) **on purpose** — three different builds have
shipped under the same zip filename. Check the commit, never the filename.

### The synthetic annuity and longevity package

`LPL_ANNUITY_SYNTH_PKG` and `LPL_ANNUITY_SYNTH_DATA_ROOT` are optional to the
engines and **silent when absent**, which is exactly the danger: without them
`last_age: auto` quietly gives 100 instead of the client's mortality horizon,
the horizon checkpoints come back empty, and a started annuity that states no
income pays nothing. The lane looks healthy and is wrong. Set both or neither.

Everything it supplies is synthetic and labelled so on every flag; a client's
own contract term always wins.

---

## The API

All under `/v1`. `API_KEY` is unset by default, meaning **open** — set it
before this is reachable from anything but localhost. There is no other
authentication in front of these routes and the runs behind them are client
portfolios.

| Method | Path | |
|---|---|---|
| `GET` | `/health` | which engine per lane, whether it is reachable, where the web build is |
| `POST` | `/runs` | start an analysis — persona + CI + proposals |
| `GET` | `/runs/{id}` | status, stage, progress, ETA |
| `GET` | `/runs/{id}/events.jsonl` | the run log, append-only |
| `GET` | `/runs/{id}/artifact/{name}` | one artifact |
| `GET` | `/runs/{id}/artifact/stream.jsonl` | progress as a stream |
| `DELETE` | `/runs/{id}` | cancel, or delete a finished run |
| `POST` | `/projections` · `GET`/`DELETE` `/projections/{id}` | the projection lane on its own |
| `POST` | `/backtests` · `GET`/`DELETE` `/backtests/{id}` | the back-test lane on its own |

Run status is one of `queued`, `running`, `complete`, `failed`, `cancelled`.

> **One uvicorn worker.** A run is a folder, but cancellation and the in-process
> job table are per-process — a second worker would answer "cancel" for a run it
> has never heard of.

### The run log

`events.jsonl` gets a line when a stage changes **and** on a timer
(`LOG_HEARTBEAT_SECONDS`, default 15). Silence reads the same whether an engine
is working hard or has hung, and stage A can sit inside one phase for 30 s at a
time. The cost is bounded: ~80 lines on a twenty-minute decision.

---

## Artifacts

Eight files per run, under `jobs/<run_id>/artifacts/`. They are the record —
every figure on the dashboard traces to one.

| File | Holds |
|---|---|
| `persona.json` | the client as the engines saw them, with `valuation_date` and `tax_year` |
| `comparison.json` | the scorecard: one row per portfolio, criteria, gates, figures |
| `decision.json` | the verdict, the winner, the final portfolio, confidence |
| `candidates.json` | what the optimiser proposed and why each was kept or dropped |
| `projection.json` | the projection lane's own output |
| `plan.json` | the optimiser's trade-by-trade transition plan |
| `portfolios.json` | holdings per candidate, read lazily |
| `manifest.json` | engine versions, timings, provenance |

### Reading them

`frontend/src/lib/adapt.ts` is the reconciler, and the single place where
"which number does this tile show" is decided. Two things it has to get right
and neither is obvious:

- **Id spaces do not line up.** The decider uses `D01..D05`, the optimiser
  `CI00, C00..C10`, the projection adds `PI00`. Rows are joined by **label**,
  never by position.
- **A paired median difference is not the difference of medians.** The engine
  compares portfolios path by path. Taking one median from another gives a
  different, wrong number — it once produced a −$106K headline on a run where
  the engine's own paired figure was ≈ 0.

`frontend/src/lib/proposal-contract.ts` is the written-down contract; every
field is optional by design, so a run that predates a field still renders.

---

## Frontend

Next.js 15 App Router, `output: "export"`, `trailingSlash: true`, React 19,
Tailwind v4, TypeScript 5.7.

| Route | |
|---|---|
| `/` | landing |
| `/client`, `/portfolio`, `/proposals` | the three input steps |
| `/analysis` | the dashboard for `?run=<id>` |
| `/analysis-example` | the same component pinned to a finished run committed under `public/sample/` — no API, no engines, cannot break |
| `/client-proposal`, `/proposal` | the client-ready and advisor documents |
| `/about` | the name, the mark and its construction |

`src/lib/` holds the record stores (`store.ts`, `ci-store.ts`, `pi-store.ts`),
the schema (`ci-schema.ts`), the artifact reconciler (`adapt.ts`) and the
dashboard's own types (`dash.ts`).

Step state is kept in **`localStorage`**, not `sessionStorage`: it was per-tab,
so opening step 2 in a new tab lost steps 1 and 2 with no explanation.

---

## Configuration

Everything is an environment variable; nothing needs a code edit.
`backend/app/config.py` documents each one, including *why* the value is what
it is — read it before overriding anything.

### The ones that matter most

| Variable | Default | |
|---|---|---|
| `WEB_DIR` | `../transition-engine-web/out` | the static export to serve |
| `JOBS_DIR` | `backend/jobs` | one folder per run |
| `API_KEY` | *(empty — open)* | **set before any non-local deployment** |
| `DEV_CORS` | `1` | set `0` in production |
| `PROJECTION_PATHS` | `100` | see below |
| `COMPARISON_PATHS` | `100` | |
| `COMPARISON_SEEDS` | 3 seeds | a switch needs all three to agree |
| `SLOW_MAX_SECONDS` | `3600` | the optimiser's worst case, not its median |
| `PROJECTION_MAX_SECONDS` | `9000` | |
| `COMPARISON_MAX_SECONDS` | `5400` | |

**On the path count.** 100 is a deliberate decision, not a default. It makes a
run minutes instead of an hour, at a cost: a standard error of 2–3 percentage
points on p(success), wide enough that two candidates two points apart cannot
be separated. That is only honest because the dashboard *shows* the band.
Raise it when preparing a result rather than exercising the pipeline; the band
narrows by roughly the square root of the increase.

**On the timeouts.** Each is set off a measured worst case. Lower them and a
slow client is reported as a failure a few minutes before it would have
finished.

---

## What is not in here

Deliberately absent from the branch:

- `node_modules/`, `.next/`, `out/` — rebuilt
- `.venv-api/`, `.venv-slow/` — rebuilt
- `backend/jobs/`, `backend/jobs-*/` — one folder per analysis: regenerable,
  sometimes large, and **they hold real client portfolios**
- `.env.local` and `backend/.env` — the `.example` files are committed, the
  real ones are not
- `runtime/unpacked/` — where the archive unpacks; the archive is tracked, its
  4,555 extracted files are not

---

## Known gaps

Stated rather than discovered later:

- **The Docker image has never been built.** `main` carries a `Dockerfile` and
  `docker-compose.yml`; no machine here had a container runtime. All 24 engine
  pins were checked against PyPI and every one installs from a Linux wheel on
  3.13, so no compiler is needed — but whether `libgomp1` is the *only* system
  library the solvers want is unproven.
- **`settings.seeds_run` and `provenance.seeds` can disagree** on the same run.
  The dashboard reads one and the report the other, so the two documents can
  describe the same run differently.
- **`wealth_difference_by_age` is absent on every run checked**, so "when a
  switch pays back" is derived from the median wealth curves and labelled as a
  median crossing — the engine's own break-even compares paths pairwise and can
  differ.
- **Expense-ratio coverage is partial.** The portfolio step has no input for it
  and the uploaded record's `costs.expense_ratio_net` is dropped by the editor,
  so the average is weighted over a small ticker catalogue and states what
  share of the portfolio it covers.

---

## Credits

Inter IIT Tech Meet 2026–27 · LPL Financial · tax-aware portfolio transition.
Synthetic clients throughout: no figure here describes a real person.
AI-assisted build, disclosed. Not investment advice.
