"""Core audit regression tests (solver, check_book, placement, settlement). One household (FIX_4302, SYNTHETIC: locked lots,
a qualified annuity, several accounts); a few small solves. Run: python tests/test_audit_core.py"""
from __future__ import annotations

import sys
from pathlib import Path

import cvxpy as cp
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))

from _harness import run_tests  # noqa: E402
from compare_steps import DATA_ROOT, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.core import solver as S  # noqa: E402
from optengine.core.check_book import check_book  # noqa: E402
from optengine.core.placement import place  # noqa: E402
from optengine.core.solver import Core  # noqa: E402

H = "FIX_4302"
_S = {}


def prepared():
    return Engine(DATA_ROOT).prepare(*inputs_of(H))


def core():
    if "core" not in _S:
        _S["core"] = Core(prepared())
    return _S["core"]


def test_settlement_never_trims_pinned_lots():
    c = core()
    pos = c.prob.held.stack().rename_axis(["instrument", "bucket"])
    pos = pos[pos > 0].astype(float).copy()
    log = S.apply_pot_deltas(pos, {}, {"tax_deferred": -50.0}, c.cap_room, out_room=c.out_room(), cash=c.cash_key)
    sol = {"sells": {}, "settlement": log}
    c.record_implied_sales(sol)
    pin = dict(zip(c.prob.lots.lot_id, c._pinned_lots()))
    assert any(pin.values()), "fixture must hold pinned (locked / annuity) lots"
    assert not [lid for lid, x in sol["sells"].items() if x > 0 and pin[lid]], sol["sells"]


def test_rounding_fallback_keeps_constraints():
    c, seen, orig, orig_round = core(), [], Core.solve_one, S._round_actions
    S._round_actions = lambda sold, value, part_ok, bought, m_min: (np.ones_like(sold), np.ones_like(sold), np.ones_like(bought))
    calls = {"n": 0}
    extra = lambda v: []

    def spy(gamma, m, **kw):
        calls["n"] += 1
        if calls["n"] > 1:                      # the nested call, made from inside the first one
            seen.append(kw)
            return {"status": "infeasible", "solver_info": {}}
        return orig(c, gamma, m, **kw)
    c.solve_one = spy
    try:
        c.solve_one(2.0, 1.0, milp=True, extra=extra, reserve={"taxable": 1.0}, tax_cap=5000.0)
    finally:
        S._round_actions = orig_round
        del c.solve_one
    assert seen, "relax-and-round did not reach its fallback"
    k = seen[0]
    assert k["extra"] is extra and k["reserve"] == {"taxable": 1.0} and k["tax_cap"] == 5000.0 and k["milp"] is True, k


def test_closure_fee_not_charged_for_part_locked_account():
    c = core()
    lots0 = c.prob.lots
    acc = lots0.account_id[lots0.locked.astype(bool)].iloc[0]
    g = lots0[lots0.account_id == acc]
    assert len(g) >= 2
    try:
        l1 = lots0.copy()
        l1["locked"] = False
        l1.loc[g.index[0], "locked"] = True               # one lot of the account stays locked
        c.prob.lots = l1
        sells = {r.lot_id: r.value for r in l1[(l1.account_id == acc) & ~l1.locked.astype(bool)].itertuples()}
        assert c.closure_fees(sells)[1] == []
        c.prob.lots = l1.assign(locked=False)            # nothing locked, everything sold: a real closure
        sells = {r.lot_id: r.value for r in g.itertuples()}
        assert c.closure_fees(sells)[1] == [acc]
    finally:
        c.prob.lots = lots0


def test_max_tax_is_hard_without_the_other_income_switch():
    c = core()
    hh, cfg = c.intake.household, c.cfg
    old = hh.get("max_tax_this_year")
    try:
        hh["max_tax_this_year"] = 1.0
        c.cfg = dict(cfg, v4=dict(cfg["v4"], other_income=False))
        sol = c.solve_one(0.5, 1.0)
    finally:
        hh["max_tax_this_year"], c.cfg = old, cfg
    assert sol["status"] not in S.OK or sol["tax_linear"] <= 1.0 + 1e-6, sol.get("tax_linear")


