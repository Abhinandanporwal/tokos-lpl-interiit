"""A client that holds, in an in-scope account, a product the platform cannot hold (spot bitcoin ...) is refused at the door with a plain sentence, instead of after the optimiser ran;
held-away accounts are left alone; and the stage names the engine's sentence when no proposal could be priced.
Run: python -B -m unittest test_nonholdable   (from the pipeline folder)"""
import csv
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

import integrated as I


def holding(hid, ticker, value):
    return {"holding_id": hid, "product_ref": {"ticker": ticker}, "market_value": value}


def ci(scope_btc):
    return {"accounts": [{"account_id": "A1", "account_type": "roth_ira", "scope": scope_btc, "holdings": [holding("H1", "VTI", 100.0), holding("H2", "BTC", 25000.0)]},
                         {"account_id": "A2", "account_type": "taxable_brokerage", "scope": "in_scope", "holdings": [holding("H3", "IBIT", 500.0), holding("H4", "BND", 900.0)]}]}


class Door(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        (Path(self.d.name) / "COSTS_FINAL" / "COSTS_V2").mkdir(parents=True)
        with open(Path(self.d.name) / "COSTS_FINAL" / "COSTS_V2" / "COST_TABLE_BY_PRODUCT.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["product_id", "can_be_held_in_lpl_sam"])
            for p, v in (("VTI", "yes"), ("BND", "yes"), ("IBIT", "yes"), ("BTC", "no"), ("GOLD_PRICE", "not applicable")):
                w.writerow([p, v])

    def tearDown(self):
        self.d.cleanup()

    def test_bitcoin_in_an_in_scope_account_is_listed(self):
        bad = I.non_holdable_in_scope(ci("in_scope"), [self.d.name])
        self.assertEqual([(b["account_id"], b["ticker"], b["value"]) for b in bad], [("A1", "BTC", 25000.0)])
        self.assertIn("BTC $25,000 in account A1 (roth_ira)", I.refusal_text(bad))

    def test_a_bitcoin_etf_and_a_held_away_account_are_not_listed(self):
        self.assertEqual(I.non_holdable_in_scope(ci("held_away"), [self.d.name]), [])

    def test_without_the_cost_table_nothing_is_blocked(self):
        old = {k: os.environ.pop(k, None) for k in ("OPTENGINE_DATA_ROOT", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
        try:
            self.assertEqual(I.non_holdable_in_scope(ci("in_scope"), ["/nowhere"]), [])
        finally:
            for k, v in old.items():
                if v is not None:
                    os.environ[k] = v

    def test_solve_client_still_refuses_a_non_spot_product_the_platform_cannot_hold(self):
        # 4 Dec 2026: spot bitcoin / ether / gold is set aside by the input policy, so it never reaches this door; the door stays as the safety net for any OTHER product the cost table says cannot be held
        os.environ["OPTENGINE_DATA_ROOT"] = self.d.name
        with open(Path(self.d.name) / "COSTS_FINAL" / "COSTS_V2" / "COST_TABLE_BY_PRODUCT.csv", "a", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerow(["XYZ", "no"])
        c = ci("in_scope")
        c["accounts"][0]["holdings"][1] = holding("H2", "XYZ", 25000.0)
        try:
            row = I.solve_client(object(), {"household": {"filing_status": "single"}}, c, Path(self.d.name) / "w", "C1")
        finally:
            del os.environ["OPTENGINE_DATA_ROOT"]
        self.assertFalse(row["ok"])
        self.assertEqual(row["not_holdable"][0]["ticker"], "XYZ")
        self.assertIn("cannot hold", row["errors"][0])

    def test_solve_client_sets_spot_bitcoin_aside_instead_of_refusing(self):
        class Stop(Exception):
            pass

        class Eng:
            config: dict = {}

            def prepare(self, persona, c):
                self.seen = (persona, c)
                raise Stop("the engine was reached")

        os.environ["OPTENGINE_DATA_ROOT"] = self.d.name
        e = Eng()
        fake = {k: types.ModuleType(k) for k in ("optengine", "optengine.steps", "optengine.steps.s7_output_validation")}      # the optimiser itself is not needed to see what reaches it
        fake["optengine"].steps = fake["optengine.steps"]
        fake["optengine.steps"].s7_output_validation = fake["optengine.steps.s7_output_validation"]
        saved = {k: sys.modules.get(k) for k in fake}
        sys.modules.update(fake)
        try:
            row = I.solve_client(e, {"household": {"filing_status": "single"}, "wealth": {"investable_wealth": 30000.0}}, ci("in_scope"), Path(self.d.name) / "w", "C1")
        finally:
            del os.environ["OPTENGINE_DATA_ROOT"]
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        self.assertNotIn("not_holdable", row)
        self.assertEqual(row["set_aside_usd"], 25000.0)
        self.assertEqual(row["set_aside_items"][0]["ticker"], "BTC")
        persona, c = e.seen
        self.assertEqual(persona["wealth"]["other_assets"], 25000.0)
        self.assertEqual([h["holding_id"] for a in c["accounts"] for h in a["holdings"]], ["H1", "H3", "H4"])


if __name__ == "__main__":
    unittest.main()
