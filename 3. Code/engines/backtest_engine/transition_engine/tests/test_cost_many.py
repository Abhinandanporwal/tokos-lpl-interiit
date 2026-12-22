"""D112: cost_many = FAST for the whole grid of weight vectors, EXACT only for the shortlist. Generator-free."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

from test_annuity_branches import case  # noqa: E402
from test_moves import TABLES  # noqa: E402
from transition.engine import cost, cost_many, prepare  # noqa: E402
from transition.model import Config  # noqa: E402

PIS = [{"weights": {"AGG": a, "VTI": 1.0 - a}} for a in (0.1, 0.3, 0.5, 0.7, 0.9)] + [{"weights": {"VTI": 0.6, "BND": 0.2, "VXUS": 0.2}}]


class CostMany(unittest.TestCase):
    def setUp(self):
        self.p, self.ci = case()
        self.prep = prepare(self.ci, self.p, [], tables=TABLES)

    def test_results_are_aligned_and_only_the_shortlist_is_exact(self):
        res, st = cost_many(self.prep, PIS, shortlist=2)
        self.assertEqual(len(res), len(PIS))
        self.assertEqual(st["n"], len(PIS))
        self.assertEqual(st["n_exact"], 2)
        self.assertEqual(sum(1 for r in res if r["phase"] == "exact"), 2)
        self.assertTrue(all(r["status"] == "ok" for r in res))
        exact = [r for r in res if r["phase"] == "exact"]
        fast_costs = sorted(r["fast_grand_total_cost"] for r in exact)
        all_fast = sorted(cost(prepare(self.ci, self.p, [], Config(milp=False), tables=TABLES), pi, bands=False)["grand_total_cost"] for pi in PIS)
        self.assertEqual([round(x, 2) for x in fast_costs], [round(x, 2) for x in all_fast[:2]])        # the two cheapest by FAST cost were re-priced

    def test_an_exact_result_equals_a_direct_exact_call_and_fast_is_never_cheaper_than_exact(self):
        res, _ = cost_many(self.prep, PIS, shortlist=len(PIS))
        for pi, r in zip(PIS, res):
            direct = cost(self.prep, pi, bands=False)
            self.assertEqual(r["phase"], "exact")
            self.assertAlmostEqual(r["grand_total_cost"], direct["grand_total_cost"], delta=1.0)
            self.assertGreaterEqual(r["fast_grand_total_cost"], r["grand_total_cost"] - 1.0)           # FAST's plan is feasible, so it cannot beat the minimum

    def test_explicit_indices_and_an_empty_shortlist(self):
        res, st = cost_many(self.prep, PIS, shortlist=[1, 4])
        self.assertEqual([r["phase"] for r in res], ["fast", "exact", "fast", "fast", "exact", "fast"])
        res0, st0 = cost_many(self.prep, PIS, shortlist=0)
        self.assertTrue(all(r["phase"] == "fast" for r in res0))
        self.assertEqual(st0["n_exact"], 0)

    def test_workers_give_the_same_results_as_the_serial_path(self):
        serial, _ = cost_many(self.prep, PIS, shortlist=3)
        par, st = cost_many(self.prep, PIS, shortlist=3, workers=2)
        self.assertEqual(st["workers"], 2)
        self.assertEqual([r["phase"] for r in par], [r["phase"] for r in serial])
        for a, b in zip(serial, par):
            self.assertEqual(a["status"], b["status"])
            self.assertAlmostEqual(a["grand_total_cost"], b["grand_total_cost"], delta=1.0)

    def test_a_refused_client_returns_the_refusal_for_every_pi(self):
        prep = prepare(self.ci, self.p, [{"type": "annuity_exchange", "holding_id": "NOPE", "product": "X", "guarantee_years": 5}], tables=TABLES)
        res, st = cost_many(prep, PIS[:2])
        self.assertEqual([r["status"] for r in res], ["infeasible", "infeasible"])


if __name__ == "__main__":
    unittest.main()
