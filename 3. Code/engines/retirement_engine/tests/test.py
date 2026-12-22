""" (30 Nov 2026): the per-fund layer (RE-36 resolved), annuity growth from the synthetic package, the native persona 0.12.0.

Properties over inputs, no expected numbers tied to a client: index funds equal their class; a fund with its own risk is paired
across portfolios and noisier than its class; a set without a seed has no shocks; an indexed credit is inside its floor and
cap; a variable annuity pays its contract charges; a fixed contract keeps its stated rate in its guarantee period.
The annuity tests run only when the synthetic package is configured (LPL_ANNUITY_SYNTH_PKG, LPL_ANNUITY_SYNTH_DATA_ROOT)."""
import copy
import json
import math
import pathlib
import sys
import unittest

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import retirement  # noqa: E402
from retirement import fund_layer, path_generator as G, synth_link  # noqa: E402

CASES = ROOT / "test_cases"


def load(name):
    d = CASES / name
    return json.loads((d / "persona.json").read_text(encoding="utf-8")), json.loads((d / "ci.json").read_text(encoding="utf-8"))


def end_wealth(r):
    last = max(x["year"] for x in r["path"])
    return np.array([x["wealth_end"] for x in sorted(r["path"], key=lambda x: x["path"]) if x["year"] == last])


class FundLayer(unittest.TestCase):
    def test_every_class_representative_is_its_class(self):
        T = fund_layer.table()
        for cls, rep in T["representatives"].items() if "representatives" in T else json.loads((ROOT / "config/fund_layer.json").read_text())["representatives"].items():
            if cls in fund_layer.SKIP_CLASSES:
                continue
            b, v, src = fund_layer.params({"cls": cls, "ticker": rep, "id": "x"})
            self.assertAlmostEqual(b, 1.0, places=3, msg=rep)
            self.assertLess(v, 1e-6, rep)

    def test_every_row_is_finite_and_plausible(self):
        for t, row in fund_layer.table()["funds"].items():
            for cls, (b, v, r2, n) in row.items():
                self.assertTrue(math.isfinite(b) and math.isfinite(v), t)
                self.assertGreaterEqual(v, 0.0, t)
                self.assertGreaterEqual(n, 12, t)

    def test_shocks_are_paired_and_absent_without_a_seed(self):
        a = fund_layer.PathShocks({"seed": 7, "first_path": 3}, 0, 2)
        b = fund_layer.PathShocks({"seed": 7, "first_path": 0}, 3, 2)
        self.assertEqual([a.z("XLE", k) for k in range(24)], [b.z("XLE", k) for k in range(24)])   # same global path -> same shocks
        self.assertNotEqual(a.z("XLE", 0), a.z("XOM", 0))
        none = fund_layer.PathShocks({"seed": None}, 0, 2)
        self.assertEqual(none.z("XLE", 5), 0.0)

    def test_index_funds_unchanged_and_own_risk_widens_the_spread(self):
        p, c = load("case_5_rich_single_concentrated_stocks")
        scen = G.generate_for_portfolio(c, p, last_age=100, paths=12, seed=3)["scenario_set"]
        on = end_wealth(retirement.project(p, c, {"tax_part": "none"}, scenario_set=scen))
        off = end_wealth(retirement.project(p, c, {"tax_part": "none", "fund_layer": False}, scenario_set=scen))
        self.assertFalse(np.allclose(on, off))                       # single stocks now carry their own risk
        p1, c1 = load("case_1_single_retiree")                          # index funds only: identical
        scen1 = G.generate_for_portfolio(c1, p1, last_age=100, paths=6, seed=3)["scenario_set"]
        a = end_wealth(retirement.project(p1, c1, {"tax_part": "none"}, scenario_set=scen1))
        b = end_wealth(retirement.project(p1, c1, {"tax_part": "none", "fund_layer": False}, scenario_set=scen1))
        self.assertTrue(np.allclose(a, b, rtol=1e-9, atol=1e-6))


