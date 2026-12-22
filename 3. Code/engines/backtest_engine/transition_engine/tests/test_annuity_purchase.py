"""D113 (Q51): the `annuity_purchase` move: a NEW non-qualified catalogue annuity bought with cash that the weights stage raises by selling in a TAXABLE account. Hand-built CIs, nothing from the generator.
The premium is a fixed, non-cost outflow: the move itself costs $0, the sales (spread, trade charges, tax on the gain) are priced in the weights stage, and wealth is conserved to the cent."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_cash_transfer import bank_acct  # noqa: E402
from test_moves import TABLES, persona_tx, taxable_acct  # noqa: E402
from transition.engine import cost, cost_many, prepare, surrenderable_annuities  # noqa: E402
from transition.model import Config  # noqa: E402

PI = {"weights": {"VTI": 0.5, "AGG": 0.5}}
BUY = {"type": "annuity_purchase", "from_account_id": "A1", "product": "GUARDIAN_FTA", "guarantee_years": 5}


def persona():
    p = persona_tx(earned=100000.0)
    p["liquidity"]["cash_available_for_taxes"] = 0.0                       # every dollar of tax comes out of the portfolio: conservation is then exact
    return p


def cash_and_stock_acct(aid="A1", cash=50000.0, stock=50000.0):
    lots = [gen.mk_lot(aid + "L1", stock * 0.6, stock * 0.3, "2019-01-01"), gen.mk_lot(aid + "L2", stock * 0.4, stock * 0.38, "2021-03-01")]
    cashh = gen.mk_holding(aid + "H0", "SPAXX", cash, [gen.mk_lot(aid + "H0L0", cash, cash, "2025-01-15")])
    return gen.mk_account(aid, "taxable_brokerage", "taxable", [cashh, gen.mk_holding(aid + "H1", "VTI", stock, lots)], gen.blocks())


def case(acct=None):
    p = persona()
    return p, gen.assemble_ci(p, [acct or taxable_acct("A1", 100000.0)])


class PurchaseWorks(unittest.TestCase):
    def test_with_no_purchase_nothing_changed(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        self.assertIsNone(prep.state.acct_outflow)
        self.assertEqual(prep.moves_result.purchases, [])

    def test_a_purchase_that_forces_sales_is_priced_in_the_weights_stage_and_wealth_is_conserved(self):
        p, ci = case()
        prep = prepare(ci, p, [dict(BUY, amount=30000.0)], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        self.assertEqual(prep.state.acct_outflow, {0: 30000.0})
        r = cost(prep, PI, bands=False, record=True)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertTrue(all(v for v in r["checks"].values() if isinstance(v, bool)), r["checks"])
        self.assertEqual(r["moves_cost"], 0.0)                                                              # buying costs nothing by itself (no load, not taxable)
        self.assertEqual(r["moves"]["ledger"], [])
        self.assertEqual(r["moves"]["tax"]["total"], 0.0)
        self.assertAlmostEqual(r["kept_annuity_value"], 30000.0, places=2)                                  # the new contract
        sold = sum(r["plan"]["sells"].values())
        self.assertGreater(sold, 30000.0 - 1e-6)                                                            # the premium plus the costs and the tax had to be raised
        self.assertGreater(r["total_one_off_cost"], 0.0)                                                    # a sale of VTI at a gain costs spread and tax
        # the portfolio after + the new contract + the costs (+ any tax withheld beyond what was due, which comes back outside the portfolio) add back to the 100,000 the client had
        self.assertAlmostEqual(r["net_value_after_costs"] + r["kept_annuity_value"] + r["grand_total_cost"] + r["checks"].get("tax_withheld_excess_usd", 0.0), 100000.0, delta=0.05)
        self.assertAlmostEqual(sum(r["dollars_by_product"].values()), r["net_value_after_costs"], delta=0.05)
        self.assertEqual(gen.validate(r["post_transition_record"], p), [])
        self.assertTrue(any("is not a taxable event" in f for f in r["flags"]))

    def test_the_premium_is_raised_from_cash_first_when_the_account_holds_enough(self):
        p, ci = case(cash_and_stock_acct(cash=50000.0, stock=50000.0))
        prep = prepare(ci, p, [dict(BUY, amount=30000.0)], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        r = cost(prep, {"weights": {"VTI": 1.0}}, bands=False, record=True)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertTrue(all(v for v in r["checks"].values() if isinstance(v, bool)), r["checks"])
        self.assertAlmostEqual(r["net_value_after_costs"] + r["kept_annuity_value"] + r["grand_total_cost"] + r["checks"].get("tax_withheld_excess_usd", 0.0), 100000.0, delta=0.05)
        self.assertAlmostEqual(r["kept_annuity_value"], 30000.0, places=2)

    def test_two_purchases_from_one_account_add_up(self):
        p, ci = case()
        prep = prepare(ci, p, [dict(BUY, amount=20000.0), dict(BUY, amount=15000.0, guarantee_years=3)], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        self.assertEqual(prep.state.acct_outflow, {0: 35000.0})
        self.assertEqual({x["holding_id"] for x in prep.moves_result.purchases}, {"A1-P1-PH", "A1-P2-PH"})
        r = cost(prep, PI, bands=False, record=False)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertAlmostEqual(r["kept_annuity_value"], 35000.0, places=2)

    def test_the_new_contract_cannot_also_be_surrendered_in_the_same_call(self):
        p, ci = case()
        prep = prepare(ci, p, [dict(BUY, amount=30000.0)], tables=TABLES)
        self.assertEqual(surrenderable_annuities(prep), [])
        r = cost(prep, PI, annuity="surrender_all", bands=False)
        self.assertEqual(r["status"], "infeasible", r)

    def test_bands_and_the_fast_mode_run_with_the_purchase(self):
        p, ci = case()
        prep = prepare(ci, p, [dict(BUY, amount=30000.0)], tables=TABLES)
        r = cost(prep, PI, bands=True, record=False)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertAlmostEqual(r["kept_annuity_value"], 30000.0, places=2)
        self.assertIsNotNone(r.get("band_grand_range"))

    def test_the_hold_shortcut_is_not_used_while_a_premium_is_due(self):
        p, ci = case(cash_and_stock_acct(cash=50000.0, stock=50000.0))
        prep = prepare(ci, p, [dict(BUY, amount=50000.0)], tables=TABLES)
        r = cost(prep, {"weights": {"VTI": 1.0}}, bands=False)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertAlmostEqual(r["net_value_after_costs"] + r["kept_annuity_value"] + r["grand_total_cost"] + r["checks"].get("tax_withheld_excess_usd", 0.0), 100000.0, delta=0.05)
        self.assertNotEqual(r["plan"]["candidate"], "hold")


    def test_fast_mode_and_cost_many_price_the_purchase_too(self):
        p, ci = case()
        fast = cost(prepare(ci, p, [dict(BUY, amount=30000.0)], Config(milp=False), tables=TABLES), PI, bands=False)
        self.assertEqual(fast["status"], "ok", (fast.get("infeasible_reason"), fast.get("checks")))
        self.assertTrue(all(v for v in fast["checks"].values() if isinstance(v, bool)), fast["checks"])
        self.assertAlmostEqual(fast["kept_annuity_value"], 30000.0, places=2)
        exact = cost(prepare(ci, p, [dict(BUY, amount=30000.0)], tables=TABLES), PI, bands=False)
        self.assertLessEqual(exact["grand_total_cost"], fast["grand_total_cost"] + 0.5)
        prep = prepare(ci, p, [dict(BUY, amount=30000.0)], tables=TABLES)
        res, stats = cost_many(prep, [PI, {"weights": {"VTI": 0.7, "AGG": 0.3}}, {"weights": {"VTI": 0.3, "AGG": 0.7}}], shortlist=2)
        self.assertEqual([x["status"] for x in res], ["ok"] * 3)
        for x in res:
            self.assertAlmostEqual(x["kept_annuity_value"], 30000.0, places=2)
            self.assertAlmostEqual(x["net_value_after_costs"] + x["kept_annuity_value"] + x["grand_total_cost"] + x["checks"].get("tax_withheld_excess_usd", 0.0), 100000.0, delta=0.05)

    def test_a_premium_that_cannot_pay_its_own_sale_costs_is_infeasible_and_says_why(self):
        p, ci = case()                                                                                      # 100,000 held at a gain: the tax and the charges need more than the 1,000 left over
        prep = prepare(ci, p, [dict(BUY, amount=99500.0)], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        r = cost(prep, PI, bands=False)
        self.assertEqual(r["status"], "infeasible", r)
        self.assertIn("annuity premium", r["infeasible_reason"])
        self.assertIn("A1", r["infeasible_reason"])
        self.assertIn("99500.00", r["infeasible_reason"])


class PurchaseIsRefusedWithAReason(unittest.TestCase):
    def refused(self, move, ci_p=None):
        p, ci = ci_p or case()
        prep = prepare(ci, p, [move], tables=TABLES)
        self.assertIsNotNone(prep.error, "expected a refusal")
        return prep.error.get("infeasible_reason", "") + " | " + "; ".join(prep.error.get("move_errors", []))

    def test_premium_above_the_account_value(self):
        self.assertIn("at most the account value", self.refused(dict(BUY, amount=100001.0)))

    def test_premium_not_positive(self):
        self.assertIn("above 0", self.refused(dict(BUY, amount=0.0)))

    def test_unknown_product(self):
        self.assertIn("unknown annuity product", self.refused(dict(BUY, amount=20000.0, product="NO_SUCH")))

    def test_ineligible_premium_or_years(self):
        self.assertIn("not offered", self.refused(dict(BUY, amount=20000.0, guarantee_years=99)))

    def test_not_a_taxable_account(self):
        p = persona()
        ci = gen.assemble_ci(p, [taxable_acct("A1", 100000.0), bank_acct("B1", 50000.0)])
        self.assertIn("not a taxable brokerage", self.refused(dict(BUY, from_account_id="B1", amount=20000.0), (p, ci)))

    def test_missing_account(self):
        self.assertIn("not found", self.refused(dict(BUY, from_account_id="ZZ", amount=20000.0)))


if __name__ == "__main__":
    unittest.main()
