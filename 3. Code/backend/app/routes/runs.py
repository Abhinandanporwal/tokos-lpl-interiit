"""The optimisation pipeline, over HTTP.

    POST   /v1/runs                              start one, get an id back now
    GET    /v1/runs/{id}                         status + where it probably is
    GET    /v1/runs/{id}/artifact/stream.jsonl   one line per candidate
    GET    /v1/runs/{id}/artifact/{name}         the results
    DELETE /v1/runs/{id}                         stop it

POST answers before the work starts, because the work can take forty minutes:
the browser polls. The shapes here are the ones src/lib/api.ts already expects.
"""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Request as HttpRequest
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from .. import config, errors, ports
from ..errors import ApiError
from ..normalise.ci import build_ci, fill_new_buy_lots
from ..normalise.persona import PersonaIncomplete, build_persona
from ..ports import Request

router = APIRouter()

# An allowlist, not a sanitiser: `name` must never be able to address a path.
ARTIFACTS = {"manifest.json", "decision.json", "candidates.json", "plan.json",
             "portfolios.json", "projection.json", "comparison.json",
             # The client's own records. They are INPUTS, not results, but the
             # investor proposal is written from them -- the client's age,
             # filing status, state, retirement age and loss limit all come
             # from the persona, and without it the document has to print
             # "not available" where the client's own goals belong. Reading
             # them from the run is also what makes the proposal reproducible
             # from a run id alone, instead of from whichever browser
             # happened to create it.
             "persona.json", "ci.json"}

# Artifacts that do not live in `artifacts/`. Kept as an explicit map rather
# than a path the caller can influence: `name` is still only ever a key of
# ARTIFACTS, so it can never address a directory.
ELSEWHERE = {"persona.json": "input", "ci.json": "input"}


class StartRun(BaseModel):
    """What the browser holds. The server owns turning it into documents the
    engines accept -- the frontend has neither schema."""
    persona: dict = Field(..., description="the form's flat draft, or a full persona record")
    accounts: list[dict] = Field(default_factory=list, description="CiAccount[]")
    # Money the client holds outside this review. Cannot be derived from
    # `accounts` -- that is what makes it excluded -- so a rebuilt record
    # is out by exactly this much and the engine refuses the portfolio.
    excluded_value: float | str | None = Field(
        default=None,
        description="wealth_reconciliation.excluded_value from the uploaded record")
    # WEB-05. An uploaded CI used to be reduced to what CiAccount[] can carry:
    # exposure_class, account facts, income character, fees, exit terms and
    # excluded_value were all dropped on the way in, and $56,000 of excluded
    # assets became $0. A record that already carries `schema_version` is
    # passed to the engines as it stands, exactly as a persona record is.
    ci: dict | None = Field(default=None, description="a full CI record, sent whole")
    # Proposal[] = {label, accounts} for one typed into the form, or
    # {label, record} when the advisor uploaded a CI-shaped file. The same
    # rule as `ci` above: a record carrying `schema_version` travels whole.
    proposals: list[dict] = Field(
        default_factory=list,
        description="Proposal[]: {label, accounts} or {label, record}")
    mode: str = "full"
    # RE-172. The persona schema requires BOTH spending figures, so neither
    # can be omitted or nulled -- the engines refuse the document. Which of
    # the two is acted on is a setting instead: `withdrawal_rate` spends
    # `rate x wealth` and only reports the yearly amount, `income_need`
    # spends the yearly amount and never reads the rate. The form knows
    # which question the advisor answered; without this it was lost at the
    # boundary and every run fell back to the engine default, so an advisor
    # who typed "$148,000 a year" was simulated at a rate derived from it.
    spending_mode: Literal["withdrawal_rate", "income_need"] = "withdrawal_rate"


