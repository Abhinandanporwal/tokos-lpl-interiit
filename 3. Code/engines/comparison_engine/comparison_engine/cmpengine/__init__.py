"""Comparison engine: CI vs advisor PI vs optimiser PI (vs any other PI), end to end.

    from cmpengine import compare_client
    out = compare_client(persona, ci, [{"label": "Advisor PI", "weights": {...}}, {"label": "Optimiser PI", "record": pi_record}],
                         settings={"mode": "persona", "paths": 100})
    out["decision"]        # the recommendation, its reasons, its confidence
    out["candidates"]      # every metric of every candidate, by engine
    from cmpengine.report_html import render; html = render(out)

Design: docs/DECISION_DESIGN.md. Metrics: docs/METRICS.md.
"""
ENGINE_VERSION = "comparison-engine 1.8.4 (3 Dec 2026): dominance only (no weights), paired median wealth after the tax owed on IRA money (floored at zero, the project owner's decision of 1 Dec); ONE meaning of running out (the first year with unpaid spending: the curve criterion, the lifetime chance and every output; the empty-account measures are gone); payback age and break-even curve for every proposal, paired by path; the retirement engine inside (the agreed output list, shared code; its embedded tax engine byte for byte the tax engine); rebalancing by the shared rule SR-2 in both engines (a 3-point band on asset groups looked at every 6 months, adopted with its loss stop); the interim-value check of an indexed annuity; any number of advisor PIs, each priced through the transition gateway as a RECORD that keeps the record's own placement; the back-test, the transition engine and the tax engine inside, synthetic package"
from .pipeline import compare_client, DEFAULTS  # noqa: E402,F401
