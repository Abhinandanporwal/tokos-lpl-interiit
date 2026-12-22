"""Historical back-testing, as its own endpoint.

Problem statement 3.1 asks for back-testing by name, over "configurable
periods such as 1, 3, 5, and 10 years". The comparison engine back-tests
internally on one fixed window and our decision adapter keeps two of the
sixty fields it produces, so neither the analysis page nor the client
proposal could show a return, a drawdown or a volatility.

This lane runs the same engine directly and keeps the answer. It mirrors
`/v1/projections`: content-addressed id, a spawned runner, artifacts on disk.

Run on demand rather than inside a run: a back-test is seconds, not minutes,
and an advisor asks for one while looking at a portfolio, not after waiting
for a whole pipeline.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

from fastapi import APIRouter, Request as HttpRequest
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import config, errors
from ..errors import ApiError
from ..normalise import input_policy
from ..normalise.ci import build_ci
from ..normalise.persona import PersonaIncomplete, build_persona

router = APIRouter()


class StartBacktest(BaseModel):
    """Either a form draft plus accounts, or records already built."""
    persona: dict = Field(..., description="a flat form draft, or a full persona record")
    accounts: list[dict] = Field(default_factory=list, description="CiAccount[] for the current portfolio")
    # Money the client holds outside this review. Cannot be derived from
    # `accounts` -- that is what makes it excluded -- so a rebuilt record
    # is out by exactly this much and the engine refuses the portfolio.
    excluded_value: float | str | None = Field(
        default=None,
        description="wealth_reconciliation.excluded_value from the uploaded record")
    portfolios: dict[str, dict] = Field(default_factory=dict,
                                        description="{name: CI-shaped record}, used as given")
    years: list[int] | None = Field(default=None, description="periods; default 1, 3, 5, 10")
    run_id: str | None = Field(
        default=None,
        description="take the three portfolios from a finished run: the current "
                    "investment, the advisor's proposal, and the recommended one")


def _three_from_run(d: Path) -> dict[str, dict]:
    """Current investment, advisor proposal, recommended portfolio.

    Reuses the projection stage's own reader so the records are exactly the
    ones the engines were given -- rebuilding them here would be a second
    version of the same documents, free to drift.

    The recommended one is the decision engine's winner when it has decided,
    and the optimiser's own pick before that. Labelled so the chart can say
    which is which without guessing from an id.
    """
    from ..jobs import _portfolios_to_project                     # noqa: PLC0415

    if not d.exists():
        return {}
    everything = _portfolios_to_project(d)
    out: dict[str, dict] = {}
    if "CI00" in everything:
        out["Current investment"] = everything["CI00"]
    for key in everything:
        if key.startswith("PI"):
            out["Advisor proposal"] = everything[key]
            break

    # Which candidate is "recommended" -- the decision engine outranks the
    # optimiser, because it is the last stage and weighs risk as well as money.
    # comparison.json is our own DecisionSet, not the engine's raw result:
    # the winner is `decision.winner_id` / `decision.winner_label`. This read
    # `decision.selected.winner`, which is the engine's shape and is not in
    # this file -- so `want` was always None and the decision engine never
    # actually got its say here. It fell through to the optimiser's
    # `is_chosen`, which is a different stage answering a different question.
    want_id = want_label = None
    cmp_f = d / "artifacts" / "comparison.json"
    if cmp_f.exists():
        try:
            decision = json.loads(cmp_f.read_text(encoding="utf-8")).get("decision") or {}
            want_id = decision.get("winner_id")
            want_label = decision.get("winner_label")
        except ValueError:
            pass

    cands: list[dict] = []
    cands_f = d / "artifacts" / "candidates.json"
    if cands_f.exists():
        try:
            cands = json.loads(cands_f.read_text(encoding="utf-8"))
        except ValueError:
            cands = []
    if cands:
        chosen = (next((c for c in cands if c.get("id") == want_id), None)
                  or next((c for c in cands if c.get("label") == want_label), None)
                  or next((c for c in cands if c.get("is_chosen")), None))
        if chosen and chosen.get("id") in everything:
            rec = everything[chosen["id"]]
            # When the verdict is "keep", the recommended portfolio IS the
            # current one. Adding it again under a second name back-tested the
            # same book twice and drew two identical bars side by side, which
            # reads as agreement between two portfolios rather than one
            # portfolio counted twice. Say it once, and say that it is both.
            same = next((k for k, v in out.items() if v is rec or v == rec), None)
            if same:
                out[f"{same} — also the recommendation"] = out.pop(same)
            else:
                out[f"Recommended: {chosen.get('label')}"] = rec

    # A chart with one bar answers nothing. When the verdict is "keep" and no
    # advisor proposal was uploaded, everything above collapses onto the
    # current portfolio -- so put the strongest alternative beside it, named
    # for what it is. "Here is what you hold, here is the best thing the
    # optimiser built, here is how each did over the same months" is the
    # comparison a reader came for, and it stays true when the answer is to
    # stay put.
    if len(out) < 2:
        def advantage(c: dict) -> float:
            try:
                return float(((c.get("metrics") or {}).get("advantage_10y") or {}).get("value"))
            except (TypeError, ValueError):
                return float("-inf")

        best = max((c for c in cands
                    if c.get("family") != "retain" and c.get("feasible")
                    and c.get("id") in everything),
                   key=advantage, default=None)
        if best:
            out[f"Best proposal: {best.get('label')} — not recommended"] = everything[best["id"]]
    return out


def _id(payload: dict) -> str:
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
    return "b_" + hashlib.sha256(blob).hexdigest()[:16]


@router.post("/backtests")
def start_backtest(body: StartBacktest, http: HttpRequest) -> dict:
    if not config.BACKTEST_ENABLED:
        raise ApiError(errors.ENGINE_MISSING, "back-testing is switched off", 503,
                       {"what": "backtester"})
    if not config.BACKTEST_ENGINE_ROOT.exists():
        raise ApiError(errors.ENGINE_MISSING, "the back-test engine is not on this machine",
                       503, {"path": str(config.BACKTEST_ENGINE_ROOT)})

    # When the portfolios come from a run, the persona must come from the
    # same run.
    #
    # Rebuilding it from the form draft mints a fresh persona_id, and can
    # differ on valuation_date and tax_year -- and the back-test engine checks
    # exactly that: "ci.persona_id differs from the persona", "tax_year or
    # valuation_date differ from the persona". Every portfolio came back
    # `refused` with no chart and no usable reason, for a disagreement we
    # created ourselves between two copies of the same client.
    persona: dict | None = None
    if body.run_id:
        f = Path(config.JOBS_DIR) / body.run_id / "input" / "persona.json"
        try:
            persona = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            persona = None

    if persona is None:
        persona_in = body.persona or {}
        try:
            persona = (persona_in if persona_in.get("schema_version")
                       else build_persona(
                           persona_in,
                           valuation_date=next(
                               (r.get("valuation_date") for r in body.portfolios.values()
                                if isinstance(r, dict) and r.get("valuation_date")), None)))
        except PersonaIncomplete as e:
            raise ApiError(errors.BAD_INPUT, str(e), 400, {"what": "persona"}) from e

    portfolios = dict(body.portfolios)

    # The three-way comparison the problem statement actually asks for:
    # what the client holds, what the advisor proposed, and what the engine
    # recommends -- all on ONE set of months, so the differences are the
    # portfolios and not the calendar.
    if body.run_id:
        portfolios.update(_three_from_run(Path(config.JOBS_DIR) / body.run_id))
        if not portfolios:
            raise ApiError(errors.NOT_FOUND,
                           "that run has no portfolios to back-test yet", 404,
                           {"run_id": body.run_id})

    if body.accounts and "CI00" not in portfolios:
        built = build_ci(
            body.accounts, persona_id=persona["persona_id"],
            valuation_date=persona.get("valuation_date"),
            investable_wealth=persona.get("wealth", {}).get("investable_wealth"),
            excluded_value=body.excluded_value)
        # The same input policy the run lane applies at intake. Without it a
        # back-test started from typed accounts rather than from a run would
        # replay a portfolio holding spot BTC through a price history the
        # engine does not have, and the lane that is supposed to agree with
        # the run would be testing a different portfolio.
        persona, built, _, _ = input_policy.apply(persona, built, [])
        portfolios["CI00"] = built
    if not portfolios:
        raise ApiError(errors.BAD_INPUT, "nothing to back-test", 400, {"what": "portfolios"})

    years = body.years or config.BACKTEST_YEARS
    bt_id = _id({"persona": persona, "portfolios": portfolios, "years": years,
                 "root": config.BACKTEST_ENGINE_ROOT.name})

    d = Path(config.JOBS_DIR) / bt_id
    if (d / "backtest" / "result.json").exists():
        # Same portfolios, same periods, same engine: the answer cannot differ.
        return {"backtest_id": bt_id, "status": "ok", "cached": True}

    d.mkdir(parents=True, exist_ok=True)
    (d / "input.json").write_text(json.dumps(
        {"persona": persona, "portfolios": portfolios, "years": years}), encoding="utf-8")

    env = dict(**{k: v for k, v in __import__("os").environ.items()})
    env["BACKTEST_ENGINE_ROOT"] = str(config.BACKTEST_ENGINE_ROOT)
    # Same package the projection and the decision get; see config.engine_env.
    env.update(config.engine_env())
    proc = subprocess.Popen(
        [str(config.BACKTEST_PYTHON or sys.executable), "-I",
         str(config.BACKTEST_RUNNER), str(d)],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        cwd=str(config.BACKTEST_ENGINE_ROOT))
    (d / "handle.json").write_text(json.dumps(
        {"pid": proc.pid, "t0": time.time(), "portfolios": len(portfolios),
         "periods": len(years)}), encoding="utf-8")
    return {"backtest_id": bt_id, "status": "queued", "cached": False}


@router.get("/backtests/{bt_id}")
def backtest_status(bt_id: str) -> dict:
    d = Path(config.JOBS_DIR) / bt_id
    if not d.exists():
        raise ApiError(errors.NOT_FOUND, "no such back-test", 404, {"backtest_id": bt_id})

    out = d / "backtest"
    done = total = 0
    for line in _lines(out / "progress.jsonl"):
        if line.get("stage") == "portfolio":
            done, total = int(line.get("done") or 0), int(line.get("total") or 0)

    if (out / "result.json").exists():
        status = "ok"
    elif (out / "error.json").exists():
        status = "failed"
    else:
        handle = _read(d / "handle.json") or {}
        started = float(handle.get("t0") or 0)
        status = ("failed" if started and time.time() - started > config.BACKTEST_MAX_SECONDS
                  else "running")

    err = _read(out / "error.json") or {}
    return {"backtest_id": bt_id, "status": status, "done": done, "total": total,
            "error": err.get("error"), "years": (_read(d / "input.json") or {}).get("years")}


@router.get("/backtests/{bt_id}/artifact/backtest.json")
def backtest_artifact(bt_id: str):
    f = Path(config.JOBS_DIR) / bt_id / "backtest" / "result.json"
    if not f.exists():
        raise ApiError(errors.NOT_FOUND, "no result yet", 404, {"backtest_id": bt_id})
    # Content-addressed, so it can never change under this id.
    return FileResponse(f, media_type="application/json",
                        headers={"cache-control": "public, max-age=31536000, immutable"})


@router.delete("/backtests/{bt_id}")
def delete_backtest(bt_id: str) -> dict:
    import shutil
    d = Path(config.JOBS_DIR) / bt_id
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
    return {"backtest_id": bt_id, "deleted": True}


def _read(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _lines(p: Path) -> list[dict]:
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out
