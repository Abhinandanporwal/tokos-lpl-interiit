# Deployment notes (for LATER; nothing here has been deployed)

The engine is a Python library (`src/transition/`) plus a local dashboard (`dashboard/`). Both are plain Python 3.10 with three pinned packages (`requirements.txt`: numpy, scipy, jsonschema). There is no database, no network call and no write outside `results/`.

## Install and check
```
python -m venv.venv &&.venv\Scripts\activate        (Windows)   |   source.venv/bin/activate   (Linux)
pip install -r requirements.txt
python tools/selfcheck.py                              # prices one client end to end and verifies it; exit code 0 = sound
python -m unittest discover -s tests                   # the unit suite (about 4 minutes; 6 tests skip without the optimiser team's generator data under external/)
```

## Run the dashboard
```
python dashboard/server.py                             # http://127.0.0.1:8765   (--port, or TRANSITION_PORT)
python tools/run_catalogue.py --max-accuracy           # the Testing tab: about 10 minutes, one process
```
`GET /api/health` answers `{"ok": true}` (a deployment health check). The server needs no saved data: the Guide, the Live run and the Test catalogue lists work on an empty `results/dashboard/`.

## Container
`Dockerfile` and `.dockerignore` are in the project root. `docker run --rm -p 127.0.0.1:8765:8765 transition-engine`. **Publish on 127.0.0.1 only.** The cost, asset, tax and persona data are licensed for the team's own work (see each package's licence note and `docs/13`); the server therefore refuses to bind any host but 127.0.0.1 / localhost unless started with `--allow-remote` (the container does that inside, and the port is published to the host's loopback). Putting it on a public address is a licence decision for the data owner, not a configuration detail.

## What must not be in a deployed copy
`external/` (the optimiser team's generator data, licensed, git-ignored), `results/generated`, `results/soak*`, caches, `.env`, anything with a personal path. `docs/` and `reference/` contain the team's own provenance text; review them against the submission's anonymity rules before anything ships.

## Settings (no code change needed)
| What | How |
|---|---|
| Host, port | `--host`, `--port`, `TRANSITION_HOST`, `TRANSITION_PORT` |
| Data folder | `--data` (default `results/dashboard`) |
| Time per solve | `Config.time_budget` (6 s), `Config.time_limit` (4 s): `model.py`; they bound each MILP, NOT a whole call (the polish and ban searches run after them: measured mean 1.07 s, slowest 12.5 s on 160 random PIs; `Config(auto_ban=False)` gives 0.32 s / 6.5 s). The maximum-accuracy preset is `model.max_accuracy` |
| Workers for a grid | `cost_many(..., workers=N)`; keep N <= 4 on a machine with under 8 GB free |

## Memory
The solver (HiGHS) can fail with `bad_alloc` when the machine has about 2 GB free. The dashboard therefore runs each live run and each re-price in a CHILD process with a timeout, and the soak and catalogue run one case at a time. The sweeps and the saved-run rebuild (`dashboard/build.py`, `tools/soak.py`) are meant to be run on a machine with free memory (they use 2-4 worker processes).

## Not done
No authentication, no TLS, no rate limit, no multi-user queue (one live run at a time, by design). Those belong to whatever hosts it.

## For the optimiser team (16 Nov)
The optimiser calls the engine through `src/transition/gateway.py` (Python), `python tools/price.py --serve` (any language, one JSON line in, one out) or `POST /api/price` on the dashboard server. Contract, examples and error codes: `docs/15_OPTIMISER_HANDOVER.md`, `examples/`. A fresh-clone check (clone, new virtual environment, `pip install -r requirements.txt`, `python tools/selfcheck.py`, one `tools/price.py` call, the unit suite) is the install test; the Docker image itself has NOT been built (Docker is not installed on the build machine).
The server's price worker restarts a dead or stuck engine process (`TRANSITION_PRICE_TIMEOUT`, default 600 s); size workers to the machine's memory: one engine process needs roughly 0.3 to 1 GB and HiGHS can fail with `bad_alloc` on about 2 GB free.
