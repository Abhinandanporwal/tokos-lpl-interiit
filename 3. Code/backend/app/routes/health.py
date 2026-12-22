"""What is actually wired up on this machine.

Deliberately blunt: it reports which engine each lane is pointing at and
whether the things that engine needs exist on disk. A demo failing because a
data folder was never extracted should be visible here in one request, not
discovered seven minutes into a run.
"""

from __future__ import annotations

from fastapi import APIRouter, Request as HttpRequest

from .. import config

router = APIRouter()


def _where(p, needed: bool = True) -> dict:
    return {"path": str(p), "present": p.exists() if needed else None}


@router.get("/health")
def health(http: HttpRequest) -> dict:
    """WEB-38. This used to answer `ok: true` unconditionally and report only
    two lanes by path existence, so a misconfigured engine looked healthy
    until a run failed seven minutes in. It now asks each adapter."""
    lanes: dict = {}
    problems: list[str] = []

    for name, attr in (("optimiser", "optimiser"), ("projection", "projector"),
                       ("decision", "decider")):
        adapter = getattr(http.app.state, attr, None)
        if adapter is None:
            lanes[name] = {"engine": None, "healthy": False,
                           "reasons": ["not configured on this server"]}
            problems.append(f"{name}: not configured")
            continue
        try:
            caps = adapter.capabilities()
            healthy = bool(getattr(caps, "healthy", True))
            # health_reasons are Reason objects, not strings.
            reasons = [
                r if isinstance(r, str)
                else f"{getattr(r, 'code', r)}: {getattr(r, 'params', '')}".strip(": ")
                for r in (getattr(caps, "health_reasons", []) or [])
            ]
            lanes[name] = {"engine": caps.name, "version": caps.version,
                           "healthy": healthy, "reasons": reasons}
            if not healthy:
                problems.append(f"{name}: " + ("; ".join(reasons) or "unhealthy"))
        except Exception as e:                                  # noqa: BLE001
            lanes[name] = {"engine": None, "healthy": False,
                           "reasons": [f"{type(e).__name__}: {e}"[:200]]}
            problems.append(f"{name}: {type(e).__name__}: {e}"[:200])

    # The back-test lane has no adapter -- it is spawned per request -- so it
    # is checked the only way it can be: are its files where they should be.
    # Leaving it out would repeat the fault this endpoint exists to fix.
    if config.BACKTEST_ENABLED:
        root = config.BACKTEST_ENGINE_ROOT
        missing = [str(p) for p in (root / "backtest_engine" / "btengine" / "api.py",
                                    root / "backtest_engine" / "cache" / "panel.npz")
                   if not p.exists()]
        lanes["backtest"] = {
            "engine": "btengine", "healthy": not missing,
            "root": str(root), "years": config.BACKTEST_YEARS,
            "reasons": [f"missing: {m}" for m in missing],
        }
        if missing:
            problems.append("backtest: " + "; ".join(lanes["backtest"]["reasons"]))
    else:
        lanes["backtest"] = {"engine": None, "healthy": True,
                             "reasons": ["switched off (BACKTEST_ENABLED=0)"]}

    # A placeholder is not a failure, but it must never pass unremarked.
    placeholder = config.OPTIMISER == "mock"
    if placeholder:
        problems.append("optimiser is the PLACEHOLDER: results are invented")

    return {
        "ok": not problems,
        "version": config.VERSION,
        "placeholder_results": placeholder,
        "problems": problems,
        "web": _where(config.WEB_DIR),
        "jobs": _where(config.JOBS_DIR),
        "lanes": lanes,
        "data_root": _where(config.SLOW_DATA_ROOT),
    }
