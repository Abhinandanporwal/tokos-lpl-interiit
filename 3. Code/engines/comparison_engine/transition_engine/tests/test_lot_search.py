"""D114: after the solver's pick, the engine tries other lot orders inside each partly sold product and keeps any exactly-cheaper plan. Generator-free: one product, one taxable account, lots with a loss, a
long-term gain and a short-term gain; the engine's cost must be at or below EVERY single-lot-order variant of its own sale."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_moves import TABLES, persona_tx  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402
from transition.evaluate import evaluate  # noqa: E402
from transition.model import Config, Infeasible, with_pi  # noqa: E402
from transition.solve import policy_score, solve  # noqa: E402

PI = {"weights": {"VTI": 0.5, "AGG": 0.5}}


def client(earned=100000.0):
    p = persona_tx(earned=earned)
    lots = [gen.mk_lot("L0", 40000.0, 60000.0, "2019-01-01"),                 # a loss lot (long term)
            gen.mk_lot("L1", 30000.0, 10000.0, "2019-01-01"),                 # a long-term gain
            gen.mk_lot("L2", 30000.0, 20000.0, "2026-05-01")]                 # a short-term gain
    acct = gen.mk_account("A1", "taxable_brokerage", "taxable", [gen.mk_holding("A1H1", "VTI", 100000.0, lots)], gen.blocks())
    return p, gen.assemble_ci(p, [acct])


class LotSearch(unittest.TestCase):
    def test_the_engine_is_at_or_below_every_lot_order_of_its_own_sale(self):
        p, ci = client()
        prep = prepare(ci, p, [], tables=TABLES)
        r = cost(prep, PI, bands=False)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        P = with_pi(prep.state, PI)
        mine = r["total_one_off_cost"]
        total = sum(r["plan"]["sells"].values())
        self.assertGreater(total, 40000.0)                                                                  # about half of the VTI must go: a lot choice exists
        lots = list(range(len(P.lots)))
        import itertools
        best_variant, feasible = None, 0
        for order in itertools.permutations(lots):
            sells, left = {}, total
            for i in order:
                take = min(P.lots[i].v, left)
                if take > 1e-6:
                    sells[i] = take
                left -= take
            try:
                alt = solve(P, [], fixed_sells=sells)
            except Infeasible:                                                                              # e.g. selling the loss lot while VTI is still held: the no-wash-sale rule
                continue
            feasible += 1
            c = evaluate(P, alt)["total_one_off_cost"]
            best_variant = c if best_variant is None else min(best_variant, c)
            self.assertLessEqual(mine, c + 0.5, "lot order %s is cheaper than the engine by %.2f" % (order, mine - c))
        self.assertGreaterEqual(feasible, 2)                                                                # the comparison is not vacuous
        self.assertIsNotNone(best_variant)

    def test_the_search_can_be_switched_off_and_never_makes_a_plan_dearer(self):
        p, ci = client()
        on = cost(prepare(ci, p, [], tables=TABLES), PI, bands=False)
        off = cost(prepare(ci, p, [], Config(lot_search=False), tables=TABLES), PI, bands=False)
        self.assertEqual((on["status"], off["status"]), ("ok", "ok"))
        self.assertLessEqual(on["grand_total_cost"], off["grand_total_cost"] + 0.5)
        self.assertTrue(all(v for v in on["checks"].values() if isinstance(v, bool)), on["checks"])


if __name__ == "__main__":
    unittest.main()
