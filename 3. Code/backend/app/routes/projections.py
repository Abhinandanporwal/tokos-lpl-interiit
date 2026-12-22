"""The retirement projection engine, over HTTP, as a thing in its own right.

    POST   /v1/projections                          start one, get an id back now
    GET    /v1/projections/{id}                     status + the log
    GET    /v1/projections/{id}/artifact/projection.json
    DELETE /v1/projections/{id}                     stop it

Deliberately separate from `/v1/runs`. A projection answers a different
question -- "what becomes of these portfolios over this client's life" -- and
needs no optimiser at all: a caller with a persona and some portfolios can ask
it directly. The optimisation pipeline uses the same engine as a second stage,
but neither owns the other.

Same shape as /v1/runs because the work has the same shape: minutes long, so
POST answers before it starts and the caller polls.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Request as HttpRequest
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import config, errors
from ..errors import ApiError
from ..jobs import projection_id_for
from ..normalise.ci import build_ci
from ..normalise.persona import PersonaIncomplete, build_persona

router = APIRouter()

ARTIFACTS = {"projection.json"}


class StartProjection(BaseModel):
    """Either shape of caller is accepted.

    A browser holds a form draft and a list of accounts; another engine holds
    finished CI-shaped documents. Both end up as {name: portfolio}, so the
    projection itself never needs to know which came in.
    """
    persona: dict = Field(..., description="a flat form draft, or a full persona record")
    accounts: list[dict] = Field(default_factory=list,
                                 description="CiAccount[] -- normalised into one portfolio")
    # Money the client holds outside this review. Cannot be derived from
    # `accounts` -- that is what makes it excluded -- so a rebuilt record
    # is out by exactly this much and the engine refuses the portfolio.
    excluded_value: float | str | None = Field(
        default=None,
        description="wealth_reconciliation.excluded_value from the uploaded record")
    # The whole uploaded record, when there is one. Preferred over
    # `accounts`: rebuilding a record from the flattened account tree loses
    # whatever the tree does not carry. It cost this lane the excluded value
    # first and then every holding's `price_series.series_ref`, each found
    # only when the engine refused the portfolio. Sent whole, nothing is
    # rebuilt, so nothing can be lost. Same bargain as POST /v1/runs.
    ci: dict | None = Field(default=None, description="a full CI record, used as uploaded")
    portfolios: dict[str, dict] = Field(default_factory=dict,
                                        description="{name: CI-shaped portfolio}, used as given")
    paths: int | None = None
    seed: int | None = None
    # "auto" is legal: the shared horizon rule. See config.as_last_age.
    last_age: int | str | None = None


@router.post("/projections")
def start_projection(body: StartProjection, http: HttpRequest) -> dict:
    projector = getattr(http.app.state, "projector", None)
    if projector is None:
        raise ApiError(errors.ENGINE_MISSING, "the projection engine is not configured", 503,
                       {"what": "projector"})
    caps = projector.capabilities()
    if not caps.healthy:
        raise ApiError(errors.ENGINE_MISSING, "the projection engine is not available", 503,
                       {"reasons": [r.code for r in caps.health_reasons]})

    persona_in = body.persona or {}
    # A persona built from a form draft is stamped with TODAY unless it is
    # told otherwise, and the engine checks that the two records agree:
    # "tax_year or valuation_date differ from the persona". While both were
    # rebuilt they shared today's date and matched by accident; the moment
    # the CI record started travelling whole -- keeping its own 2026-11-07 --
    # every client in the folder failed, on the day the clock rolled over.
    #
    # The record on the table is the one with a real valuation date. Take it
    # from there rather than from the server's clock.
    given = body.ci or next(iter(body.portfolios.values()), {}) or {}
    try:
        persona = (persona_in if persona_in.get("schema_version")
                   else build_persona(persona_in,
                                      valuation_date=given.get("valuation_date")))
    except PersonaIncomplete as e:
        raise ApiError(errors.BAD_INPUT, str(e), 400, {"what": "persona"}) from e

    portfolios = dict(body.portfolios)
    if (body.ci or {}).get("schema_version"):
        # Uploaded whole. Only the two fields that tie it to THIS persona are
        # rewritten -- the engine checks that the record and the persona agree
        # -- and nothing else is touched.
        whole = dict(body.ci or {})
        whole["persona_id"] = persona["persona_id"]
        whole["persona_schema_version"] = persona.get(
            "schema_version", whole.get("persona_schema_version"))
        portfolios.setdefault("CI00", whole)
    elif body.accounts:
        # No record to go on: the accounts tree becomes the current portfolio,
        # with the excluded value carried in beside it.
        portfolios.setdefault("CI00", build_ci(
            body.accounts, persona_id=persona["persona_id"],
            valuation_date=persona.get("valuation_date"),
            investable_wealth=persona.get("wealth", {}).get("investable_wealth"),
            excluded_value=body.excluded_value))
    if not portfolios:
        raise ApiError(errors.BAD_INPUT,
                       "give either `accounts` or `portfolios` to project", 400,
                       {"what": "portfolios"})

    paths = int(body.paths or config.PROJECTION_PATHS)
    seed = int(body.seed or config.PROJECTION_SEED)
    last_age = config.as_last_age(body.last_age)
    # The paths and the seed are in the hash: a different market is a
    # different answer, and must not be served from the same cache entry.
    proj_id = projection_id_for(
        {"persona": persona, "portfolios": portfolios,
         "paths": paths, "seed": seed, "last_age": last_age}, caps)

    store = http.app.state.store
    existing = store.read(proj_id)
    if existing:
        status = existing.get("status")
        if status in ("ok", "partial"):
            return {"projection_id": proj_id, "status": status, "cached": True}
        if status in ("queued", "claimed", "running"):
            return {"projection_id": proj_id, "status": status, "cached": False}

    store.create_projection(proj_id, persona, portfolios, paths, seed, last_age, caps)
    return {"projection_id": proj_id, "status": "queued", "cached": False,
            "portfolios": len(portfolios), "paths": paths}


@router.get("/projections/{proj_id}")
def projection_status(proj_id: str, http: HttpRequest, since: int = 0) -> dict:
    store = http.app.state.store
    state = store.read(proj_id)
    if not state or state.get("kind") != "projection":
        raise ApiError(errors.NOT_FOUND, "no such projection", 404, {"projection_id": proj_id})
    events = store.events(proj_id, since=since)
    return {
        "projection_id": proj_id,
        "status": state.get("status"),
        "done": state.get("done", 0),
        "total": state.get("total", 0),
        "paths": state.get("paths"),
        "seed": state.get("seed"),
        "portfolios": state.get("portfolios"),
        "engine": state.get("engine"),
        "error": state.get("error"),
        "elapsed_s": state.get("elapsed_s"),
        "log": events,
        "log_total": since + len(events),
    }


@router.get("/projections/{proj_id}/artifact/{name}")
def projection_artifact(proj_id: str, name: str, http: HttpRequest):
    if name not in ARTIFACTS:
        raise ApiError(errors.NOT_FOUND, "unknown artifact", 404,
                       {"name": name, "known": sorted(ARTIFACTS)})
    store = http.app.state.store
    path = store.dir(proj_id) / "artifacts" / name
    if not path.exists():
        state = store.read(proj_id)
        if not state:
            raise ApiError(errors.NOT_FOUND, "no such projection", 404,
                           {"projection_id": proj_id})
        raise ApiError(errors.NOT_COMPLETE, "the projection has not finished", 409,
                       {"status": state.get("status")})
    # Content-addressed and written once, so it can be cached indefinitely.
    return FileResponse(path, media_type="application/json",
                        headers={"cache-control": "public, max-age=31536000, immutable"})


@router.delete("/projections/{proj_id}")
def cancel_projection(proj_id: str, http: HttpRequest) -> dict:
    store = http.app.state.store
    state = store.read(proj_id)
    if not state or state.get("kind") != "projection":
        raise ApiError(errors.NOT_FOUND, "no such projection", 404, {"projection_id": proj_id})
    store.patch(proj_id, cancel_requested=True)
    (store.dir(proj_id) / "projection").mkdir(parents=True, exist_ok=True)
    (store.dir(proj_id) / "projection" / "cancelled").touch()
    return {"projection_id": proj_id, "status": "cancelling"}