def _normalise(body: StartRun) -> tuple[dict, dict, list[dict]]:
    """Form answers in, schema-valid documents out."""
    persona_in = body.persona or {}
    # The valuation date comes from the record on the table, never from the
    # server's clock: a persona built from a form draft is stamped with today
    # unless told otherwise, and the engine refuses the pair when the two
    # records disagree. See app/routes/projections.py for the full account.
    try:
        # A record already carrying schema_version has been through here (or
        # came from a file) and is passed on untouched.
        persona = (persona_in if persona_in.get("schema_version")
                   else build_persona(persona_in,
                                      valuation_date=(body.ci or {}).get("valuation_date")))
    except PersonaIncomplete as e:
        raise ApiError(errors.BAD_INPUT, str(e), 400,
                       {"what": "persona"}) from e

    record = body.ci or {}
    if record.get("schema_version"):
        # Uploaded whole. Only the two fields that tie it to THIS run are
        # rewritten; nothing else is rebuilt, so nothing else can be lost.
        ci = dict(record)
        ci["persona_id"] = persona["persona_id"]
        ci["persona_schema_version"] = persona.get("schema_version", ci.get("persona_schema_version"))
    elif body.accounts:
        ci = build_ci(body.accounts, persona_id=persona["persona_id"],
                      valuation_date=persona.get("valuation_date"),
                      investable_wealth=persona.get("wealth", {}).get("investable_wealth"),
                      excluded_value=body.excluded_value)
    else:
        raise ApiError(errors.BAD_INPUT, "the portfolio has no accounts", 400,
                       {"what": "ci"})

    # WEB-16. The label used to be merged INTO the record. `label` is not a
    # CI field and the schema is additionalProperties:false, so the decision
    # engine rejected every proposal the app built -- back-test refused,
    # retirement check invalid_input, no score and no reason on screen. The
    # missing investable_wealth left wealth_reconciliation null, which the
    # schema types as a number, and failed it a second time.
    #
    # The label now rides outside the record, where it belongs.
    #
    # A proposal that ALREADY IS a record is passed whole, exactly as `ci`
    # above is (WEB-04/05). Rebuilding it was asymmetric and lossy: the
    # current portfolio travelled intact while an uploaded advisor proposal
    # went through `build_ci`, which replaces whatever the form cannot carry
    # -- advisory and plan fees, custodian, units, tickers, lot detail,
    # annuity facts -- with stand-ins. The engines then priced an
    # approximation of the advisor's file rather than the file, so our answer
    # for a given pi.json could not match the pipeline's for the same bytes.
    # Hand-typed proposals still have only `accounts`, and those are built.
    proposals = []
    for i, p in enumerate(body.proposals):
        label = p.get("label") or f"proposal {i + 1}"
        rec = p.get("record") or {}
        if rec.get("schema_version"):
            # A proposal's new buys have no tax lot, and every CI schema the
            # engines ship requires one. Supply it here rather than refusing
            # the file or letting the engine refuse it 35 seconds in; the lot
            # is derived from the valuation date and recorded in provenance.
            record, _added = fill_new_buy_lots(
                rec, valuation_date=persona.get("valuation_date"))
            record["persona_id"] = persona["persona_id"]
            record["persona_schema_version"] = persona.get(
                "schema_version", record.get("persona_schema_version"))
        elif p.get("accounts"):
            record = build_ci(
                p["accounts"], persona_id=persona["persona_id"],
                valuation_date=persona.get("valuation_date"),
                investable_wealth=persona.get("wealth", {}).get("investable_wealth"))
        else:
            continue
        proposals.append({"label": label, "record": record})
    return persona, ci, proposals


@router.post("/runs")
def start_run(body: StartRun, http: HttpRequest) -> dict:
    store = http.app.state.store
    optimiser = http.app.state.optimiser
    caps = optimiser.capabilities()

    persona, ci, proposals = _normalise(body)

    run_id = jobs_run_id(persona, ci, proposals, body.mode, caps,
                         body.spending_mode)

    existing = store.read(run_id)
    if existing:
        status = existing.get("status")
        if status == "complete":
            # WEB-37. A `complete` run used to be returned from cache even
            # when its later stages had failed, so a decision that died once
            # could never be retried -- the same request came back
            # `cached: true` with still no verdict.
            #
            # The optimiser's artifacts are kept (they are correct, and they
            # are served under this id with a year-long immutable header, so
            # they must never be rewritten); only the failed later stages are
            # cleared so their workers pick them up again.
            retry = {}
            for field, start, fin, secs in (
                ("projection_status", "projection_started_at",
                 "projection_finished_at", "projection_seconds"),
                ("decision_status", "decision_started_at",
                 "decision_finished_at", "decision_seconds"),
            ):
                if existing.get(field) in ("unavailable", "failed", "cancelled"):
                    retry.update({field: "", start: None, fin: None, secs: None})
            if retry:
                store.patch(run_id, **retry)
                store.log(run_id, "stage_retry", stages=sorted(retry)[:2])
                return {"run_id": run_id, "status": "complete", "cached": False}
            return {"run_id": run_id, "status": "complete", "cached": True}
        if status in ("queued", "running"):
            return {"run_id": run_id, "status": status, "cached": False}
        # A previous failure is usually the engine being absent or killed, so
        # a repeat request is a retry, not a replay.

    req = Request(run_id=run_id, persona=persona, ci=ci, proposals=proposals,
                  mode=body.mode, spending_mode=body.spending_mode)
    store.create(run_id, req, caps)
    return {"run_id": run_id, "status": "queued", "cached": False}


