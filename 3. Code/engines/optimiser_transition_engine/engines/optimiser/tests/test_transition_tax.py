"""D-032 (19 Nov 2026): the optimiser's switch-year tax taken from the transition engine (TransitionTaxModel). Hand-checkable properties, no LP solve.

Run: python tests/test_transition_tax.py
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _harness import run_tests  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.config import DEFAULT_CONFIG  # noqa: E402
from optengine.interfaces.tax import DefaultTaxModel, TaxModel  # noqa: E402
from optengine.interfaces.transition_tax import TransitionTaxModel  # noqa: E402

PROJECT = ROOT.parents[2]
DATA_ROOT = Path(__import__("os").environ.get("OPTENGINE_DATA_ROOT") or PROJECT / "INTEGRATION_2026-11-17" / "data" / "unzipped")
CLIENTS = Path(__import__("os").environ.get("OPTENGINE_CLIENTS_100") or PROJECT / "CLIENTS_100_2026-11-16")      #: $OPTENGINE_CLIENTS_100 first; the 100 profiles in the CURRENT schemas (the old tests/fixtures_final are persona 0.9 and fail intake)
_S: dict = {}


def inputs_of(cid: str):
    return CLIENTS / "personas" / f"{cid}.json", CLIENTS / "ci" / f"{cid}_ci.json"


def _ctx(model: str, fixture: str = "CL001"):
    k = (model, fixture)
    if k not in _S:
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["tax"]["model"] = model
        _S[k] = Engine(DATA_ROOT, config=cfg).prepare(*inputs_of(fixture))
    return _S[k]


def _tm(fixture="CL001") -> TransitionTaxModel:
    return _ctx("transition", fixture).models.tax


def _independent(tm, st=0.0, lt=0.0, coll=0.0, ordinary=0.0):
    """the transition engine's own tax calls, written here from the engine's API, not from the adapter"""
    from transition.taxmodel import Events, marginal
    return marginal(tm.tp, tm.base_t, Events(st=st, lt=lt, coll=coll, ordinary=ordinary, nii_extra=ordinary))["total"]


def test_switch_selects_the_model_and_default_is_unchanged():
    assert DEFAULT_CONFIG["tax"]["model"] == "old"
    assert type(_ctx("old").models.tax) is DefaultTaxModel
    t = _ctx("transition").models.tax
    assert isinstance(t, TransitionTaxModel) and isinstance(t, TaxModel)


def test_empty_trade_list_costs_nothing():
    tm = _tm()
    p = tm.price({})
    assert abs(p["tax_increase"]["total_tax"]) < 1e-9 and p["model"] == "transition_engine_taxmodel"


def test_price_of_a_realised_gain_equals_the_transition_engines_own_tax():
    tm = _tm()
    lots = tm.lots
    cand = lots[(lots.taxable_on_sale == True) & (lots.gain_fraction > 0.05) & (lots.value > 1000) & (lots.get("locked", False) == False)]       # noqa: E712
    assert len(cand), "fixture has no taxable gain lot"
    for term in ("short", "long"):
        c = cand[cand.term == term]
        if not len(c):
            continue
        lid, row = c.iloc[0].lot_id, c.iloc[0]
        s = 0.5 * float(row.value)
        g = float(row.gain_fraction) * s
        p = tm.price({lid: s})
        coll = tm._collectible(row.instrument) and term == "long"
        want = _independent(tm, st=g if term == "short" else 0.0, lt=g if term == "long" else 0.0, coll=g if coll else 0.0)
        assert abs(p["tax_increase"]["total_tax"] - want) < 1e-6, (term, p["tax_increase"]["total_tax"], want)
        assert abs(p["realised_st" if term == "short" else "realised_lt"] - g) < 1e-6


def test_price_is_monotone_in_the_sale_and_a_loss_never_raises_it():
    tm = _tm()
    lots = tm.lots
    gain = lots[(lots.taxable_on_sale == True) & (lots.gain_fraction > 0.05) & (lots.value > 1000)].iloc[0]       # noqa: E712
    a = tm.price({gain.lot_id: 0.25 * gain.value})["tax_increase"]["total_tax"]
    b = tm.price({gain.lot_id: 0.75 * gain.value})["tax_increase"]["total_tax"]
    assert 0.0 <= a <= b + 1e-9
    loss = lots[(lots.taxable_on_sale == True) & (lots.gain_fraction < -0.02) & (lots.value > 1000)]       # noqa: E712
    if len(loss):
        both = tm.price({gain.lot_id: 0.75 * gain.value, loss.iloc[0].lot_id: loss.iloc[0].value})["tax_increase"]["total_tax"]
        assert both <= b + 1e-9, "selling a loss lot raised the tax"


def test_a_sale_in_a_non_taxable_account_realises_nothing():
    tm = _tm()
    lots = tm.lots
    ded = lots[(lots.taxable_on_sale == False) & (lots.value > 1000)]       # noqa: E712
    if not len(ded):
        return
    p = tm.price({ded.iloc[0].lot_id: float(ded.iloc[0].value)})
    assert p["realised_st"] == 0.0 and p["realised_lt"] == 0.0 and abs(p["tax_increase"]["total_tax"]) < 1e-9 + p["annuity_ordinary"]


def test_linearise_makes_rate_times_coefficient_the_transition_rate():
    tm = _tm()
    old = _ctx("old").models.tax
    lots = tm.lots
    lin_new, lin_old = tm.linearise(lots), old.linearise(lots)
    tr, m4 = tm.transition_rates(), tm._rates
    assert (lin_new["short"].values == lin_old["short"].values).all(), "the term flags must be untouched"
    short = lin_new["short"].values
    coll = np.array([tm._collectible(i) for i in lots.instrument])
    for mask, a, b in ((short, tr["st"], m4["st_gain"]), (~short & ~coll, tr["lt"], m4["lt_gain"]), (~short & coll, tr["coll"], m4["lt_gain"])):
        if mask.any() and b > 1e-9 and a > 0:
            got = lin_new["gain"].values[mask] * b
            want = lin_old["gain"].values[mask] * a
            assert np.allclose(got, want, atol=1e-9), (a, b)


def test_a_collectible_lot_is_scaled_by_the_collectible_rate_and_its_rate_is_capped_at_28pc():
    tm = _tm()
    tr = tm.transition_rates()
    assert 0.0 < tr["coll"] <= 0.28 + 0.038 + 0.10 + 1e-9, tr                     # 28% cap + NIIT 3.8% + state, bounded
    lots = tm.lots.iloc[:1].copy()
    lots["instrument"], lots["term"], lots["gain_fraction"], lots["taxable_on_sale"], lots["collectible_stated"] = "GLD", "long", 0.4, True, None
    plain = lots.copy()
    plain["instrument"] = "VTI"
    assert not tm._collectible("VTI", None) and tm._collectible("GLD", None)
    assert not tm._collectible("GLD", False) and tm._collectible("VTI", True), "the CI's own statement must win over the ticker list"
    g_coll, g_plain = tm.linearise(lots)["gain"].iloc[0], tm.linearise(plain)["gain"].iloc[0]
    assert tm._collectible("GLD") and not tm._collectible("VTI")
    assert abs(g_coll * tm._rates["lt_gain"] - 0.4 * tr["coll"]) < 1e-9 and abs(g_plain * tm._rates["lt_gain"] - 0.4 * tr["lt"]) < 1e-9
    assert tr["coll"] >= tr["lt"] - 1e-9, "a collectible gain is never taxed below a plain long-term gain"


def test_price_of_a_collectible_sale_uses_the_28pc_regime():
    tm = _tm()
    lots = tm.lots.copy()
    lots["collectible_stated"] = lots["collectible_stated"].astype(object)
    lots.loc[lots.index[0], ["instrument", "term", "gain_fraction", "taxable_on_sale", "value", "collectible_stated"]] = ["GLD", "long", 0.5, True, 100000.0, None]
    keep, tm.lots = tm.lots, lots
    try:
        lid = lots.iloc[0].lot_id
        p = tm.price({lid: 100000.0})
        assert abs(p["realised_collectible"] - 50000.0) < 1e-6
        assert abs(p["tax_increase"]["total_tax"] - _independent(tm, lt=50000.0, coll=50000.0)) < 1e-6
        assert p["tax_increase"]["total_tax"] >= _independent(tm, lt=50000.0) - 1e-6
    finally:
        tm.lots = keep                                   # the model is shared by the other tests


def test_a_later_year_base_falls_back_to_m4():
    tm, old = _tm(), _ctx("old").models.tax
    lots = tm.lots
    lid = lots[(lots.taxable_on_sale == True) & (lots.gain_fraction > 0.05) & (lots.value > 1000)].iloc[0]       # noqa: E712
    a = tm.price({lid.lot_id: 0.5 * lid.value}, base=copy.deepcopy(old._base_income))["tax_increase"]["total_tax"]     # M4 price mutates the base it is given: a copy each
    b = old.price({lid.lot_id: 0.5 * lid.value}, base=copy.deepcopy(old._base_income))["tax_increase"]["total_tax"]
    assert abs(a - b) < 1e-9


def test_yearly_parts_stay_m4():
    tm, old = _tm(), _ctx("old").models.tax
    assert tm.marginal_rates() == old.marginal_rates() and tm.retirement_rate() == old.retirement_rate()
    assert tm.agi() == old.agi() and tm.federal_bracket_rate() == old.federal_bracket_rate()


def test_bracket_room_is_finite_non_negative_and_capped():
    tm = _tm()
    r = tm.bracket_room(0.0, 0.01)
    assert 0.0 <= r < np.inf
    assert tm.bracket_room(0.0, 0.01, cap=5000.0) <= 5000.0 + 1e-9


def test_other_households_build_and_price():
    for fx in ("CL002", "CL076", "CL089", "CL052", "CL079"):
        tm = _tm(fx)
        tr = tm.transition_rates()
        assert all(0.0 <= v < 1.0 for v in tr.values()), (fx, tr)
        lots = tm.lots[(tm.lots.taxable_on_sale == True) & (tm.lots.value > 500)]       # noqa: E712
        if len(lots):
            p = tm.price({lots.iloc[0].lot_id: float(lots.iloc[0].value)})
            assert np.isfinite(p["tax_increase"]["total_tax"]), fx


def test_stated_net_figures_replace_the_gross_ones_in_the_optimisers_intake():
    """D-034 (persona schema 0.13.0): a self-employed person's income is the stated net profit; a rental / business / royalty stream's amount is the stated net amount; nothing else changes"""
    from optengine.lib.m0_intake import earned_income_of, other_income_net
    se = {"earned_income": {"annual_gross": 100000.0, "self_employed": True, "annual_net_profit": 60000.0}}
    assert earned_income_of(se) == 60000.0
    assert earned_income_of({"earned_income": {"annual_gross": 100000.0, "self_employed": True}}) == 100000.0, "not stated: the gross, as before"
    assert earned_income_of({"earned_income": {"annual_gross": 100000.0, "self_employed": False, "annual_net_profit": 5.0}}) == 100000.0, "an employee's gross is never replaced"
    assert earned_income_of({"earned_income": {"annual_gross": 100000.0, "self_employed": True, "annual_net_profit": 0.0}}) == 0.0, "a stated zero is a statement"
    rows = other_income_net([{"type": "rental", "annual_amount": 20000.0, "net_annual_amount": 12000.0}, {"type": "rental", "annual_amount": 9000.0},
                             {"type": "pension", "annual_amount": 7000.0, "net_annual_amount": 1.0}])
    assert [r["annual_amount"] for r in rows] == [12000.0, 9000.0, 7000.0]


if __name__ == "__main__":
    run_tests(globals())
