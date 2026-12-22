"""In-plan rebalance (D134): swapping funds INSIDE an employer plan (401(k) / 403(b) / 457(b)) the client keeps, with no rollover.

Why it is separate from the weights stage: the plan's money cannot leave the plan and no other money can enter it, and a trade inside the plan is not a taxable event
(pre-tax money stays pre-tax, Roth money stays Roth). So the plan is its own closed pot: its cost does not interact with the household's tax or with the other accounts, and
it is priced exactly on its own and ADDED to the household's cost.

What is charged, per trade, under the scenario asked for (favours / base / against):
  sale: the holding's own exit_terms charge (redemption fee / surrender schedule, from the CI) + half the full spread + a per-trade charge
  purchase: half the full spread + a per-trade charge
  tax: $0 (no distribution: the money stays inside the plan)
The per-trade charge of the PLAN is not in our data (missing item M36): the LPL SAM per-trade charge of the product (the T-rows of the cost table) stands in for it, which leans
against the transition (most plans charge nothing for a fund exchange), and it is flagged. The plan's fund MENU is not in our data either (M36): every product bought is flagged
`assumed:` on the plan menu. A product outside the cost table is refused (closed universe). A holding that is not sellable or is locked is refused if the target sells it.

Input: targets {account_id: {ticker: weight}} (proportions of the plan's value; dollars or percent are fine). Output: a dict with the cost, ledger lines, trades and flags.
"""
import copy

from .costs import CASH, split_flags

PLAN_TYPES = ("plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental")
TOL_USD = 1.0                       # a target within $1 of what is held is not traded


class InPlanError(Exception):
    def __init__(self, code, reasons, products=None):
        super().__init__("; ".join(reasons))
        self.code, self.reasons, self.products = code, reasons, products or []


def held_by_ticker(a):
    """{ticker or holding id: dollars} of a plan account (a holding with no ticker is keyed by its holding id: it can be sold, never bought)"""
    out = {}
    for h in a["holdings"]:
        k = h["product_ref"].get("ticker") or (CASH if h["product_ref"].get("catalog_id") == CASH else "holding:" + h["holding_id"])
        out[k] = out.get(k, 0.0) + float(h["market_value"] or 0.0)
    return out


def _sell_rate(a, key, sold, val, cost, scn, flags):
    """exit_terms charge of selling `sold` dollars of `key`: pro rata over the holdings of that product"""
    hs = [h for h in a["holdings"] if (h["product_ref"].get("ticker") or (CASH if h["product_ref"].get("catalog_id") == CASH else "holding:" + h["holding_id"])) == key]
    tot = sum(float(h["market_value"] or 0.0) for h in hs) or 1.0
    charge, why = 0.0, []
    for h in hs:
        liq = h.get("liquidity") or {}
        if liq.get("sellable") is False or (liq.get("lockup_end_date") and liq["lockup_end_date"] > val):
            why.append("holding %s (%s) in %s is not sellable or is locked: the target sells it" % (h["holding_id"], key, a["account_id"]))
            continue
        rate, rf = cost.exit_rate(h.get("exit_terms"), val, scn)
        flags.update(split_flags(rf))
        charge += rate * sold * float(h["market_value"] or 0.0) / tot
    return charge, why


def _trade_charge(cost, sym, scn, flags):
    if sym == CASH or sym.startswith("holding:"):
        if sym.startswith("holding:"):
            flags.add("range:plan-side sale cost of an unidentified holding (%s) is not in the data: its exit terms only" % sym[8:])
        return 0.0
    try:
        return float(cost.trade_charge(sym, scn))
    except KeyError:
        flags.add("range:no per-trade charge for %s in the cost table: $0 counted" % sym)
        return 0.0


HELD_AWAY_PLANS = ("client_executes", "refuse")


