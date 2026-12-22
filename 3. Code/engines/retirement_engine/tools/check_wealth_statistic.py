"""tools/check_wealth_statistic.py: run from the retirement_engine_V20 folder with  python -B tools/check_wealth_statistic.py
End-to-end check on the real engine: a heavily withdrawing client, two portfolios on the SAME generated paths (the second pays a 1.5% advisory fee, so it is
worse on every path). Does the floored median tell them apart? Does wealth net of unfunded spending? Does the flag fire?"""
import copy
import pathlib
import sys

import numpy as np

sys.path.insert(0, ".")      # run from the engine folder
import retirement  # noqa: E402
from retirement import path_generator as G  # noqa: E402

case = pathlib.Path("test_cases/case_1_single_retiree")
p0, c0 = retirement.load_json(case / "persona.json"), retirement.load_json(case / "ci.json")
dear = copy.deepcopy(c0)
for a in dear["accounts"]:
    a["advisory_fee"] = {"rate": 0.015, "paid_from_account_id": None}
out = G.generate_for_portfolio(c0, p0, last_age=100, paths=300, seed=7)
scen = out["scenario_set"]


def per_path(res):
    last, short = {}, {}
    for r in res["path"]:
        last[r["path"]] = r
        short[r["path"]] = short.get(r["path"], 0.0) + r["shortfall"]
    return np.array([last[i]["wealth_end"] for i in sorted(last)]), np.array([short[i] for i in sorted(short)])


for wr in (0.04, 0.065, 0.08):
    p = copy.deepcopy(p0)
    p["retirement"]["withdrawal_rate"] = wr
    ra = retirement.project(p, c0, {"tax_part": "none", "last_age": 100}, scen)
    rb = retirement.project(p, dear, {"tax_part": "none", "last_age": 100}, scen)
    wa, _ = per_path(ra)
    wb, _ = per_path(rb)
    sa, sb = ra["summary"], rb["summary"]
    # paired median differences, floored and net (net per path = the engine's own per-path values are not exported, so recompute with the same carry rule)
    from retirement import price_models
    tips = price_models.table_values("equilibrium")["tips"]

    def net(res):
        last, tot = {}, {}
        for r in res["path"]:
            last[r["path"]] = r
        for r in res["path"]:
            tot[r["path"]] = tot.get(r["path"], 0.0) + r["shortfall"] * (1 + tips) ** (last[r["path"]]["year"] - r["year"])
        return np.array([last[i]["wealth_end"] - tot[i] for i in sorted(last)])
    xa, xb = net(ra), net(rb)
    assert abs(np.median(xa) - sa["wealth_net_of_unfunded"]["middle"]) < 1e-6 * max(1, abs(np.median(xa))), "per-path recompute disagrees with the engine"
    flag = any("middle (median) wealth at the last age is zero" in f for f in ra["run_record"]["flags"])
    print("withdrawal rate %.3f | paths with a shortfall: current %.0f%%, with fee %.0f%% | flag on current: %s" % (
        wr, 100 * sa["share_of_paths_with_any_shortfall"], 100 * sb["share_of_paths_with_any_shortfall"], flag))
    print("   floored wealth   median current %9.0f  with fee %9.0f | paired median diff %9.0f | with-fee worse on %.0f%% of paths" % (
        sa["wealth_at_last_age"]["middle"], sb["wealth_at_last_age"]["middle"], np.median(wa - wb), 100 * (wa > wb).mean()))
    print("   net of unfunded  median current %9.0f  with fee %9.0f | paired median diff %9.0f | with-fee worse on %.0f%% of paths" % (
        sa["wealth_net_of_unfunded"]["middle"], sb["wealth_net_of_unfunded"]["middle"], np.median(xa - xb), 100 * (xa > xb).mean()))
