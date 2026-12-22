"""D105: the `cash_transfer` move (bank savings -> taxable brokerage), free and untaxed, so cash a PI deploys is part of the weight base. Hand-built CIs, nothing from the generator."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_moves import TABLES, persona_tx, taxable_acct  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402

PI = {"weights": {"VTI": 0.5, "AGG": 0.5}}


def bank_acct(aid, value, owner="primary", cd=False):
    h = gen.mk_holding(aid + "H0", "SPAXX", value, [gen.mk_lot(aid + "H0L0", value, value, "2024-01-15")])
    h["product_type"], h["product_ref"]["ticker"] = ("cd" if cd else "bank_deposit"), None
    h["performance_source"] = {"kind": "deposit_rate", "series_ref": "FDIC national rate", "first_date": None, "proxy_label": None, "proxy_reason": None, "distribution_data_tier": None, "data_tier_label": None}
    return gen.mk_account(aid, "bank_deposit", "taxable", [h], gen.blocks(bank={"rate": 0.02, "maturity_date": None, "early_withdrawal_penalty_months": None, "fdic_insured": True}),
                          transferable=False, owner=owner)


def case(bank=60000.0, taxable=100000.0, cd=False, bank_owner="primary"):
    p = persona_tx(earned=100000.0)
    return p, gen.assemble_ci(p, [taxable_acct("A1", taxable), bank_acct("B1", bank, owner=bank_owner, cd=cd)])


XFER = {"type": "cash_transfer", "from_account_id": "B1", "to_account_id": "A1"}


class CashTransferWorks(unittest.TestCase):
    def test_a_bank_account_that_cannot_move_in_kind_is_out_of_the_base_without_the_move(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        self.assertEqual({a.aid for a in prep.state.accounts}, {"A1"})

    def test_the_cash_joins_the_base_and_the_move_costs_nothing(self):
        p, ci = case()
        before = sum(a["value"] for a in ci["accounts"])
        prep = prepare(ci, p, [dict(XFER, amount=40000.0)], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        self.assertEqual({a.aid for a in prep.state.accounts}, {"A1"})
        self.assertAlmostEqual(sum(l.v for l in prep.state.lots), 140000.0, places=2)                     # 100,000 invested + the 40,000 transferred
        self.assertAlmostEqual(prep.moves_result.tax["total"], 0.0, places=6)
        self.assertEqual(prep.moves_result.ledger, [])
        after = prep.moves_result.ci_after
        self.assertAlmostEqual(sum(a["value"] for a in after["accounts"]), before, places=2)              # nothing created or lost
        b = [a for a in after["accounts"] if a["account_id"] == "B1"][0]
        self.assertAlmostEqual(b["value"], 20000.0, places=2)
        self.assertTrue(any("cash transfer" in f for f in prep.moves_result.flags))
        r = cost(prep, PI, bands=False, record=True)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertTrue(all(v for v in r["checks"].values() if isinstance(v, bool)), r["checks"])
        self.assertEqual(r["moves_cost"], 0.0)
        self.assertEqual([x for x in r["moves"]["ledger"]], [])                                              # the transfer adds no cost line of its own (the PI's own rebalancing is priced in the weights stage)
        self.assertEqual(gen.validate(r["post_transition_record"], p), [])

    def test_a_fraction_is_the_same_as_the_amount_and_a_second_transfer_adds_up(self):
        p, ci = case()
        a = prepare(ci, p, [dict(XFER, fraction=0.5)], tables=TABLES)
        b = prepare(ci, p, [dict(XFER, amount=30000.0)], tables=TABLES)
        self.assertAlmostEqual(sum(l.v for l in a.state.lots), sum(l.v for l in b.state.lots), places=2)
        c = prepare(ci, p, [dict(XFER, amount=10000.0), dict(XFER, amount=20000.0)], tables=TABLES)
        self.assertIsNone(c.error, c.error)
        self.assertAlmostEqual(sum(l.v for l in c.state.lots), 130000.0, places=2)

    def test_the_whole_balance_can_move(self):
        p, ci = case()
        prep = prepare(ci, p, [dict(XFER, amount=60000.0)], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        r = cost(prep, PI, bands=False, record=True)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        self.assertEqual(gen.validate(r["post_transition_record"], p), [])


class CashTransferCanOpenTheTaxableAccount(unittest.TestCase):
    """D117 (Q50): a PI may move cash into a taxable account the CI does not have; the move opens it (explicit flag), same owner and registration"""

    def only_bank(self):
        p = persona_tx(earned=100000.0)
        return p, gen.assemble_ci(p, [bank_acct("B1", 90000.0), taxable_acct("A1", 50000.0)])

    def test_the_move_opens_a_new_taxable_account_for_the_cash(self):
        p, ci = self.only_bank()
        mv = {"type": "cash_transfer", "from_account_id": "B1", "to_account_id": "A9", "amount": 60000.0, "open_account": True}
        prep = prepare(ci, p, [mv], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        after = prep.moves_result.ci_after
        new = [a for a in after["accounts"] if a["account_id"] == "A9"][0]
        self.assertEqual((new["account_type"], new["tax_bucket"], new["owner"]), ("taxable_brokerage", "taxable", "primary"))
        self.assertAlmostEqual(new["value"], 60000.0, places=2)
        self.assertAlmostEqual(sum(a["value"] for a in after["accounts"]), 140000.0, places=2)
        self.assertTrue(prep.moves_result.applied[-1]["opened_account"])
        self.assertTrue(any("new taxable brokerage account A9" in f for f in prep.moves_result.flags))
        r = cost(prep, PI, bands=False, record=True)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertTrue(all(v for v in r["checks"].values() if isinstance(v, bool)), r["checks"])
        self.assertEqual(gen.validate(r["post_transition_record"], p), [])

    def test_without_the_flag_an_unknown_account_is_still_refused(self):
        p, ci = self.only_bank()
        prep = prepare(ci, p, [{"type": "cash_transfer", "from_account_id": "B1", "to_account_id": "A9", "amount": 1000.0}], tables=TABLES)
        self.assertIn("not found", " ".join(prep.error["move_errors"]))

    def test_only_a_bank_account_may_open_one(self):
        p, ci = self.only_bank()
        prep = prepare(ci, p, [{"type": "cash_transfer", "from_account_id": "A1", "to_account_id": "A9", "amount": 1000.0, "open_account": True}], tables=TABLES)
        self.assertIsNotNone(prep.error)


class CashTransferIsRefusedWithTheReason(unittest.TestCase):
    def refused(self, ci, p, mv, text):
        prep = prepare(ci, p, [mv], tables=TABLES)
        self.assertIsNotNone(prep.error)
        self.assertIn(text, " ".join(prep.error["move_errors"]))

    def test_refusals(self):
        p, ci = case()
        self.refused(ci, p, dict(XFER, amount=70000.0), "must be above 0 and at most the account value")
        self.refused(ci, p, dict(XFER, amount=0.0), "must be above 0")
        self.refused(ci, p, dict(XFER), "exactly one of amount or fraction")
        self.refused(ci, p, dict(XFER, amount=1000.0, fraction=0.1), "exactly one of amount or fraction")
        self.refused(ci, p, dict(XFER, from_account_id="A1", to_account_id="B1", amount=1000.0), "not a bank deposit account")
        self.refused(ci, p, dict(XFER, from_account_id="NOPE", amount=1000.0), "not found")
        p, ci = case(cd=True)
        self.refused(ci, p, dict(XFER, amount=1000.0), "holds a CD")


if __name__ == "__main__":
    unittest.main()
