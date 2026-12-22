"""Back-test every candidate on the SAME months, with the same fee rule, then compare each PI with the CI.

Same months: the common span every candidate's holdings cover (Backtester.common_span over ALL candidates, not pair by pair),
so a late-starting product in one PI shortens the window for every candidate alike. Same fee: an account whose record states
no advisory fee pays the proposed 1.00% (A01) on EVERY side (back-test B50), so a missing input never tilts the comparison.
"""
from __future__ import annotations

import time

from . import paths

_BT = None


def run_settings(settings: dict, terminal_age_supported: bool = False) -> dict:
    out = {"tax_provider": "v2", "walk_forward": None, "proxy_run": False, "use_proxies": bool(settings.get("use_proxies", False)),
           "rebalance": "shared", "rebalancing": settings.get("rebalancing")}
    if terminal_age_supported:
        out["terminal_age"] = settings.get("last_age")
    return out


def backtester():
    global _BT
    if _BT is None:
        paths.backtest()
        from btengine.api import Backtester
        _BT = Backtester()
    return _BT


def rule_in_words(rebalancing):
    """the shared rebalancing rule both engines use (SR-2 from), in words (the same settings go to the back-test and the projection)"""
    paths.backtest()
    from btengine import shared_rebalance as SR
    return SR.describe(SR.config(rebalancing if rebalancing is not None else "shared"))


def run_all(persona: dict, cands: list[dict], settings: dict) -> dict:
    """-> {"window", "results": {label: result}, "compare": {label: compare vs CI}, "flags", "seconds"}"""
    paths.backtest()
    from btengine.api import PROPOSED_FEE
    from btengine.report import strip_internal
    bt = backtester()
    t0 = time.time()
    from btengine.api import DEFAULTS as BT_DEFAULTS
    st = run_settings(settings, terminal_age_supported="terminal_age" in BT_DEFAULTS)          #: the same rebalancing settings as the projection (run_retirement)
    fee = settings.get("fee_for_unstated", PROPOSED_FEE["base"])
    live = [c for c in cands if c.get("status") == "ok" and c.get("record") is not None]
    flags = []
    span = bt.common_span([(c["record"], persona, None, st) for c in live])
    if span is None:
        flags.append("no common back-test window covers every candidate: each candidate is back-tested on its own months, and the comparison with the CI is refused where the months differ")
    else:
        st["span"] = span
    results, raw, returns = {}, {}, {}
    for c in live:
        r = bt.run(c["record"], persona, None, dict(st, fee_for_unstated=fee))
        raw[c["label"]] = r
        results[c["label"]] = strip_internal(r)
        try:                                             #: the monthly returns (after fees and trade costs) on the common months, for the dominance decider's paired block bootstrap
            returns[c["label"]] = r["_paths"]["full"]["net_fees"].returns if r.get("status") == "ok" else None
        except Exception:  # noqa: BLE001
            returns[c["label"]] = None
    ci_label = cands[0]["label"]
    cmp = {}
    if ci_label in raw and raw[ci_label].get("status") == "ok":
        for c in live[1:]:
            if raw[c["label"]].get("status") == "ok":
                cmp[c["label"]] = strip_internal(bt.compare(raw[ci_label], raw[c["label"]], ("CI", "PI")))
    months = None
    if span:
        months = sum(1 for m in bt.panel.months if span[0] <= m <= span[1])
    return {"window": {"start": span[0], "end": span[1], "months": months} if span else None, "results": results, "compare": cmp,
            "returns": returns, "fee_for_unstated": fee, "settings": st, "flags": flags, "seconds": round(time.time() - t0, 2)}
