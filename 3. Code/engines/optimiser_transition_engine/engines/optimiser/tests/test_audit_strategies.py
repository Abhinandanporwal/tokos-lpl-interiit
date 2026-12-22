"""Strategy audit regression tests (staged plans' settlement, run_all robustness, A6 day-0 limit, A5 dropped classes).
One SYNTHETIC generator  household (seed 7105; skipped when the generator is absent) and one shared A1 grid.
Run: python tests/test_audit_strategies.py   (a few minutes: one grid)"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _gen import household  # noqa: E402
from _harness import run_tests  # noqa: E402
from _paths import DATA_ROOT  # noqa: E402
from optengine import Engine  # noqa: E402
from optengine.contracts import Context  # noqa: E402
from optengine.core import solver as S  # noqa: E402
from optengine.core.check_book import check_book  # noqa: E402
from optengine.strategies import a5_glide_path, a6_goals_dp  # noqa: E402
from optengine.strategies._common import Deps  # noqa: E402

_S: dict = {}
ONLY_EW = {f"strategies.{n}.on": False for n in ("benchmark_60_40", "benchmark_target_date", "a3_hrp", "a3_erc",
                                                    "a5_glide_path", "a4_tips_floor")}


def eng():
    if "e" not in _S:
        _S["e"] = Engine(DATA_ROOT, config=ONLY_EW)
    return _S["e"]


def ctx():
    if "c" not in _S:
        _S["c"] = eng().prepare(*household(7105))        # Skip when the generator is absent (no vacuous pass)
    return _S["c"]


def _book(c):
    return {"positions": c.positions, "sells": c.sells, "buys": c.buys, "tax": c.tax, "cost": c.cost,
            "cash_used": c.cash_for_taxes_used, "pot_costs": c.solver.get("pot_costs"), "settlement": c.solver.get("settlement"),
            "solver_info": c.solver.get("info"), "tax_loop_converged": c.solver.get("tax_loop_converged"),
            "tax_linear_excess": c.solver.get("tax_linear_excess")}


def test_staged_plans_settle_with_the_cores_floors_and_pins():
    c = ctx()
    calls = []
    orig = S.apply_pot_deltas

    def spy(*a, **k):
        calls.append(k.get("out_room"))
        return orig(*a, **k)
    S.apply_pot_deltas = spy
    try:
        res = [eng().run(c, n, finisher=None) for n in ("staged_half_split", "staged_transition")]
    finally:
        S.apply_pot_deltas = orig
    assert calls and all(x is not None for x in calls), "a staged settlement ran without the core's out_room"
    core = c.a1_grid()["core"]
    pinned = core._pinned_value()
    n = 0
    a1 = list(eng().run(c, "a1_cvar_options", finisher=None).candidates)
    for r in res:
        for cd in r.candidates:
            n += 1
            for k, v in pinned.items():
                assert cd.positions.get(k, 0.0) >= v - 0.01, f"{cd.label}: pinned {k} trimmed"
            log = cd.solver.get("settlement") or {}
            assert not any("implied_sales" in v for v in log.values()), "unrecorded implied sales left in the log"
            flag = lambda x: [f for f in check_book(core, _book(x)) if "off by" in f or "not self-financing" in f
                              or "could not be settled" in f]
            par = next((o for o in a1 if o.label == cd.parent), None)      # a flag the parent option already has is the core's
            bad = [f for f in flag(cd) if par is None or f not in flag(par)]
            assert not bad, (cd.label, bad)
    assert n, "no staged plan on this household: the test would be vacuous"


def test_run_all_survives_a_failed_grid_and_honours_the_a1_switch():
    c = ctx()
    c.a1_grid()                                           # warm (memo)
    orig = Context.a1_grid

    def boom(self, solve=None):
        raise RuntimeError("grid exploded")
    Context.a1_grid = boom
    try:
        run = eng().run_all(c, finisher=None)
    finally:
        Context.a1_grid = orig
    st = {r.strategy: r for r in run.results}
    assert st["a1_cvar_options"].status == "failed" and "grid exploded" in st["a1_cvar_options"].reason
    for n in ("staged_half_split", "staged_transition", "a6_goals_dp"):
        assert st[n].status == "skipped" and "A1 failed" in st[n].reason, (n, st[n])
    assert st["benchmark_equal_weight"].status in ("ok", "skipped", "infeasible") and st["benchmark_equal_weight"].reason is not None
    assert run.baseline.label == "CI (retain)"
    off = Engine(DATA_ROOT, config={**ONLY_EW, "strategies.a1_cvar_options.on": False, "strategies.benchmark_equal_weight.on": False})
    run2 = off.run_all(c, finisher=None)
    st2 = {r.strategy: r for r in run2.results}
    assert st2["a1_cvar_options"].status == "skipped" and "switched off" in st2["a1_cvar_options"].reason
    assert not st2["staged_half_split"].candidates and not st2["staged_transition"].candidates


def test_a6_never_starts_from_a_ci_above_the_loss_limit():
    c = ctx()
    core, ci_eval = c.a1_grid()["core"], c.a1_grid()["ci_eval"]
    deps = Deps(core, dict(ci_eval, meets_risk_limit=False), None)
    out = a6_goals_dp.build(c, deps)
    if not out:
        assert deps.skipped, "A6 built nothing and gave no reason"
        return
    pm = out[0].extras["policy_map"]
    assert pm["day0_book"] != "CI (retain)", "A6 started from a CI that breaks the loss limit"
    assert any("breaks a hard limit" in f for f in out[0].flags)


def test_a5_market_split_reports_the_classes_it_drops():
    mw = {"classes": {"us_equity": {"proxy_sleeve": "us_total_market", "value_tn": 3.0},
                      "gold": {"proxy_sleeve": "gold", "value_tn": 1.0},
                      "us_taxable_bonds": {"proxy_sleeve": "us_aggregate", "value_tn": 2.0}}}
    dropped = []
    g, d = a5_glide_path.market_split({"us_total_market", "us_aggregate"}, {"us_aggregate", "cash"}, mw, dropped)
    assert dropped == ["gold"] and abs(sum(g.values()) - 1) < 1e-12 and abs(sum(d.values()) - 1) < 1e-12


def test_bracket_plan_charges_second_tickets_only_on_split_holdings():     # Q-S1
    import numpy as np
    import pandas as pd
    from types import SimpleNamespace as N
    from optengine.strategies import staged_transition as st
    lots = pd.DataFrame({"lot_id": ["L1", "L2", "L3"], "instrument": ["X", "X", "Y"], "account_bucket": ["taxable"] * 3})
    core = N(prob=N(lots=lots), ticket_charges_by_pot=lambda sells, buys: {"taxable": float((np.asarray(sells) > 1).sum())})
    # X sold in both years (L1 now, L2 later): one extra ticket; Y only deferred: its one ticket just moves
    assert st.second_year_tickets(core, {"L1": 100.0}, {"L2": 50.0, "L3": 70.0}) == {"taxable": 1.0}
    assert st.second_year_tickets(core, {"L1": 100.0}, {"L3": 70.0}) == {"taxable": 0.0}


def test_a6_day0_wealth_adds_back_the_tax_on_realised_gain():                # Q-S2
    from types import SimpleNamespace as N
    core = N(rates={"lt_gain": 0.15})
    p = {"sol": {"tax_detail": {"realised_st": 100.0, "realised_lt": 300.0}}}
    assert abs(a6_goals_dp.realised_addback(core, p, 250.0) - 37.5) < 1e-9      # capped at the embedded gain
    assert abs(a6_goals_dp.realised_addback(core, p, 1000.0) - 60.0) < 1e-9
    assert a6_goals_dp.realised_addback(core, {"sol": None}, 1000.0) == 0.0     # the CI realises nothing


def test_a4_floor_deflates_non_indexed_other_income_and_honours_the_switch():  # Q-S3
    from optengine.strategies import a4_tips_floor
    from _harness import skip
    c = ctx()
    core = c.a1_grid()["core"]
    hh, v4 = core.intake.household, core.cfg["v4"]
    saved = {k: hh.get(k) for k in ("income_need", "essential_spending_share", "other_income", "ss_primary", "ss_spouse")}, v4.get("other_income")
    floors = []
    orig = core.solve

    def spy(*a, **k):
        floors.append(k["floor"]["dollars"])
        return {"status": "infeasible", "solver_info": {}}
    core.solve = spy
    avail = a4_tips_floor.available_sleeves
    a4_tips_floor.available_sleeves = lambda _core: {"tips"}          # this household may hold no buyable TIPS fund

    def run(indexed, switch):
        floors.clear()
        hh["other_income"] = [{"owner": "primary", "annual_amount": 0.01 * core.prob.total_value, "start_age": 0,
                               "end_age": None, "inflation_indexed": indexed}]
        v4["other_income"] = switch
        d = Deps(core, c.a1_grid()["ci_eval"], None)
        a4_tips_floor.build(c, d)
        return floors[0] if floors else None
    try:
        hh["income_need"], hh["essential_spending_share"] = 0.02 * core.prob.total_value, 1.0
        hh["ss_primary"] = hh["ss_spouse"] = 0.0                      # the gap is then the need less the other income only
        ind, non, off = run(True, True), run(False, True), run(False, False)
    finally:
        core.solve = orig
        a4_tips_floor.available_sleeves = avail
        for k, v in saved[0].items():
            hh[k] = v
        v4["other_income"] = saved[1]
    if ind is None:
        skip("A4 does not apply on this household (no TIPS sleeve / no gap)")
    assert ind < non < off, (ind, non, off)


def test_a5_equity_share_uses_the_sleeve_table_and_keeps_v43_where_pending():  # S12 / G2
    import pandas as pd
    from types import SimpleNamespace as N
    from optengine import sleeves as SLV
    from optengine.strategies._common import growth_share
    dfn = {"cash", "us_aggregate"}
    assert growth_share("us_aggregate", dfn) == 0.0 and growth_share("us_large_blend", dfn) == 1.0
    assert growth_share("target_date", dfn) == 1.0                    # None (pending): v4.3 rule
    old = SLV.SLEEVES["target_date"]
    SLV.SLEEVES["target_date"] = (old[0], old[1], 0.6)
    try:
        assert growth_share("target_date", dfn) == 0.6
        core = N(screen=N(instruments=pd.DataFrame({"instrument": ["TDF", "AGG"], "sleeve": ["target_date", "us_aggregate"]})),
                 cfg={"vol_cap_exempt_sleeves": ["us_aggregate"]},
                 intake=N(lots=pd.DataFrame({"instrument": ["TDF", "AGG"], "value": [100.0, 100.0], "is_annuity": [False, False]})))
        assert abs(a5_glide_path.ci_equity_share(core) - 0.3) < 1e-9
    finally:
        SLV.SLEEVES["target_date"] = old


def _stub_model(extra_cols=None):
    import pandas as pd
    from types import SimpleNamespace as N
    ids = ["EQ1", "EQ2", "REIT", "GLD", "TDF50", "MA"]
    sleeve = ["us_large_blend", "us_large_blend", "us_real_estate", "gold", "target_date", "multi_asset"]
    cov = {"EQ1": [.04, .04, .032, .004, .03, .02], "EQ2": [.04, .04, .032, .004, .03, .02]}
    S = pd.DataFrame(0.0, index=ids, columns=ids)
    for i, t in enumerate(ids):
        S.loc[t, t] = 0.05
    for t in ("EQ1", "EQ2"):
        S.loc[t, "EQ1"] = S.loc["EQ1", t] = S.loc[t, "EQ2"] = S.loc["EQ2", t] = 0.04
    for t, c in (("REIT", .032), ("GLD", .004), ("TDF50", .03), ("MA", .02)):
        for q in ("EQ1", "EQ2"):
            S.loc[t, q] = S.loc[q, t] = c
    uni = pd.DataFrame({"instrument": ids, "sleeve": sleeve, "name": ["a", "b", "REIT", "Gold", "Target Retirement 2050", "Balanced"]})
    for k, v in (extra_cols or {}).items():
        uni[k] = v
    return N(screen=N(universe=uni, instruments=uni[["instrument", "sleeve"]]), mi=N(sigma=S),
             ctx=N(config={"market_model": {"sleeve_equity_glide": {"far": 0.9, "at_vintage": 0.5, "years": 25.0}}},
                   profile=N(valuation_date="2026-10-31")))


def test_open_sleeves_get_their_equity_share_from_the_market_model():         # G2b
    from optengine import sleeves as SLV
    from optengine.strategies._common import equity_share_notes, growth_share
    core, dfn, used = _stub_model(), {"cash", "us_aggregate"}, {}
    assert abs(growth_share("us_real_estate", dfn, core, used) - 0.8) < 1e-9          # REIT: beta 0.8
    assert abs(growth_share("gold", dfn, core, used) - 0.1) < 1e-9                    # gold: beta 0.1
    td = growth_share("target_date", dfn, core, used)                                 # no fund data: SYNTHETIC glide
    assert abs(td - (0.5 + 0.4 * 24 / 25)) < 1e-9 and "SYNTHETIC" in used["target_date"][1]
    assert abs(growth_share("multi_asset", dfn, core, used) - 0.5) < 1e-9             # no vintage: beta 0.02/0.04
    notes = " ".join(equity_share_notes(used))
    assert "us_real_estate" in notes and "gold" in notes and "SYNTHETIC vintage glide" in notes
    assert growth_share("us_large_blend", dfn, core, used) == 1.0 and "us_large_blend" not in used   # table value
    old = SLV.SLEEVES["gold"]
    SLV.SLEEVES["gold"] = (old[0], old[1], 0.25)                                       # a table value overrides
    try:
        assert growth_share("gold", dfn, core, {}) == 0.25
    finally:
        SLV.SLEEVES["gold"] = old
    fd = _stub_model({"equity_weight": [None, None, None, None, 55.0, None]})         # fund data wins over the glide
    assert abs(growth_share("target_date", dfn, fd, {}) - 0.55) < 1e-9
    assert growth_share("gold", dfn, None, {}) == 1.0                                  # no model: v4.3 rule


if __name__ == "__main__":
    run_tests(globals())
