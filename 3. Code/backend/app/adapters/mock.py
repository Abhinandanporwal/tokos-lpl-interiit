"""A mock optimiser that behaves like a slow one.

Not a toy: it is the proof that the proxy works. It satisfies the same port as
optengine, so the whole pipeline -- trigger, poll, progress, stream, artifacts,
cancel, cached replay -- can be built and the frontend finished before any real
engine is installed. When optengine (or its replacement) is wired in, nothing
above this file changes.

It also stands in for optengine's worst property: silence. Like the real one it
reports no internal progress, so the core has to fall back on the time model,
which means the estimate path gets exercised every day rather than on the one
day it matters.
"""

from __future__ import annotations

import json
import os
import random
import time
from pathlib import Path

from .. import ports
from ..ports import (
    SLEEVES, Candidate, Capabilities, Handle, Progress, Quantity, Reason, Request, Result,
)


def _mix(family: str, rng) -> dict[str, float]:
    """The family's mix, nudged a little so two candidates are never identical."""
    base = MIX.get(family, MIX["other"])
    jittered = [max(0.0, w + (rng.uniform(-0.04, 0.04) if w else 0.0)) for w in base]
    total = sum(jittered) or 1.0
    return {s: round(w / total, 4) for s, w in zip(SLEEVES, jittered)}

# Short enough to iterate against, long enough to watch the stages move.
DURATION_S = float(os.environ.get("MOCK_DURATION_S", "14"))

FAMILIES = [
    ("retain", "Keep the current portfolio"),
    ("risk_target", "Minimum-CVaR at the client's loss limit"),
    ("diversify", "Risk parity across sleeves"),
    ("diversify", "Equal risk contribution"),
    ("benchmark", "60/40"),
    ("benchmark", "Target-date glide"),
    ("benchmark", "Equal weight"),
    ("glide", "Age-based glide path"),
    ("tax_aware", "TIPS floor for the income need"),
    ("staged", "Half this year, half next"),
    ("staged", "Fill the bracket each year"),
    ("goal_driven", "Goals-based dynamic programme"),
]

# A plausible sleeve mix per family, so the dashboard has something real to
# compare. Synthetic like everything else the mock returns.
MIX = {
    "retain":      (0.58, 0.24, 0.06, 0.12, 0.00),
    "risk_target": (0.46, 0.40, 0.08, 0.06, 0.00),
    "diversify":   (0.52, 0.33, 0.07, 0.05, 0.03),
    "benchmark":   (0.60, 0.40, 0.00, 0.00, 0.00),
    "glide":       (0.44, 0.46, 0.10, 0.00, 0.00),
    "tax_aware":   (0.38, 0.50, 0.12, 0.00, 0.00),
    "staged":      (0.55, 0.30, 0.09, 0.06, 0.00),
    "goal_driven": (0.50, 0.36, 0.14, 0.00, 0.00),
    "other":       (0.56, 0.30, 0.08, 0.06, 0.00),
}

STAGES = (
    ("intake", 0.04), ("market_data", 0.14), ("risk_grid", 0.05),
    ("strategies", 0.50), ("finisher", 0.08), ("build_portfolios", 0.14),
    ("validate", 0.05),
)


