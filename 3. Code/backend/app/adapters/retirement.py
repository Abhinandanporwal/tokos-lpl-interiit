"""The projection stage: the retirement engine, behind the `Projector` port.

Same shape as `adapters/integrated.py` and for the same reasons -- the engine
needs a different interpreter and minutes of wall clock, so it runs as a
subprocess and this file only writes its inputs, watches its progress file and
translates its answer into neutral DTOs.

What it adds that the optimiser cannot: a DISTRIBUTION. The optimiser's
advantage compounds two expected rates in closed form; this simulates many
market paths through a full annual tax return each year. So its numbers carry
an error bar, and the two may legitimately disagree -- that disagreement is a
finding, not a fault.

It also carries the engine's `comparison_key`: the fingerprint of the market
paths every portfolio was run through. Projections with different keys were
measured against different futures and must never share an axis.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from pathlib import Path

from . import resume
from .. import config, ports
from ..ports import (
    Capabilities, Handle, Progress, Projection, ProjectionRequest, ProjectionSet,
    Quantity, Reason,
)

# One stage per portfolio, so progress is a count rather than a clock.
STAGES = (("projecting", 1.0),)


def _q(value, *, basis: str, tier: int = 5, caveat: str | None = None) -> Quantity:
    if value is None:
        return Quantity.unknown(caveat or "projection.not_computed")
    return Quantity(f"{float(value):.2f}", basis=basis, tier=tier, caveat=caveat)


def _process_alive(pid) -> bool:
    """WEB-35. poll() looked only at files, so an engine that had already
    exited without writing a result stayed "running" until its budget ran out
    -- 3600 s for the optimiser and the projection, 5400 s for the decision.
    A dead process is a failed stage, and the page should say so in seconds.
    """
    if not pid:
        return True                      # nothing to check: assume alive
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/NH"],
                             capture_output=True, text=True, timeout=5)
        return str(pid) in (out.stdout or "")
    except Exception:                                       # noqa: BLE001
        return True                      # cannot tell: do not kill the run

class RetirementProjector:
    def capabilities(self) -> Capabilities:
        reasons: list[Reason] = []
        root, py = config.PROJECTION_ENGINE_ROOT, Path(config.PROJECTION_PYTHON or "")
        if not (root / "retirement" / "engine.py").exists():
            reasons.append(Reason("projection.root_missing", {"path": str(root)}))
        if not py.exists():
            reasons.append(Reason("projection.python_missing", {"path": str(py)}))
        if not config.PROJECTION_RUNNER.exists():
            reasons.append(Reason("projection.runner_missing",
                                  {"path": str(config.PROJECTION_RUNNER)}))
        return Capabilities(
            name="retirement",
            # Bumped when the translation below changes, so a cached run is
            # never served to a newer reader.
            version="2.0.0",
            healthy=not reasons,
            supports_progress=True,
            supports_cancel=True,
            typical_seconds=max(60, config.PROJECTION_PATHS // 2),
            max_seconds=config.PROJECTION_MAX_SECONDS,
            stage_model=STAGES,
            health_reasons=reasons,
        )

    # ---- lifecycle --------------------------------------------------------

    def start(self, req: ProjectionRequest, workdir: Path) -> Handle:
        caps = self.capabilities()
        if not caps.healthy:
            raise ports.EngineError(ports.ENGINE_UNAVAILABLE, caps.health_reasons[0])

        out = workdir / "projection"
        out.mkdir(parents=True, exist_ok=True)
        payload = {
            "persona": req.persona,
            "portfolios": req.portfolios,
            "paths": req.paths,
            "seed": req.seed,
            "last_age": req.last_age,
            # RE-172: which spending figure the engine acts on. Without it
            # every projection falls back to the engine default and an
            # advisor's stated yearly amount is only ever reported.
            "spending_mode": req.spending_mode,
            "workers": config.PROJECTION_WORKERS,
        }

        # A previous server's engine may have finished this exact projection,
        # or still be running it. Polling reads files, not a process, so
        # attach rather than spawn a second one over the same output.
        found = resume.adoptable(out, payload)
        if found:
            return Handle(adapter="retirement", run_id=req.run_id, workdir=str(workdir),
                          state={"pid": None, "t0": time.time(),
                                 "total": len(req.portfolios), "adopted": found})

        resume.clear(out)
        (out / "input.json").write_text(json.dumps(payload), encoding="utf-8")

        env = {**os.environ,
               "PROJECTION_ENGINE_ROOT": str(config.PROJECTION_ENGINE_ROOT),
               # Worth ~13x on the tax engine. Never let it be turned off here.
               "ANNUAL_TAX_POLICY_INDEX": "1",
               "PYTHONUNBUFFERED": "1",
               # The synthetic annuity and longevity package. Silent when
               # absent, so it is passed here rather than hoped for.
               **config.engine_env()}
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        proc = subprocess.Popen(
            [config.PROJECTION_PYTHON, str(config.PROJECTION_RUNNER), str(workdir)],
            cwd=str(config.PROJECTION_ENGINE_ROOT), env=env,
            stdout=(out / "engine.log").open("wb"), stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        return Handle(adapter="retirement", run_id=req.run_id, workdir=str(workdir),
                      state={"pid": proc.pid, "t0": time.time(),
                             "total": len(req.portfolios)})

    def poll(self, handle: Handle) -> Progress:
        out = Path(handle.workdir) / "projection"
        total = int(handle.state.get("total") or 1)
        if (out / "cancelled").exists():
            return Progress("cancelled", "cancelled", 0, total, False)
        if (out / "result.json").exists():
            return Progress("done", "complete", total, total, False)
        if (out / "error.json").exists():
            return Progress("failed", "failed", 0, total, False)

        done = 0
        for line in _lines(out / "progress.jsonl"):
            if line.get("stage") == "portfolio":
                done = max(done, int(line.get("done") or 0))
        # Saturate one short: only a written result.json means finished.
        # WEB-35. The files say nothing yet -- but if the process is gone,
        # nothing will ever write them.
        if not _process_alive(handle.state.get("pid")):
            return Progress("failed", "engine exited without a result", 0,
                            int(handle.state.get("total") or 1), False)
        # An adopted engine has no pid of ours to check, so judge it by
        # whether it is still writing (app/adapters/resume.py).
        if handle.state.get("adopted") == "running" and resume.stalled(out):
            return Progress("failed", "the adopted engine stopped writing", 0, total, False)

        return Progress("running", "projecting", min(done, total - 1), total, False)

    def cancel(self, handle: Handle) -> None:
        out = Path(handle.workdir) / "projection"
        out.mkdir(parents=True, exist_ok=True)
        (out / "cancelled").touch()
        pid = handle.state.get("pid")
        if not pid:
            return
        if os.name == "nt":
            # /T: the runner owns a pool of worker processes.
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, check=False)
        else:
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass

    # ---- the translation --------------------------------------------------

    def collect(self, handle: Handle) -> ProjectionSet:
        out = Path(handle.workdir) / "projection"
        err = out / "error.json"
        if err.exists() and not (out / "result.json").exists():
            e = json.loads(err.read_text(encoding="utf-8"))
            raise ports.EngineError(
                ports.ENGINE_INTERNAL,
                Reason("projection.failed", {"code": e.get("code", "?")}))
        return _to_set(json.loads((out / "result.json").read_text(encoding="utf-8")))


def _lines(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue        # a line the writer had not finished; next poll sees it
    return out


def _projection(v: dict, paths: int) -> Projection:
    status = v.get("status") or "failed"
    if status != "ok":
        # The engine's own sentence, carried verbatim. "This annuity has no
        # crediting rate so its growth cannot be computed" tells an advisor
        # exactly what to go and ask the client.
        code = ("projection.refused" if status == "skipped" else "projection.failed")
        return Projection(
            paths=paths, status=status,
            reason=Reason(code, {"text": str(v.get("reason_text") or "")[:400]}),
        )

    p = v.get("p_success")
    return Projection(
        paths=paths,
        p_success=(Quantity(f"{float(p):.4f}", basis="fraction", tier=5)
                   if p is not None else Quantity.unknown("projection.not_computed")),
        p_success_stderr=(Quantity(
                              f"{float(v['p_success_stderr']):.4f}", basis="fraction", tier=5,
                              # A one-sided bound is not a standard error, and
                              # a reader who is not told will average it.
                              caveat=("bound.one_sided_rule_of_three"
                                      if v.get("p_success_bound_is_one_sided") else None))
                          if v.get("p_success_stderr") is not None
                          else Quantity.unknown("projection.not_computed")),
        wealth_p10=_q(v.get("wealth_p10"), basis="usd_2026"),
        wealth_median=_q(v.get("wealth_median"), basis="usd_2026"),
        wealth_p90=_q(v.get("wealth_p90"), basis="usd_2026"),
        lifetime_tax_median=_q(v.get("lifetime_tax_median"), basis="usd_2026"),
        # No path running out is not an age; it is the absence of one.
        depletion_age_median=(_q(v.get("depletion_age_median"), basis="age", tier=5)
                              if v.get("depletion_age_median") is not None
                              else Quantity.unknown("projection.never_depleted")),
        money_left_by_age={k: float(x) for k, x in (v.get("money_left_by_age") or {}).items()},
        money_left_curve={k: float(x) for k, x in (v.get("money_left_curve") or {}).items()},
        status="ok",
    )


def _to_set(raw: dict) -> ProjectionSet:
    paths = int(raw.get("paths") or 0)
    by = {cid: _projection(v, paths) for cid, v in (raw.get("by_candidate") or {}).items()}
    reasons = [Reason(r.get("code", "projection.note"), r.get("params") or {})
               for r in (raw.get("reasons") or [])]

    skipped = [c for c, p in by.items() if p.status == "skipped"]
    if skipped:
        first = by[skipped[0]].reason
        reasons.append(Reason("projection.some_refused", {
            "count": len(skipped),
            "text": (first.params.get("text") if first else "")[:300],
        }))

    return ProjectionSet(
        comparison_key=str(raw.get("comparison_key") or ""),
        paths=paths,
        engine_version=f"retirement-{RetirementProjector().capabilities().version}",
        by_candidate=by,
        status=raw.get("status") or "unavailable",
        reasons=reasons,
        seconds=float(raw.get("seconds") or 0.0),
    )


def build(_config) -> ports.Projector:
    return RetirementProjector()
