"""Turn a generated (persona, CI, PI record) into what the engine prices, WITHOUT hard-coding any client, product or amount, and say what could not be priced.

The engine prices a transition as: weights over the investable base (placement across accounts is the solver's choice) + moves (rollover, Roth conversion, annuity 1035 exchange) + an
annuity branch (keep / surrender). A generated PI is a per-account portfolio plus a list of actions. This module maps one to the other and records the gaps:

  priced_faithfully      False when money crosses the engine's base boundary (cash deployed from a bank account the CI marks not transferable): the row is 'partly priced', not a transition cost
  unmapped_actions       PI actions the engine has no move for (e.g. a NEW annuity that is not in the catalogue, or is not paid from a taxable brokerage account; a catalogue purchase from one IS a move since D113)
  intake / prepare refusals and 'PI product not in the cost table' are reported by the caller as closed-universe gaps (never filled)
"""
import collections

PLAN_TYPES = ("plan_401k_traditional", "plan_401k_roth", "plan_403b", "plan_457b_governmental", "plan_457b_nongovernmental")
ANNUITY_TYPES = ("fixed_annuity", "variable_annuity", "income_annuity", "indexed_annuity")


def _catalog_target(dest, catalog):
    """destination {'catalog_id': 'FIXED_MVA:<name>:<years>'} -> (product key, years), or (None, None) when the contract is not in the engine's catalogue"""
    parts = ((dest or {}).get("catalog_id") or "").split(":")
    name = parts[1] if len(parts) >= 3 else None
    key = catalog.product_for(name) if name else None
    if name and not key:                                              # the generator writes a service-mark suffix ("Guardian Fixed Target AnnuitySM"): try the name without it
        key = catalog.product_for(name.rstrip().removesuffix("SM").rstrip().rstrip("℠®™").rstrip())
    return (key, int(parts[-1])) if key and parts[-1].isdigit() else (None, None)


def moves_from_actions(ci, actions, catalog):
    """-> (moves, unmapped). Only what the PI's own action list says; nothing is added."""
    moves, unmapped = [], []
    for a in (actions or {}).get("actions", []) or []:
        t, tid = a.get("type"), (a.get("target_ids") or [None])[0]
        if t == "roll_over":
            moves.append({"type": "rollover", "account_id": tid})
        elif t == "convert_to_roth":
            mv = {"type": "roth_conversion", "account_id": tid}
            if a.get("fraction") not in (None, 0):
                mv["fraction"] = float(a["fraction"])
            elif a.get("amount"):
                mv["amount"] = float(a["amount"])
            moves.append(mv)
        elif t == "exchange_1035":
            cid = ((a.get("destination") or {}).get("catalog_id") or "")
            parts = cid.split(":")
            name = parts[1] if len(parts) >= 3 else None
            key = catalog.product_for(name) if name else None
            if name and not key:                                              # the generator writes a service-mark suffix ("Guardian Fixed Target AnnuitySM"): try the name without it
                key = catalog.product_for(name.rstrip().removesuffix("SM").rstrip().rstrip("℠®™").rstrip())
            if key and parts[-1].isdigit():
                moves.append({"type": "annuity_exchange", "holding_id": tid, "product": key, "guarantee_years": int(parts[-1])})
            else:
                unmapped.append({"type": t, "why": "target contract %r is not in the engine's annuity catalogue" % cid, "amount": a.get("amount")})
        elif t == "move_cash":
            src = next((a["account_id"] for a in ci["accounts"] for h in a["holdings"] if h["holding_id"] == tid), None)
            dest = (a.get("destination") or {}).get("account_id")
            exists = dest in {x["account_id"] for x in ci["accounts"]}
            if src and dest and a.get("amount") and (exists or (a.get("destination") or {}).get("account_type") == "taxable_brokerage"):
                mv = {"type": "cash_transfer", "from_account_id": src, "to_account_id": dest, "amount": round(float(a["amount"]), 2)}
                if not exists:
                    mv["open_account"] = True                              # D117: the PI puts the cash into a taxable account the CI does not have yet
                moves.append(mv)
            else:
                unmapped.append({"type": t, "why": "cash moved to %r, an account that is not in the CI (or the source holding is unknown): not priced" % dest, "amount": a.get("amount")})
        elif t == "add_new":
            key, years = _catalog_target(a.get("destination"), catalog)
            src = next((x for x in ci["accounts"] if x["account_id"] == tid), None)
            if key and src is not None and src.get("account_type") == "taxable_brokerage" and a.get("amount"):
                moves.append({"type": "annuity_purchase", "from_account_id": tid, "amount": round(float(a["amount"]), 2), "product": key, "guarantee_years": years})          # D113
            else:
                unmapped.append({"type": t, "why": "a NEW annuity that is not in the engine's catalogue (e.g. a variable annuity) or is not paid from a taxable brokerage account of the CI: not priced", "amount": a.get("amount")})
    # one move per account/holding: a duplicate would be refused by the engine, keep the first
    seen, out = set(), []
    for m in moves:
        k = (m["type"], m.get("account_id") or m.get("holding_id") or m.get("from_account_id"), m.get("to_account_id") or (m.get("product") if m["type"] == "annuity_purchase" else None), m.get("guarantee_years") if m["type"] == "annuity_purchase" else None)
        if k in seen:
            unmapped.append({"type": m["type"], "why": "duplicate move for %s dropped" % (k[1],), "amount": None})
            continue
        seen.add(k)
        out.append(m)
    return out, unmapped


from transition.pireader import weights_from_record as weights_from_pi   # the one reader of a PI record (src/transition/pireader.py)


def retention(state, weights):
    """on the engine's own state: how much of the portfolio is kept as it is.
       product_retained_share = value of CI products that the PI also holds / base value (the product-set view);
       min_turnover           = 1 - sum_j min(have_j, target_j) / V = the least that must be sold (the dollar view; differs when retained products are over/underweight)."""
    from transition.model import with_pi
    P = with_pi(state, weights)
    V = sum(l.v for l in P.lots)
    have = collections.defaultdict(float)
    for l in P.lots:
        have[l.sym] += l.v
    if V <= 0:
        return {}
    kept_set = sum(v for s, v in have.items() if s in P.pi) / V
    kept_dollars = sum(min(have.get(s, 0.0), P.pi[s] * V) for s in P.pi) / V
    over = sum(max(0.0, have[s] - P.pi[s] * V) for s in P.pi if s in have) / V
    return {"base_value": round(V, 2), "n_ci_products": len(have), "n_pi_products": len(P.pi), "n_retained_products": sum(1 for s in P.pi if s in have), "n_new_products": sum(1 for s in P.pi if s not in have),
            "n_dropped_products": sum(1 for s in have if s not in P.pi), "product_retained_share": round(kept_set, 4), "min_turnover": round(1.0 - kept_dollars, 4),
            "overweight_excess_share": round(over, 4), "pi_has_cash": "CASH" in P.pi, "ci_has_cash": "CASH" in have,
            "n_loss_lots": sum(1 for l in P.lots if l.taxable and l.basis_ratio > 1.0 + 1e-9), "n_gain_lots": sum(1 for l in P.lots if l.taxable and l.basis_ratio < 1.0 - 1e-9),
            "n_short_term_lots": sum(1 for l in P.lots if l.taxable and not l.long_term)}
