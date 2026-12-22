# Architecture — transition-api

A thin HTTP server in front of three heavyweight Python engines it is not
allowed to import.

Everything here exists to make one sentence true: **nothing engine-shaped
reaches the browser, and nothing browser-shaped reaches an engine.** Read
`app/ports.py` first — it is the boundary the rest of the design serves.

---

## 1. The problem this shape solves

The engines are not libraries we can call.

- They need **Python 3.13** with numpy 2.3.4, scipy 1.18.1, cvxpy and highspy.
  This server runs on **3.12** and cannot share that environment.
- One client takes **3–20 minutes** and about **2 GB**. A request cannot wait
  on that, and a worker that blocks cannot be cancelled or report progress.
- They are **other teams' code on their own branches**. We do not patch them;
  we wrap them from outside. (The repo rule: never edit engine code.)
- Their failure vocabulary is tracebacks containing their own filenames.

So: the server never shares a process with an engine. It learns an engine's
*location* and *interpreter*, writes its inputs to a folder, spawns it, watches
a progress file, and reads its answer back.

---

## 2. The shape

```
                     browser (static Next.js export)
                               |
                       same origin, no CORS
                               |
  ┌────────────────────────────┴────────────────────────────┐
  │                      FastAPI (app/)                      │
  │                                                           │
  │   routes/   HTTP surface, pydantic request models         │
  │   normalise/  form answers  ->  schema-legal documents    │
  │   jobs.py   file-backed store + 3 async workers           │
  │   ports.py  ===== THE SWAP BOUNDARY =====                 │
  │   adapters/ one per engine; the only engine-aware code    │
  └────────────────────────────┬──────────────────────────────┘
                               │ subprocess, separate interpreter
          ┌────────────────────┼────────────────────┬──────────────┐
          │                    │                    │              │
   engines/run_         engines/run_         engines/run_   engines/run_
   integrated.py        projection.py        comparison.py  backtest.py
          │                    │                    │              │
   optimiser +          retirement           comparison/    back-test
   transition engine    projection           decision       (own lane)
   └─────────── LPL_ENGINES_main_7c06241 (one release) ────────────┘
```

`app/main.py` mounts the frontend's static build at `/` **last**, after the
`/v1` routers — a mount at `/` would otherwise swallow them. That mount is why
the browser never learns a second origin and needs no CORS in production.

---

## 3. The swap boundary (`app/ports.py`)

Three Protocols, each with the **same four verbs**:

| Port | Question it answers | Adapter | Alternative |
|---|---|---|---|
| `Optimiser` | *what should this portfolio be?* | `adapters/integrated.py` | `adapters/e2e.py` |
| `Projector` | *what becomes of this portfolio?* | `adapters/retirement.py` | — |
| `Decider` | *which one, and how sure?* | `adapters/comparison.py` | `adapters/e2e.py` |

```python
capabilities() -> Capabilities
start(req, workdir) -> Handle
poll(handle) -> Progress
collect(handle) -> Result | ProjectionSet | DecisionSet
cancel(handle) -> None
```

Deliberately **synchronous** — a replacement team should not have to learn
asyncio; the worker runs them in a thread. Deliberately **start/poll/collect**
rather than one blocking call, because a blocking call cannot be cancelled,
cannot report progress, and cannot survive a restart. The same shape works for
a subprocess, a thread, a remote HTTP optimiser or a cloud batch job.

Engines are selected **by name, at startup**, in `adapters/__init__.py`:

```
ENGINE_OPTIMISER=integrated | e2e | mock | yourpkg.module:YourClass
ENGINE_PROJECTOR=retirement
ENGINE_DECIDER=comparison | e2e
```

Changing an engine is an env var, never a code edit. `load_*` asserts the
result satisfies the Protocol, so a mis-wired engine fails at boot rather than
seven minutes into a run.

### What may cross

Only the frozen dataclasses in `ports.py`: `Quantity`, `Candidate`, `Plan`,
`Projection`, `Scorecard`, `Decision`, `Reason`, `Progress`. Plus exactly one
exception type, `EngineError`, carrying a code from a closed list
(`input_invalid`, `infeasible`, `timeout`, `cancelled`, `engine_unavailable`,
`engine_internal`).

