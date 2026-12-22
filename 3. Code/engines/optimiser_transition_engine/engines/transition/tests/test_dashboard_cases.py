"""The dashboard's case harness (dashboard/cases.py, runner.matrix_weights, coverage): generator-free. It decides what counts as 'priced as the PI says', so it is tested like the engine."""
import copy
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ENGINE, "src"))
sys.path.insert(0, HERE)
sys.path.insert(0, ENGINE)

from dashboard import cases, coverage, runner  # noqa: E402
from test_cash_transfer import XFER, case  # noqa: E402
from test_moves import TABLES  # noqa: E402
from transition.engine import prepare  # noqa: E402


class MatrixWeights(unittest.TestCase):
    HAVE = {"AAA": 50000.0, "BBB": 30000.0, "CCC": 15000.0, "DDD": 5000.0}
    UNI = ["N1", "N2", "N3", "N4", "N5", "N6", "AAA", "BBB", "CCC", "DDD"]

    def test_weights_sum_to_one_and_are_seeded(self):
        for seed in range(40):
            for r in (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0):
                for mode in ("as_is", "overweight", "underweight", "mixed"):
                    a, pa = runner.matrix_weights(dict(self.HAVE), random.Random(seed), r, mode, 3, 0.1, self.UNI)
                    b, _ = runner.matrix_weights(dict(self.HAVE), random.Random(seed), r, mode, 3, 0.1, self.UNI)
                    self.assertEqual(a, b)
                    self.assertAlmostEqual(sum(a.values()), 1.0, places=9)
                    self.assertTrue(all(v > 0 for v in a.values()))

    def test_the_retained_set_stays_within_the_target(self):
        for seed in range(60):
            for r in (0.1, 0.25, 0.5, 0.75, 0.9):
                w, _ = runner.matrix_weights(dict(self.HAVE), random.Random(seed), r, "as_is", 2, 0.0, self.UNI)
                held = sum(v for k, v in self.HAVE.items() if k in w) / sum(self.HAVE.values())
                self.assertLessEqual(held, r + 1e-9, (seed, r, w))

    def test_zero_keeps_nothing_and_one_keeps_everything(self):
        for seed in range(30):
            w0, _ = runner.matrix_weights(dict(self.HAVE), random.Random(seed), 0.0, "as_is", 2, 0.0, self.UNI)
            self.assertFalse(set(w0) & set(self.HAVE), w0)
            w1, _ = runner.matrix_weights(dict(self.HAVE), random.Random(seed), 1.0, "as_is", 0, 0.0, self.UNI)
            self.assertEqual(set(w1), set(self.HAVE))
            for k, v in self.HAVE.items():                                                       # as is, no new money: the same weights
                self.assertAlmostEqual(w1[k], v / sum(self.HAVE.values()), places=9)


class MovesFromActions(unittest.TestCase):
    def setUp(self):
        self.ci = {"accounts": [{"account_id": "B1", "holdings": [{"holding_id": "B1H0"}]}, {"account_id": "A1", "holdings": [{"holding_id": "A1H0"}]}, {"account_id": "P1", "holdings": []}]}
        self.key = sorted(TABLES.catalog.products)[0]

    def test_every_action_the_engine_can_price_becomes_a_move(self):
        acts = {"actions": [{"type": "roll_over", "target_ids": ["P1"]}, {"type": "convert_to_roth", "target_ids": ["I1"], "fraction": 0.25}, {"type": "convert_to_roth", "target_ids": ["I2"], "fraction": None, "amount": 900.0},
                            {"type": "exchange_1035", "target_ids": ["H9"], "destination": {"catalog_id": "FIXED_MVA:%s:5" % self.key}},
                            {"type": "move_cash", "target_ids": ["B1H0"], "amount": 1234.567, "destination": {"account_id": "A1"}}, {"type": "sell_part"}, {"type": "keep"}]}
        mv, un = cases.moves_from_actions(self.ci, acts, TABLES.catalog)
        self.assertEqual(un, [])
        self.assertEqual(mv[0], {"type": "rollover", "account_id": "P1"})
        self.assertEqual(mv[1], {"type": "roth_conversion", "account_id": "I1", "fraction": 0.25})
        self.assertEqual(mv[2], {"type": "roth_conversion", "account_id": "I2", "amount": 900.0})
        self.assertEqual(mv[3], {"type": "annuity_exchange", "holding_id": "H9", "product": self.key, "guarantee_years": 5})
        self.assertEqual(mv[4], {"type": "cash_transfer", "from_account_id": "B1", "to_account_id": "A1", "amount": 1234.57})

    def test_a_new_annuity_from_a_taxable_account_becomes_a_purchase_move(self):
        self.ci["accounts"][1]["account_type"] = "taxable_brokerage"
        self.ci["accounts"][0]["account_type"] = "bank_deposit"
        acts = {"actions": [{"type": "add_new", "target_ids": ["A1"], "amount": 5000.456, "destination": {"account_id": "N9", "catalog_id": "FIXED_MVA:%s:5" % self.key}},
                            {"type": "add_new", "target_ids": ["B1"], "amount": 100.0, "destination": {"catalog_id": "FIXED_MVA:%s:5" % self.key}},          # a bank account: not a taxable source
                            {"type": "add_new", "target_ids": ["A1"], "amount": 100.0, "destination": {"catalog_id": "VA:Some Variable:0"}}]}                  # not in the catalogue
        mv, un = cases.moves_from_actions(self.ci, acts, TABLES.catalog)
        self.assertEqual(mv, [{"type": "annuity_purchase", "from_account_id": "A1", "amount": 5000.46, "product": self.key, "guarantee_years": 5}])
        self.assertEqual([u["type"] for u in un], ["add_new", "add_new"])

    def test_what_the_engine_cannot_price_is_reported_never_dropped_silently(self):
        acts = {"actions": [{"type": "add_new", "target_ids": ["A1"], "amount": 5000.0, "destination": {"account_id": "N9"}},
                            {"type": "exchange_1035", "target_ids": ["H9"], "destination": {"catalog_id": "FIXED_MVA:No Such Contract:3"}},
                            {"type": "move_cash", "target_ids": ["B1H0"], "amount": 10.0, "destination": {"account_id": "NOT_IN_THE_CI"}},
                            {"type": "roll_over", "target_ids": ["P1"]}, {"type": "roll_over", "target_ids": ["P1"]}]}
        mv, un = cases.moves_from_actions(self.ci, acts, TABLES.catalog)
        self.assertEqual([m["type"] for m in mv], ["rollover"])                                    # the duplicate is dropped and said so
        self.assertEqual(sorted(u["type"] for u in un), ["add_new", "exchange_1035", "move_cash", "rollover"])


