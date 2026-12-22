"""D63 order (taxable, then a pre-tax distribution, Roth last), the tax-audit interface (D92) and D95 (an annuity never moves in kind): GENERATOR-FREE, so they run without the optimiser team's data."""
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_annuity_branches import PI, case  # noqa: E402
from test_moves import TABLES  # noqa: E402
from transition.engine import cost, prepare, surrenderable_annuities  # noqa: E402
from transition.model import Config  # noqa: E402
from transition.taxaudit import TaxEngineV1Audit  # noqa: E402

EX = {"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}


def big_conversion_case():
    """the IRA/Roth case of the regression test: a $180K conversion with no taxable money"""
    ci, pi, persona = gen.random_case(6, allow=("ira", "roth", "annuity_nq", "annuity_q"), n_accounts=random.Random(6).randint(1, 3))
    return ci, pi, persona, [{"type": "roth_conversion", "account_id": "A2", "amount": 179462.68}]


class RothLastIsAStrictOrderByDefault(unittest.TestCase):
    def test_the_ira_pays_before_the_roth_by_default_and_the_price_is_an_option(self):
        ci, pi, persona, moves = big_conversion_case()
        strict = cost(prepare(ci, persona, moves, tables=TABLES), pi, bands=False)
        self.assertEqual(strict["status"], "ok", strict.get("checks"))
        self.assertGreater(strict["plan"]["pretax_distribution"], 50000.0)                       # an IRA distribution pays, as D63 words it
        roth_paid = sum(v for k, v in strict["plan"]["funding"]["accounts"].items() if k.endswith("-R1"))
        self.assertEqual(roth_paid, 0.0)
        cheap = cost(prepare(ci, persona, moves, Config(roth_last_price=0.5), tables=TABLES), pi, bands=False)
        self.assertEqual(cheap["status"], "ok", cheap.get("checks"))
        self.assertLess(cheap["grand_total_cost"], strict["grand_total_cost"] - 1000.0)          # the lever is visible: at 0.5 the Roth pays and the ledger cost falls a lot
        self.assertGreater(sum(v for k, v in cheap["plan"]["funding"]["accounts"].items() if k.endswith("-R1")), 5000.0)


class BothRothOrdersArePriced(unittest.TestCase):
    """D115 (Q47, user: 'let the optimiser choose'): the engine returns the strict D63 plan and ALSO prices the order where the Roth pays earlier; it picks neither"""

    def test_both_orders_are_reported_and_the_returned_plan_stays_strict(self):
        ci, pi, persona, moves = big_conversion_case()
        r = cost(prepare(ci, persona, moves, tables=TABLES), pi, bands=False)
        ro = r["roth_order"]
        self.assertIsNotNone(ro)
        self.assertEqual(ro["returned"], "strict")
        self.assertAlmostEqual(ro["strict"]["grand_total_cost"], r["grand_total_cost"], places=2)          # the headline IS the strict order
        self.assertGreater(ro["strict"]["pretax_distribution"], 50000.0)
        alt = ro["roth_earlier"]
        self.assertEqual(alt["status"], "ok")
        self.assertLess(alt["grand_total_cost"], r["grand_total_cost"] - 1000.0)                           # the day-zero ledger cost is lower when the Roth pays
        self.assertAlmostEqual(ro["ledger_difference"], alt["grand_total_cost"] - r["grand_total_cost"], places=2)
        self.assertGreater(sum(v for k, v in alt["tax_paid_from"].items() if k.endswith("-R1")), 5000.0)
        cheap = cost(prepare(ci, persona, moves, Config(roth_last_price=0.5), tables=TABLES), pi, bands=False)
        self.assertAlmostEqual(alt["grand_total_cost"], cheap["grand_total_cost"], delta=1.0)             # the alternative is what the other setting returns

    def test_it_can_be_switched_off_and_is_absent_when_both_orders_are_the_same_plan(self):
        ci, pi, persona, moves = big_conversion_case()
        r = cost(prepare(ci, persona, moves, Config(report_roth_order=False), tables=TABLES), pi, bands=False)
        self.assertIsNone(r["roth_order"])
        p, ci2 = case()                                                                                    # no Roth, no IRA distribution: nothing to compare
        r2 = cost(prepare(ci2, p, [], tables=TABLES), PI, bands=False)
        self.assertIsNone(r2["roth_order"])


class AnnuitiesNeverMoveInKind(unittest.TestCase):
    def test_transferable_in_kind_false_does_not_stop_a_surrender_or_an_exchange(self):
        for qualified in (False, True):
            p, ci = case(qualified=qualified)
            for a in ci["accounts"]:
                if a["account_type"].startswith("annuity"):
                    a["transferable_in_kind"] = False                                              # what every generated annuity says
            prep = prepare(ci, p, [], tables=TABLES)
            self.assertEqual(surrenderable_annuities(prep), ["AN1H0"], qualified)
            r = cost(prep, PI, bands=False, annuity="surrender_all")
            self.assertEqual(r["status"], "ok", (qualified, r.get("infeasible_reason")))
            self.assertEqual(r["annuity_branch"]["surrender"], ["AN1H0"])
            self.assertIsNone(prepare(ci, p, [EX], tables=TABLES).error)


class Fake:
    def __init__(self, delta):
        self.delta = delta

    def audit(self, events, persona, post_record, ours):
        return {"provider_total_tax": ours["total_one_off_tax"] + self.delta, "notes": ["a fake provider"]}


class Boom:
    def audit(self, *a):
        raise ValueError("boom")


class TaxAuditInterface(unittest.TestCase):
    """interface only: the real tax engine was never run (D92); a fake provider stands in"""

    def setUp(self):
        self.p, self.ci = case()

    def run_(self, provider):
        prep = prepare(self.ci, self.p, [], Config(tax_audit=provider), tables=TABLES)
        return cost(prep, PI, bands=False, annuity="surrender_all")

    def test_the_difference_is_reported_and_the_decision_is_untouched(self):
        base = self.run_(None)
        r = self.run_(Fake(12.5))
        self.assertEqual(r["tax_audit"]["status"], "ok")
        self.assertAlmostEqual(r["tax_audit"]["difference"], 12.5, places=2)
        self.assertTrue(r["tax_audit"]["decision_unchanged"])
        self.assertNotIn("tax_audit", base)
        for k in ("grand_total_cost", "total_one_off_cost", "net_value_after_costs", "status"):
            self.assertEqual(r[k], base[k], k)
        self.assertEqual(r["plan"]["sells"], base["plan"]["sells"])

    def test_a_failing_or_missing_adapter_never_breaks_a_price(self):
        base = self.run_(None)
        for prov, status in ((Boom(), "audit_error"), (TaxEngineV1Audit(), "not_available")):
            r = self.run_(prov)
            self.assertEqual(r["tax_audit"]["status"], status)
            self.assertEqual(r["grand_total_cost"], base["grand_total_cost"])
            self.assertEqual(r["status"], "ok")


if __name__ == "__main__":
    unittest.main()