`Handle` is opaque to the core but **must survive a JSON round trip** — the
store writes it to disk so a job can be reconciled after a restart.

---

## 3b. The second backend: the end-to-end pipeline (`adapters/e2e.py`)

    ENGINE_OPTIMISER=e2e  ENGINE_DECIDER=e2e

answers the identical HTTP contract with the team's pipeline underneath
instead of this server's own shortlist and seed folding. Same routes, same job
store, same progress and cancellation, same artifacts, same frontend -- it is
the same server. A second instance on another port with its own `JOBS_DIR`
gives two servers without a line of duplicated code, which is why there is no
fork of `jobs.py` anywhere.

| | `integrated` + `comparison` | `e2e` |
|---|---|---|
| candidates | the optimiser's, all of them | the same, then `e2e_select.pick` K=3 menu |
| arms | `COMPARISON_SEEDS`, 100 paths each | 100 / 100 / **200** (`E2E_ARMS`) |
| the fold | `jobs.py:_agree` | vendored `stable_decision` |
| `provenance.decision_source` | `app` | `pipeline` |

**The pipeline's logic is called, never reimplemented.** `e2e_select.main` is
invoked with the argument list `run_end_to_end.sh` passes it, over a
one-client rows file, so the folder stage B reads is the folder the cluster
would have written; `stable_decision` delivers the verdict. Rewriting either
would give this server its own opinion, and the first time the team changed
theirs the two would disagree silently.

**The translation is reused, not rewritten.** The pipeline's stage A row and
its per-seed `comparison.json` are the same documents `integrated.py` and
`comparison.py` already parse, so `collect()` calls `_to_result` and `_to_set`.
A second reading of the same file is a second thing that can drift.

**Phases are reported under the pipeline's own names** -- `stage_a`, `select`,
`stage_b:v15`, `stage_b:v15s2`, `stage_b:v15s3`, `deliver` -- so a reader
watching a run sees the stage it is actually in.

Two load-bearing details:

- `poll()` on the decider is a **pump**: it starts the next arm when the
  current one ends. An arm whose process dies without a document is recorded
  and the rest still run -- the pipeline's own rule covers it, as
  `keep / incomplete_seeds` rather than a crash.
- `config.COMPARISON_SEEDS` is **collapsed to one entry** when this decider is
  selected. `jobs.py` calls the decider once per seed in that list; this one
  runs all three arms inside a single call, so three entries would start nine
  arms and fold the pipeline's verdict three times with this server's rule on
  top of it.

---

## 4. The honesty rules

These are load-bearing, not stylistic. Several are the reason a type exists.

**`Quantity.value: str | None` — `None` means *could not be computed*, never
zero.** That distinction is the whole reason `Quantity` is not a float. Money
is a decimal **string** across the wire; `normalise/money.py` does every sum in
`Decimal` and `total()` propagates `None` on purpose, because a total that
silently treats an unknown lot as $0 is a lie the frontend cannot detect.

**Reason codes, not prose.** `Reason {code, params}`. The frontend owns every
sentence a user reads. An engine's own wording never reaches the screen.

**Invented values are published.** `normalise/` must produce schema-legal
documents, and the schemas mark ~150 leaves non-nullable — so "write null for
what we weren't told" is not literally available. Those leaves get a typed
stand-in **and** their JSON pointer goes into `unknown_fields`; derived values
are recorded in `provenance` with `confidence: "low"`.

**The progress bar may not lie.** The optimiser reports nothing, so the bar is
a clock. A clock is never allowed to claim the work is finished: `done`
saturates one stage short, and only a real completion moves it to the end.
`Progress.is_estimate` marks it as a clock rather than a fact.

---

## 5. The job store (`app/jobs.py`)

**File-backed, one folder per run.** Not a queue server, because a run that
outlives the process has to be readable afterwards and a demo should be
shippable as a folder with no database to restore.

