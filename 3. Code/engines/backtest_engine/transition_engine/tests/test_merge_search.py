"""D115: after the solver's pick, the engine tries selling a product from FEWER accounts (one fixed trade charge per sold cell). Generator-free: one mutual fund held in two taxable accounts with no gain,
a plan that sells it from both is dearer by one trade charge than the same dollars from one account, and the search must find that."""
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_moves import TABLES, persona_tx  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402
from transition.evaluate import evaluate  # noqa: E402
from transition.model import Config, with_pi  # noqa: E402
from transition.solve import _merge_search, solve  # noqa: E402

PI = {"weights": {"FXAIX": 0.6, "AGG": 0.4}}


def client():
    p = persona_tx(earned=100000.0)
    accts = [gen.mk_account(aid, "taxable_brokerage", "taxable", [gen.mk_holding(aid + "H1", "FXAIX", 50000.0, [gen.mk_lot(aid + "L1", 50000.0, 50000.0, "2019-01-01")])], gen.blocks())
             for aid in ("A1", "A2")]
    return p, gen.assemble_ci(p, accts)


class MergeSearch(unittest.TestCase):
    def test_a_split_sale_is_merged_into_one_account_and_is_cheaper_by_a_trade_charge(self):
        p, ci = client()
        prep = prepare(ci, p, [], Config(merge_search=False), tables=TABLES)
        P = with_pi(prep.state, PI)
        ia = [i for i, l in enumerate(P.lots) if P.accounts[l.acct].aid == "A1"][0]
        ib = [i for i, l in enumerate(P.lots) if P.accounts[l.acct].aid == "A2"][0]
        split = solve(P, [], fixed_sells={ia: 20000.0, ib: 20000.0})
        score = split.meta["candidate_scores"][0][1]
        self.assertEqual(sorted(P.lots[i].lid for i in split.sells), ["A1L1", "A2L1"])
        (sc, plan, label), tried, improved = _merge_search(P, [], (score, split, "x"), {}, time.perf_counter() + 20.0)
        self.assertGreaterEqual(tried, 1)
        self.assertEqual(improved, 1)
        self.assertEqual(len({P.lots[i].acct for i in plan.sells}), 1)                                       # one account sells now
        self.assertLess(sc, score - 20.0)                                                                    # a mutual-fund sale costs a $26.50 trade charge
        self.assertTrue(label.endswith("+merge"))
        ev = evaluate(P, plan)
        self.assertTrue(all(v for v in ev["checks"].values() if isinstance(v, bool)), ev["checks"])
        self.assertAlmostEqual(ev["total_one_off_cost"], score - (score - sc), delta=1.0)

    def test_the_engine_does_not_pay_two_charges_for_what_one_account_can_give(self):
        p, ci = client()
        r = cost(prepare(ci, p, [], tables=TABLES), PI, bands=False)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        sold_from = {k.split("L1")[0] for k in r["plan"]["sells"]}
        self.assertEqual(len(sold_from), 1, r["plan"]["sells"])

    def test_it_can_be_switched_off_and_never_makes_a_plan_dearer(self):
        p, ci = client()
        on = cost(prepare(ci, p, [], tables=TABLES), PI, bands=False)
        off = cost(prepare(ci, p, [], Config(merge_search=False), tables=TABLES), PI, bands=False)
        self.assertLessEqual(on["grand_total_cost"], off["grand_total_cost"] + 0.5)


if __name__ == "__main__":
    unittest.main()
