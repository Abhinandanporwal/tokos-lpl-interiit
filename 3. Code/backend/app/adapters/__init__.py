"""Engine selection, by name, at startup.

The product is the team's end-to-end pipeline, and as of 4 December 2026 it is
the only thing this server will run: `integrated` (this server's own shortlist)
and `comparison` (its own three-seed fold) are no longer selectable. Half the
pipeline behind one port and this server's own rule behind the other was never
a product anybody shipped, and leaving the alternative reachable by an
environment variable meant a deployment could quietly deliver it.

What that does NOT mean is that those two modules are gone. `e2e.py` is built
on both of them -- it imports `_to_set` from `comparison` and `_to_result` from
`integrated` to turn the pipeline's document into this server's artifacts, and
its two stages run out of the integrated optimiser's root and the comparison
engine's root. They are the shared translation layer, not a rival backend.
Only the registry entries are gone.

`mock` stays, deliberately: it is how the frontend is worked on with no engine
installed, and /v1/health reports it loudly so nobody mistakes a placeholder
for a result. `yourpackage.module:YourClass` still resolves, so a replacement
engine can still be plugged in without editing this file.
"""

from __future__ import annotations

import importlib

from .. import ports

BUILTIN = {
    # The team's end-to-end pipeline, stage A.
    "e2e": "app.adapters.e2e:build",
    "mock": "app.adapters.mock:build",
}

# The projection stage is a second, independent engine: either can be swapped
# without the other, so it gets its own registry and its own env var.
BUILTIN_PROJECTOR = {
    "retirement": "app.adapters.retirement:build",
}

# The last stage: chooses between candidates and says how sure it is.
BUILTIN_DECIDER = {
    # Selection, the three arms and `stable_decision`, from the vendored
    # pipeline. See app/adapters/e2e.py.
    "e2e": "app.adapters.e2e:build_decider",
}


def load_optimiser(spec: str, config) -> ports.Optimiser:
    target = BUILTIN.get(spec, spec)
    module, _, attr = target.partition(":")
    factory = getattr(importlib.import_module(module), attr or "build")
    engine = factory(config)
    if not isinstance(engine, ports.Optimiser):
        raise RuntimeError(f"{target} does not satisfy the Optimiser port")
    return engine


def load_projector(spec: str, config) -> ports.Projector:
    target = BUILTIN_PROJECTOR.get(spec, spec)
    module, _, attr = target.partition(":")
    factory = getattr(importlib.import_module(module), attr or "build")
    engine = factory(config)
    if not isinstance(engine, ports.Projector):
        raise RuntimeError(f"{target} does not satisfy the Projector port")
    return engine


def load_decider(spec: str, config) -> ports.Decider:
    target = BUILTIN_DECIDER.get(spec, spec)
    module, _, attr = target.partition(":")
    factory = getattr(importlib.import_module(module), attr or "build")
    engine = factory(config)
    if not isinstance(engine, ports.Decider):
        raise RuntimeError(f"{target} does not satisfy the Decider port")
    return engine
