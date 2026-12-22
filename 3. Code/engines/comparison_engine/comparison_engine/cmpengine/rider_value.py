""" (1 Dec 2026), item C3 of the engine update plan: the value of an INCOME RIDER (a guaranteed lifetime withdrawal benefit) that a proposal gives up, shown NEXT TO the cost of the move, never inside it.

Before  this number existed only in the transition engine's answer for a weight-based proposal and was never shown; a proposal that arrives as a RECORD (the optimiser's PIs, the advisor's PI) carried no such number at all,
although those are the proposals most likely to surrender a variable annuity. Now every candidate has `value_given_up`, computed one way for all of them:

for each annuity holding of the CURRENT portfolio that carries a rider (a stated rider fee or a stated benefit base) and that is absent from the proposal's record, or smaller in it, the synthetic annuity package values the rider
(`complete_contract(...)["rider"]`: the forfeited value with a low and a high figure, and the yearly income it would have paid); a partly surrendered holding gives up that share. Labelled synthetic.
A contract exchanged (1035) into a new contract loses its rider too: the old holding id is gone from the record, so it is counted. Without the package nothing is computed (an empty list)."""
from __future__ import annotations

from . import synth_link

ANNUITY = ("variable_annuity", "indexed_annuity", "fixed_annuity", "income_annuity")


def _has_rider(acct: dict, h: dict) -> bool:
    an = (acct.get("account_facts") or {}).get("annuity") or {}
    ch = an.get("annual_charges") or {}
    return bool((an.get("income_rider_value") or 0) > 0 or (isinstance(ch.get("rider"), (int, float)) and ch["rider"] > 0))


def given_up(persona: dict, ci: dict, rec: dict | None) -> list[dict]:
    """-> [{holding_id, what, value, low, high, annual_income, share_given_up, source, label}] for one proposal record (empty without the package or without riders)"""
    if rec is None or not synth_link.available():
        return []
    left = {}
    for a in rec.get("accounts", []):
        for h in a.get("holdings", []):
            left[h["holding_id"]] = float(h.get("market_value") or 0.0)
    out = []
    for a in ci.get("accounts", []):
        for h in a.get("holdings", []):
            if h.get("product_type") not in ANNUITY or not _has_rider(a, h):
                continue
            before = float(h.get("market_value") or 0.0)
            kept = left.get(h["holding_id"], 0.0)
            share = 1.0 if before <= 0 else max(0.0, min(1.0, 1.0 - kept / before))
            if share < 0.01:
                continue
            try:
                rd = synth_link.complete(a, h, ci["valuation_date"], persona, "base").get("rider")
            except Exception:                                                   # a contract the package cannot read: nothing is invented
                rd = None
            if not rd:
                continue
            f = lambda k: (float(rd[k]) * share) if rd.get(k) is not None else None      # noqa: E731
            out.append({"holding_id": h["holding_id"], "what": "income rider / guaranteed lifetime withdrawal benefit", "value": f("forfeit"), "low": f("forfeit_low"), "high": f("forfeit_high"),
                        "annual_income": f("annual_income"), "share_given_up": round(share, 4), "source": "synthetic GLWB family table", "label": synth_link.LABEL})
    return out


def total(c: dict) -> float | None:
    """the base figure of a candidate (None when it gives up nothing)"""
    xs = [g.get("value") for g in (c.get("value_given_up") or []) if g.get("value") is not None]
    return float(sum(xs)) if xs else None
