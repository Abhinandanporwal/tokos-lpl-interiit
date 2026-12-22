"""4 Dec 2026: (1) bank deposits and CDs are never sold or moved by the optimiser (the transition engine follows the record's own accounts and refuses a plan that moves money between accounts, so
the proceeds of a sold savings account put into the brokerage account made most proposals unpriceable); (2) the emergency reserve is CASH only: bank deposits, CDs and money-market funds; an ETF
(short Treasuries, short bonds, even a T-bill ETF) is not cash.
Fixture FIX_4302 holds an in-scope bank deposit. SYNTHETIC inputs only. Run: python tests/test_cash_reserve_pin.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))

from _harness import run_tests  # noqa: E402
from compare_steps import DATA_ROOT, inputs_of  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine import config as C  # noqa: E402
from optengine.core.solver import Core  # noqa: E402

H = "FIX_4302"
_S = {}


def core():
    if "core" not in _S:
        _S["core"] = Core(Engine(DATA_ROOT).prepare(*inputs_of(H)))
    return _S["core"]


def test_the_reserve_sleeves_are_cash_only():
    assert C.get(C.DEFAULT_CONFIG, "screening.reserve_sleeves") == ["cash"], C.get(C.DEFAULT_CONFIG, "screening.reserve_sleeves")
    assert C.get(C.DEFAULT_CONFIG, "screening.reserve_excludes_etfs") is True


def test_only_cash_counts_as_reserve_not_short_bond_etfs():
    inst = core().screen.instruments.set_index("instrument")
    res = inst[inst.is_reserve.astype(bool)]
    assert len(res) > 0 and set(res.sleeve) == {"cash"}, set(res.sleeve)
    for t in ("BSV", "SHY", "BIL", "SGOV", "VGSH", "IEF"):                    # short bond / Treasury / T-bill ETFs: never the reserve
        if t in inst.index:
            assert not bool(inst.loc[t, "is_reserve"]), t


def test_deposit_and_cd_lots_are_unsellable_and_pinned():
    c = core()
    lots = c.prob.lots
    dep = lots.instrument.astype(str).str.startswith("DEP_")
    assert dep.any(), "fixture must hold an in-scope bank deposit"
    assert not lots.loc[dep, "sellable"].astype(bool).any()
    pin = dict(zip(lots.lot_id, c._pinned_lots()))
    assert all(pin[x] for x in lots.loc[dep, "lot_id"])


def test_a_solve_never_sells_a_deposit():
    c = core()
    sol = c.solve_one(2.0, 1.0)
    assert sol["status"] in ("optimal", "optimal_inaccurate"), sol["status"]
    lots = c.prob.lots
    dep_ids = set(lots.loc[lots.instrument.astype(str).str.startswith("DEP_"), "lot_id"])
    sold = {lid: v for lid, v in (sol.get("sells") or {}).items() if lid in dep_ids and v > 1e-6}
    assert not sold, sold


if __name__ == "__main__":
    run_tests({k: v for k, v in globals().items() if k.startswith("test_")})