def price_plans(ci_after, targets, cost, scn, val, held_away="client_executes"):
    """targets {account_id: {ticker: weight}} -> {"cost", "accounts": [...], "ledger": [...], "flags": [...]}. Raises InPlanError.
     (1 Dec 2026): `held_away` = "client_executes" (default): an employer plan the firm does not hold (scope held_away) may be rebalanced
    INSIDE itself by the client, priced exactly like an in-scope plan (untaxed, exit terms + half-spread + the trade-charge proxy) and marked
    executed_by "client". "refuse" =  (refused). Any other out-of-scope scope is refused either way."""
    if held_away not in HELD_AWAY_PLANS:
        raise InPlanError("pi_invalid", ["held_away_plans must be one of %s, got %r" % (list(HELD_AWAY_PLANS), held_away)])
    by_id = {a["account_id"]: a for a in ci_after["accounts"]}
    out = {"cost": 0.0, "tax": 0.0, "accounts": [], "ledger": [], "flags": [], "scenario": scn}
    flags = set()
    for aid in sorted(targets):
        w = targets[aid]
        a = by_id.get(aid)
        if a is None:
            raise InPlanError("pi_invalid", ["plan_weights names account %s, which is not in the client's portfolio" % aid])
        if a["account_type"] not in PLAN_TYPES:
            raise InPlanError("pi_invalid", ["plan_weights names account %s (%s): only an employer plan the client keeps is rebalanced inside itself; other accounts take `weights`" % (aid, a["account_type"])])
        by_client = a.get("scope") == "held_away" and held_away == "client_executes"
        if a.get("scope") != "in_scope" and not by_client:
            raise InPlanError("pi_invalid", ["plan account %s is out of scope (%s): the engine does not trade it" % (aid, a.get("scope"))])
        held = held_by_ticker(a)
        unknown = sorted(k for k in w if k != CASH and not (k.startswith("holding:") and k in held) and not cost.known(k))
        if unknown:
            raise InPlanError("pi_unknown_product", ["not in the cost table (closed universe): %s" % ", ".join(unknown)], unknown)
        bad = sorted(k for k, v in w.items() if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v < 0 or v == float("inf"))
        if bad:
            raise InPlanError("pi_invalid", ["plan_weights of %s: weights must be finite numbers >= 0 (%s)" % (aid, ", ".join(bad))])
        tw = sum(w.values())
        if tw <= 0:
            raise InPlanError("pi_invalid", ["plan_weights of %s are all zero: a plan cannot be emptied inside itself (a withdrawal is a distribution, not a rebalance)" % aid])
        value = sum(held.values())
        if value <= 0:
            raise InPlanError("pi_invalid", ["plan account %s holds nothing to rebalance" % aid])
        acct_flags = set()
        # the costs are paid from the plan: the purchases are sized on what is left after them (two passes are exact to the cent for these small rates)
        c_total = 0.0
        for _ in range(3):
            target = {k: (value - c_total) * v / tw for k, v in w.items() if v > 0}
            sells = {k: held[k] - target.get(k, 0.0) for k in held if held[k] - target.get(k, 0.0) > TOL_USD}
            buys = {k: target[k] - held.get(k, 0.0) for k in target if target[k] - held.get(k, 0.0) > TOL_USD}
            lines, refusals = [], []
            for k, s in sorted(sells.items()):
                exit_c, why = _sell_rate(a, k, s, val, cost, scn, acct_flags)
                refusals += why
                hs = 0.0 if k.startswith("holding:") else cost.half_spread(k, scn) * s
                tc = _trade_charge(cost, k, scn, acct_flags)
                lines.append({"side": "sell", "product": k, "amount_usd": round(s, 2), "exit_charge": exit_c, "spread": hs, "trade_charge": tc})
            for k, b in sorted(buys.items()):
                if k.startswith("holding:"):
                    refusals.append("the target buys more of an unidentified holding (%s) in %s: only a product of the cost table can be bought" % (k[8:], aid))
                    continue
                hs = cost.half_spread(k, scn) * b
                tc = _trade_charge(cost, k, scn, acct_flags)
                lines.append({"side": "buy", "product": k, "amount_usd": round(b, 2), "exit_charge": 0.0, "spread": hs, "trade_charge": tc})
                if k != CASH:
                    acct_flags.update(cost.flags_for(k))
            if refusals:
                raise InPlanError("infeasible", refusals)
            new_total = sum(x["exit_charge"] + x["spread"] + x["trade_charge"] for x in lines)
            if abs(new_total - c_total) < 0.005:
                break
            c_total = new_total
        c_total = sum(x["exit_charge"] + x["spread"] + x["trade_charge"] for x in lines)
        for x in lines:
            x.update(exit_charge=round(x["exit_charge"], 2), spread=round(x["spread"], 2), trade_charge=round(x["trade_charge"], 2), cost=round(x["exit_charge"] + x["spread"] + x["trade_charge"], 2))
        cat = {"exit_charge": ("surrender_charge", "exit_terms", "sale charge of the holding's own exit terms (CI)"), "spread": ("spread", "half-spread", "half the full spread, this leg"),
               "trade_charge": ("trade_charge", "T-rows (proxy)", "per-trade charge: the plan's own charge is not in the data, the LPL SAM charge stands in (leans against)")}
        for x in lines:
            for part, (c, rule, basis) in cat.items():
                if x[part] > 0:
                    out["ledger"].append({"category": c, "amount_usd": x[part], "rule": rule, "basis": "in-plan %s of %s: %s" % (x["side"], x["product"], basis), "scope": "%s/%s" % (aid, x["product"]), "in_plan": True})
        bought = sorted(k for k in buys if k != CASH)
        if bought:
            acct_flags.add("assumed:%s is on the fund menu of plan %s (plan menus are not in the data, M36)" % (", ".join(bought), aid))
        if lines and by_client:
            acct_flags.add("assumed:%s is held away: the client makes these in-plan trades at the plan; the firm cannot place them" % aid)
        if lines:
            acct_flags.add("assumed:in-plan trades of %s are not taxed (no distribution: the money stays in the plan) and the plan's own trade charge is proxied by the LPL SAM per-trade charge" % aid)
        after = {k: round(v, 2) for k, v in target.items()} if lines else {k: round(v, 2) for k, v in held.items()}
        conserved = abs(sum(x["amount_usd"] for x in lines if x["side"] == "sell") - sum(x["amount_usd"] for x in lines if x["side"] == "buy") - c_total) <= 0.05 + 0.01 * len(lines) + TOL_USD * len(set(held) | set(target))         # trades under $1 are not made
        out.setdefault("checks", {})[aid] = {"money_stays_in_plan": bool(conserved), "tax_zero": True}
        out["accounts"].append({"account_id": aid, "account_type": a["account_type"], "value_before": round(value, 2), "value_after": round(value - c_total, 2), "cost": round(c_total, 2),
                                "sold_total": round(sum(sells.values()), 2) if lines else 0.0, "bought_total": round(sum(buys.values()), 2) if lines else 0.0, "trades": lines,
                                "holdings_before": {k: round(v, 2) for k, v in held.items()}, "holdings_after": after, "unchanged": not lines,
                                "executed_by": "client" if by_client else "firm"})
        out["cost"] += c_total
        flags |= acct_flags
    out["cost"] = round(out["cost"], 2)
    out["flags"] = sorted(flags)
    return out


