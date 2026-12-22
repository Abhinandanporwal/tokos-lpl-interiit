"""optengine: the Optimization Engine of the LPL Advisor Transition case (Step 4).

Persona JSON (schema 0.9.0) + current investment JSON (CI schema 0.1.0) -> proposed investments (PIs) per strategy, in the
CI schema, with trade lists, costs, pre-simulation metrics and provenance. No simulation, no ranking, no winner.
Every client, persona, account and lot it is run on is synthetic. Spec: docs/ARCHITECTURE_OPTENGINE_2026-11-15.md.
"""
__version__ = "1.1.0"   #: the FINAL data packages, all six build phases (PROMPT section 6) passed

from .engine import Engine, NotBuiltError, run_strategy  # noqa: E402
from .strategies import list_strategies  # noqa: E402

__all__ = ["Engine", "NotBuiltError", "run_strategy", "list_strategies", "__version__"]