def test_check_book_flags_missing_liquidity_reserve():
    c = core()
    inst = c.screen.instruments.set_index("instrument")
    pos = c.ci_positions().astype(float)
    keep = pos[[not (k[0] in inst.index and bool(inst.loc[k[0], "is_reserve"])) for k in pos.index]]
    flags = check_book(c, {"positions": keep, "sells": {}, "buys": {}, "tax": 0.0, "cost": 0.0})
    assert any(f.startswith("liquidity reserve short") for f in flags), flags
    bad = pos.copy()
    bad.iloc[0] = np.nan
    assert any("NaN" in f for f in check_book(c, {"positions": bad, "sells": {}, "buys": {}, "tax": 0.0, "cost": 0.0}))


class _Stub:
    def __init__(self, script):
        self.script, self.status, self.log = list(script), None, []

    def solve(self, solver=None):
        r = self.script.pop(0) if self.script else "optimal"
        self.log.append((solver, r))
        if r == "error":
            raise cp.error.SolverError("x")
        self.status = r


def test_solver_chain_prefers_accurate_status():
    p = _Stub(["optimal_inaccurate", "optimal"])
    S._solve_chain(p, [cp.CLARABEL, cp.HIGHS, cp.SCS])
    assert p.status == "optimal" and len(p.log) == 2
    p = _Stub(["optimal_inaccurate", "error", "optimal_inaccurate"])         # only the inaccurate answer exists: kept, SCS not tried
    S._solve_chain(p, [cp.CLARABEL, cp.HIGHS, cp.SCS])
    assert p.status == "optimal_inaccurate" and all(s != cp.SCS for s, _ in p.log) and p.log[-1][0] == cp.CLARABEL
    p = _Stub(["infeasible", "optimal"])
    S._solve_chain(p, [cp.HIGHS, cp.CLARABEL])
    assert p.status == "infeasible" and len(p.log) == 1         # proven: no fallback (S6)


def test_placement_flags_unplaced_proceeds():
    c = core()
    lots = c.prob.lots
    lot = lots[(lots.account_bucket == "taxable") & (lots.instrument == "FXAIX")].iloc[0]
    out = place(c, {"sells": {lot.lot_id: 10000.0}, "buys": {}, "tax": 0.0, "cash_used": 0.0})
    assert any("account budgets" in f for f in out["flags"]), out["flags"]


def test_evaluate_empty_book_does_not_divide_by_zero():
    c = core()
    pos = pd.Series(dtype=float, index=pd.MultiIndex.from_tuples([], names=["instrument", "bucket"]))
    assert c.evaluate("empty", pos, 0.0, 0.0)["expected_after_tax_return"] == 0.0


def test_annuity_surrender_without_taxable_pot_keeps_the_money():
    ctx = prepared()
    hh = ctx.profile.intake.household
    hh.update(near_liquidity_need=0.0, L=5.0, risk_direction="more")
    L = ctx.profile.intake.lots
    L = L[L.account_bucket != "taxable"].copy()
    i = L.index[L.is_annuity.astype(bool)][0]
    L.loc[i, ["account_bucket", "annuity_gain_fraction", "gain_fraction", "sellable", "locked"]] = ["nq_annuity", 0.3, 0.0, True, False]
    ctx.profile.intake.lots = L.reset_index(drop=True)
    c = Core(ctx)
    assert "taxable" in c.prob.held.columns
    aid = int(np.where(c.prob.lots.is_annuity.astype(bool))[0][0])
    sol = c.solve_one(2.0, 1.0, extra=lambda v: [v["s"][aid] == float(c.prob.lots.value[aid])])
    assert sol["status"] in S.OK, sol["status"]
    lp_cost = sum(v["lp"] for v in sol["pot_costs"].values())
    assert abs(sol["positions"].sum() - (c.prob.total_value - lp_cost - sol["tax_paid_lp"])) < 1.0


