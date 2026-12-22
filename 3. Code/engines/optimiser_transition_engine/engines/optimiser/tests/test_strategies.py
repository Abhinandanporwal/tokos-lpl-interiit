"""Phase 6: a contract test per strategy (11) and per finisher (2) on one SYNTHETIC generator  household (seed 7105; the
locked-lot fixture FIX_4302 when the generator is absent). What every strategy must satisfy, by rule (no household-specific
numbers): a typed status with a reason when it is not ok, frozen Candidates with unique labels, books that pass check_book,
the memoised A1 grid never mutated, and the finishers returning valid books. The v4.3 parity gate is tools/compare_strategies.py.

Run: python tests/test_strategies.py   (about 8 minutes: one household, run_all + the finishers on A1)
"""
from __future__ import annotations

import dataclasses
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _gen import household  # noqa: E402
from _harness import raises, run_tests  # noqa: E402
from _paths import DATA_ROOT, inputs_of  # noqa: E402
from optengine import Engine, list_strategies  # noqa: E402
from optengine.core.check_book import check_book  # noqa: E402
from optengine.strategies import KINDS, PLANNED, registry  # noqa: E402
from optengine.config import DEFAULT_CONFIG  # noqa: E402

_S: dict = {}
STATUS = ("ok", "skipped", "infeasible", "failed")


def eng():
    if "e" not in _S:
        _S["e"] = Engine(DATA_ROOT)
    return _S["e"]


def ctx():
    if "c" not in _S:
        try:
            _S["c"] = eng().prepare(*household(7105))
        except Exception as e:     # the harness Skip: no generator next to this package -> the fixture
            if type(e).__name__ != "Skip":
                raise
            _S["c"] = eng().prepare(*inputs_of("FIX_4302"))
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
            "solver_info": c.solver.get("info"), "tax_loop_converged": c.solver.get("tax_loop_converged"),
            "tax_linear_excess": c.solver.get("tax_linear_excess")}


def flags_of(c, core) -> list:
    return [f for f in check_book(core, book(c), c.recipe.floor) if not f.startswith(("solver status", "exact-tax loop", "liquidity reserve short", "tax refund"))]


# ------------------------------------------------------------------ registry
def test_registry_lists_the_fifteen_in_run_order():
    reg = registry()
    assert tuple(reg) == PLANNED and len(PLANNED) == 15
    for n, m in reg.items():
        assert m.KIND in KINDS and m.NAME == n and callable(m.applies) and callable(m.build) and m.NEEDS
    assert all(r["built"] for r in list_strategies())


def test_applies_answers_with_a_reason():
    for n, m in registry().items():
        ok, why = m.applies(ctx())
        assert isinstance(ok, bool) and isinstance(why, str), (n, ok, why)
        if not ok:
            assert why, f"{n}: not applicable without a reason"


# ------------------------------------------------------------------ run_all: every strategy, one contract
def test_every_strategy_reports_a_typed_status_with_a_reason():
    r = run_all()
    on = [n for n in PLANNED if DEFAULT_CONFIG["strategies"].get(n, {}).get("on", True) or n == "a1_cvar_options"]   #: a strategy switched off in the config (a10_inplan) is not run
    assert [x.strategy for x in r.results] == on, ([x.strategy for x in r.results], on)
    for x in r.results:
        assert x.status in STATUS, (x.strategy, x.status)
        if x.status != "ok":
            assert x.reason, f"{x.strategy}: {x.status} without a reason"
        if x.status == "ok":
            assert x.candidates, f"{x.strategy}: ok without a candidate"
    assert not [x for x in r.results if x.status == "failed"], [(x.strategy, x.reason) for x in r.results if x.status == "failed"]
    assert r.baseline.label == "CI (retain)" and r.baseline.kind == "retain" and r.baseline.tax == 0.0


def test_candidates_are_frozen_labelled_and_unique():
    r = run_all()
    labels = [c.label for x in r.results for c in x.candidates]
    assert len(labels) == len(set(labels)), "two candidates share a label"
    for x in r.results:
        for c in x.candidates:
            assert c.strategy == x.strategy and c.kind and (c.positions >= -1e-6).all(), (x.strategy, c.label)
            assert c.metrics["CVaR95_pct"] == c.metrics["CVaR95_pct"] and "expected_after_tax_return" in c.metrics
            with raises(dataclasses.FrozenInstanceError):
                c.label = "changed"


def test_every_strategy_book_passes_check_book():
    core = ctx().a1_grid()["core"]
    bad = {c.label: f for x in run_all().results for c in x.candidates if (f := flags_of(c, core))}
    assert not bad, bad


def test_no_strategy_mutates_the_memoised_grid():
    run_all()
    assert grid_hash(ctx()) == _S["h0"], "a strategy changed the A1 grid"


# ------------------------------------------------------------------ the finishers
def test_finishers_return_valid_books():
    core = ctx().a1_grid()["core"]
    for f in ("relax_round", "milp", None):
        x = eng().run(ctx(), "a1_cvar_options", finisher=f)
        assert x.status in STATUS and (x.status == "ok" or x.reason), (f, x.status)
        bad = {c.label: v for c in x.candidates if (v := flags_of(c, core))}
        assert not bad, (f, bad)
    with raises(ValueError):
        eng().run(ctx(), "a1_cvar_options", finisher="both")


def test_the_worked_example_of_the_how_to_runs_through_the_engine():
    """docs/HOW_TO_ADD_A_STRATEGY.md: a new strategy is one module with NAME, KIND, NEEDS, applies, build; the registry's own
    check accepts it and Engine._build runs it on the shared core like any built-in."""
    import example_70_30 as ex
    from optengine.strategies import _check
    from optengine.strategies._common import Deps
    _check(ex)
    g = ctx().a1_grid()
    res = eng()._build(ctx(), ex, Deps(g["core"], g["ci_eval"], None))
    assert res.status in STATUS and res.status != "failed" and (res.status == "ok" or res.reason), (res.status, res.reason)
    assert not [f for c in res.candidates for f in flags_of(c, g["core"])]


def test_a_strategy_can_be_switched_off_in_the_config():
    off = Engine(DATA_ROOT, config={"strategies.a3_erc.on": False})
    assert off._on("a3_erc") is False and off._on("a3_hrp") is True


if __name__ == "__main__":
    run_tests(globals())
