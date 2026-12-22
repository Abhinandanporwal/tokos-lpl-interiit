"""Plain-language reasons for the decision.: the dominance decider is the only decider, so its own words are the narrative
(dominance.narrative: a headline, why, what the client gives up, what to watch; built only from numbers in the result)."""
from __future__ import annotations


def build(out: dict) -> dict:
    from . import dominance as _dom
    return _dom.narrative(out)
