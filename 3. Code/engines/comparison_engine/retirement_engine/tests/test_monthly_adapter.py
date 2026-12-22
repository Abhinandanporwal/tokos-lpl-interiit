"""Tests of the link between the path generator  (monthly) and the projection engine (RE-155)."""
import copy
import math
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import retirement  # noqa: E402
from retirement import monthly_adapter, path_generator as G  # noqa: E402

CASE = ROOT / "test_cases" / "case_1_single_retiree"
NO_TAX = {"tax_part": "none"}


def toy_set(first_year, first_month, months, paths=2):
    cr = [[{"a": 0.01 * (1 + m % 3), "b": -0.005} for m in range(months)] for _ in range(paths)]
    infl = [[0.002 + 0.0001 * (m % 12) for m in range(months)] for _ in range(paths)]
    return {"model": "toy", "frequency": "monthly", "paths": paths, "months": months, "seed": 1, "first_month": {"year": first_year, "month": first_month},
            "class_return": cr, "inflation": infl, "income_yield": {}, "excluded_wealth_class": "a", "fees_already_in_returns": False, "notes": [], "settings": {}}


class T(unittest.TestCase):
    def test_compounding_and_dropped_stub(self):
        s = toy_set(2026, 12, 1 + 24)                                  # December 2026, then two whole years
        y = monthly_adapter.monthly_to_yearly(s)
        self.assertEqual((y["years"], y["first_year"]), (2, 2027))
        want = math.prod(1 + s["class_return"][0][1 + k]["a"] for k in range(12)) - 1
        self.assertAlmostEqual(y["class_return"][0][0]["a"], want, places=12)
        want_i = math.prod(1 + s["inflation"][1][13 + k] for k in range(12)) - 1
        self.assertAlmostEqual(y["inflation"][1][1], want_i, places=12)
        self.assertEqual(len(y["class_return_monthly"][0][1]), 12)

    def test_december_valuation_starts_in_january(self):
        y = monthly_adapter.monthly_to_yearly(toy_set(2027, 1, 12))
        self.assertEqual((y["years"], y["first_year"]), (1, 2027))

    def test_set_not_ending_in_december_is_refused(self):
        with self.assertRaises(ValueError):
            monthly_adapter.monthly_to_yearly(toy_set(2026, 12, 1 + 13))

    def test_generator_to_engine_and_monthly_equals_yearly(self):
        p, c = retirement.load_json(CASE / "persona.json"), retirement.load_json(CASE / "ci.json")
        out = G.generate_for_portfolio(c, p, last_age=100, paths=3, seed=5)
        scen = out["scenario_set"]
        a = retirement.project(p, c, dict(NO_TAX, last_age=100, rebalancing="none"), scenario_set=scen)   #: rebalancing is on by default; this test is about the adapter
        self.assertEqual(a["status"], "ok", a.get("reason"))
        yearly = monthly_adapter.monthly_to_yearly(scen)
        no_month = {k: v for k, v in yearly.items() if k != "class_return_monthly"}
        b = retirement.project(p, c, dict(NO_TAX, last_age=100, rebalancing="none"), scenario_set=no_month)
        self.assertEqual(b["status"], "ok")
        wa = [r["wealth_end"] for r in a["path"]]
        wb = [r["wealth_end"] for r in b["path"]]
        self.assertEqual(len(wa), 3 * yearly["years"])
        for x, y in zip(wa, wb):
            self.assertAlmostEqual(x, y, places=4)                     # rebalancing is off: months and years must give the same wealth

    def test_wrong_first_year_stops(self):
        p, c = retirement.load_json(CASE / "persona.json"), retirement.load_json(CASE / "ci.json")
        s = G.generate_for_portfolio(c, p, last_age=100, paths=2, seed=1)["scenario_set"]
        s = copy.deepcopy(s)
        s["first_month"] = {"year": 2030, "month": 1}
        r = retirement.project(p, c, dict(NO_TAX, last_age=100), scenario_set=s)
        self.assertEqual(r["status"], "stopped")


if __name__ == "__main__":
    unittest.main()
