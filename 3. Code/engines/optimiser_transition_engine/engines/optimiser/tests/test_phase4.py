"""Phase 4 acceptance (unit level): the 11 strategies + 2 finishers on one default-config household (D9 on), the owner's
phase-4 decisions (Q1 deposits as cash, Q2 TaxModel price(terms=) / bracket_room(base=, cap=), Q3 half-split outside cash),
and the advisor's guards (the memoised grid is never mutated; plans and A6 are never de-duplicated; tracebacks carry no
folders). The parity gate vs v4.3 is tools/compare_strategies.py --v43-settlement.

Run: python tests/test_phase4.py   (about 8 minutes: one household, run_all + single runs)
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))

from _harness import raises, run_tests  # noqa: E402
from compare_steps import DATA_ROOT, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.core.check_book import check_book  # noqa: E402
from optengine.core.solver import is_cash  # noqa: E402
from optengine.strategies._common import Deps, short_trace  # noqa: E402

H = "GEN_4300"           # deposits (a CD), outside cash for taxes $5,600, a staged plan in v4.3's reference
_S = {}


def eng():
    if "e" not in _S:
        _S["e"] = Engine(DATA_ROOT)
    return _S["e"]


def ctx():
    if "c" not in _S:
        _S["c"] = eng().prepare(*inputs_of(H))
    return _S["c"]


def grid_hash(c) -> str:
    h = hashlib.sha256()
    for s in c.a1_grid()["solutions"]:
        if "positions" in s:
            h.update(s["positions"].round(6).to_json().encode())
            h.update(repr(sorted((str(k), round(v, 6)) for k, v in s["buys"].items())).encode())
    return h.hexdigest()


def run_all():
    if "r" not in _S:
        c = ctx()
        _S["h0"] = grid_hash(c)
        _S["r"] = eng().run_all(c)
    return _S["r"]


def book(c):
    return {"positions": c.positions, "sells": c.sells, "buys": c.buys, "tax": c.tax, "cost": c.cost,
            "cash_used": c.cash_for_taxes_used, "pot_costs": c.solver.get("pot_costs"), "settlement": c.solver.get("settlement"),
            "solver_info": c.solver.get("info"), "tax_loop_converged": c.solver.get("tax_loop_converged"), "tax_linear_excess": c.solver.get("tax_linear_excess")}


def test_run_all_covers_every_strategy_and_the_ci():
    r = run_all()
    from optengine.config import DEFAULT_CONFIG
    from optengine.strategies import PLANNED
    on = [n for n in PLANNED if DEFAULT_CONFIG["strategies"].get(n, {}).get("on", True) or n == "a1_cvar_options"]   #: was 11 (phase 4); every strategy the config switches on
    assert [x.strategy for x in r.results][0] == "a1_cvar_options" and len(r.results) == len(on), ([x.strategy for x in r.results], on)
    assert all(x.status in ("ok", "skipped", "infeasible", "failed") for x in r.results)
    assert not [x for x in r.results if x.status == "failed"], [(x.strategy, x.reason) for x in r.results if x.status == "failed"]
    assert r.baseline.label == "CI (retain)" and r.baseline.kind == "retain"
    for x in r.results:
        if x.status != "ok":
            assert x.reason, f"{x.strategy}: {x.status} without a reason"


def test_grid_is_never_mutated():
    run_all()
    assert grid_hash(ctx()) == _S["h0"], "a strategy changed the memoised A1 grid"


def test_every_final_book_passes_check_book():
    core = ctx().a1_grid()["core"]
    bad = {}
    for x in run_all().results:
        for c in x.candidates:
            f = [y for y in check_book(core, book(c), c.recipe.floor) if not y.startswith(("solver status", "exact-tax loop", "liquidity reserve short", "tax refund"))]
            if f:
                bad[c.label] = f
    assert not bad, bad


def test_plans_and_a6_are_not_deduplicated():
    r = {x.strategy: x for x in run_all().results}
    for n in ("staged_half_split", "staged_transition", "a6_goals_dp"):
        for c in r[n].candidates:
            assert c.kind in ("plan", "goals_dp")
    hs = r["staged_half_split"].candidates
    if hs:
        assert hs[0].parent and hs[0].extras["staged_plan"]["schema"] == "staged_plan.v1"
    a6 = r["a6_goals_dp"].candidates
    if a6:
        pm = a6[0].extras["policy_map"]
        assert pm["schema"] == "policy_map.v1" and "not comparable with simulation" in pm["p_solvent_day0"]["label"]
        assert np.array(pm["equity_share"]).shape == (pm["years"], len(pm["wealth_grid"]))


def test_half_split_keeps_outside_cash_q3():
    hs = {x.strategy: x for x in run_all().results}["staged_half_split"].candidates
    if not hs:
        return
    c = hs[0]
    cash = float(ctx().profile.intake.household.get("cash_available_for_taxes") or 0.0)
    if not ctx().config["intake"]["cash_for_taxes"]:            #  (OPT-01): default off, the portfolio pays the tax
        cash = 0.0
    assert abs(c.cash_for_taxes_used - min(cash, max(c.tax, 0.0))) < 1e-6
    core = ctx().a1_grid()["core"]
    assert abs(float(c.positions.sum()) - (core.prob.total_value + c.cash_for_taxes_used - c.tax - c.cost)) <= 1.0


def test_deposits_move_like_cash_q1():
    core = ctx().a1_grid()["core"]
    dep = [t for t in core.prob.lots.instrument if str(t).startswith("DEP_")]
    assert dep, "fixture needs a deposit"
    assert all(is_cash(t) for t in dep)
    lots = core.prob.lots
    sells = np.where(lots.instrument.isin(dep), lots.value, 0.0)
    assert core.ticket_charges(sells, {}) == 0.0


def test_tax_interface_q2():
    t = ctx().models.tax
    lots = t.lots
    short = lots[(lots.term == "short") & lots.taxable_on_sale.astype(bool) & (lots.gain_fraction > 0)]
    if len(short):
        lid = short.lot_id.iloc[0]
        s = {lid: float(short.value.iloc[0])}
        assert t.price(s, terms={lid: "long"})["tax_increase"]["total_tax"] <= t.price(s)["tax_increase"]["total_tax"] + 1e-6
    r = t.bracket_room(0.0, 0.005, cap=10_000.0)
    assert isinstance(r, float) and 0.0 <= r <= 10_000.0


def test_run_alone_plan_equals_run_all():
    alone = eng().run(ctx(), "staged_half_split")
    inall = {x.strategy: x for x in run_all().results}["staged_half_split"]
    assert [c.label for c in alone.candidates] == [c.label for c in inall.candidates]
    for a, b in zip(alone.candidates, inall.candidates):
        assert abs(a.tax - b.tax) < 1e-6 and abs(a.metrics["CVaR95_pct"] - b.metrics["CVaR95_pct"]) < 1e-9


def test_failed_strategy_trace_has_no_folders():
    try:
        raise RuntimeError("boom")
    except RuntimeError as e:
        tr = short_trace(e)
    assert "boom" in tr and "\\" not in tr and "/" not in tr.split("|", 1)[1]


def test_skip_and_infeasible_are_typed():
    d = Deps(None, {}, None)
    assert d.skip("why") == [] and d.skipped == "why"
    from optengine.engine import Engine as E
    r = E._result("x", [], d, 0.0)
    assert r.status == "skipped" and r.reason == "why"
    d2 = Deps(None, {}, None)
    d2.notes.append("Benchmark 1/N: no feasible book (infeasible)")
    assert E._result("x", [], d2, 0.0).status == "infeasible"
    with raises(ValueError):
        eng().run_all(ctx(), finisher="both")


if __name__ == "__main__":
    run_tests(globals())