```
jobs/<run_id>/
  handle.json          the adapter's opaque handle (survives restart)
  state.json           single source of truth, replaced atomically
  input/persona.json   the normalised persona record, as the engines read it
  input/ci.json        the normalised current-investment record, ditto
  input/input_policy.json   what the input policy set aside (only if it did)
  input/submitted/…    persona / ci / proposals exactly as sent (only if the
                       policy changed them — otherwise the files above ARE
                       what was sent)
  progress.jsonl       one line per stage boundary, flushed as it happens
  result.json          the engine's own output
  <artifacts>.json     manifest / candidates / plan / portfolios / …
  projection/…         stage 2's own workdir
  comparison/…         stage 3's own workdir
```

Nothing infers status from which files happen to exist — `state.json` decides.

**The input policy, applied once.** Spot bitcoin, ether, USDT, physical gold
and the gold price series are not investable wealth on this platform. From
`LPL_ENGINES_main_7c06241` the optimiser sets them aside rather than refusing
the client — but `solve_client` only conforms the persona and the CI, and
leaves the advisor's proposal to the caller. So `app/normalise/input_policy.py`
loads the engine's *own* `pipeline/input_policy.py` and applies it to all
three inputs in `Store.create`, before the run starts. Every lane downstream
reads the trimmed files and therefore agrees; `solve_client` applying it again
is a no-op. Applied anywhere else, the optimiser would build candidates on one
portfolio while the decision, projection and back-test stages scored them
against a larger one, and every number would still render. ETFs on gold,
silver or bitcoin are funds the platform holds and are untouched. When the
policy moves money, `GET /v1/runs/{id}` carries an `input_policy` block saying
how much and from where.

**Content-addressed ids.** `run_id_for(payload, caps)` hashes the inputs *plus
the engine name and version*, so identical inputs through the identical engine
are a cache hit instead of another 7 minutes — and swapping the optimiser
misses the whole cache rather than silently serving another engine's answer.
`CACHE_EPOCH` bumps to invalidate everything.

**Restart recovery.** A job left `running` by a dead server cannot be polled
back to life — its handle belonged to that process. `jobs.recover()` marks
those failed at boot. `adapters/resume.py` is the exception: the projection and
decision stages poll purely by reading files, so a stage whose `result.json`
already exists can be picked up instead of redone.

### The run log (`events.jsonl`)

Append-only, one line per event, readable while the run is in flight and
unchanged afterwards. `GET /v1/runs/{id}?since=N` returns only what is new, so
a poll every second carries a few lines rather than the whole history.

**Every stage reports on a timer, not only when its name changes.** The log
used to speak only on a transition, which meant 30 s of silence inside
`stage_a: strategy` and 57 s inside `stage_b:v15` — and silence reads exactly
the same whether an engine is working hard or has hung. `jobs.Ticker` has
three triggers:

| trigger | event | meaning |
|---|---|---|
| the stage changed | `stage` | the run moved on |
| the note changed | `stage` | same stage, new news |
| `LOG_HEARTBEAT_SECONDS` elapsed | `heartbeat` | neither, but time passed |

`heartbeat` is a separate event name on purpose: a reader asking *what
happened* drops them with one predicate, and a reader asking *is it alive*
keeps only them. Set `LOG_HEARTBEAT_SECONDS=0` for change-only logging.

**Every line carries a `note`.** `Progress.note` is the adapter's own
sentence — which arm is running and on how many paths, what the engine put on
its progress line, how the finished arms voted. When an adapter has nothing to
add, `app/explain.py` supplies one from the stage name:

```
stage_b:v15s2
  -> "the comparison engine is testing every proposal against the current
      portfolio on simulated paths, with the back-test, the retirement
      projection and the tax engine running inside it
      (arm 2 of 3 -- 100 paths, seed 20261121)"
```

`explain()` returns `None` for a name it has not seen, and the line carries the
bare stage. Inventing a description for an unknown engine stage would be worse
than silence.

**This is developer text, not UI copy.** The rule that the frontend owns every
sentence a user reads still holds — nothing in `explain.py` is a `Reason`, and
none of it is translated. It sits beside the machine-readable `stage` the same
way the error envelope's `message` sits beside its `code`.

**The e2e decider reports its arms as they land**, not only at the end:

