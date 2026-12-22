"""Bridge to the transition engine (shared code, ARCHITECTURE section 8). Imported, never copied or edited:
CI intake check, persona / tax-profile resolution, tax model (federal + team state parameters), cost book.
The two folders ship together: LPL/transition_engine and LPL/backtest_engine."""
import os
import sys

TE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "transition_engine"))
_src = os.path.join(TE_ROOT, "src")
if _src not in sys.path:
    sys.path.insert(0, _src)

from transition import gateway, intake, taxmodel  # noqa: E402
from transition.costs import CostBook  # noqa: E402

_CACHE = {}


def tax_params():
    if "tp" not in _CACHE:
        _CACHE["tp"] = taxmodel.TaxParams()
    return _CACHE["tp"]


def cost_book():
    if "cb" not in _CACHE:
        _CACHE["cb"] = CostBook()
    return _CACHE["cb"]


def resolve_household(ci, persona=None, tax_profile=None):
    """-> (persona_dict, source, warnings, error). Same rules as the gateway: a persona record, a tax profile, or the reference
    persona matched by the CI's persona_id. Nothing about the client is assumed."""
    warnings = []
    req = {}
    if persona is not None:
        req["persona"] = persona
    if tax_profile is not None:
        req["tax_profile"] = tax_profile
    p, err, src = gateway._resolve_persona(req, ci, warnings)
    return p, src, warnings, err


def validate_ci(ci, persona):
    return intake.validate_ci(ci, persona)


def baseline(persona):
    return taxmodel.baseline_from_persona(tax_params(), persona)
