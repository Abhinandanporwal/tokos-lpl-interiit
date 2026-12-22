"""Tax-engine AUDIT hook (D92, user 14 Nov: "audit only now").

An audit REPLAYS what the engine decided on another tax model and REPORTS the difference. It never changes the plan, the cost or the status: decisions stay on this engine's own model
(the tax engine of record is federal-only, FIFO-only and provisional, D76). Plug a provider in with `Config(tax_audit=provider)`; the result then carries `out["tax_audit"]`.

A provider is any object with   audit(events, persona, post_record, ours) -> dict
    events       `transition_events` (the tax engine's event vocabulary, audit only, unverified draft)
    persona      the persona record
    post_record  the post-transition CI record (or None)
    ours         {"total_one_off_tax": float, "by_category": {...}, "moves_tax": float}   (this engine's own numbers)
and returns {"provider_total_tax": float (or None), "notes": [...],...}. This module adds `difference` and a status.

STATUS (14 Nov, after the user supplied the data bundle, branch tax_person3 of the team repo): the interface is built and tested with a FAKE provider only. The REPLAY adapter for the tax engine
(`transition_events` -> its ledger -> `calculate_annual_federal_v1`) is NOT built, because (1) the engine takes Persona 0.5.0 and our personas are 0.6.0, (2) it picks lots FIFO and refuses a lot
selection, so a replay of our lot choices would differ by design, (3) its household facts (coverage, wash status, deduction, NIIT bases...) are caller attestations that this engine cannot make for the
user, and (4) it needs Python 3.11 (it imported and ran here on 3.10, untested beyond that). What WAS done instead, and is stronger evidence of the tax LEVEL: two differential tools that feed the SAME
incomes and events to both tax models and compare the marginal tax, `tools/audit_federal_vs_tax_engine.py` (3,600 scenarios: federal tax equal to the cent on all of them after one fix) and
`tools/audit_state_vs_tax_engine.py` (state tax: equal within $1 on 960 of 1,152 rows, ours about 1.2% low in total). Expected differences in a replay: non-FIFO lot choice, state tax, Form 8606 line 9.
"""


class TaxEngineV1Audit:
    """placeholder for the events-replay adapter: NOT implemented (see the module docstring for why); the differential tools in tools/ are what was built"""

    def audit(self, events, persona, post_record, ours):
        raise NotImplementedError("the tax-engine events-replay adapter is not built (Persona 0.5.0 vs 0.6.0, FIFO-only, caller attestations); use tools/audit_federal_vs_tax_engine.py; see docs/01 D104")


def run_audit(provider, events, persona, post_record, ours):
    """-> the audit block of the result. Never raises, never alters the plan."""
    try:
        r = dict(provider.audit(events, persona, post_record, ours))
    except NotImplementedError as e:
        return {"status": "not_available", "reason": str(e), "decision_unchanged": True}
    except Exception as e:                                         # an audit must never break a price
        return {"status": "audit_error", "reason": "%s: %s" % (type(e).__name__, str(e)[:160]), "decision_unchanged": True}
    pt = r.get("provider_total_tax")
    r.update(status="ok" if pt is not None else "incomplete", our_total_tax=ours["total_one_off_tax"], decision_unchanged=True,
             difference=None if pt is None else round(pt - ours["total_one_off_tax"], 2))
    return r