```
arm 3 of 3 running (v15s3, 200 paths, seed 20261122) · v15 keep / Current (CI)
  · v15s2 switch / Optimiser PI 2 · the arms have named different winners, so
  the three-seed rule can no longer deliver a switch
```

The arms disagreeing is the single most important thing that can happen in
that stage — it decides whether a switch is deliverable at all — so a reader
should watch it form rather than learn it from the final verdict.

### Three workers, deliberately serialised

`main.py`'s lifespan starts one asyncio task per stage:

1. `worker` — the optimiser.
2. `projection_worker` — runs **behind** the optimiser, never in front of it.
   A run is complete and its page renders before this starts.
3. `decision_worker` — waits for the projection stage **of the same run**.

The ordering is a resource decision: the two heavy engines must never hold
sixteen worker processes between them. Each stage is skipped with a logged
reason if its adapter reports `capabilities().healthy == False`.

---

## 6. HTTP surface

All under `/v1`. One error envelope everywhere:
`{"error": {"code", "message", "params"}}` — the frontend branches on `code`
and writes the sentence; `message` is for a developer reading a network tab.

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | asks each adapter; reports which engine each lane points at |
| POST | `/runs` | returns an id **before** the work starts |
| GET | `/runs/{id}?since=N` | status + progress + log tail |
| GET | `/runs/{id}/events.jsonl` | |
| GET | `/runs/{id}/artifact/stream.jsonl` | one line per candidate |
| GET | `/runs/{id}/artifact/{name}` | allowlisted, see below |
| DELETE | `/runs/{id}` | cancel |
| POST/GET/DELETE | `/projections[/{id}]` | same shape, independent lane |
| POST/GET/DELETE | `/backtests[/{id}]` | same shape, independent lane |

`ARTIFACTS` in `routes/runs.py` is an **allowlist, not a sanitiser** — `name`
must never be able to address a path:

```
manifest.json  decision.json  candidates.json  plan.json
portfolios.json  projection.json  comparison.json
persona.json  ci.json          <- inputs, included so a proposal is
                                  reproducible from a run id alone
```

`/v1/projections` and `/v1/backtests` are deliberately **not** sub-resources of
a run. A projection answers a different question and needs no optimiser; a
back-test is seconds, not minutes, and an advisor asks for one while looking at
a portfolio rather than after waiting for a whole pipeline.

**Auth:** `API_KEY` guards `/v1` only. The static frontend must load before
anyone can type a key, and `/v1/health` stays open so a deployment can be
probed.

---

## 7. Normalisation (`app/normalise/`)

The browser sends what a form can collect. The engines want schema-legal
documents with `additionalProperties: false` and deep `required` arrays.

| Module | Job |
|---|---|
| `skeleton.py` | generates an empty schema-legal document **from the schema itself** — hand-writing those nulls would rot the moment the schema moved |
| `persona.py` | 13 of 22 roots, ~17 of 216 leaves → a 0.13.0-shaped record, stamped `schema_version: "0.12.0"` (see below) |
| `ci.py` | flat `accounts[]` → ci.schema.json 0.1.0 (18 roots, ~208 fields) |
| `money.py` | the three money representations, in `Decimal` |

`money.py` documents the boundary crossings that look like a bug and are not:

```
browser -> server   JSON string  "125000.00"   (the form's medium)
server  -> engine   JSON number  125000.0      (ci.schema.json says number)
engine  -> browser  JSON string  "125000.00"   (types.ts: Decimal strings)
```

`app/moves.py` is separate: it splits an advisor's bundled proposal into the
independent decisions it is actually made of (Roth conversion, 1035 annuity
exchange, in-plan fund change, …) so each can be priced and judged alone.

---

## 8. Configuration (`app/config.py`)

Everything about the surroundings in one file. **Nothing here imports an
engine** — that is what keeps them swappable.

