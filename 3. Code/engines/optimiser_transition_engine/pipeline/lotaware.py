"""LOT-AWARE TAX OF A PARTIAL MOVE (D-041, 19 Nov 2026).

Finding L-032: a blend or a shrink of a parent PI at step t used `t x (the parent's tax)`. The exact engine sells the lots with the highest basis (lowest gain) first, so a partial move costs LESS than t x the full tax:
the optimiser's estimate was 25 to 33% too high (median, hub rows), which ranked small moves too low.  Here the dollars the parent sells in each holding are scaled by t and filled lot by lot, lowest gain first
(a short-term gain is weighted 1.6 x: its rate is higher), and the tax model prices THAT list of lot sales (the same `price` the solver uses).

    partial_tax(core, c, t) -> (tax, sells_t)      falls back to t x c.tax (and t x the parent's sells) when anything is missing: never raises
"""
from __future__ import annotations

ST_WEIGHT = 1.6                                   # ranking only: a short-term gain is taxed at a higher rate than a long-term one


def _scaled(c, t):
    return {k: v * t for k, v in c.sells.items()}


def _fb(fallback, why):
    import os as _os
    import sys as _sys
    if _os.environ.get("LPL_LOTAWARE_DEBUG") == "1":
        print("lotaware fallback:", why, file=_sys.stderr, flush=True)
    return fallback


def scaled_tax(core, c, t: float):
    """the tax model's price of the parent's sells scaled by t (progressive tax: bands, NIIT threshold, state brackets make it smaller than t x the full tax even without choosing other lots)"""
    sells_t = _scaled(c, t)
    tax = max(float(core.tax.price(sells_t)["tax_increase"]["total_tax"]), 0.0)
    return tax, sells_t


def partial_tax(core, c, t: float):
    import os as _os
    fallback = (t * c.tax, _scaled(c, t))
    if _os.environ.get("LPL_LOTAWARE_MODE", "scaled") == "scaled":
        try:
            return scaled_tax(core, c, t)
        except Exception as e:  # noqa: BLE001
            return _fb(fallback, "scaled: " + repr(e))
    try:
        lots = core.prob.lots
        if "lot_id" not in lots or "holding_id" not in lots:
            return _fb(fallback, "no lot_id / holding_id columns")
        idx = lots.set_index("lot_id")
        per_h = {}                                 # holding -> dollars the parent sells
        for lid, s in c.sells.items():
            if s <= 1e-6:
                continue                                       # LP solutions carry zero entries: skip them (a zero entry used to abort the whole function silently)
            if lid not in idx.index:
                return _fb(fallback, "lot id not in the lots frame: " + str(lid))
            per_h[idx.at[lid, "holding_id"]] = per_h.get(idx.at[lid, "holding_id"], 0.0) + float(s)
        out = {}
        for h, tot in per_h.items():
            sub = lots[lots.holding_id == h]
            parent_lots = [lid for lid in c.sells if lid in set(sub.lot_id)]
            special = any(float(idx.at[l, "annuity_gain_fraction"] if "annuity_gain_fraction" in idx else 0.0) > 0 or float(idx.at[l, "exit_fee_pct"] if "exit_fee_pct" in idx else 0.0) > 0 for l in parent_lots)
            locked = sub["locked"].fillna(False).astype(bool) if "locked" in sub else None
            if special or (locked is not None and locked.any() and any(bool(locked[sub.lot_id == l].iloc[0]) for l in parent_lots)):
                for l in parent_lots:               # a whole-contract / annuity / locked lot cannot be picked lot by lot: proportional
                    out[l] = c.sells[l] * t
                continue
            need = t * tot
            ranked = sub.assign(_k=sub.gain_fraction * sub.term.map(lambda x: ST_WEIGHT if x == "short" else 1.0)).sort_values("_k")
            for _, r in ranked.iterrows():
                if need <= 1e-6:
                    break
                if "sellable" in ranked and not bool(r["sellable"]):
                    continue
                take = min(float(r["value"]), need)
                out[r["lot_id"]] = out.get(r["lot_id"], 0.0) + take
                need -= take
            if need > 1e-6:                          # the holding's lots could not cover it: proportional for this holding
                for l in parent_lots:
                    out[l] = c.sells[l] * t
        tax = max(float(core.tax.price(out)["tax_increase"]["total_tax"]), 0.0)
        return tax, out
    except Exception:  # noqa: BLE001
        import os as _os
        import sys as _sys
        import traceback as _tb
        if _os.environ.get("LPL_LOTAWARE_DEBUG") == "1":
            print("lotaware fallback:", _tb.format_exc()[-600:], file=_sys.stderr, flush=True)
        return fallback
