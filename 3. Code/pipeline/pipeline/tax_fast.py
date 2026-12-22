"""FAST persona + CI -> tax facts (D-015): thin wrapper over the tax engine's own OPT-IN `annual_tax/fast_path.py` (one implementation, no copy to drift).

    import tax_fast; tax_fast.install(engine_root)        # once per process; the engine's own code runs, only persona/CI-only work is memoised
    tax_fast.run(engine, persona, ci, events, run_context, attestations)   # = run_persona_ci
Verified: identical JSON with and without it (tests/test_fast_path_equivalence.py in the tax engine; pipeline/test_tax_fast.py on 100 clients x 3 scenarios), engine suite with it on: see DECISIONS D-015.
"""
import os
import sys


def install(engine_root=None):
    if engine_root:
        root = os.path.abspath(engine_root)
        if root not in sys.path:
            sys.path.insert(0, root)
        os.chdir(root)
    from annual_tax import fast_path
    fast_path.enable()


def uninstall():
    from annual_tax import fast_path
    fast_path.disable()


def stats():
    from annual_tax import fast_path
    return fast_path.stats()


def run(engine, persona, ci, events, run_context, attestations):
    from annual_tax.persona_ci_bridge import run_persona_ci
    return run_persona_ci(persona, ci, events, run_context, attestations, engine)
