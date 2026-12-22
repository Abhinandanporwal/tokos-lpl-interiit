"""Test inputs from the OPTIMISATION TEAM'S generator (generator_v2): persona (0.6.0), CI (0.1.0) and 1-20 PIs, all drawn from the team's  data, nothing hand-written here.

Why: the engine must be exercised on cases nobody typed by hand and on a much wider range than my own `gen.py`; an exhaustive run over every combination is not feasible, so the
checks are INVARIANTS over seeded draws (see test_generated.py) and the cases can be reproduced from (seed, answers).

Setup once:  python tools/setup_generator.py      (extracts ~21 MB of the team's data into external/Strategy, which is git-ignored)
Use:         case = make(seed, answers={...})  ->  {"persona", "ci", "pis": [{"pi", "actions", "stress"}], "seed", "answers"}
             base_weights(prep, pi_record) -> the PI as weights over the accounts that are IN the engine's base (see its docstring)
Generated cases are cached as JSON under results/generated/ (git-ignored), so a seed is generated once.
"""
import hashlib
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
GEN_DIR = os.path.join(ENGINE, "external", "Strategy", "generator")
CACHE = os.path.join(ENGINE, "results", "generated")

_MOD = {}


FILES = {"2.0": "generator.py", "2.1": "generator_V2_1.py"}


def version():
    """which generator: env LPL_GEN_VERSION, '2.0' (default, keeps the existing tests reproducible) or '2.1' (the optimiser team's: CI defects and PI styles, 14 Nov)"""
    v = os.environ.get("LPL_GEN_VERSION", "2.0")
    if v not in FILES:
        raise ValueError("LPL_GEN_VERSION must be one of %s" % sorted(FILES))
    return v


def available(v=None):
    return os.path.exists(os.path.join(GEN_DIR, FILES[v or version()]))


def _module():
    v = version()
    if ("m", v) not in _MOD:
        if not available(v):
            raise RuntimeError("generator %s not set up: run `python tools/setup_generator.py`" % v)
        spec = importlib.util.spec_from_file_location("lpl_generator_" + v.replace(".", "_"), os.path.join(GEN_DIR, FILES[v]))
        m = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = m
        spec.loader.exec_module(m)
        _MOD[("m", v)] = m
    return _MOD[("m", v)]


def _ref():
    v = version()
    if ("ref", v) not in _MOD:
        _MOD[("ref", v)] = _module().load_reference()
    return _MOD[("ref", v)]


def make(seed, n_pi=3, stress=True, answers=None, cache=True):
    """one generated case; deterministic in (seed, n_pi, stress, answers)"""
    answers = dict(answers or {})
    key_in = [seed, n_pi, stress, answers] + ([] if version() == "2.0" else ["v" + version()])      # a v2.0 key is unchanged
    key = hashlib.sha1(json.dumps(key_in, sort_keys=True).encode()).hexdigest()[:12]
    path = os.path.join(CACHE, "g_%d_%s.json" % (seed, key))
    if cache and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return _final_schema(json.load(f))
    m = _module()
    ans = dict(answers, n_pi=n_pi, stress="yes" if stress else "no", n_stress=1)
    out = m.generate(ans, seed, _ref())
    case = m.to_py({"persona": out["persona"], "ci": out["ci"], "seed": seed, "answers": answers,
                    "pis": [{"pi": pi, "actions": doc, "stress": (doc or {}).get("stress_type")} for pi, doc in out["pis"]],
                    "validation_problems": m.n_problems(out["validation"])})
    if cache:
        os.makedirs(CACHE, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(case, f)
    return _final_schema(case)


def _final_schema(case):
    """the optimiser team's generator writes CIs for the EARLIER schema: add the fields the final schema requires as legal nulls (legacy_ci.upgrade_ci changes no value). Idempotent."""
    from transition.legacy_ci import upgrade_ci
    case["ci"] = upgrade_ci(case["ci"])
    for p in case.get("pis", []):
        if isinstance(p, dict) and isinstance(p.get("pi"), dict) and "accounts" in p["pi"]:
            p["pi"] = upgrade_ci(p["pi"])
    return case


def base_weights(prep, pi_record):
    """the generated PI (a per-account portfolio) as the WEIGHTS the engine takes: the holdings of the accounts that are in the engine's weight base, annuity holdings left out
    (they are moves, not weights), a bank deposit as CASH. A generated PI that trades INSIDE an employer plan the engine keeps out of the base (no rollover move) contributes nothing
    for that plan: the engine is asked for the portfolio of the money it can actually move. Returns {"weights": {...}} or None when the PI holds nothing in the base."""
    from transition.pireader import weights_from_record                    # the one reader of a PI record (src/transition/pireader.py)
    return weights_from_record(prep, prep.ci, pi_record)[0]