def test_reserve_is_hard_unless_the_ci_is_short_qb():
    c = core()
    hh = c.intake.household
    old = hh["near_liquidity_need"]
    ci_have = c.reserve_have(c.ci_positions())
    try:
        hh["near_liquidity_need"] = ci_have - 100.0
        assert abs(c.reserve_floor() - (ci_have - 100.0)) < 1e-6          # CI meets it: hard at the need
        hh["near_liquidity_need"] = ci_have + 10000.0
        assert abs(c.reserve_floor() - ci_have) < 1e-6                     # CI short: floor = the CI's own level
        sol = c.solve_one(0.5, 1.0)
        assert sol["status"] in S.OK and c.reserve_have(sol["positions"]) >= ci_have - 1.0
        flags = check_book(c, {"positions": c.ci_positions().astype(float), "sells": {}, "buys": {}, "tax": 0.0, "cost": 0.0})
        assert any(f.startswith("liquidity reserve short") for f in flags)  # the CI's shortfall stays flagged
    finally:
        hh["near_liquidity_need"] = old


def test_settlement_never_trims_a_taxable_position_qc():
    idx = pd.MultiIndex.from_tuples([("FXAIX", "taxable"), ("CASH_SWEEP", "taxable"), ("VTI", "tax_deferred")], names=["instrument", "bucket"])
    free = lambda k, pos: np.inf
    pos = pd.Series([1000.0, 40.0, 1000.0], index=idx)
    log = S._take_above_floors(pos, {}, "taxable", 100.0, free)
    assert pos[("FXAIX", "taxable")] == 1000.0 and abs(pos[("CASH_SWEEP", "taxable")]) < 1e-9     # cash only
    assert abs(log["short"] - 60.0) < 1e-6 and set(log["implied_sales"]) == {("CASH_SWEEP", "taxable")}
    pos = pd.Series([1000.0, 40.0, 1000.0], index=idx)
    log = S._take_above_floors(pos, {}, "tax_deferred", 100.0, free)                              # no tax: may trim
    assert abs(pos[("VTI", "tax_deferred")] - 900.0) < 1e-6 and "short" not in log


def test_refund_is_floored_at_zero_qd():
    c = core()
    orig = c.tax.price

    def refund(sells, *a, **k):
        r = dict(orig(sells, *a, **k))
        r["tax_increase"] = dict(r["tax_increase"], total_tax=-123.0)
        return r
    c.tax.price = refund
    try:
        sol = c.solve(0.5, 1.0, max_iter=1)
    finally:
        del c.tax.price
    assert sol["tax_exact"] == 0.0 and sol["tax_raw"] == -123.0
    book = {"positions": sol["positions"], "sells": sol["sells"], "buys": sol["buys"], "tax": sol["tax_exact"], "cost": sol["trade_cost"],
            "cash_used": sol.get("cash_for_taxes_used"), "tax_raw": sol["tax_raw"]}
    assert any("refund" in f for f in check_book(c, book))
    lots = c.prob.lots
    lot = lots[(lots.account_bucket == "taxable") & (lots.instrument == "FXAIX")].iloc[0]
    out = place(c, {"sells": {lot.lot_id: 1000.0}, "buys": {}, "tax": -50.0, "cash_used": 0.0})
    assert all(a["tax"] == 0.0 for a in out["accounts"].values())


def test_solver_overshoot_does_not_create_money_s18():
    """S18: seed 7105, A1 grid point (gamma 2, m 0.5): the LP sold up to $0.56 above a lot's value, the clip of the resulting
    negative position created $1.32 (book total off, taxable pot not self-financing)."""
    from _gen import household
    c = Core(Engine(DATA_ROOT).prepare(*household(7105)))
    sol = c.solve(2.0, 0.5)
    assert sol["status"] in S.OK
    v = c.prob.lots.set_index("lot_id").value
    assert all(x <= v[lid] + 1e-9 for lid, x in sol["sells"].items()), "a lot sold above its value"
    book = {"positions": sol["positions"], "sells": sol["sells"], "buys": sol["buys"], "tax": sol["tax_exact"], "cost": sol["trade_cost"],
            "cash_used": sol.get("cash_for_taxes_used"), "pot_costs": sol["pot_costs"], "settlement": sol.get("settlement"),
            "tax_raw": sol.get("tax_raw")}
    bad = [f for f in check_book(c, book) if "off by" in f or "self-financing" in f or "differs from" in f]
    assert not bad, bad


if __name__ == "__main__":
    run_tests(globals())
