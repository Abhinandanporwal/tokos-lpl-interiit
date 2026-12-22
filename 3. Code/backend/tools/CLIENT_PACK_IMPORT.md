# Importing a client pack

`tools/import_client_pack.py` takes one client's finished answer from the
end-to-end pipeline and writes it into a run folder, so the web frontend renders
it exactly as it renders a run this server computed itself.

Use it when you have a `CP09/`-style folder and want to see it as a client
proposal or a full analysis page, without re-running the optimiser.

---

## 1. What you need

| | |
|---|---|
| a client pack directory | `CP09/` with the four file kinds below |
| this server's venv | `.venv-api` (created from `requirements.txt`) |
| the API running, to view the result | `uvicorn app.main:app --port 8000` |

The tool is **not standalone**. It imports `app.config`, `app.ports`,
`app.adapters.comparison`, `app.adapters.integrated` and `app.jobs` from this
repository, on purpose: it feeds the pack's own engine output through the *same*
normaliser the live decision worker uses, agrees the seeds with the *same* rule,
and writes the artifacts with the *same* writers. An imported run and a live one
therefore differ in how they were computed, never in what they mean. Copying the
script somewhere else without the server will not work.

### Pack layout

```
CP09/
  CP09.json                 schema `lpl_client_result` — the whole result
  CP09_persona.json         the persona it was computed from
  CP09_ci.json              the current-investment record
  CP09_advisor_pi_1.json    an advisor proposal (zero or more)
  CP09_advisor_pi_2.json
```

The result file is normally `<foldername>.json`. If it is named something else,
the tool finds it, provided exactly one `.json` in the folder is not a
`_persona` / `_ci` / `_advisor_pi_N` file. The `schema` key must read
`lpl_client_result` or the tool refuses the folder.

---

## 2. Import one pack

From the repository root:

```bash
.venv-api/Scripts/python.exe tools/import_client_pack.py "C:/path/to/CLIENT_PACK/CP09"
```

It prints what it did and the two URLs to open:

```
CP09 -> r_8935392adfd710ab
  jobs dir        C:\...\transition-api\jobs\r_8935392adfd710ab
  seeds read      3  agree=True
  scorecard       4 rows (0 advisor, 3 optimiser)
  verdict         keep  winner=Current (CI)
  projection      4 candidates  key=client_pack:CP09:v15:seed20261120
  portfolios      4 documents  (16 holdings)
  metrics         3 of 3 candidates matched an optimiser row
  artifacts       candidates.json, comparison.json, decision.json, manifest.json, portfolios.json, projection.json
  NOT written     plan.json -- selection.has_plan is false and the pack carries no trades
  client proposal /client-proposal/?run=r_8935392adfd710ab
  full analysis   /analysis/?run=r_8935392adfd710ab
```

Then open, against whichever server holds that jobs folder:

```
http://127.0.0.1:8000/client-proposal/?run=r_8935392adfd710ab
http://127.0.0.1:8000/analysis/?run=r_8935392adfd710ab
```

## 3. Import a whole folder of packs

```bash
for d in "C:/path/to/CLIENT_PACK"/CP*/; do
  .venv-api/Scripts/python.exe tools/import_client_pack.py "$d"
done
```

To keep an index of what landed where:

```bash
for d in "C:/path/to/CLIENT_PACK"/CP*/; do
  .venv-api/Scripts/python.exe tools/import_client_pack.py "$d" | head -1
done | tee client-pack-runs.txt
```

## 4. Options

| flag | effect |
|---|---|
| `pack` *(positional)* | the pack directory, e.g. `.../CP09` |
| `--jobs-dir DIR` | write into another server's jobs folder (default: this server's `jobs/`) |
| `--run-id r_xxxx` | override the derived run id |

### Run ids are derived, not random

The id is `sha256("client_pack:<CACHE_EPOCH>:<client>")[:16]`, so **re-importing
a pack overwrites its own run** instead of littering `jobs/` with near-identical
copies. CP09 always lands on `r_8935392adfd710ab`.

If you change the tool in a way that should invalidate everything already
imported, bump `CACHE_EPOCH` at the top of the script; every pack then moves to a
fresh id in one step.

---

## 5. What gets written, and from where

`/analysis` reads seven artifacts and fetches an eighth on demand. Six of the
eight are built here, plus the two input records:

| file | built from |
|---|---|
| `comparison.json` | `seeds[].comparison` → `_to_set` → `_agree` |
| `decision.json` | `decision` + `candidates.rows`, then `_name_the_recommendation` |
| `candidates.json` | `candidates.rows` + `optimiser_stage.row.pis[]` |
| `projection.json` | `seeds[].comparison.candidates[].rt` |
| `portfolios.json` | `optimiser_stage.row.all_pi_docs` + the client's own CI |
| `manifest.json` | `optimiser_stage.row.stages`, and `_assumed_fields` |
| `input/persona.json` | `CP09_persona.json`, copied |
| `input/ci.json` | `CP09_ci.json`, copied |
| `input/proposals.json` | the advisor PI files, labelled from `candidates.menu.advisor` — written only when the pack has any |

### What is deliberately not written

**`plan.json` — and it cannot be.** The pack says so itself in
`optimiser_stage.selection.has_plan`, and the file contains no trade list: no
`sell`, no `buy`, no `ledger`, no `cost_lines` anywhere in it. `/analysis`
degrades rather than breaks, and reports the plan as "this run did not produce
it", which is the truth. A 404 on `artifact/plan.json` in the browser console is
expected on every imported run.

**Nothing is invented.** `net_benefit` and `delta_pts` are
`Quantity(value=None)` with a reason code, not zero — the pipeline did not
compute them, and a zero would read as "switching gains nothing" rather than
"nobody worked it out". The same rule holds for every metric a given pack
happens not to carry.

**The input policy is not applied.** `Store.create` sets spot gold and crypto
aside before a live run starts. This is not a run starting: the answer in the
pack was computed from these exact inputs, and trimming them now would leave the
inputs disagreeing with the result sitting beside them. The records go in as the
pipeline had them.

---

## 6. Troubleshooting

**"NO SUCH RUN", and every artifact 404s in the browser.**
Nearly always the frontend is asking a *different server* than the one holding
the run. Check which origin the page actually calls — open DevTools → Network
and read the host on the failing request. Two known causes:

- `transition-engine-web/.env.local` sets `NEXT_PUBLIC_API_URL=http://127.0.0.1:8001`
  for development. A production `next build` **bakes that absolute URL into the
  static export**, so the bundle served by :8000 asks :8001 for its artifacts.
  Build the export with the variable empty so it stays same-origin:
  ```bash
  NEXT_PUBLIC_API_URL= npx next build
  ```
- Runs do not all live on one server. `:8000` is the app backend, `:8001` the
  pipeline backend, and `:3000` is `next dev` talking to whichever `.env.local`
  names. Import into the right one with `--jobs-dir`.

Confirm from the shell before blaming the page:

```bash
curl -s -o /dev/null -w "%{http_code}\n" \
  "http://127.0.0.1:8000/v1/runs/<run-id>/artifact/comparison.json"
```

200 from `curl` but 404 in the browser means it is the origin, not the data.
If `curl` also 404s while the files exist on disk, you are talking to a stale
server process — restart it.

**`schema is None, expected 'lpl_client_result'`.** The tool picked the wrong
file as the result, or the pack is not a client pack. Check the folder has
exactly one non-suffixed `.json`.

**`CP09_ci.json is missing -- the pack is incomplete`.** Both `_persona` and
`_ci` are required. An incomplete pack is rejected rather than half-imported.

**`the pack carries no seeds to read`.** `seeds[]` is empty, so there is no
comparison to normalise and nothing to agree. The pack did not finish.

**"What changes" says the trade list is not available.** Expected whenever the
winner is an advisor proposal. `_winner_trades` resolves the winner by label
into `portfolios.json`, which holds the optimiser's candidates only — so an
advisor winner yields no trade list, on a live run as much as an imported one.

---

## 7. Checking the result

The import prints a summary; these confirm it independently.

**On disk** — the artifacts are plain JSON in `jobs/<run-id>/artifacts/`:

```bash
ls jobs/<run-id>/artifacts/
python -I -c "import json,sys;d=json.load(open(sys.argv[1]));\
print(d['decision']['verdict'], d['decision']['winner_label'], len(d['scorecard']))" \
  jobs/<run-id>/artifacts/comparison.json
```

**Through the API** — proves the server can serve them, which is what the page
actually depends on:

```bash
curl -s "http://127.0.0.1:8000/v1/runs/<run-id>" | head -c 400     # status + event log
for a in comparison decision candidates projection portfolios manifest; do
  printf "%-12s " $a
  curl -s -o /dev/null -w "%{http_code}\n" \
    "http://127.0.0.1:8000/v1/runs/<run-id>/artifact/$a.json"
done
```

All six should return 200. `plan.json` returning 404 is correct — see §5.

Note that `tools/show_contract.py` and `tools/show_log.py` are **not** usable
here: both create their own run through the API from the fixtures in `tests/`,
rather than reading an existing run id.
