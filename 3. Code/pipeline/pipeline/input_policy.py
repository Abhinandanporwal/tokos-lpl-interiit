"""INPUT POLICY (4 Dec 2026): spot gold and spot crypto are NOT investable wealth here.

Spot bitcoin and ether, USDT and a physical-gold holding (product type `crypto_spot` / `gold_spot`, or the tickers BTC, ETH, BTCUSDT, ETHUSDT, USDT, GOLD_PRICE) have no model we trust, and the platform cannot
hold them. They are therefore SET ASIDE before any engine sees the client: the client keeps them, nothing is done with them, they are not modelled (no return, no risk, no tax, no sale). ETFs on gold, silver or
bitcoin (GLD, IAU, SGOL, SIVR, IBIT, FBTC ...) are funds the platform holds: they stay investable and are modelled as before.

What the function does (same call everywhere: stage A, stage B, the app; idempotent):
  CI        every spot holding leaves its account; an account that held only spot assets leaves the CI; the account values, `total_value`, `value_by_scope` follow; `wealth_reconciliation` follows (the persona's
            investable wealth falls by the same dollars, so the difference stays what it was)
  persona   `wealth.investable_wealth` falls by the dollars set aside and `wealth.other_assets` ("assets outside the review") rises by them; a provenance line says so. No engine reads `other_assets`.
  advisor PI  a spot holding in an advisor's proposal is stripped and its accounts are conformed to the trimmed CI (same account values), so the proposal is compared as a fully invested portfolio of the same size,
            and the dollars are reported (`proposal_set_aside`) so that the output can flag them. A proposal account that held only spot assets is dropped (the report says so).
It does NOT put the amount in the CI's `excluded_value`: the retirement engine spends that pool as cash and taxes it as ordinary income.
All functions return copies; the inputs are never changed."""
from __future__ import annotations

import copy

SPOT_TYPES = ("crypto_spot", "gold_spot")
SPOT_TICKERS = ("BTC", "ETH", "BTCUSDT", "ETHUSDT", "USDT", "GOLD_PRICE")
MARK = "input policy: spot gold and crypto set aside (not investable wealth)"


def is_spot(h: dict) -> bool:
    return h.get("product_type") in SPOT_TYPES or (h.get("product_ref") or {}).get("ticker") in SPOT_TICKERS


def _r2(x) -> float:
    return round(float(x), 2)


def _val(a: dict) -> float:
    """an account's value: its own `value`, else the sum of its holdings"""
    v = a.get("value")
    return float(v) if v is not None else sum(float(h.get("market_value") or 0.0) for h in a.get("holdings") or [])


def _item(a: dict, h: dict) -> dict:
    return {"account_id": a.get("account_id"), "account_type": a.get("account_type"), "scope": a.get("scope"), "holding_id": h.get("holding_id"),
            "ticker": (h.get("product_ref") or {}).get("ticker"), "product_type": h.get("product_type"), "value_usd": _r2(h.get("market_value") or 0.0)}


def set_aside_ci(ci: dict) -> tuple:
    """-> (new CI, items, dollars set aside)"""
    c = copy.deepcopy(ci)
    items, keep_accounts = [], []
    for a in c.get("accounts") or []:
        spot = [h for h in a.get("holdings") or [] if is_spot(h)]
        if not spot:
            keep_accounts.append(a)
            continue
        items += [_item(a, h) for h in spot]
        rest = [h for h in a["holdings"] if not is_spot(h)]
        if rest:
            a["holdings"] = rest
            a["value"] = _r2(sum(float(h["market_value"]) for h in rest))
            keep_accounts.append(a)                                              # an account that held only spot assets leaves the CI
    total = _r2(sum(i["value_usd"] for i in items))
    if not items:
        return c, [], 0.0
    c["accounts"] = keep_accounts
    c["total_value"] = _r2(sum(_val(a) for a in keep_accounts))
    if isinstance(c.get("value_by_scope"), dict):
        for sc in list(c["value_by_scope"]):
            c["value_by_scope"][sc] = _r2(sum(_val(a) for a in keep_accounts if a.get("scope") == sc))
    wr = c.get("wealth_reconciliation")
    if isinstance(wr, dict):
        wr["persona_investable_wealth"] = _r2(max(0.0, float(wr.get("persona_investable_wealth") or 0.0) - total))
        wr["difference"] = _r2(c["total_value"] + float(wr.get("excluded_value") or 0.0) - wr["persona_investable_wealth"])
        wr["pass"] = abs(wr["difference"]) <= float(wr.get("tolerance") or 0.0) + 1e-9
    c.setdefault("provenance", []).append({"field": "/accounts", "source_type": "synthetic", "confidence": "high", "source": "input policy",
                                           "note": "%s: %s" % (MARK, "; ".join("%s $%s in %s" % (i["ticker"] or i["product_type"], format(i["value_usd"], ",.0f"), i["account_id"]) for i in items[:8]))})
    return c, items, total


