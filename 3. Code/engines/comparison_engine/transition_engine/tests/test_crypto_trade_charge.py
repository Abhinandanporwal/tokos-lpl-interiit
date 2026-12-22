"""30 Nov 2026: a product the cost data marks as not held in SAM (spot crypto) has no SAM trade charge; selling it must not crash
the engine (it raised KeyError 'no SAM trade charge for BTC'). The charge is $0 and an unsourced-cost flag says the venue fee is not charged.
A product whose charge is simply missing (no 'none' rule) still raises."""
import csv
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
from transition.costs import CostBook  # noqa: E402

TABLE = os.path.join(HERE, "..", "reference", "costs", "COST_TABLE_BY_PRODUCT.csv")


class NotHeldInSam(unittest.TestCase):
    def setUp(self):
        self.cb = CostBook()
        with open(TABLE, encoding="utf-8", newline="") as f:
            self.none_rule = [r["product_id"] for r in csv.DictReader(f)
                              if str(r["sam_trade_charge_rule"]).startswith("none") and not r["sam_trade_charge_usd_base"]]

    def test_every_not_held_product_costs_zero_and_is_flagged(self):
        self.assertTrue(self.none_rule, "the cost table lists no product outside SAM")
        for t in self.none_rule:
            for scn in ("favours", "base", "against"):
                self.assertEqual(self.cb.trade_charge(t, scn), 0.0, t)
            self.assertTrue(any(f.startswith("unsourced_cost:") and "not held in SAM" in f for f in self.cb.flags_for(t)), t)

    def test_a_missing_charge_without_the_rule_still_raises(self):
        t = next(iter(self.cb.prod))
        saved = dict(self.cb.prod[t])
        try:
            self.cb.prod[t]["sam_trade_charge_usd_base"] = ""
            self.cb.prod[t]["sam_trade_charge_rule"] = "per trade"
            with self.assertRaises(KeyError):
                self.cb.trade_charge(t, "base")
        finally:
            self.cb.prod[t] = saved


if __name__ == "__main__":
    unittest.main()