class FidelityOfAPI(unittest.TestCase):
    def pi_record(self, ci, moved):
        pi = copy.deepcopy(ci)
        for a in pi["accounts"]:
            if a["account_id"] == "A1":
                a["holdings"][0]["market_value"] += moved
            if a["account_id"] == "B1":
                a["holdings"][0]["market_value"] -= moved
        return pi

    def test_cash_the_pi_deploys_is_priced_faithfully_only_with_the_transfer_move(self):
        p, ci = case()
        pi = self.pi_record(ci, 40000.0)
        with_move = prepare(ci, p, [dict(XFER, amount=40000.0)], tables=TABLES)
        w, info = cases.weights_from_pi(with_move, ci, pi)
        self.assertTrue(info["priced_faithfully"], info)
        self.assertEqual(info["outside_changed_value"], 0.0)
        without = prepare(ci, p, [], tables=TABLES)
        w2, info2 = cases.weights_from_pi(without, ci, pi)
        self.assertFalse(info2["priced_faithfully"], info2)                                         # 40,000 left the bank account but the engine's base never saw it
        self.assertGreater(info2["outside_changed_value"], 39000.0)
        self.assertLess(info2["base_value_ratio"], 0.99)

    def test_a_pi_that_changes_nothing_is_faithful_and_retains_everything(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        w, info = cases.weights_from_pi(prep, ci, copy.deepcopy(ci))
        self.assertTrue(info["priced_faithfully"], info)
        ret = cases.retention(prep.state, w)
        self.assertAlmostEqual(ret["product_retained_share"], 1.0, places=6)
        self.assertAlmostEqual(ret["min_turnover"], 0.0, places=6)


class CoverageMatrices(unittest.TestCase):
    def row(self, groups, age, moves):
        return {"status": "ok", "source": "matrix", "ci_features": {"account_groups": groups, "age_band": age}, "moves_applied": moves, "overweight_excess_share": 0.0, "pi_has_cash": False,
                "n_new_products": 1, "n_dropped_products": 1}

    def test_cells_are_counted_and_the_empty_ones_are_listed(self):
        rows = [self.row(["taxable", "ira"], "50-59.5", ["roth_conversion"]), self.row(["taxable"], "73+", [])]
        cov = coverage.build(rows, 1)
        grid = {(c["a"], c["b"]): c["n"] for c in cov["matrices"]["account group x age band"]}
        self.assertEqual(grid[("taxable", "50-59.5")], 1)
        self.assertEqual(grid[("taxable", "73+")], 1)
        self.assertEqual(grid[("roth", "73+")], 0)
        mv = {(c["a"], c["b"]): c["n"] for c in cov["matrices"]["account group x move"]}
        self.assertEqual(mv[("ira", "roth_conversion")], 1)
        self.assertEqual(mv[("taxable", "no move")], 1)
        self.assertTrue(any(e["a"] == "roth" and e["b"] == "73+" for e in cov["empty_cells"]))
        self.assertNotIn("retention", cov["single"])                                              # there is no retention category

    def test_not_priced_rows_do_not_count(self):
        cov = coverage.build([dict(self.row(["taxable"], "73+", []), status="infeasible")], 1)
        self.assertEqual(cov["n_priced"], 0)


if __name__ == "__main__":
    unittest.main()
