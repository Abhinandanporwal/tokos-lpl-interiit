"""R4: favours / base / against bands on the moves cost and on the annuity branches, with the ranking and flip report. One case per unknown field (Q36 cases A, B, C, D and the lot basis)."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_annuity_branches import PI  # noqa: E402
from test_moves import TABLES, persona_tx  # noqa: E402
from test_unknowns import EXCH, build  # noqa: E402
from transition.engine import annuity_branches, cost, prepare  # noqa: E402
from transition.model import Config  # noqa: E402

SCN = ("favours", "base", "against")


def grand(r):
    return {k: v["grand_total_cost"] for k, v in r["band_grand_cost"].items()}


def taxable(aid="T1", value=100000.0, basis=90000.0):
    return gen.mk_account(aid, "taxable_brokerage", "taxable", [gen.mk_holding(aid + "H1", "VTI", value, [gen.mk_lot(aid + "L1", value, basis, "2019-01-01")])], gen.blocks())


class R4Bands(unittest.TestCase):
    """the band equals what the engine returns when the unknown is replaced by the band's value and the scenario is run directly"""

    def direct(self, mut, scn, annuity="surrender_all", **kw):
        p, ci = build(mut, **kw)
        prep = prepare(ci, p, [], Config(scenario=scn), tables=TABLES)
        r = cost(prep, PI, bands=False, annuity=annuity)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        return r["grand_total_cost"]

    def test_unknown_basis_of_a_surrendered_contract_case_b(self):
        p, ci = build(lambda a, h: a["account_facts"]["annuity"].update(investment_in_contract=None))
        r = cost(prepare(ci, p, [], tables=TABLES), PI, annuity="surrender_all")
        g = grand(r)
        self.assertLess(g["favours"], g["base"])
        self.assertLess(g["base"], g["against"])
        for s, inv in (("favours", 100000.0), ("base", 70000.0), ("against", 0.0)):                      # basis = 100% / 70% / 0% of value
            self.assertAlmostEqual(g[s], self.direct(lambda a, h: None, s, inv=inv), places=2, msg=s)
        self.assertGreater(r["band_grand_range"]["width"], 25000.0)
        self.assertTrue(r["plan_flips_across_band"] or r["band_grand_range"]["width"] > 0)
        self.assertTrue(any(f.startswith("band:investment in contract unknown") and "favours 100% / base 70% / against 0%" in f for f in r["band_drivers"]), r["band_drivers"])
        self.assertAlmostEqual(g["base"], r["grand_total_cost"], places=2)

    def test_unknown_free_share_of_an_exchange_case_a(self):
        p, ci = build(lambda a, h: h["exit_terms"].update(free_withdrawal_pct=None))
        prep = prepare(ci, p, [EXCH], tables=TABLES)
        r = cost(prep, PI)
        by = r["moves"]["cost_by_scenario"]
        self.assertAlmostEqual(by["against"], 0.05 * 100000.0, places=2)                                  # 0% free: 5% of the whole amount
        self.assertAlmostEqual(by["base"], by["against"], places=6)
        self.assertAlmostEqual(by["favours"], 0.05 * 90000.0, places=2)                                   # 10% free
        self.assertLess(grand(r)["favours"], grand(r)["base"])
        self.assertTrue(any(f.startswith("band:free-withdrawal share unknown") for f in r["band_drivers"]))

    def test_incomplete_exit_terms_cases_c_and_d(self):
        for label, mut, rate in (("C", lambda a, h: h["exit_terms"].update(anchor_date=None), 0.07), ("D", lambda a, h: h["exit_terms"].update(schedule=[]), 0.06)):
            p, ci = build(mut)
            r = cost(prepare(ci, p, [], tables=TABLES), PI, annuity="surrender_all")
            g = grand(r)
            self.assertLess(g["favours"], g["base"], label)
            none = self.direct(lambda a, h: h.__setitem__("exit_terms", gen.exit_none()), "favours")
            self.assertAlmostEqual(g["favours"], none, places=2, msg=label)                                    # favours = no charge
            for s in ("base", "against"):
                known = self.direct(lambda a, h: h["exit_terms"].update(schedule=[{"from_year": 1, "rate": rate}]), s)
                self.assertAlmostEqual(g[s], known, places=2, msg=label + s)
            self.assertTrue(any(f.startswith("band:exit terms incomplete") for f in r["band_drivers"]), r["band_drivers"])

    def test_unknown_lot_basis_is_banded_too(self):
        p = persona_tx(earned=100000.0)
        lots = [gen.mk_lot("T1L1", 100000.0, None, "2019-01-01", status="unknown")]
        ci = gen.assemble_ci(p, [gen.mk_account("T1", "taxable_brokerage", "taxable", [gen.mk_holding("T1H1", "VTI", 100000.0, lots)], gen.blocks())])
        r = cost(prepare(ci, p, [], tables=TABLES), {"weights": {"AGG": 1.0}})
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        g = grand(r)
        self.assertLess(g["favours"], g["base"])
        self.assertLess(g["base"], g["against"])
        self.assertTrue(any(f.startswith("band:basis unknown on 1 taxable lot") for f in r["band_drivers"]), r["band_drivers"])
        self.assertAlmostEqual(r["bands"]["base"], r["total_one_off_cost"], places=6)

    def test_no_unknown_means_no_driver_and_the_base_band_is_the_result(self):
        p, ci = build()
        r = cost(prepare(ci, p, [], tables=TABLES), PI, annuity="surrender_all")
        self.assertEqual(r["band_drivers"], [])
        self.assertAlmostEqual(r["band_grand_cost"]["base"]["grand_total_cost"], r["grand_total_cost"], places=6)
        self.assertEqual(set(r["bands"]), set(SCN))
        self.assertEqual(set(r["moves"]["cost_by_scenario"]), set(SCN))

    def test_a_scenario_is_priced_only_when_bands_are_asked_for(self):
        p, ci = build()
        prep = prepare(ci, p, [EXCH], tables=TABLES)
        cost(prep, PI, bands=False)
        self.assertEqual(set(prep._mr), {"base"})
        cost(prep, PI, bands=True)
        self.assertEqual(set(prep._mr), set(SCN))

    def test_a_move_refused_in_another_scenario_is_reported_not_raised(self):
        m = TABLES.catalog.products["NYL_STMVA4"]["min_premium"]
        v = round(m / 0.9525, 2)                                                                          # premium 0.955V (10% free) clears the minimum, 0.95V (0% free) does not
        p = persona_tx(earned=100000.0)
        ci = gen.assemble_ci(p, [gen.hand_annuity_account("AN1", v, "2023-06-01", inv=0.7 * v), taxable()])
        ci["accounts"][0]["holdings"][0]["exit_terms"]["free_withdrawal_pct"] = None
        mv = dict(EXCH, product="NYL_STMVA4")
        self.assertIsNotNone(prepare(ci, p, [mv], tables=TABLES).error)                                  # base: refused
        prep = prepare(ci, p, [mv], Config(scenario="favours"), tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        r = cost(prep, PI)
        self.assertIn("error", r["band_grand_cost"]["base"])
        self.assertIn("minimum", r["band_grand_cost"]["base"]["error"])
        self.assertIn("grand_total_cost", r["band_grand_cost"]["favours"])


class R4BranchBands(unittest.TestCase):
    def two_contracts(self):
        p = persona_tx(earned=100000.0)
        a1 = gen.hand_annuity_account("AN1", 100000.0, "2023-06-01", inv=70000.0)
        a1["account_facts"]["annuity"]["investment_in_contract"] = None                                     # unknown basis: a wide band
        a2 = gen.hand_annuity_account("AN2", 100000.0, "2023-06-01", inv=50000.0)                           # known basis: a narrow one
        return p, gen.assemble_ci(p, [taxable(), a1, a2])

    def test_branch_extra_cost_band_rank_and_flip(self):
        p, ci = self.two_contracts()
        br = annuity_branches(prepare(ci, p, [], tables=TABLES), PI, bands=True)
        self.assertEqual(len(br), 4)
        by = {tuple(r["annuity_branch"]["surrender"]): r for r in br}
        keep = by[()]
        self.assertEqual(keep["rank_by_scenario"], {"favours": 1, "base": 1, "against": 1})              # keeping is never beaten on cost (D68)
        for r in br:
            self.assertTrue(all(v >= -1e-6 for v in r["extra_cost_vs_keep_by_scenario"].values()), r["extra_cost_vs_keep_by_scenario"])
        a1, a2 = by[("AN1H0",)], by[("AN2H0",)]
        ex1, ex2 = a1["extra_cost_vs_keep_by_scenario"], a2["extra_cost_vs_keep_by_scenario"]
        self.assertLess(ex1["favours"], ex2["favours"])                                                     # unknown basis taken as 100%: AN1 is the cheaper one to break...
        self.assertGreater(ex1["against"], ex2["against"])                                                  #...and with basis 0% it is the dearer one
        self.assertTrue(a1["rank_flips_across_band"] and a2["rank_flips_across_band"])
        self.assertFalse(keep["rank_flips_across_band"])
        self.assertGreater(a1["extra_cost_band_width"], 20000.0)
        self.assertLess(a2["extra_cost_band_width"], a1["extra_cost_band_width"])

    def test_without_bands_nothing_extra_is_computed(self):
        p, ci = self.two_contracts()
        br = annuity_branches(prepare(ci, p, [], tables=TABLES), PI)
        self.assertTrue(all("rank_by_scenario" not in r for r in br))


if __name__ == "__main__":
    unittest.main()