def jobs_run_id(persona, ci, proposals, mode, caps,
                spending_mode="withdrawal_rate"):
    """The content hash of everything that changes the answer.

    `spending_mode` is in it because it changes the answer more than almost
    anything else: the same persona is $8,550 a year under `withdrawal_rate`
    and $148,000 under `income_need`. Leaving it out would serve one of those
    two runs from the other's cache.
    """
    from ..jobs import run_id_for
    return run_id_for(
        {"persona": persona, "ci": ci, "proposals": proposals, "mode": mode,
         "spending_mode": spending_mode}, caps)


# The three stages, in the order they run. Each is allowed to fail without
# disturbing the one before it, which is exactly why a caller needs to see
# all three rather than infer the pipeline from `status`.
TERMINAL = {"ok", "partial", "unavailable", "complete", "failed", "skipped"}


def _stage(name: str, label: str, status: str, started, finished, seconds,
           done=None, total=None, detail="") -> dict:
    return {
        "name": name, "label": label,
        "status": status or "pending",
        "terminal": (status or "") in TERMINAL,
        "started_at": started, "finished_at": finished, "seconds": seconds,
        "done": done, "total": total, "detail": detail,
    }


def _pipeline(state: dict) -> list[dict]:
    opt_s = state.get("elapsed_s")
    if opt_s is None and state.get("started_at") and state.get("finished_at"):
        opt_s = round(state["finished_at"] - state["started_at"], 1)

    # A stage that is switched off never writes a status, so without this it
    # would read "pending" forever and any caller waiting on the pipeline
    # would wait for something that is never going to happen. The decision
    # stage also depends on the projection having reached a terminal state
    # (see Store.queued_decisions), so disabling the projection skips both.
    proj = state.get("projection_status", "")
    dec = state.get("decision_status", "")
    if not config.PROJECTION_ENABLED:
        proj = proj or "skipped"
    if not config.COMPARISON_ENABLED or not config.PROJECTION_ENABLED:
        dec = dec or "skipped"

    return [
        _stage("optimiser", "Optimiser + transition", state.get("status", ""),
               state.get("started_at"), state.get("finished_at"), opt_s,
               state.get("done"), state.get("total"), state.get("stage") or ""),
        _stage("projection", "Retirement projection", proj,
               state.get("projection_started_at"), state.get("projection_finished_at"),
               state.get("projection_seconds"),
               state.get("projection_done"), state.get("projection_total")),
        _stage("decision", "Comparison + verdict", dec,
               state.get("decision_started_at"), state.get("decision_finished_at"),
               state.get("decision_seconds"),
               detail=state.get("decision_stage") or ""),
    ]


def _pipeline_done(state: dict) -> bool:
    """True once no stage can still change.

    A failed or cancelled optimiser ends the pipeline outright: nothing
    downstream is queued from a run that never produced artifacts.
    """
    stages = _pipeline(state)
    if not stages[0]["terminal"]:
        return False
    if state.get("status") in ("failed", "cancelled"):
        return True
    return all(s["terminal"] for s in stages[1:])