class MockOptimiser:
    def capabilities(self) -> Capabilities:
        return Capabilities(
            name="mock",
            version="0.2.0",   # bumped: candidates now carry `allocation`, so cached
                               # runs from 0.1.0 must not be served for them
            healthy=True,
            supports_progress=False,   # exactly like optengine
            supports_cancel=True,
            typical_seconds=int(DURATION_S),
            max_seconds=int(DURATION_S * 4),
            stage_model=STAGES,
        )

    def start(self, req: Request, workdir: Path) -> Handle:
        workdir.mkdir(parents=True, exist_ok=True)
        # A deterministic seed from the run id: the same inputs give the same
        # numbers, which is what makes a cached replay honest.
        seed = int(req.run_id[-8:], 16) if req.run_id[-8:].isalnum() else 0
        (workdir / "mock.json").write_text(
            json.dumps({"t0": time.time(), "seed": seed, "proposals": len(req.proposals)}),
            encoding="utf-8",
        )
        return Handle(adapter="mock", run_id=req.run_id, workdir=str(workdir),
                      state={"t0": time.time(), "seed": seed,
                             "proposals": len(req.proposals)})

    def _elapsed(self, handle: Handle) -> float:
        return time.time() - float(handle.state["t0"])

    def poll(self, handle: Handle) -> Progress:
        if (Path(handle.workdir) / "cancelled").exists():
            return Progress("cancelled", "cancelled", 0, len(STAGES), False)
        done = self._elapsed(handle) >= DURATION_S
        # The core owns the stage estimate; the adapter only says running/done.
        return Progress("done" if done else "running", "", 0, len(STAGES), True)

    def cancel(self, handle: Handle) -> None:
        (Path(handle.workdir) / "cancelled").touch()

    def collect(self, handle: Handle) -> Result:
        rng = random.Random(handle.state["seed"])
        n_proposals = int(handle.state.get("proposals") or 0)

        candidates: list[Candidate] = []
        base_success = rng.uniform(0.62, 0.74)

        for i, (family, label) in enumerate(FAMILIES):
            retain = family == "retain"
            p = base_success if retain else base_success + rng.uniform(-0.05, 0.16)
            p = max(0.0, min(0.99, p))
            cost = 0 if retain else rng.uniform(900, 14000)
            feasible = retain or rng.random() > 0.12
            candidates.append(Candidate(
                id=f"C{i:02d}",
                family=family,
                label=label,
                feasible=feasible,
                risk_rule="pass" if (retain or rng.random() > 0.2) else "fail",
                cost_to_switch=Quantity(f"{cost:.2f}", basis="usd_nominal", tier=3),
                net_benefit=(Quantity.unknown("metric.horizon_undefined")
                             if retain else Quantity(f"{(p - base_success) * 400000:.2f}",
                                                     basis="usd_nominal", tier=6)),
                p_success=f"{p:.4f}",
                delta_pts=f"{(p - base_success) * 100:.2f}",
                volatility=f"{rng.uniform(0.07, 0.17):.4f}",
                is_chosen=False,
                allocation=_mix(family, rng),
            ))

        if n_proposals:
            # The advisor's own proposal, priced alongside the engine's ideas.
            p = base_success + rng.uniform(-0.03, 0.10)
            candidates.append(Candidate(
                id="PI00", family="other", label="Advisor proposal", feasible=True,
                risk_rule="pass",
                cost_to_switch=Quantity(f"{rng.uniform(1200, 9000):.2f}",
                                        basis="usd_nominal", tier=3),
                net_benefit=Quantity(f"{(p - base_success) * 400000:.2f}",
                                     basis="usd_nominal", tier=6),
                p_success=f"{p:.4f}", delta_pts=f"{(p - base_success) * 100:.2f}",
                volatility=f"{rng.uniform(0.07, 0.17):.4f}", is_proposal=True,
                allocation=_mix("other", rng),
            ))

        ok = [c for c in candidates if c.feasible and c.risk_rule == "pass"]
        best = max(ok, key=lambda c: float(c.p_success or 0)) if ok else None
        chosen = best.id if best else "C00"
        candidates = [
            Candidate(**{**c.__dict__, "is_chosen": c.id == chosen}) for c in candidates
        ]

        gain = float(best.delta_pts) if best else 0.0
        verdict = "retain" if gain < 1.0 else ("partial" if gain < 4.0 else "full")

        return Result(
            status="ok",
            candidates=candidates,
            chosen_id=chosen,
            verdict=verdict,
            reasons=[Reason("engine.mock", {"note": "synthetic numbers, no engine ran"})],
            # Read back from capabilities so the manifest can never report a
            # different version from the one the cache key was built with.
            engine_version=f"mock-{self.capabilities().version}",
            data_version="mock-data-0",
        )


def build(_config) -> ports.Optimiser:
    return MockOptimiser()
