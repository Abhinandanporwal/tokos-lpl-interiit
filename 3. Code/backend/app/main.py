"""The server.

Two lanes behind one origin:

    POST /v1/derive    instant    no engine at all
    POST /v1/analyse   seconds    the fast engine (price one CI -> PI)
    POST /v1/runs      minutes    the optimiser (build candidate PIs)

and the frontend's own static build underneath, so the browser never learns a
second origin.

Route order matters: the catch-all static mount is registered last, because a
mount at "/" would otherwise swallow /v1/*.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, errors, jobs
from .adapters import load_decider, load_optimiser, load_projector
from .routes import backtests, health, projections, runs


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = jobs.Store(config.JOBS_DIR)
    app.state.optimiser = load_optimiser(config.OPTIMISER, config)

    # A job left "running" by a server that has since died cannot be polled
    # back to life -- its handle belonged to that process.
    orphans = jobs.recover(app.state.store)
    if orphans:
        print(f"[jobs] marked {orphans} orphaned run(s) failed after restart")

    tasks = [asyncio.create_task(jobs.worker(app.state.store, app.state.optimiser))]

    # The projection stage runs behind the optimiser, never in front of it: a
    # run is complete, and its page renders, before this starts.
    if config.PROJECTION_ENABLED:
        app.state.projector = load_projector(config.PROJECTOR, config)
        caps = app.state.projector.capabilities()
        if caps.healthy:
            tasks.append(asyncio.create_task(
                jobs.projection_worker(app.state.store, app.state.projector)))
        else:
            print("[jobs] projection stage off:",
                  ", ".join(r.code for r in caps.health_reasons))
    # The decision stage waits for the projection stage of the same run, so
    # the two heavy engines never hold sixteen worker processes between them.
    if config.COMPARISON_ENABLED:
        app.state.decider = load_decider(config.DECIDER, config)
        caps = app.state.decider.capabilities()
        if caps.healthy:
            tasks.append(asyncio.create_task(
                jobs.decision_worker(app.state.store, app.state.decider)))
        else:
            print("[jobs] decision stage off:",
                  ", ".join(r.code for r in caps.health_reasons))
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()


app = FastAPI(
    title="Transition API",
    version=config.VERSION,
    docs_url="/v1/docs",
    openapi_url="/v1/openapi.json",
    lifespan=lifespan,
)

errors.install(app)

# Production is same-origin (the static build is mounted below), so CORS is a
# development-only concession to `next dev` on :3000.
if config.DEV_CORS:
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=config.DEV_ORIGIN_REGEX,
        # DELETE too: cancelling a run is a DELETE, and leaving it out makes
        # the cancel button fail in dev only.
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["content-type"],
    )

@app.middleware("http")
async def _require_key(request, call_next):
    """WEB-46. Only the /v1 API is guarded: the static frontend has to load
    before anyone can type a key, and health stays open so a deployment can
    be probed."""
    if (config.API_KEY
            and request.url.path.startswith("/v1")
            and request.url.path != "/v1/health"
            and request.headers.get("x-api-key") != config.API_KEY):
        return JSONResponse({"error": {"code": "unauthorised"}}, status_code=401)
    return await call_next(request)


app.include_router(health.router, prefix="/v1")
app.include_router(runs.router, prefix="/v1")
app.include_router(projections.router, prefix="/v1")
app.include_router(backtests.router, prefix="/v1")


# Last: the frontend. html=True makes a directory serve its index.html, which
# is what the export's `trailingSlash: true` needs -- /analysis/ -> analysis/index.html.
if config.WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(config.WEB_DIR), html=True), name="web")
