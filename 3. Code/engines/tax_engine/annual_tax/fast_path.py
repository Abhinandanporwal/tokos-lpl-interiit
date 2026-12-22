"""OPTIONAL FAST PATH (added 17 Nov 2026 in the integrated project; OFF by default; see _update_log/FAST_PATH.md).

`AnnualTaxEngine.calculate` and the persona + CI bridge repeat work that depends only on the persona and the CI, never on the events or the year: three schema reads and meta-checks, the persona and CI
validation, the realised-event state, the persona income assembly, and a linear scan of every rule row per lookup. `enable` replaces exactly those functions, in this process, with memoised wrappers that call
the ORIGINAL functions on a miss. The cache key is a hash of the full persona and CI JSON (plus the policy target year), a hit returns a deep copy, and the rule-row lookup caches the filtered list of the
same row objects the original returns, and only while the rows list is unchanged. No rule, tax figure or refusal is changed: tests/test_fast_path_equivalence.py compares the full JSON output with and without it.
Turn it on with `AnnualTaxEngine(fast_path=True)` or the environment variable ANNUAL_TAX_FAST=1. Do not turn it on in code that edits the rule rows or the schemas while the process runs.
"""
from __future__ import annotations

import copy
import functools
import hashlib
import json

_STATE = {"on": False, "orig": {}, "hits": 0, "misses": 0, "cache": {}, "find_cache": {}}


def _key(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str, separators=(",", ":")).encode("utf-8")).hexdigest()


def enable() -> None:
    if _STATE["on"]:
        return
    from . import federal, inputs, new_ci, policy as policy_mod, realizations
    orig = {"inputs.load_contract": inputs.load_contract, "new_ci.load_contract": new_ci.load_contract, "inputs.validate": inputs.validate,
            "realizations.determine": realizations.determine, "federal.assemble_income": federal.assemble_income}
    PolicyCls = next(c for c in vars(policy_mod).values() if isinstance(c, type) and "find" in vars(c) and c.__module__ == policy_mod.__name__)
    orig["Policy.find"] = (PolicyCls, vars(PolicyCls)["find"])
    _STATE["orig"] = orig
    cached_contract = functools.lru_cache(maxsize=None)(orig["inputs.load_contract"])
    inputs.load_contract = cached_contract
    new_ci.load_contract = cached_contract
    cache, find_cache, plain_find = _STATE["cache"], _STATE["find_cache"], orig["Policy.find"][1]

    def memo(name, make_key):
        fn = orig[name]

        def wrapper(*a, **k):
            key = make_key(*a, **k)
            if key in cache:
                _STATE["hits"] += 1
                return copy.deepcopy(cache[key])
            _STATE["misses"] += 1
            out = fn(*a, **k)
            cache[key] = copy.deepcopy(out)
            return out
        return wrapper

    def find(self, **filters):
        # The engine scans every rule row per call and says "do not cache mutable rows". A cached list is reused only while the rows list is the same object with the same length and every cached row
        # still matches the filters; otherwise the engine's own scan runs. Not detected: editing a NON-matching row in place so that it starts to match (do not enable the fast path in code that does that).
        try:
            key = (id(self), tuple(sorted(filters.items())))
            hash(key)
        except TypeError:
            return plain_find(self, **filters)
        rows = self.rows
        hit = find_cache.get(key)
        if hit is not None and hit[0] is rows and hit[1] == len(rows) and all(r.get(k) == v for r in hit[2] for k, v in filters.items()):
            return list(hit[2])
        out = list(plain_find(self, **filters))
        find_cache[key] = (rows, len(rows), out)
        return list(out)

    PolicyCls.find = find
    inputs.validate = memo("inputs.validate", lambda persona, portfolio, policy: _key("validate", persona, portfolio, getattr(policy, "target_year", None)))
    # keys hold EVERYTHING the function reads from ctx: determine reads ctx.validation; assemble_income reads ctx.validation AND ctx.realizations (tests inject events there)
    realizations.determine = memo("realizations.determine", lambda ctx: _key("realizations", ctx.persona, ctx.portfolio, repr(ctx.validation)))
    federal.assemble_income = memo("federal.assemble_income", lambda ctx: _key("income", ctx.persona, ctx.portfolio, repr(ctx.validation), repr(ctx.realizations)))
    _STATE["on"] = True


def disable() -> None:
    if not _STATE["on"]:
        return
    from . import federal, inputs, new_ci, realizations
    o = _STATE["orig"]
    o["Policy.find"][0].find = o["Policy.find"][1]
    inputs.load_contract, new_ci.load_contract = o["inputs.load_contract"], o["new_ci.load_contract"]
    inputs.validate, realizations.determine, federal.assemble_income = o["inputs.validate"], o["realizations.determine"], o["federal.assemble_income"]
    _STATE["cache"].clear(); _STATE["find_cache"].clear()
    _STATE.update(on=False, hits=0, misses=0)


def stats() -> dict:
    return {"on": _STATE["on"], "hits": _STATE["hits"], "misses": _STATE["misses"], "entries": len(_STATE["cache"])}
