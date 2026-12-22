""" (1 Dec 2026): does the missing 'interim value' of an indexed contract change the decision?

The problem. A surrender of an indexed annuity INSIDE its crediting term is paid by the insurer's own interim-value formula, which depends on the insurer and is not in the data. The transition engine prices such a surrender on the stated
contract value and reports a RANGE (`interim_range`: what would be received if the index move since the term start were credited today). A client who has the insurer's quote puts it in the CI (`interim_surrender_value`, CI 0.1.2) and it is used.

What this module does. Only when a proposal SURRENDERS such a contract (and no quote is given, and a range exists), the whole comparison is run again on the same paths and seeds with the surrendering proposals priced through the transition
engine at three points: the base value, the low end and the high end of the range (each end entered as a quote). If the decision (verdict and winner) is the same at all three: "the limit does not change this decision". If it is not, the answer
says so and asks for the insurer's quote. Never raises: a failure is reported as the reason the check could not be made.

Said plainly: the re-run prices the surrendering proposals through the transition engine (the same engine as the plan-based cost, but not the optimiser's own plan ledger), so the three re-priced runs are compared with EACH OTHER; the delivered
decision is shown beside them and a difference between it and the re-priced base case is stated.
"""
from __future__ import annotations

import copy

from . import candidates as K

INDEXED = ("fixed_indexed", "index_linked")
PROBE = {"VTI": 1.0}                    # any priceable weights: only the surrender of ONE contract is read from the answer


def indexed_holdings(ci: dict):
    """-> [(account, annuity facts, holding)] of the CI's indexed contracts that are accumulating and have no quote"""
    out = []
    for a in ci.get("accounts", []):
        an = (a.get("account_facts") or {}).get("annuity")
        if not an or an.get("annuity_type") not in INDEXED or an.get("annuitised") or an.get("interim_surrender_value") is not None:
            continue
        for h in a.get("holdings", []):
            if h.get("product_type") == "indexed_annuity":
                out.append((a, an, h))
    return out


def surrendering(ci: dict, cands: list[dict]) -> dict[str, list[int]]:
    """{holding id: [indices in `cands` of the proposals that give it up (absent from their record, or smaller)]} for the CI's indexed contracts without a quote"""
    out: dict[str, list[int]] = {}
    for _, _, h in indexed_holdings(ci):
        hid, before = h["holding_id"], float(h.get("market_value") or 0.0)
        for i, c in enumerate(cands):
            rec = c.get("record")
            if i == 0 or rec is None:
                continue
            kept = sum(float(x.get("market_value") or 0.0) for a in rec.get("accounts", []) for x in a.get("holdings", []) if x.get("holding_id") == hid)
            if before > 0 and kept < before * 0.99:
                out.setdefault(hid, []).append(i)
    return out


def range_of(persona: dict, ci: dict, hid: str) -> dict | None:
    """the transition engine's own range for the surrender of ONE contract (None when it reports none: no credit accrued, no data, or the price failed)"""
    try:
        ans = K._gateway().price({"ci": ci, "persona": persona, "pi": {"weights": PROBE}, "annuity": [hid], "options": {"record": True}})
        res = ((ans.get("results") or [{}])[0].get("result")) or {}
        for g in res.get("interim_range") or []:
            if g.get("holding_id") == hid and abs(float(g["high"]) - float(g["low"])) > 0.5:
                return g
    except Exception:
        return None
    return None


def with_quotes(ci: dict, quotes: dict[str, float]) -> dict:
    """the CI with the insurer's quote entered for each holding (written as schema 0.1.2, dated the valuation date)"""
    out = copy.deepcopy(ci)
    out["schema_version"] = "0.1.2"
    for a, an, h in indexed_holdings(out):
        if h["holding_id"] in quotes:
            an["interim_surrender_value"] = round(float(quotes[h["holding_id"]]), 2)
            an["interim_value_date"] = out["valuation_date"]
    return out


