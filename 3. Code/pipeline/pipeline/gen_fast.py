"""Opt-in use of the path generator  speed options (workers, per-client cache, stored bank) by the callers of the projection engine (option 3, 20 Nov 2026).

The retirement engine reads a MONTHLY scenario set as lists of dicts (class_return[path][month][class], inflation[path][month]); the fast generator options only exist for output="arrays" (numpy).  So a caller that wants
them gets the arrays and turns them into the engine's own list format with `arrays_to_lists` (the same layout `generate_monthly` returns by default).  Default = OFF: `scenario_set(..., fast=False)` is exactly the call
the callers made before (`generate_for_portfolio(...)["scenario_set"]`).

What to expect (measured numbers: docs/PATH_GENERATOR_V3_CHANGES.md section 3 in retirement_engine_V4, and the Param job of 20 Nov in the review log): `workers` only helps when ONE request is made on a node with spare cores
(a request of at least 200 paths; the generator makes chunks of at least 100 paths); `cache=True` only helps when the same client's paths are asked for again (same months, paths, seed); `bank` only serves seed 1 default-model requests
that its folder was built for.  A campaign that runs one task per core with a different seed per chunk gets none of the three: leave them off there."""
from __future__ import annotations


def arrays_to_lists(scen):
    """An array set (class_return paths x months x classes, inflation ONE vector, `classes`) -> the engine's monthly lists-of-dicts set, key for key what generate_monthly returns without as_arrays.
    Values are the array values as Python floats (the arrays differ from the list generator's by at most 1e-14: tests/test_speed_paths.py, to 14 places).  The input (possibly a read-only cached view) is not changed."""
    cr, classes = scen["class_return"], list(scen["classes"])
    infl = [float(v) for v in scen["inflation"]]
    out = {k: v for k, v in scen.items() if k != "classes"}
    out["class_return"] = [[dict(zip(classes, row)) for row in path] for path in cr.tolist()]
    out["inflation"] = [list(infl) for _ in range(len(cr))]
    out["notes"] = list(scen["notes"])
    out["settings"] = dict(scen["settings"])
    out["income_yield"] = dict(scen["income_yield"])
    out["first_month"] = None if scen["first_month"] is None else dict(scen["first_month"])
    return out


def scenario_set(G, ci, persona, last_age, paths, seed, fast=False, workers=1, cache=False, bank=None):
    """The monthly scenario set for the engine.  fast=False: the original call.  fast=True: the  array generator with the given workers / cache / bank, converted to the engine's list format.
    G = the engine's `retirement.path_generator` module."""
    if not fast:
        if workers != 1 or cache or bank is not None:
            raise ValueError("workers, cache and bank need fast=True")
        return G.generate_for_portfolio(ci, persona, last_age=last_age, paths=paths, seed=seed)["scenario_set"]
    out = G.generate_for_portfolio(ci, persona, last_age=last_age, paths=paths, seed=seed, output="arrays", workers=workers, cache=cache, bank=bank)["scenario_set"]
    return arrays_to_lists(out)


def add_arguments(ap):
    """The same four flags for every caller (all default off)."""
    ap.add_argument("--gen-fast", action="store_true", help="use the V3 array generator and convert (default: the original list generator)")
    ap.add_argument("--gen-workers", type=int, default=1, help="generator worker processes for ONE request (needs --gen-fast; at least 200 paths to use more than one)")
    ap.add_argument("--gen-cache", action="store_true", help="keep the last two class-path sets of the process (needs --gen-fast)")
    ap.add_argument("--gen-bank", default=None, help="folder of a stored path bank (needs --gen-fast)")


def from_args(a):
    return dict(fast=a.gen_fast, workers=a.gen_workers, cache=a.gen_cache, bank=a.gen_bank)