def apply_to_record(rec, inp, cost, val, fresh=False):
    """write the in-plan swaps into a post-transition record (a CI-schema dict, changed in place): each swapped plan holds its new funds at their values after the cost,
    and total_value / value_by_scope / wealth_reconciliation follow. `fresh`: the record is a copy of the CI (a client with nothing in the weight base) and still needs
    its post-transition identity (ci_id -POST, variant_id). Returns rec."""
    from .postrecord import _new_holding
    shim = type("S", (), {"cost": cost})()
    by_id = {a["account_id"]: a for a in rec["accounts"]}
    prov, spent = [], 0.0
    total_before = sum(float(a.get("value") or 0.0) for a in rec["accounts"])
    for pa in inp["accounts"]:
        a = by_id.get(pa["account_id"])
        if a is None or pa["unchanged"]:
            continue
        old = {}
        for h in a["holdings"]:
            k = h["product_ref"].get("ticker") or (CASH if h["product_ref"].get("catalog_id") == CASH else "holding:" + h["holding_id"])
            old.setdefault(k, []).append(h)
        new_hs, n = [], 0
        for k, v in pa["holdings_after"].items():
            if v <= 0.005:
                continue
            if k in old:                                                    # a product the plan already held: its first holding carries the new value (one lot, plan rules)
                h = copy.deepcopy(old[k][0])
                was = sum(float(x["market_value"] or 0.0) for x in old[k])
                if h.get("units") is not None and was > 0:
                    h["units"] = round(sum(float(x.get("units") or 0.0) for x in old[k]) * v / was, 6)
                lot = copy.deepcopy(h["lots"][0]) if h.get("lots") else {"lot_id": h["holding_id"] + "-L1", "acquisition_date": None, "units": None, "basis_total": None, "basis_status": "not_applicable",
                                                                         "how_acquired": "other", "donor_basis": None, "gift_date_value": None, "date_of_death_value": None}
                lot.update(market_value=round(v, 2), units=h.get("units"))
                h["lots"] = [lot]
            else:
                n += 1
                hid = "%s-P%d" % (a["account_id"], n)
                while any(x["holding_id"] == hid for x in a["holdings"]):
                    n += 1
                    hid = "%s-P%d" % (a["account_id"], n)
                h = _new_holding(shim, k, hid, None, prov, val)
                h["holding_name"] = ("in-plan buy " + k)[:80]
                h["lots"] = [{"lot_id": hid + "-L1", "acquisition_date": None, "units": None, "market_value": round(v, 2), "basis_total": None, "basis_status": "not_applicable", "how_acquired": "other",
                              "donor_basis": None, "gift_date_value": None, "date_of_death_value": None}]
                prov.append({"field": "@" + hid, "source_type": "derived", "confidence": "high", "source": "transition_engine in-plan rebalance", "note": "fund bought inside plan %s (assumed on the plan menu, M36)" % a["account_id"]})
            h["market_value"] = round(v, 2)
            new_hs.append(h)
        a["holdings"] = new_hs
        a["value"] = round(sum(h["market_value"] for h in new_hs), 2)
        spent += pa["cost"]
    pointer = {"@" + h["holding_id"]: "/accounts/%d/holdings/%d" % (i, j) for i, a in enumerate(rec["accounts"]) for j, h in enumerate(a["holdings"])}
    prov = [dict(p, field=pointer[p["field"]]) for p in prov if p["field"] in pointer]
    total = round(sum(a["value"] for a in rec["accounts"]), 2)
    scope = {"in_scope": 0.0, "held_away": 0.0, "restricted": 0.0}
    for a in rec["accounts"]:
        scope[a["scope"]] = round(scope.get(a["scope"], 0.0) + a["value"], 2)
    rec.update(total_value=total, value_by_scope=scope)
    if fresh:
        rec.update(ci_id=(rec["ci_id"] + "-POST")[:40], variant_id="post_transition")
        rec["unknown_fields"] = sorted(u for u in rec.get("unknown_fields", []) if "/holdings/" not in u)
    wr = rec.get("wealth_reconciliation")
    if isinstance(wr, dict) and wr.get("persona_investable_wealth") is not None:
        diff = round(total + (wr.get("excluded_value") or 0.0) - wr["persona_investable_wealth"], 2)
        n_pos = sum(len(x["holdings"]) for x in rec["accounts"])
        if fresh:                                                           # the CI's own gap (moves, rounding) + what the swaps spent
            tol = round(abs(total_before + (wr.get("excluded_value") or 0.0) - wr["persona_investable_wealth"]) + spent + 0.05 + 0.005 * n_pos, 2)
        else:
            tol = round((wr.get("tolerance") or 0.0) + spent, 2)
        wr.update(difference=diff, tolerance=tol, **{"pass": abs(diff) <= tol + 0.01})
    prov.append({"field": "/wealth_reconciliation", "source_type": "derived", "confidence": "high", "source": "transition_engine in-plan rebalance",
                 "note": "the in-plan swaps are written into the plans; their cost (%.2f) left the plans, so total_value is that much lower as well" % spent})
    rec["provenance"] = list(rec.get("provenance", [])) + prov
    return rec


def targets_from_record(ci_after, pi, base_ids):
    """the plans the PI RECORD changes inside themselves: {account_id: {ticker: dollars}} for every employer plan outside the weight base whose holdings differ (by product, over $1)"""
    pi_by = {a["account_id"]: a for a in pi.get("accounts") or [] if isinstance(a, dict)}
    out = {}
    for a in ci_after["accounts"]:
        aid = a["account_id"]
        if a["account_type"] not in PLAN_TYPES or aid in base_ids or aid not in pi_by:
            continue
        before, after = held_by_ticker(a), held_by_ticker(pi_by[aid])
        if any(abs(before.get(k, 0.0) - after.get(k, 0.0)) > TOL_USD for k in set(before) | set(after)) and sum(after.values()) > 0:
            out[aid] = after
    return out