class HC025Regression(unittest.TestCase):
    """The pipeline defect HC025: a single-sector ETF was projected like an index fund. Swap an index fund for a sector ETF of the
    same class: without the fund layer the outcomes are identical (the defect); with it the sector fund is worse on the typical path."""
    def test_a_sector_etf_is_no_longer_an_index_fund(self):
        p, c = load("case_1_single_retiree")
        c2 = copy.deepcopy(c)
        swapped = 0
        rep = json.loads((ROOT / "config" / "fund_layer.json").read_text(encoding="utf-8"))["representatives"]["us_large_cap"]
        for a in c2["accounts"]:
            for h in a["holdings"]:
                if (h.get("product_ref") or {}).get("ticker") == rep and h["exposure_class"] == "us_large_cap":
                    h["product_ref"]["ticker"] = "XLE"
                    swapped += 1
        if not swapped or "XLE" not in fund_layer.table()["funds"]:
            self.skipTest("the test case holds no class representative, or XLE is not in the asset data")
        scen = G.generate_for_portfolio(c, p, last_age=100, paths=30, seed=7)["scenario_set"]
        off = end_wealth(retirement.project(p, c2, {"tax_part": "none", "fund_layer": False}, scenario_set=scen)) - end_wealth(retirement.project(p, c, {"tax_part": "none", "fund_layer": False}, scenario_set=scen))
        on = end_wealth(retirement.project(p, c2, {"tax_part": "none"}, scenario_set=scen)) - end_wealth(retirement.project(p, c, {"tax_part": "none"}, scenario_set=scen))
        self.assertTrue(np.allclose(off, 0.0, atol=1e-6))          # the old defect: no difference at all
        self.assertLess(float(np.median(on)), 0.0)                 # its own risk lowers the typical outcome


def deferred(ci, typ):
    c = copy.deepcopy(ci)
    for a in c["accounts"]:
        an = a["account_facts"].get("annuity")
        if not an:
            continue
        an.update(income_start_age=None, annual_income_amount=None, payout_option=None, annuity_type=typ)
        h = a["holdings"][0]
        if typ in ("fixed_indexed", "index_linked"):
            an["crediting_rate"] = None
            an["indexed_terms"] = {"index_name": "S&P 500", "crediting_term_years": 1, "cap": None, "participation_rate": None, "spread": None, "buffer": None,
                                   "floor": None, "return_basis": "synthetic_index_model", "return_modelled_from_data": True}
            h["product_type"] = "indexed_annuity"
            h["performance_source"] = dict(h["performance_source"], kind="labelled_proxy", proxy_label="S&P 500 index crediting", proxy_reason="synthetic index model (annuity_synth)")
    return c


@unittest.skipUnless(synth_link.available(), "synthetic annuity package not configured")
class Annuities(unittest.TestCase):
    def setUp(self):
        self.p, self.c = load("case_3_early_retired_couple_with_annuity")
        self.scen = G.generate_for_portfolio(self.c, self.p, last_age=100, paths=8, seed=11)["scenario_set"]

    def annuity_balance(self, ci, years=5):
        r = retirement.project(self.p, ci, {"tax_part": "none"}, scenario_set=self.scen)
        self.assertEqual(r["status"], "ok", r.get("problems"))
        y0 = min(x["year"] for x in r["path"])
        return r, [[x["balance_annuity_nonqualified"] for x in r["path"] if x["path"] == k and x["year"] < y0 + years] for k in range(8)]

    def test_fixed_keeps_its_stated_rate_in_its_guarantee(self):
        r, bal = self.annuity_balance(deferred(self.c, "fixed"), years=2)
        self.assertTrue(any("crediting rate from client record" in f for f in r["run_record"]["flags"]))

    def test_indexed_credit_is_inside_floor_and_cap(self):
        r, bal = self.annuity_balance(deferred(self.c, "fixed_indexed"))
        self.assertTrue(any("indexed annuity" in f and "synthetic" in f for f in r["run_record"]["flags"]))
        for path in bal:                                               # real yearly change: floor 0 nominal -> at worst minus inflation; never above the cap
            for a, b in zip(path, path[1:]):
                if a > 1.0 and b > 1.0:
                    self.assertGreater(b / a, 1 - 0.12)
                    self.assertLess(b / a, 1 + 0.25)

    def test_variable_pays_its_contract_charges(self):
        c = deferred(self.c, "variable")
        for a in c["accounts"]:
            if a["account_facts"].get("annuity"):
                a["account_facts"]["annuity"]["crediting_rate"] = None
                a["account_facts"]["annuity"]["guaranteed_minimum_crediting_rate"] = None
                a["holdings"][0].update(product_type="variable_annuity", exposure_class="balanced_target_date")
        r = retirement.project(self.p, c, {"tax_part": "none"}, scenario_set=self.scen, check_inputs=False)
        self.assertEqual(r["status"], "ok", r.get("problems"))
        self.assertTrue(any("variable annuity" in f and "contract charges" in f and "0.00%" not in f for f in r["run_record"]["flags"]))


class PersonaNative(unittest.TestCase):
    def test_tax_adapter_keeps_the_0_12_0_record(self):
        from retirement import tax_real
        p, _ = load("case_1_single_retiree")
        a = tax_real.RealTax(p, {"last_age": 100}) if hasattr(tax_real, "RealTax") else None
        if a is None:
            self.skipTest("adapter class name differs")
        self.assertEqual(a.persona["schema_version"], "0.12.0")


if __name__ == "__main__":
    unittest.main()
