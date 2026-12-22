"""The final CI schema (15 Nov): plan fee, qualified-opportunity-fund flag, annuity income terms, indexed annuities. Hand-built records; nothing from the generator.
Every record the ENGINE builds (an exchange, a purchase, an opened account, a rollover, a conversion, a post-transition record) must itself be legal under the final schema."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_moves import TABLES, persona_tx, taxable_acct  # noqa: E402
from transition.engine import cost, prepare, surrenderable_annuities  # noqa: E402
from transition.intake import validate_ci  # noqa: E402
from transition.legacy_ci import upgrade_ci  # noqa: E402

PI = {"weights": {"AGG": 0.5, "VTI": 0.5}}


def indexed_account(aid="IX1", value=100000.0, kind="fixed_indexed", bonus=0.05, recapture=True):
    a = gen.hand_annuity_account(aid, value, "2023-06-01", inv=70000.0)
    h = a["holdings"][0]
    h["product_type"] = "indexed_annuity"
    h["performance_source"] = {"kind": "labelled_proxy", "series_ref": None, "first_date": None, "proxy_label": "client-stated crediting rate", "proxy_reason": "indexed annuity: return not modelled from data (client terms)",
                               "distribution_data_tier": None, "data_tier_label": None}
    fa = a["account_facts"]["annuity"]
    fa.update(annuity_type=kind, crediting_rate=0.04, premium_bonus_rate=bonus, bonus_recapture=recapture, guaranteed_minimum_crediting_rate=0.01)
    fa["indexed_terms"] = {"index_name": "S&P 500", "crediting_term_years": 1, "cap": 0.07, "participation_rate": 1.0, "spread": None, "buffer": 0.10 if kind == "index_linked" else None, "floor": 0.0,
                           "return_basis": "client_stated_crediting_rate", "return_modelled_from_data": False}
    return a


def persona():
    p = persona_tx(earned=100000.0)
    p["liquidity"]["cash_available_for_taxes"] = 0.0
    return p


def case(*accts):
    p = persona()
    return p, gen.assemble_ci(p, [taxable_acct("A1", 100000.0)] + list(accts))


class LegacyRecords(unittest.TestCase):
    def test_a_record_of_the_earlier_schema_is_rejected_by_intake_and_legal_after_the_upgrade(self):
        p, ci = case(gen.hand_annuity_account("AN1", 80000.0, "2023-06-01"))
        old = copy.deepcopy(ci)
        for a in old["accounts"]:
            a.pop("plan_fee", None)
            a["account_facts"].get("annuity") and [a["account_facts"]["annuity"].pop(k, None) for k in ("indexed_terms", "payout_rate_by_age", "income_cola")]
            for h in a["holdings"]:
                h["tax_flags"].pop("qof", None)
        errs, _ = validate_ci(old, p)
        self.assertTrue(errs and any("plan_fee" in e or "qof" in e or "indexed_terms" in e for e in errs), errs[:3])
        prep = prepare(old, p, [], tables=TABLES)
        self.assertIsNotNone(prep.error)                                                                     # intake does NOT repair a record
        up = upgrade_ci(old)
        self.assertEqual(validate_ci(up, p)[0], [])
        self.assertEqual(upgrade_ci(up), up)                                                                 # idempotent
        for a, b in zip(ci["accounts"], up["accounts"]):                                                     # no existing value changed
            self.assertEqual(a["value"], b["value"])
            self.assertEqual([h["market_value"] for h in a["holdings"]], [h["market_value"] for h in b["holdings"]])


class IndexedAnnuity(unittest.TestCase):
    def test_an_indexed_annuity_is_legal_kept_out_of_the_base_and_surrenderable(self):
        for kind in ("fixed_indexed", "index_linked"):
            p, ci = case(indexed_account(kind=kind))
            self.assertEqual(validate_ci(ci, p)[0], [], kind)
            prep = prepare(ci, p, [], tables=TABLES)
            self.assertIsNone(prep.error, prep.error)
            self.assertEqual(surrenderable_annuities(prep), ["IX1H0"])
            keep = cost(prep, PI, bands=False)
            self.assertEqual(keep["status"], "ok", keep.get("infeasible_reason"))
            self.assertAlmostEqual(keep["kept_annuity_value"], 100000.0, places=2)
            self.assertTrue(any(o["holding_id"] == "IX1H0" for o in keep["out_of_base"]))

    def test_the_surrender_branch_prices_the_charge_and_says_what_is_not_priced(self):
        p, ci = case(indexed_account(kind="index_linked", bonus=0.05, recapture=True))
        prep = prepare(ci, p, [], tables=TABLES)
        sur = cost(prep, PI, bands=False, annuity="surrender_all", record=True)
        self.assertEqual(sur["status"], "ok", (sur.get("infeasible_reason"), sur.get("checks")))
        self.assertGreater(sur["by_category"].get("surrender_charge", 0.0), 0.0)                              # year 4 of the schedule, 5% on 90% of the value
        fl = " | ".join(sur["flags"])
        self.assertIn("indexed annuity", fl)
        self.assertIn("NOT modelled from data", fl) if "NOT modelled from data" in fl else self.assertIn("not modelled from data", fl)
        self.assertIn("interim index credits", fl)
        self.assertIn("5.00% of the premium", fl)                                                           # the bonus the CI states is quoted, not costed
        self.assertEqual(gen.validate(sur["post_transition_record"], p), [])

    def test_an_indexed_annuity_can_be_exchanged_and_the_new_contract_is_a_plain_mva_contract(self):
        p, ci = case(indexed_account())
        prep = prepare(ci, p, [{"type": "annuity_exchange", "holding_id": "IX1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        new = [a for a in prep.moves_result.ci_after["accounts"] if a["account_id"].endswith("-X1")][0]
        fa = new["account_facts"]["annuity"]
        self.assertEqual(fa["annuity_type"], "fixed")
        self.assertIsNone(fa["indexed_terms"])
        self.assertIsNone(fa["premium_bonus_rate"])
        r = cost(prep, PI, bands=False, record=True)
        self.assertEqual(r["status"], "ok", (r.get("infeasible_reason"), r.get("checks")))
        self.assertEqual(gen.validate(r["post_transition_record"], p), [])


class VariableAnnuityRecordedAsNone(unittest.TestCase):
    """R11 / D109: for a DEFERRED ANNUITY the schema cannot tell exit terms `none` from unknown, so `none` is priced as an unknown schedule (default, band, flag), never as a silent $0"""

    def variable(self):
        a = gen.hand_annuity_account("VA1", 100000.0, "2021-03-01")
        h = a["holdings"][0]
        h["product_type"] = "variable_annuity"
        h["exit_terms"] = gen.exit_none()
        a["account_facts"]["annuity"]["annuity_type"] = "variable"
        return a

    def test_the_charge_is_the_default_in_base_and_against_and_zero_in_favours_and_it_is_flagged(self):
        from transition.model import Config
        from transition.costs import unknown_exit_rate
        p, ci = case(self.variable())
        out = {}
        for scn in ("favours", "base", "against"):
            prep = prepare(ci, p, [], Config(scenario=scn), tables=TABLES)
            r = cost(prep, PI, bands=False, annuity="surrender_all")
            self.assertEqual(r["status"], "ok", (scn, r.get("infeasible_reason")))
            out[scn] = r["by_category"].get("surrender_charge", 0.0)
            if scn == "base":
                self.assertTrue(any("records exit terms `none`" in f for f in r["flags"]), r["flags"])
                self.assertTrue(any(f.startswith("band:exit terms incomplete") for f in r["flags"]), r["flags"])
        self.assertEqual(out["favours"], 0.0)
        self.assertAlmostEqual(out["base"], unknown_exit_rate() * 100000.0 * (1 - 0.0), delta=100000.0 * 0.011)       # the default rate on the value above the free share (the free-share default leans against: 0%)
        self.assertGreater(out["base"], 1000.0)
        self.assertAlmostEqual(out["against"], out["base"], places=2)

    def test_a_fund_with_exit_terms_none_is_unchanged(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        r = cost(prep, PI, bands=False)
        self.assertFalse(any("records exit terms `none`" in f for f in r["flags"]))

    def test_an_exchange_of_such_a_contract_charges_the_same_default(self):
        p, ci = case(self.variable())
        prep = prepare(ci, p, [{"type": "annuity_exchange", "holding_id": "VA1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        r = cost(prep, PI, bands=False)
        self.assertGreater(r["moves"]["nontax_cost"], 1000.0)
        self.assertTrue(any("records exit terms `none`" in f for f in r["flags"]), r["flags"])


class EngineBuiltRecordsAreLegal(unittest.TestCase):
    def test_every_move_leaves_a_legal_post_record(self):
        p = persona_tx(earned=150000.0)
        p["liquidity"]["cash_available_for_taxes"] = 0.0
        ann = gen.hand_annuity_account("AN1", 60000.0, "2018-01-01")
        ci = gen.assemble_ci(p, [taxable_acct("A1", 120000.0), ann])
        moves = [[{"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}],
                 [{"type": "annuity_purchase", "from_account_id": "A1", "amount": 30000.0, "product": "GUARDIAN_FTA", "guarantee_years": 5}]]
        for mv in moves:
            prep = prepare(ci, p, mv, tables=TABLES)
            self.assertIsNone(prep.error, (mv, prep.error))
            r = cost(prep, PI, bands=False, record=True)
            self.assertEqual(r["status"], "ok", (mv, r.get("infeasible_reason"), r.get("checks")))
            self.assertEqual(gen.validate(r["post_transition_record"], p), [], mv)
            if mv[0]["type"] != "annuity_purchase":                                                          # (limitation 94: after a purchase `ci_after` counts the premium twice, so its totals cannot reconcile)
                self.assertEqual(validate_ci(prep.moves_result.ci_after, p)[0], [], mv)                  # the CI AFTER the move is legal too


if __name__ == "__main__":
    unittest.main()
