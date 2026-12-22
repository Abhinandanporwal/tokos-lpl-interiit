""" (30 Nov 2026): the ages the longevity gate checks, from the shared horizon rule (the lead's decision of 29 Nov 2026): 80, 90 and the last age (the later of 100 and the client's mortality horizon).
Without the package: 80, 90 and 95 as the final stack of  used (the end age stays 95 there). The gate itself (gates.py) is unchanged and generic: it checks the ages it is given."""
import horizon_rule as hr
import synth_link


def gate_ages(persona):
    try:
        H = hr.horizon(synth_link.synth(), persona)
    except Exception:
        H = None
    return hr.gate_ages(H) if H is not None else [80, 90, 95]