| Variable | Default | What it points at |
|---|---|---|
| `WEB_DIR` | `../transition-engine-web/out` | the static build served at `/` |
| `JOBS_DIR` | `./jobs` | one folder per run |
| `ENGINE_OPTIMISER` | `integrated` | `mock` for UI work |
| `SLOW_ENGINE_ROOT` | `../engines-latest/LPL_ENGINES_main_7c06241/optimiser_transition_engine` | main at 7c06241, 4 Dec 07:16; `retirement_engine/` and `comparison_engine/` beside it. The folder is named after the COMMIT: three builds have shipped as `LPL_ENGINES_2026-12-03.zip` |
| `SLOW_ENGINE_PYTHON` | `./.venv-slow/Scripts/python.exe` | **3.13**, not ours |
| `OPTENGINE_DATA_ROOT` | `../optengine-data` | 5 data packages, doubled layout |
| `PROJECTION_*` | paths 100, seed 1, workers 8, `last_age=auto` | |
| `COMPARISON_*` | paths 100, mode `dominance`, shortlist 6 | |
| `BACKTEST_YEARS` | 1, 3, 5, 10 | problem statement 3.1 |
| `API_KEY` | *(empty)* | guards `/v1` when set |
| `DEV_CORS` | `1` | dev-only concession to `next dev` on :3000 |
| `LOG_HEARTBEAT_SECONDS` | `15` | how often a stage reports when nothing changed; `0` = change-only |

Two venvs exist on purpose: `.venv-api` (3.12, FastAPI) and `.venv-slow` (3.13,
the engines' pins). They can never be merged.

---

## 9. Things that will bite

- **`app/main.py`'s docstring is stale.** It advertises `POST /v1/derive` and
  `POST /v1/analyse`. Neither route exists — only `health`, `runs`,
  `projections` and `backtests` are mounted. Trust the routers.
- **`ENGINE_OPTIMISER=mock` serves invented candidates that look exactly like
  real ones.** It is no longer the default for that reason, and `/v1/health`
  reports it loudly. Check health before believing a demo.
- **Route order is load-bearing.** The static mount at `/` must stay last.
- **The comparison engine bundles its own copies** of the back-test, retirement
  and tax engines, bundled so it runs on its own. Those
  are **not** the versions behind `/v1/projections` and `/v1/backtests`, so two
  numbers for "the same" quantity can legitimately differ. `provenance` on
  `DecisionSet` exists to make that visible.
- **`comparison_key` is a refusal mechanism.** Two projections with different
  keys were measured against different market paths and must not share an axis.
  The engine publishes the key precisely so a reader can refuse.
- **Seeds are configuration, not noise.** `COMPARISON_SEEDS` runs the decision
  more than once; `_agree()` folds the results, and agreement across modes *is*
  the reported confidence.
- **`jobs/` is committed working data**, not scratch — ids are content hashes,
  so deleting it costs a re-run, not correctness.
- **The persona version is deliberately behind its shape.** `persona.py` builds
  a 0.13.0-shaped record but stamps `schema_version: "0.12.0"`, because the
  2026-11-15 engine packages pin `const: "0.12.0"` and 0.13.0 only adds. The
  vendored schema accepts either; the pinned packages do not. Do not "fix" the
  version string without checking which packages are installed.

---

## 10. Map

```
app/
  main.py         app wiring, lifespan, middleware, static mount
  config.py       all environment knowledge; imports no engine
  ports.py        THE BOUNDARY — DTOs + three Protocols
  errors.py       the one error envelope + the stable code list
  jobs.py         Store, three workers, recovery, caching
  moves.py        split an advisor proposal into priceable moves
  explain.py      one sentence per engine stage name, for the run log
  routes/         health, runs, projections, backtests
  normalise/      skeleton, persona, ci, money
  adapters/       integrated, retirement, comparison, mock, resume
engines/          subprocess runners (the only code that imports an engine)
reference/        the schemas we must satisfy
samples/          clean + deliberately messy fixtures
tools/            fixture builders, artifact rebuilders, log/contract viewers
tests/            persona, ci, pipeline, integrated-over-HTTP
```

**To replace the optimiser:** write one class with four methods, set
`ENGINE_OPTIMISER`. The HTTP contract, job store, progress, cancellation,
artifacts and the entire frontend stay exactly as they are.

See also: `../transition-engine-web/ARCHITECTURE.md` for the consumer of this
API, and its `docs/artifact-field-map.md` for which artifact supplies which
value on screen.