def set_aside_persona(persona: dict, dollars: float, items: list) -> dict:
    p = copy.deepcopy(persona)
    if dollars <= 0:
        return p
    w = p.setdefault("wealth", {})
    w["investable_wealth"] = _r2(max(0.0, float(w.get("investable_wealth") or 0.0) - dollars))
    w["other_assets"] = _r2(float(w.get("other_assets") or 0.0) + dollars)
    p.setdefault("provenance", []).append({"field": "/wealth/other_assets", "source_type": "derived", "confidence": "high", "source": "input policy",
                                           "note": "%s: $%s of spot gold / crypto moved from investable wealth to assets outside the review" % (MARK, format(dollars, ",.0f"))})
    return p


def set_aside(persona: dict, ci: dict) -> tuple:
    """-> (persona, CI, report). report = {"set_aside_usd", "items", "rule"}; the dollars are 0 and the inputs unchanged (as copies) when the client holds no spot gold or crypto."""
    c, items, total = set_aside_ci(ci)
    p = set_aside_persona(persona, total, items)
    rep = {"set_aside_usd": total, "items": items, "rule": MARK + ": spot bitcoin, ether, USDT, physical gold and the gold price series; ETFs stay investable"}
    return p, c, rep


def _scale_holdings(rest: list, target: float) -> None:
    cur = sum(float(h["market_value"]) for h in rest)
    f = target / cur if cur > 0 else 1.0
    for h in rest:
        h["market_value"] = _r2(float(h["market_value"]) * f)
        if h.get("units"):
            h["units"] = round(float(h["units"]) * f, 4)
        for lot in h.get("lots") or []:
            for k in ("units", "market_value", "basis_total"):
                if lot.get(k) is not None:
                    lot[k] = round(float(lot[k]) * f, 4 if k == "units" else 2)
        if h.get("lots"):                                                        # the lots add up to the holding to the cent
            s = _r2(sum(float(l["market_value"]) for l in h["lots"][:-1]))
            h["lots"][-1]["market_value"] = _r2(float(h["market_value"]) - s)
    if rest:                                                                     # the holdings add up to the target to the cent
        d = _r2(target - sum(float(h["market_value"]) for h in rest))
        if d:
            big = max(rest, key=lambda h: float(h["market_value"]))
            big["market_value"] = _r2(float(big["market_value"]) + d)
            if big.get("lots"):
                big["lots"][-1]["market_value"] = _r2(float(big["lots"][-1]["market_value"]) + d)


def set_aside_pi(rec: dict, ci_before: dict, ci_after: dict) -> tuple:
    """An advisor's proposal (CI-schema record), conformed to the CI after the set-aside: its spot holdings are stripped; every account of the client whose value the set-aside changed (and every account
    of the proposal that held spot assets) is scaled so that it has the SAME value as in the trimmed CI, i.e. the proposal is compared as a fully invested portfolio of the same size. An account of the CI that
    left it (it held only spot assets) leaves the proposal too; accounts that exist only in the proposal (new accounts) are left alone. -> (new record, report)"""
    r = copy.deepcopy(rec)
    after = {a["account_id"]: _val(a) for a in ci_after.get("accounts") or []}
    before = {a["account_id"]: _val(a) for a in ci_before.get("accounts") or []}
    items, kept, dropped, scaled = [], [], [], []
    for a in r.get("accounts") or []:
        aid = a.get("account_id")
        spot = [h for h in a.get("holdings") or [] if is_spot(h)]
        items += [_item(a, h) for h in spot]
        if aid in before and aid not in after:                                   # the account held only spot assets in the CI
            dropped.append(aid)
            continue
        changed = aid in after and abs(after[aid] - before.get(aid, after[aid])) > 0.005
        cents = aid in after and 0.005 < abs(_val(a) - after[aid]) <= 1.0               # a rounding cent between the proposal and the CI: make the account exactly the CI's
        if spot or changed or cents:
            rest = [h for h in a["holdings"] if not is_spot(h)]
            if not rest:
                dropped.append(aid)
                continue
            _scale_holdings(rest, after.get(aid, _val(a)))
            a["holdings"] = rest
            a["value"] = _r2(sum(float(h["market_value"]) for h in rest))
            scaled.append(aid)
        kept.append(a)
    total = _r2(sum(i["value_usd"] for i in items))
    if items or dropped or scaled:
        r["accounts"] = kept
        r["total_value"] = _r2(sum(_val(a) for a in kept))
        if isinstance(r.get("value_by_scope"), dict):
            for sc in list(r["value_by_scope"]):
                r["value_by_scope"][sc] = _r2(sum(_val(a) for a in kept if a.get("scope") == sc))
        wr, wc = r.get("wealth_reconciliation"), ci_after.get("wealth_reconciliation")
        if isinstance(wr, dict) and isinstance(wc, dict):
            wr["persona_investable_wealth"] = wc["persona_investable_wealth"]
            wr["difference"] = _r2(r["total_value"] + float(wr.get("excluded_value") or 0.0) - float(wr["persona_investable_wealth"]))
            wr["pass"] = abs(wr["difference"]) <= float(wr.get("tolerance") or 0.0) + 1e-9
    return r, {"proposal_set_aside_usd": total, "items": items, "accounts_dropped": dropped, "accounts_scaled": scaled,
               "note": ("spot gold / crypto is not modelled: it was removed from the proposal and its accounts conformed to the client's trimmed accounts (flagged)" if (items or dropped or scaled) else "")}