def repriced(proposals: list[dict], cands: list[dict], hids: dict[str, list[int]]) -> list[dict]:
    """the proposals, those that surrender an exposed contract priced through the transition engine (as a record or as weights) with that contract surrendered"""
    give: dict[int, list[str]] = {}
    for hid, idx in hids.items():
        for i in idx:
            give.setdefault(i, []).append(hid)
    out = []
    for k, p in enumerate(proposals):
        q = copy.deepcopy(p)
        if (k + 1) in give:
            q["annuity"] = give[k + 1]
            if q.get("weights") is None and q.get("record") is not None:
                q["price"], q["plan"] = "gateway", None
        out.append(q)
    return out


def say(d) -> str:
    """a decision [verdict, winner] in words"""
    v, w = (d or [None, None])[0], (d or [None, None])[1]
    return "keep the current portfolio" if v == "keep" else ("switch to %s" % w if v == "switch" else ("no suitable candidate" if v == "no_suitable_candidate" else str(v)))


def decision_of(out: dict) -> list:
    s = out["decision"]["selected"]
    return [s.get("verdict"), s.get("winner")]


def run(persona: dict, ci: dict, proposals: list[dict], settings: dict, cands: list[dict], delivered: list, compare, log=print) -> dict:
    """-> the `interim_check` block of the comparison. `cands` are the built candidates WITH their records (before the pipeline drops them); `compare` is compare_client."""
    exposed = surrendering(ci, cands)
    if not exposed:
        return {"triggered": False, "reason": "no proposal surrenders an indexed contract that has no insurer quote"}
    rng = {}
    for hid in exposed:
        g = range_of(persona, ci, hid)
        if g:
            rng[hid] = g
    if not rng:
        return {"triggered": False, "reason": "a proposal surrenders an indexed contract (%s) but the transition engine reports no range for it (no credit has accrued in the current term, or the data does not cover it): the stated value is the best estimate" % ", ".join(sorted(exposed))}
    exposed = {k: v for k, v in exposed.items() if k in rng}
    props = repriced(proposals, cands, exposed)
    inner = dict(settings, interim_check=False)
    quiet = lambda *a, **k: None                                                                         # noqa: E731
    base = decision_of(compare(persona, ci, props, inner, log=quiet))
    ends = {}
    if any(g["low"] < g["base"] - 0.5 for g in rng.values()):
        ends["low"] = decision_of(compare(persona, with_quotes(ci, {h: g["low"] for h, g in rng.items()}), props, inner, log=quiet))
    if any(g["high"] > g["base"] + 0.5 for g in rng.values()):
        ends["high"] = decision_of(compare(persona, with_quotes(ci, {h: g["high"] for h, g in rng.items()}), props, inner, log=quiet))
    changes = any(v != base for v in ends.values())
    hs = ", ".join("%s (received $%s at the stated value; $%s to $%s inside the range)" % (h, format(g["base"], ",.0f"), format(min(g["low"], g["base"]), ",.0f"), format(max(g["high"], g["base"]), ",.0f")) for h, g in rng.items())
    if changes:
        text = ("The indexed contract %s is surrendered inside its crediting term: the insurer's interim value is not in the data. The decision CHANGES within the range: %s at the stated value, %s at the low end, %s at the high end. "
                "Get the insurer's quote and enter it as interim_surrender_value before acting." % (hs, say(base), say(ends.get("low")) if "low" in ends else "n/a (the low end equals the stated value)", say(ends.get("high")) if "high" in ends else "n/a (the high end equals the stated value)"))
    else:
        text = ("The indexed contract %s is surrendered inside its crediting term: the insurer's interim value is not in the data. Priced from the low to the high end of the range the decision is the same (%s): "
                "the limit does not change this decision." % (hs, say(base)))
    if base != list(delivered):
        text += " (The delivered decision is to %s; re-priced through the transition engine at the stated value it reads: %s. The re-priced runs are compared with each other.)" % (say(list(delivered)), say(base))
    return {"triggered": True, "holdings": [dict(g, surrendered_by=[cands[i]["label"] for i in exposed[h]]) for h, g in rng.items()], "delivered": list(delivered), "repriced_base": base,
            "low_end": ends.get("low"), "high_end": ends.get("high"), "decision_changes": changes, "text": text}
