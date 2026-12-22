"""The engine's input policy, applied to a run's inputs once, at intake.

WHAT THE POLICY IS
Spot bitcoin, ether, USDT, physical gold and the gold price series are not
investable wealth on this platform. From `LPL_ENGINES_main_7c06241` (4 Dec
2026) the optimiser no longer refuses a client who holds them -- it SETS THEM
ASIDE: they leave the CI, an account that held only those leaves the CI too,
and the dollars move out of the persona's investable wealth into
`other_assets`. The client keeps them; nothing is modelled, sold or taxed.
ETFs on gold, silver or bitcoin (GLD, IAU, IBIT, FBTC ...) are funds the
platform holds, so they stay investable and are untouched.

WHY THIS FILE EXISTS
`solve_client` applies the policy to the persona and the CI by itself, so the
optimiser lane needed nothing from us. It does NOT apply it to an advisor's
proposal: `input_policy.set_aside_pi` is written for exactly that and the
engine never calls it, because the record belongs to the caller. We are the
caller.

Left alone, that split is a silent wrong answer rather than a crash: the
optimiser would build candidates on a trimmed portfolio while the decision,
projection and back-test stages compared them against the untrimmed one, and
the advisor's proposal would still carry a BTC position the engine has no
model for. The numbers would all render.

So the policy is applied ONCE, here, to all three inputs before the run
starts, and every lane downstream reads the trimmed files. `solve_client`
applying it again is a no-op -- the engine's own functions are idempotent, and
by then there is nothing left to set aside.

NOT REIMPLEMENTED
The rules themselves are the engine team's, so this loads THEIR module from
`SLOW_ENGINE_ROOT` rather than copying the ticker list. `input_policy.py`
imports nothing but `copy`, so it loads cleanly under this server's 3.12 even
though the engine runs on 3.13. If the configured engine predates the policy
the module is absent, and then this is a pass-through: an older engine refuses
spot holdings at the door, which is the behaviour that matches it.
"""

from __future__ import annotations

import importlib.util
from typing import Any

from .. import config

_MODULE: Any = None
_LOADED = False


def _engine() -> Any:
    """The engine's own `pipeline/input_policy.py`, or None if it has none."""
    global _MODULE, _LOADED
    if _LOADED:
        return _MODULE
    _LOADED = True
    path = config.SLOW_ENGINE_ROOT / "pipeline" / "input_policy.py"
    if not path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("lpl_input_policy", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)          # pure stdlib: no engine imports
    except Exception:                          # a build we cannot read is a
        return None                            # build whose policy we skip
    if not all(hasattr(mod, n) for n in ("set_aside", "set_aside_pi")):
        return None
    _MODULE = mod
    return mod


def available() -> bool:
    return _engine() is not None


def _record_of(entry: Any) -> dict | None:
    """WEB-16 put the label outside the record; older runs have it inside."""
    if isinstance(entry, dict) and "record" in entry:
        rec = entry.get("record")
        return rec if isinstance(rec, dict) else None
    return entry if isinstance(entry, dict) else None


def apply(persona: dict, ci: dict, proposals: list) -> tuple[dict, dict, list, dict]:
    """-> (persona, ci, proposals, report), all copies, inputs never changed.

    `report` is written to the run folder and carried in `state.json` so the
    run can SAY what was set aside. It is {} when nothing was, and when the
    engine has no policy -- an empty report means "no dollars moved", which is
    true either way.
    """
    mod = _engine()
    if mod is None:
        return persona, ci, proposals, {}

    new_persona, new_ci, rep = mod.set_aside(persona, ci)
    if not rep.get("items"):
        # Nothing to set aside. Return the ORIGINALS rather than the engine's
        # deep copies, so a client with no spot assets writes byte-identical
        # input files and existing runs stay cache-comparable.
        return persona, ci, proposals, {}

    out: list = []
    pi_reports: list[dict] = []
    for i, entry in enumerate(proposals or []):
        rec = _record_of(entry)
        if rec is None:
            out.append(entry)
            continue
        new_rec, pi_rep = mod.set_aside_pi(rec, ci, new_ci)
        if isinstance(entry, dict) and "record" in entry:
            out.append({**entry, "record": new_rec})
        else:
            out.append(new_rec)
        if pi_rep.get("items") or pi_rep.get("accounts_dropped") or pi_rep.get("accounts_scaled"):
            label = entry.get("label") if isinstance(entry, dict) else None
            pi_reports.append({"index": i, "label": label, **pi_rep})

    report = {
        "set_aside_usd": rep["set_aside_usd"],
        "items": rep["items"],
        "rule": rep["rule"],
        "engine_root": str(config.SLOW_ENGINE_ROOT),
    }
    if pi_reports:
        report["proposals"] = pi_reports
    return new_persona, new_ci, out, report
