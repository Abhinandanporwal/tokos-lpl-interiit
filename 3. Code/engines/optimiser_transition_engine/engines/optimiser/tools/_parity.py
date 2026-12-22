"""TEST ONLY: v4.3's settlement rules, swapped in at optengine's one settlement seam (core.solver.apply_pot_deltas), to prove
that the owner's per-pot / within-caps settlement (P4, C1) is the only cause of a difference from v4.3.

    import _parity; _parity.install      # before any solve; affects this process only
v4.3 rules: every pot's difference is settled in the taxable pot;
  "settle_book" (solve loop, staged half split): taxable buys pro rata if they exceed the gap, else taxable positions, else
      every position;
  "largest_taxable_buy" (staged bracket plan): the whole amount on one buy, `v43_key`.
"""
from __future__ import annotations

import numpy as np


def v43_apply_pot_deltas(pos, buys, delta, room=None, v43_rule="settle_book", v43_key=None, out_room=None, cash=None) -> dict:
    total = float(sum(delta.values()))
    if v43_rule == "largest_taxable_buy":
        buys[v43_key] = buys.get(v43_key, 0.0) + total
        pos[v43_key] = pos.get(v43_key, 0.0) + total
        return {"taxable": {"gap_settled": -total, "from": f"v4.3 largest taxable buy {v43_key}"}}
    if v43_rule == "settle_book" and v43_key is not None:   # a call site where v4.3 settled a different amount
        total = float(v43_key)
    gap = -total
    if abs(gap) <= 0.01:
        return {}
    tb = [k for k, v in buys.items() if k[1] == "taxable" and v > 0]
    tp = [k for k in pos.index if k[1] == "taxable" and pos[k] > 0]
    keys, base = ((tb, np.array([buys[k] for k in tb])) if tb and sum(buys[k] for k in tb) > gap
                  else (tp, pos[tp].values) if tp and pos[tp].sum() > gap else (list(pos.index[pos > 0]), pos[pos > 0].values))
    for k, x in zip(keys, gap * base / base.sum()):
        pos[k] -= x
        if k in buys:
            buys[k] = max(buys[k] - x, 0.0)
    return {"taxable": {"gap_settled": gap, "from": "v4.3"}}


def install() -> None:
    import optengine.core.solver as S
    S.apply_pot_deltas = v43_apply_pot_deltas
    S.LEGACY_TAX_PAY = True          # v4.3's one-sided tax-payment variable in tracking mode (owner T1 fixed it)