@router.get("/runs/{run_id}")
def run_status(run_id: str, http: HttpRequest, since: int = 0) -> dict:
    """Status and the log in one request.

    `since` is how many log lines the caller already has, so a poll every
    second carries only what is new rather than the whole history each time.
    """
    store = http.app.state.store
    state = store.read(run_id)
    if not state:
        raise ApiError(errors.NOT_FOUND, "no such run", 404, {"run_id": run_id})
    events = store.events(run_id, since=since)
    return {
        "log": events,
        "log_total": since + len(events),
        "run_id": run_id,
        "status": state["status"],
        # How far down the pipeline this run actually got, in one place.
        # `status` alone answers only for the optimiser, which is why a run
        # could read "complete" with two stages still to go.
        "pipeline": _pipeline(state),
        "pipeline_done": _pipeline_done(state),
        # Reported apart from `status`: a run is complete and readable before
        # its projection exists, and may stay readable if the projection never
        # arrives. Folding the two together would hide a finished analysis
        # behind a stage that is allowed to fail.
        "projection_status": state.get("projection_status") or "",
        "decision_status": state.get("decision_status") or "",
        "decision_stage": state.get("decision_stage") or "",
        # What the current stage is actually doing, in a sentence. Developer
        # text, not UI copy -- the frontend may show it in a log or a tooltip,
        # but the sentences a client reads are still the frontend's own.
        "note": state.get("note") or "",
        "decision_note": state.get("decision_note") or "",
        "projection_done": state.get("projection_done", 0),
        "projection_total": state.get("projection_total", 0),
        "stage": state.get("stage") or "",
        "done": state.get("done", 0),
        "total": state.get("total", 1),
        # api.ts destructures only the four above; these are additive and say
        # plainly that the bar is a clock, not a measurement.
        "estimated": state.get("progress_is_estimate", True),
        "eta_s": state.get("eta_s"),
        "elapsed_s": state.get("elapsed_s"),
        "engine": state.get("engine"),
        "error": state.get("error"),
        # Absent on every run that holds no spot gold or crypto, which is the
        # normal case. When present it says that money the client typed in was
        # taken out of the analysis before it started -- never inferred from a
        # total that does not add up.
        "input_policy": state.get("input_policy"),
    }


@router.get("/runs/{run_id}/events.jsonl")
def run_events(run_id: str, http: HttpRequest) -> PlainTextResponse:
    """The whole log as a file: what happened, in order, with timestamps."""
    store = http.app.state.store
    if not store.exists(run_id):
        raise ApiError(errors.NOT_FOUND, "no such run", 404, {"run_id": run_id})
    path = store.dir(run_id) / "events.jsonl"
    return PlainTextResponse(path.read_text(encoding="utf-8") if path.exists() else "",
                             media_type="application/x-ndjson")


# Registered BEFORE /artifact/{name}, or the generic route swallows it.
@router.get("/runs/{run_id}/artifact/stream.jsonl")
def run_stream(run_id: str, http: HttpRequest) -> PlainTextResponse:
    store = http.app.state.store
    if not store.exists(run_id):
        raise ApiError(errors.NOT_FOUND, "no such run", 404, {"run_id": run_id})
    path = store.dir(run_id) / "stream.jsonl"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    return PlainTextResponse(text, media_type="application/x-ndjson")


@router.get("/runs/{run_id}/artifact/{name}")
def run_artifact(run_id: str, name: str, http: HttpRequest):
    store = http.app.state.store
    if name not in ARTIFACTS:
        raise ApiError(errors.NOT_FOUND, "unknown artifact", 404,
                       {"name": name, "known": sorted(ARTIFACTS)})
    state = store.read(run_id)
    if not state:
        raise ApiError(errors.NOT_FOUND, "no such run", 404, {"run_id": run_id})
    if state["status"] != "complete":
        raise ApiError(errors.NOT_COMPLETE, "the run has not produced results", 409,
                       {"status": state["status"]})
    path = store.dir(run_id) / ELSEWHERE.get(name, "artifacts") / name
    if not path.exists():
        raise ApiError(errors.NOT_FOUND, "artifact missing", 404, {"name": name})
    # Content-addressed and immutable, so it can be cached hard.
    return FileResponse(path, media_type="application/json",
                        headers={"cache-control": "public, max-age=31536000, immutable"})


@router.delete("/runs/{run_id}")
def cancel_run(run_id: str, http: HttpRequest) -> dict:
    store = http.app.state.store
    state = store.read(run_id)
    if not state:
        raise ApiError(errors.NOT_FOUND, "no such run", 404, {"run_id": run_id})
    if state["status"] in ("complete", "failed"):
        return {"run_id": run_id, "status": state["status"]}
    store.request_cancel(run_id)
    return {"run_id": run_id, "status": "cancelling"}
