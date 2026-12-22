"""Phase 3 acceptance (unit level): core solver, exact-tax loop, check_book, placement, settlement, risk rule, dedupe, the
TaxModel interface (owner P2) and the plan fee (P1). The full grid regression vs v4.3 is tools/compare_grid.py.

Run: python tests/test_phase3.py   (about 2 minutes: one household prepared, two solves)
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path
from types import SimpleNamespace as N

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))

from _harness import run_tests  # noqa: E402
from compare_steps import DATA_ROOT, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.core.check_book import check_book  # noqa: E402
from optengine.core.dedupe import dedupe  # noqa: E402
from optengine.core.placement import holds_funds, place  # noqa: E402
from optengine.core.risk_rule import mark  # noqa: E402
from optengine.core.solver import OK, Core, settle_by_pot  # noqa: E402
from optengine.interfaces.tax import TaxModel  # noqa: E402

H = "FIX_4302"            # locked lots, an annuity priced by the default, several accounts and owners
_S = {}


def ctx():
    if "ctx" not in _S:
        _S["ctx"] = Engine(DATA_ROOT).prepare(*inputs_of(H))
    return _S["ctx"]


def core():
    if "core" not in _S:
        _S["core"] = Core(ctx())
    return _S["core"]


def sol():
    if "sol" not in _S:
        _S["sol"] = core().solve(2.0, 1.0)
    return _S["sol"]


def book(s):
    return {"positions": s["positions"], "sells": s["sells"], "buys": s["buys"], "tax": s["tax_exact"], "cost": s["trade_cost"],
            "cash_used": s.get("cash_for_taxes_used"), "pot_costs": s["pot_costs"], "settlement": s.get("settlement"),
            "solver_info": s["solver_info"], "tax_loop_converged": s["tax_loop_converged"],
            "closed_accounts": s.get("closed_accounts")}


def test_tax_model_interface_p2():
    t = ctx().models.tax
    assert isinstance(t, TaxModel)
    for m in ("agi", "base_income", "retirement_need_tax", "federal_bracket_rate"):
        assert callable(getattr(t, m))
    assert t.agi() == float(t.base_tax["agi"]) and isinstance(t.base_income(), dict)
    assert t.retirement_need_tax() == float(t.retirement["retirement_year_tax"]["total_tax"])


def test_linearise_matches_the_bound():
    lots = core().prob.lots
    lin = ctx().models.tax.linearise(lots)
    assert list(lin.columns) == ["gain", "short", "ordinary"] and len(lin) == len(lots)
    gf = lots.gain_fraction.values * lots.taxable_on_sale.values
    wash = lots.bought_within_30d.fillna(False).astype(bool).values
    assert np.allclose(lin.gain.values, np.where(wash, np.maximum(gf, 0), gf))


def test_one_solve_runs_the_exact_tax_loop():
    s = sol()
    assert s["status"] in OK
    it = s["m4_iterations"]
    assert it and it[-1]["tax_exact"] == s["tax_exact"]
    assert s["tax_loop_converged"] == (it[-1]["gap"] <= max(50.0, 0.01 * max(s["tax_exact"], 1.0)))
    assert abs(sum(c["actual"] for c in s["pot_costs"].values()) - s["trade_cost"]) < 1e-6


def test_check_book_clean_on_a_solved_book():
    flags = check_book(core(), book(sol()))
    hard = [f for f in flags if not f.startswith(("solver status", "exact-tax loop", "liquidity reserve short", "tax refund"))]
    assert not hard, hard


def test_check_book_catches_violations():
    b = book(sol())
    lots = core().prob.lots
    locked = lots[lots.locked.fillna(False).astype(bool)].lot_id
    assert len(locked), "fixture needs a locked lot"
    bad = dict(b, sells=dict(b["sells"], **{locked.iloc[0]: 100.0}))
    assert any("locked" in f for f in check_book(core(), bad))
    pos = b["positions"].copy()
    td = [k for k in pos.index if k[1] == "tax_deferred" and pos[k] > 200]
    tx = [k for k in pos.index if k[1] == "taxable" and pos[k] > 0]
    pos[td[0]] -= 100.0
    pos[tx[0]] += 100.0                                    # $100 moved across pots, total unchanged
    f = check_book(core(), dict(b, positions=pos))
    assert any("not self-financing" in x for x in f) and not any("book total" in x for x in f)


def test_settlement_keeps_each_pot_whole():
    pos = pd.Series({("A", "taxable"): 1000.0, ("B", "tax_deferred"): 500.0})
    s = {"positions": pos, "buys": {("A", "taxable"): 400.0, ("B", "tax_deferred"): 200.0},
         "pot_costs": {"taxable": {"lp": 10.0, "actual": 12.0}, "tax_deferred": {"lp": 5.0, "actual": 14.0}},
         "tax_paid_lp": 100.0, "tax_exact": 130.0}
    settle_by_pot(s, cash_used=0.0)
    assert abs(s["positions"][("B", "tax_deferred")] - 491.0) < 1e-9      # its own $9 of tickets, inside its pot
    assert abs(s["positions"][("A", "taxable")] - 968.0) < 1e-9           # $2 costs + $30 exact-vs-linear tax


def test_refund_settles_within_caps_c1():
    pos = pd.Series({("CRY1", "taxable"): 40.0, ("CRY2", "taxable"): 40.0, ("BND", "taxable"): 900.0})
    buys = {("CRY1", "taxable"): 40.0, ("CRY2", "taxable"): 40.0, ("BND", "taxable"): 100.0}
    crypto = {"CRY1", "CRY2"}

    def room(k, p, b):                                  # shared crypto cap 100; BND buy cap 130
        if k[0] in crypto:
            return max(100.0 - sum(v for kk, v in p.items() if kk[0] in crypto), 0.0)
        return max(130.0 - b.get(k, 0.0), 0.0)
    s = {"positions": pos, "buys": buys, "pot_costs": {"taxable": {"lp": 0.0, "actual": 0.0}},
         "tax_paid_lp": 200.0, "tax_exact": 100.0}      # $100 refund
    settle_by_pot(s, cash_used=0.0, room=room)
    p = s["positions"]
    assert p[("CRY1", "taxable")] + p[("CRY2", "taxable")] <= 100.0 + 1e-9     # shared cap held
    assert s["buys"][("BND", "taxable")] <= 130.0 + 1e-9
    assert abs(p.sum() - (980.0 + 100.0)) < 1e-9                                 # every refund dollar placed
    assert p.get(("CASH_SWEEP", "taxable"), 0.0) > 0                             # the rest to the cash sweep


def test_outflow_settles_above_floors_f1():
    pos = pd.Series({("TIP", "taxable"): 1000.0, ("EQ", "taxable"): 300.0})
    buys = {("TIP", "taxable"): 1000.0, ("EQ", "taxable"): 30.0}

    def out_room(k, p):                                 # TIPS floor 990
        return max(p[("TIP", "taxable")] - 990.0, 0.0) if k[0] == "TIP" else np.inf
    s = {"positions": pos, "buys": buys, "pot_costs": {"taxable": {"lp": 0.0, "actual": 0.0}},
         "tax_paid_lp": 100.0, "tax_exact": 150.0}      # $50 more tax than the LP funded
    settle_by_pot(s, cash_used=0.0, out_room=out_room)
    p = s["positions"]
    assert p[("TIP", "taxable")] >= 990.0 - 1e-9                                 # the floor holds
    # owner Q-C (16 Nov): buys outside the floor (30) then floor buys down to the floor (10) are taken; a taxable held
    # position is never trimmed (its gain is not priced), so the last $10 is logged short instead of being taken from EQ
    assert abs(p.sum() - 1260.0) < 1e-9 and abs(p[("EQ", "taxable")] - 270.0) < 1e-9   # only the EQ buy was taken
    assert abs(s["settlement"]["taxable"]["short"] - 10.0) < 1e-6


def test_placement_is_self_financing_per_account():
    s = sol()
    pl = place(core(), book(s))
    assert pl["feasible"], pl["flags"]
    for a, r in pl["accounts"].items():
        assert abs(r["budget"] - (sum(r["buys"].values()) + r["buy_costs"])) < 1.0, (a, r)
        assert r["budget"] <= r["proceeds"] + r["annuity_in"] + r["moved_in"] - r["tax"] - r["sale_costs"] + 0.01
        if r["pot"] != "taxable":
            assert r["tax"] == 0.0, (a, r)          # only the taxable pot pays the transition tax (P22 bug, 15 Nov)
    assert not [f for f in pl["flags"] if "account budgets" in f], pl["flags"]
    for src, dst in pl["annuity_to"].items():
        acct = core().prob.lots.drop_duplicates("account_id").set_index("account_id")
        assert dst.startswith("NEW_TAXABLE_") or acct.owner[dst] == acct.owner[src]
    # OQ1: a move out of an account that cannot hold funds stays with the same owner and pot, into one that can
    acct = core().prob.lots.drop_duplicates("account_id").set_index("account_id")
    for m in pl["moved"]:
        assert acct.owner[m["to"]] == acct.owner[m["from"]], m
        assert core().flow_pot(acct.account_bucket[m["to"]]) == core().flow_pot(acct.account_bucket[m["from"]]), m
        assert holds_funds(core().account_types, acct.account_type[m["to"]])[0] and m["to"] in pl["accounts"], m


def test_risk_rule_marks_never_drops():
    c = core()
    r = mark(ctx(), sol()["positions"], c.ci_positions())
    assert set(r) >= {"feasible", "measured", "cap_ok", "note"} and isinstance(r["feasible"], bool)


def test_a1_grid_is_memoised():
    e = Engine(DATA_ROOT)
    c = copy.copy(ctx())
    object.__setattr__(c, "_memo", {})
    calls = []
    g1 = c.a1_grid(solve=lambda x: calls.append(1) or {"x": 1})
    g2 = c.a1_grid(solve=lambda x: calls.append(1) or {"x": 2})
    assert g1 is g2 and len(calls) == 1
    del e


def test_dedupe_kind_aware():
    ci = pd.Series({"A": 100.0})
    a = N(label="Growth", positions=pd.Series({"B": 100.0}), parent=None)
    st = N(label="Staged (Growth)", positions=pd.Series({"B": 100.0}), parent="Growth")
    copy_ = N(label="Copy", positions=pd.Series({"B": 99.6, "A": 0.4}), parent=None)
    kept, notes = dedupe([a, st, copy_], ci, 0.01)
    assert [k.label for k in kept] == ["Growth", "Staged (Growth)"] and len(notes) == 1


def test_plan_fee_rate_and_amount_are_summed_p1():
    cm = ctx().models.costs
    assert abs(cm.plan_fee({"plan_fee_rate": 0.004, "plan_fee_amount": 100.0, "value": 50_000.0}) - 0.006) < 1e-12
    assert cm.plan_fee({"plan_fee_rate": None, "plan_fee_amount": None, "value": 1.0}) is None
    tot, unknown = cm.plan_fee_dollars(pd.DataFrame([{"account_id": "P", "account_type": "plan_401k_traditional",
                                                      "plan_fee_rate": 0.005, "plan_fee_amount": None, "value": 10_000.0},
                                                     {"account_id": "Q", "account_type": "plan_403b", "plan_fee_rate": None,
                                                      "plan_fee_amount": None, "value": 5_000.0}]))
    assert abs(tot - 50.0) < 1e-9 and unknown == ["Q"]


if __name__ == "__main__":
    run_tests(globals())
