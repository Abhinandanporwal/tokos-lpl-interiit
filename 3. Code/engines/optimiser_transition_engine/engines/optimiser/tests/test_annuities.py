""" (1 Dec 2026): items O4 and O5 of the engine update plan - what the optimiser believes about a HELD variable or indexed annuity.
Before: a held variable annuity earned exactly 0% with no market exposure and a flat weekly history; a held indexed annuity was LOCKED (kept, never sold) and also earned 0%.
Now (only with the synthetic annuity package, LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT; without it every test below that needs it is skipped and the old behaviour stands):
  variable  a market row from the funds it holds (the client's own labelled blend, else the package's default allocation), an expected return = the funds' less the contract's charges, a weekly history = the
            funds' less the contract charges / 52, variance and covariances from the funds
  indexed   unlocked when its crediting term is ONE year: its scenario return is the credit of each scenario's index return by the contract's terms; a longer term (a six-year RILA) stays locked

Run: python tests/test_annuities.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _harness import run_tests, skip  # noqa: E402
from _paths import DATA_ROOT, inputs_of  # noqa: E402
from optengine.lib import synth_link as SL  # noqa: E402
from optengine.lib.m1_screening import va_market_row  # noqa: E402
from optengine.lib.risk_rule import annuity_weekly_maps, portfolio_weekly  # noqa: E402

HAVE = bool(os.environ.get("LPL_ANNUITY_SYNTH_PKG") and os.environ.get("LPL_ANNUITY_SYNTH_DATA_ROOT"))
_S: dict = {}


def need_package():
    if not HAVE:
        skip("needs LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT")


# ------------------------------------------------------------------ unit level (no engine run)
def uu_stub():
    return pd.DataFrame({"expense_ratio": [0.0010, 0.0020, 0.0030]}, index=["AAA", "BBB", "CCC"])


def test_va_row_charges_the_contract_and_the_funds_of_a_stated_allocation():
    a = {"va_blend": {"AAA": 0.5, "BBB": 0.5}, "va_contract_charge": 0.0200, "va_unknown_allocation": False}
    legs, er = va_market_row(a, uu_stub())
    assert legs == {"AAA": 0.5, "BBB": 0.5}
    assert abs(er - (0.0200 + 0.5 * 0.0010 + 0.5 * 0.0020)) < 1e-12                      # contract charges + the funds' own expense ratios, as a plain holding of those funds would pay


def test_va_row_of_the_default_allocation_charges_the_contract_only():
    a = {"va_blend": {"AAA": 1.0}, "va_contract_charge": 0.0310, "va_unknown_allocation": True}      # the sub-account fee stands in for the funds' fees
    legs, er = va_market_row(a, uu_stub())
    assert legs == {"AAA": 1.0} and abs(er - 0.0310) < 1e-12


def test_va_row_drops_funds_without_data_and_renormalises_or_gives_up():
    a = {"va_blend": {"AAA": 0.6, "ZZZ": 0.4}, "va_contract_charge": 0.02, "va_unknown_allocation": True}
    legs, _ = va_market_row(a, uu_stub())
    assert legs == {"AAA": 1.0}
    assert va_market_row({"va_blend": {"ZZZ": 1.0}, "va_contract_charge": 0.02}, uu_stub()) == ({}, None)
    assert va_market_row({"va_blend": None}, uu_stub()) == ({}, None)
    assert va_market_row({"va_blend": {"AAA": 1.0}}, uu_stub()) == ({}, None)               # no charge computed: the old rule


def test_weekly_history_of_a_variable_annuity_is_its_funds_less_the_charges_over_52():
    wk = pd.DataFrame({"AAA": [0.01, -0.02, 0.015, 0.0], "BBB": [0.0, 0.01, -0.01, 0.02]}, index=pd.period_range("2024-01-05", periods=4, freq="W-FRI"))
    pos_fund = pd.Series({("AAA", "taxable"): 100.0})
    pos_va = pd.Series({("H1", "nq_annuity"): 100.0})
    proxies = {"H1": {"AAA": 1.0}}
    const, drag = annuity_weekly_maps({"H1": {"va_contract_charge": 0.0312, "product_type": "variable_annuity"}}, proxies, 0.0)
    assert const == {} and drag == {"H1": 0.0312}
    r_fund, _ = portfolio_weekly(pos_fund, wk, proxies, {}, {})
    r_va, m = portfolio_weekly(pos_va, wk, proxies, const, drag)
    assert m == 1.0
    assert np.allclose(r_va.values, r_fund.values - 0.0312 / 52)                          # exactly the funds' series less the charge a week
    assert np.isclose(r_va.std(), r_fund.std())                                           # the same risk rows: a constant does not change the volatility


def test_a_fixed_annuity_and_a_variable_one_without_funds_keep_the_flat_history():
    const, drag = annuity_weekly_maps({"F": {"r_expected": 0.04}, "V": {"va_contract_charge": 0.03}}, {}, 0.0)
    assert const == {"F": 0.04, "V": 0.0} and drag == {}                                  # V has no funds in the proxies: the old flat line (0% base) stands


def test_index_credits_follow_the_contracts_own_payoff():
    need_package()
    S = SL.synth()
    fia = S.indexed.solve_terms("2026-11-07", "FIA_CAP_1Y")
    c = SL.index_credits([-0.4, -0.05, 0.0, 0.03, 0.5], fia)
    assert c.min() >= 0.0 and abs(c.max() - fia["cap"]) < 1e-12 and abs(c[3] - 0.03) < 1e-12            # an FIA never loses, pays the index up to its cap
    rila = S.indexed.solve_terms("2026-11-07", "RILA_BUFFER10_1Y")
    c = SL.index_credits([-0.30, -0.05, 0.05], rila)
    assert abs(c[0] - (-0.20)) < 1e-12 and c[1] == 0.0 and abs(c[2] - 0.05) < 1e-12                      # a 10% buffer absorbs the first 10% of loss


# ------------------------------------------------------------------ engine level (a prepared client)
def prepared(household):
    if household not in _S:
        if not (DATA_ROOT / "ASSET_DATA_FINAL").exists():
            skip("no data root")
        from optengine import Engine
        _S[household] = Engine(DATA_ROOT).prepare(*inputs_of(household))
    return _S[household]


def test_a_held_variable_annuity_moves_with_its_funds_and_pays_its_charges():
    need_package()
    c = prepared("GEN_4308")
    ann = c.profile.intake.annuities
    t = next(k for k, v in ann.items() if v.get("annuity_type") == "variable")
    mi = c.market.mi
    row = mi.B.loc[t]
    legs = {k: v for k, v in row.items() if v != 0}
    assert legs and abs(sum(legs.values()) - 1.0) < 1e-9, legs                              # a market row that adds to one
    assert c.market.proxies.get(t) is not None                                                # and a weekly history from its funds
    assert mi.sigma.loc[t, t] > 0                                                              # risk: it is no longer a riskless line
    a = ann[t]
    assert mi.er[t] >= a["va_contract_charge"] - 1e-12                                         # it pays at least its contract charges
    if len(legs) == 1 and next(iter(legs)) in mi.mu.index:
        f = next(iter(legs))
        assert abs(mi.mu[t] - mi.mu[f]) < 1e-12                                                # the same expected return before costs as the fund it holds
        assert abs((mi.mu_after.loc[t, "nq_annuity"] if "nq_annuity" in mi.mu_after else mi.mu_after.loc[t, "tax_deferred"]) - (mi.mu[f] - mi.er[t])) < 1e-9
    assert any("Variable annuities (V17 O4)" in line for line in mi.log)


def test_the_variable_annuity_is_still_sellable_whole_and_never_bought():
    need_package()
    c = prepared("GEN_4308")
    inst = c.universe.screen.instruments.set_index("instrument")
    t = next(k for k, v in c.profile.intake.annuities.items() if v.get("annuity_type") == "variable")
    assert bool(inst.loc[t, "is_annuity"]) and not bool(inst.loc[t, "buy_allowed"])


def test_a_one_year_indexed_contract_is_unlocked_and_credits_its_scenarios():
    need_package()
    c = prepared("FIX_4309_qof_indexed")
    ann = c.profile.intake.annuities
    t = next((k for k, v in ann.items() if v.get("annuity_type") in ("fixed_indexed", "index_linked")), None)
    if t is None:
        skip("no indexed contract in this fixture")
    a = ann[t]
    lots = c.profile.intake.lots
    held = lots[lots.instrument == t]
    if a.get("index_term_years") != 1:
        assert bool(held.locked.all()), "a longer term stays locked"
        return
    mi = c.market.mi
    k = list(mi.instruments).index(t)
    credits = mi.scen[:, k]
    assert a["r_expected"] is not None and abs(credits.mean() - a["r_expected"]) < 1e-9        # its expected return is the mean credit of the scenarios
    assert credits.min() >= -0.5 and credits.std() > 0                                        # a payoff that moves with the index
    assert mi.sigma.loc[t, t] > 0                                                              # variance from its own credits
    assert not bool(held.locked.any())                                                         # no longer kept by force


def test_without_the_package_the_old_behaviour_stands():
    keep = {k: os.environ.pop(k, None) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
    SL.reset()
    try:
        from optengine.lib.m0_intake import _synth_annuity_terms
        acct = {"account_facts": {"annuity": {"annuity_type": "variable"}}}
        assert _synth_annuity_terms(acct, {"holding_id": "H1"}, "2026-11-07") == {}
    finally:
        for k, v in keep.items():
            if v:
                os.environ[k] = v
        SL.reset()


def test_the_finisher_catches_a_partial_annuity_sale_whatever_the_rank_of_the_option():
    from optengine.finishers.relax_round import partial_whole_sale, round_plan
    lots = pd.DataFrame({"lot_id": ["L1", "L2", "L3"], "holding_id": ["H1", "H2", "H2"], "product_type": ["etf", "indexed_annuity", "indexed_annuity"],
                         "is_annuity": [False, True, True], "value": [1000.0, 60000.0, 40000.0], "locked": [False, False, False], "sellable": [True, True, True]})
    assert not partial_whole_sale(lots, {"L1": 400.0})                                    # a partial sale of a plain fund is fine
    assert partial_whole_sale(lots, {"L2": 60000.0, "L3": 25000.0})                       # 85% of a contract is a partial surrender (the transition engine refuses it, D100)
    assert not partial_whole_sale(lots, {"L2": 60000.0, "L3": 40000.0})                   # the whole contract
    assert not partial_whole_sale(lots, {})                                               # nothing sold
    plan = round_plan(lots, {"L2": 60000.0, "L3": 25000.0}, 250.0, False)
    assert plan["H2"][0] == "all"                                                         # rounded to a full sale (at least half sold)
    assert round_plan(lots, {"L2": 30000.0}, 250.0, False)["H2"][0] == "none"            # under half: kept
    from optengine.finishers.relax_round import flip_partial_whole
    flipped = flip_partial_whole(plan, lots, {"L2": 60000.0, "L3": 25000.0})
    assert flipped["H2"][0] == "none" and flipped["H1"][0] == plan["H1"][0]               # the retry turns only the partly sold contract the other way


if __name__ == "__main__":
    run_tests(globals())
