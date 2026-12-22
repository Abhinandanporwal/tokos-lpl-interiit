"""Runs one test case and prints a readable summary.

    python -B run_case.py test_cases/case_1_single_retiree
    python -B run_case.py test_cases/case_1_single_retiree --last-age 95 --plan proportional --json out.json
"""
import argparse
import json
import pathlib

import retirement

ap = argparse.ArgumentParser()
ap.add_argument("case", help="folder holding persona.json and ci.json")
ap.add_argument("--last-age", type=int)
ap.add_argument("--plan", choices=["ordered", "proportional"])
ap.add_argument("--spending-mode", choices=["withdrawal_rate", "income_need"], help="V21: how the yearly amount is set (default withdrawal_rate)")
ap.add_argument("--inflation", choices=["path_a", "constant_market_2_23", "constant_low", "constant_high"])
ap.add_argument("--thresholds", choices=["indexed_by_law", "indexed_with_inflation", "frozen_2026"])
ap.add_argument("--returns", choices=["equilibrium", "borrowed_long_run", "ten_year_window"])
ap.add_argument("--json", help="write the full result to this file")
a = ap.parse_args()

case = pathlib.Path(a.case)
over = {}
if a.last_age:
    over["last_age"] = a.last_age
if a.spending_mode:
    over["spending_mode"] = a.spending_mode
if a.plan:
    over["withdrawal_plan"] = a.plan
if a.returns:
    over["return_table"] = a.returns
if a.thresholds:
    over["tax_thresholds"] = a.thresholds
if a.inflation:
    over["inflation_case"] = a.inflation
res = retirement.project(retirement.load_json(case / "persona.json"), retirement.load_json(case / "ci.json"), over)
print("status:", res["status"])
if res["status"] != "ok":
    print(json.dumps({k: v for k, v in res.items() if k != "status"}, indent=1))
    raise SystemExit(1)
print("2026 dollars. target = the yearly amount AFTER tax; gross = taken from the portfolio to deliver it; w.tax = the tax that withdrawal causes;\nall tax = the year's whole tax (federal + state where computed); net all = left to spend after tax, outside income included.\n")
print("%4s %4s %-12s %8s %8s %8s %8s %8s %8s %8s %8s %8s %10s" % ("year", "age", "phase", "wages", "soc.sec", "req.dist", "target", "gross", "w.tax", "all tax", "state", "net all", "wealth end"))
for r in res["path"]:
    if r["path"] == 0:
        print("%4d %4d %-12s %8.0f %8.0f %8.0f %8.0f %8.0f %8.0f %8.0f %8s %8.0f %10.0f%s" % (
            r["year"], r["age_primary"], r["phase"], r["wages"], r["social_security"], r["required_distribution"], r["target_amount_after_tax"],
            r["withdrawn_from_portfolio_gross"], r["tax_on_withdrawal"], r["tax_total"], "-" if r["tax_state"] is None else "%.0f" % r["tax_state"],
            r["net_spendable_after_tax"], r["wealth_end"], "  SHORT %.0f" % r["shortfall"] if r["shortfall"] else ""))
s = res["summary"]
print("\nREAD THIS:", s["how_to_read_this"])
print("\nmoney runs out at age:", s["depletion_age_by_path"][0], "| wealth at age %d: %.0f" % (s["last_age"], s["wealth_at_last_age"]["middle"]),
      "| lifetime tax: %.0f | lifetime costs: %.0f" % (s["lifetime_tax"]["middle"], s["lifetime_costs"]["middle"]))
print("checks:", json.dumps(res["checks"]))
print("\nflags:")
for fl in res["run_record"]["flags"]:
    print(" -", fl)
if a.json:
    pathlib.Path(a.json).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("\nfull result written to", a.json)
