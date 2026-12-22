"""run.json: inputs (relative paths only), data-bundle hash, config, seeds, solver names and versions, timings, and every
strategy's status with its reason (PROMPT rule 9)."""
from __future__ import annotations

import dataclasses
import importlib.metadata as md
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

from ..contracts import RunManifest

SOLVER_PACKAGES = ("cvxpy", "highspy", "clarabel", "scs", "numpy", "scipy", "pandas", "jsonschema")


def solver_versions() -> dict:
    out = {"python": platform.python_version()}
    for p in SOLVER_PACKAGES:
        try:
            out[p] = md.version(p)
        except md.PackageNotFoundError:
            out[p] = None
    try:
        import cvxpy as cp
        out["installed_solvers"] = sorted(cp.installed_solvers())
    except ImportError:
        out["installed_solvers"] = []
    return out


def _plain(x):
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    if hasattr(x, "item"):
        return x.item()
    return str(x)


def write(out_dir, manifest: RunManifest) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = out / "run.json"
    d = _plain(dataclasses.asdict(manifest))
    if d.get("created") is None:                  # --reproducible: no wall-clock timestamp in the file
        d.pop("created", None)
    p.write_text(json.dumps(d, indent=1), encoding="utf-8")
    return p


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()   # UTC: no local time zone in outputs
