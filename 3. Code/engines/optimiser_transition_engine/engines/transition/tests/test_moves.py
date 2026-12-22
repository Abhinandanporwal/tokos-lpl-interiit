"""Tests of MOVES (annuity exchange, rollover, Roth conversion), the annuity catalogue, the prepare/cost API and the post-transition record."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from transition.annuity import AnnuityCatalog, RATE_NAMES  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402
from transition.model import Config, with_pi  # noqa: E402
from transition.solve import gains, solve  # noqa: E402
from transition.taxmodel import Events, baseline_from_persona, marginal  # noqa: E402

TABLES = prepare()
CAT = TABLES.catalog


def persona_tx(age_dob=None, earned=150000.0):
    p = copy.deepcopy([x for x in gen.PERSONAS if x["persona_id"] == "P17"][0])
    p["household"]["state"] = "TX"
    p["household"]["primary"]["earned_income"]["annual_gross"] = earned
    p["liquidity"]["cash_available_for_taxes"] = 1e6
    p["liquidity"]["needs"] = []
    if age_dob:
        p["household"]["primary"]["date_of_birth"] = age_dob
    return p


def taxable_acct(aid="A1", value=100000.0):
    lots = [gen.mk_lot(aid + "L1", value * 0.6, value * 0.4, "2019-01-01"), gen.mk_lot(aid + "L2", value * 0.4, value * 0.38, "2021-03-01")]
    return gen.mk_account(aid, "taxable_brokerage", "taxable", [gen.mk_holding(aid + "H1", "VTI", value, lots)], gen.blocks())


class CatalogTests(unittest.TestCase):
    def test_every_rate_name_resolves_and_no_row_is_dropped(self):
        self.assertEqual(CAT.unmapped, [])
        self.assertEqual(len(CAT.rates), 1068)
        self.assertEqual(set(RATE_NAMES.values()), set(CAT.products))
        for key, p in CAT.products.items():
            self.assertTrue(p["schedules"], key)
            self.assertIsNotNone(p["min_premium"], key)
            self.assertEqual(p["max_issue_age"], 85, key)

    def test_state_schedule_variants(self):
        self.assertEqual(CAT.schedule("NYL_STMVA4", "TX", 5)[0], [0.07, 0.07, 0.07, 0.06, 0.05])
        self.assertEqual(CAT.schedule("NYL_STMVA4", "NY", 5)[0], [0.07, 0.06, 0.05, 0.04, 0.03])
        self.assertEqual(len(CAT.schedule("USAA_PDA", "CA", 10)[0]), 9)
        self.assertEqual(len(CAT.schedule("USAA_PDA", "TX", 10)[0]), 10)

    def test_refusal_reasons(self):
        ok, why = CAT.check_exchange("FIDELITY_FDRA", "NY", 3, 20000, 60)
        self.assertFalse(ok)
        self.assertTrue(any("New York" in w for w in why))
        ok, why = CAT.check_exchange("NYL_STMVA4", "TX", 5, 40000, 60)
        self.assertTrue(any("minimum" in w for w in why))
        ok, why = CAT.check_exchange("GUARDIAN_FTA", "TX", 5, 50000, 90)
        self.assertTrue(any("maximum issue age" in w for w in why))
        ok, why = CAT.check_exchange("GUARDIAN_FTA", "TX", 7, 50000, 60)
        self.assertTrue(any("not offered" in w for w in why))
        self.assertTrue(CAT.check_exchange("GUARDIAN_FTA", "TX", 5, 50000, 60)[0])


class AnnuityExchangeTests(unittest.TestCase):
    def setUp(self):
        self.p = persona_tx()
        val = self.p["valuation_date"]
        self.issue = "2023-06-01"                                  # contract year 4 on 2026-11-07
        self.ci = gen.assemble_ci(self.p, [taxable_acct(), gen.hand_annuity_account("AN1", 100000.0, self.issue, inv=70000.0)])
        self.assertEqual(gen.validate(self.ci, self.p), [])

    def test_hand_computed_surrender_charge_and_new_contract(self):
        prep = prepare(self.ci, self.p, [{"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        mr = prep.moves_result
        charge = [x for x in mr.ledger if x["category"] == "surrender_charge"][0]["amount_usd"]
        self.assertAlmostEqual(charge, 0.05 * (100000.0 - 0.10 * 100000.0), places=2)         # year 4 = 5%; 10% free: 5% x 90,000
        self.assertEqual(mr.tax["total"], 0.0)                                                # a 1035 exchange is tax-free
        new = [a for a in mr.ci_after["accounts"] if a["account_id"].startswith("AN1-X")][0]
        fa = new["account_facts"]["annuity"]
        self.assertEqual(fa["issue_date"], self.p["valuation_date"])
        self.assertEqual(fa["guarantee_period_years"], 5)
        self.assertAlmostEqual(fa["crediting_rate"], 0.0495, places=6)                        # Guardian 5-year base rate (jumbo not used)
        self.assertAlmostEqual(new["value"], 95500.0, places=2)
        self.assertEqual(new["holdings"][0]["exit_terms"]["anchor_date"], self.p["valuation_date"])
        self.assertEqual([s["rate"] for s in new["holdings"][0]["exit_terms"]["schedule"]], [0.07, 0.07, 0.07, 0.06, 0.05])
        self.assertFalse(any(a["account_id"] == "AN1" for a in mr.ci_after["accounts"]))
        self.assertTrue(any("1035" in f for f in mr.flags))

    def test_the_new_contract_stays_outside_the_weight_base(self):
        prep = prepare(self.ci, self.p, [{"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}], tables=TABLES)
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False)
        self.assertEqual(res["status"], "ok", res)
        self.assertTrue(any("annuity kept" in o["reason"] for o in res["out_of_base"]))
        self.assertAlmostEqual(res["moves_cost"], 4500.0, places=2)
        self.assertAlmostEqual(res["grand_total_cost"], res["moves_cost"] + res["total_one_off_cost"], places=6)

    def test_a_partial_exchange_is_refused_with_the_reason(self):                                     # user 14 Nov (D89)
        prep = prepare(self.ci, self.p, [{"type": "annuity_exchange", "holding_id": "AN1H0", "product": "MASSMUTUAL_SV", "guarantee_years": 4, "fraction": 0.5}], tables=TABLES)
        self.assertEqual(prep.error["status"], "infeasible")
        self.assertIn("partial 1035 exchange is not offered", " ".join(prep.error["move_errors"]))

    def test_each_refusal_is_explicit_never_silent(self):
        cases = [
            (self.ci, {"holding_id": "AN1H0", "product": "FIDELITY_FDRA", "guarantee_years": 4}, "not offered"),
            (self.ci, {"holding_id": "AN1H0", "product": "NYL_STMVA4", "guarantee_years": 9}, "not offered"),
            (self.ci, {"holding_id": "NOPE", "product": "GUARDIAN_FTA", "guarantee_years": 5}, "not found"),
            (self.ci, {"holding_id": "AN1H0", "product": "NOT_A_PRODUCT", "guarantee_years": 5}, "unknown annuity product"),
            (self.ci, {"holding_id": "A1H1", "product": "GUARDIAN_FTA", "guarantee_years": 5}, "not a deferred annuity"),
        ]
        for ci, mv, text in cases:
            prep = prepare(ci, self.p, [dict(mv, type="annuity_exchange")], tables=TABLES)
            self.assertIsNotNone(prep.error, mv)
            self.assertEqual(prep.error["status"], "infeasible")
            self.assertIn(text, " ".join(prep.error["move_errors"]), mv)
        ci2 = gen.assemble_ci(self.p, [gen.hand_annuity_account("AN2", 100000.0, self.issue, annuitised=True)])
        prep = prepare(ci2, self.p, [{"type": "annuity_exchange", "holding_id": "AN2H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}], tables=TABLES)
        self.assertIn("annuitised", " ".join(prep.error["move_errors"]))
        old = persona_tx(age_dob="1935-01-01")
        ci3 = gen.assemble_ci(old, [taxable_acct(), gen.hand_annuity_account("AN3", 100000.0, self.issue)])
        prep = prepare(ci3, old, [{"type": "annuity_exchange", "holding_id": "AN3H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}], tables=TABLES)
        self.assertIn("maximum issue age", " ".join(prep.error["move_errors"]))
        small = gen.assemble_ci(self.p, [taxable_acct(), gen.hand_annuity_account("AN4", 45000.0, self.issue)])
        prep = prepare(small, self.p, [{"type": "annuity_exchange", "holding_id": "AN4H0", "product": "NYL_STMVA4", "guarantee_years": 5}], tables=TABLES)
        self.assertIn("minimum", " ".join(prep.error["move_errors"]))


class RolloverAndRothTests(unittest.TestCase):
    def setUp(self):
        self.p = persona_tx()

    def _plan(self, aid, sep, other_firm=True, value=80000.0, atype="plan_401k_traditional"):
        h = gen.mk_holding(aid + "H1", "VTI", value, [gen.mk_lot(aid + "L1", value, None, None, "not_applicable", "other")])
        rb = gen.retirement_block()
        rb["separation_date"] = sep
        return gen.mk_account(aid, atype, "tax_deferred", [h], gen.blocks(retirement=rb), other_firm=other_firm)

    def test_rollover_needs_a_separation_date_and_puts_the_account_in_the_base(self):
        ci = gen.assemble_ci(self.p, [taxable_acct(), self._plan("P1", "2024-05-01")])
        prep = prepare(ci, self.p, [{"type": "rollover", "account_id": "P1"}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        fee = [x for x in prep.moves_result.ledger if x["category"] == "account_fee"][0]
        self.assertAlmostEqual(fee["amount_usd"], 125.0)                                 # C03 outside-firm termination (proxy)
        acct = [a for a in prep.moves_result.ci_after["accounts"] if a["account_id"] == "P1"][0]
        self.assertEqual(acct["account_type"], "rollover_ira")
        self.assertAlmostEqual(acct["value"], 80000.0 - 125.0, places=2)
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False)
        self.assertEqual(res["status"], "ok", res)
        self.assertFalse(any(o["account_id"] == "P1" for o in res["out_of_base"]))
        no_sep = gen.assemble_ci(self.p, [taxable_acct(), self._plan("P2", None)])
        prep = prepare(no_sep, self.p, [{"type": "rollover", "account_id": "P2"}], tables=TABLES)
        self.assertIn("separation date", " ".join(prep.error["move_errors"]))

    def test_plan_is_out_of_the_base_unless_rolled_over(self):
        ci = gen.assemble_ci(self.p, [taxable_acct(), self._plan("P1", "2024-05-01")])
        res = cost(prepare(ci, self.p, [], tables=TABLES), {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False)
        self.assertTrue(any(o["account_id"] == "P1" for o in res["out_of_base"]))

    def test_roth_conversion_tax_is_the_marginal_tax_of_the_taxable_part(self):
        p = persona_tx(earned=120000.0)
        h = gen.mk_holding("R1H1", "VTI", 100000.0, [gen.mk_lot("R1L1", 100000.0, None, None, "not_applicable", "other")])
        ira = gen.mk_account("R1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=gen.retirement_block()))
        ci = gen.assemble_ci(p, [taxable_acct(), ira])
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 40000.0}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        base = baseline_from_persona(TABLES.tp, p)
        expected = marginal(TABLES.tp, base, Events(ordinary=40000.0))["total"]                # after-tax basis 0 -> the whole amount is taxable
        self.assertAlmostEqual(prep.moves_result.tax["total"], expected, places=4)
        self.assertGreater(expected, 8000.0)
        accts = {a["account_id"]: a for a in prep.moves_result.ci_after["accounts"]}
        self.assertAlmostEqual(accts["R1-R1"]["value"], 40000.0, places=2)
        self.assertEqual(accts["R1-R1"]["account_type"], "roth_ira")
        self.assertAlmostEqual(accts["R1"]["value"], 60000.0 - 25.0, delta=0.05)               # 60,000 left, less the $25 conversion fee (C05)
        old = persona_tx(age_dob="1948-01-01")
        ci2 = gen.assemble_ci(old, [taxable_acct(), gen.mk_account("R2", "traditional_ira", "tax_deferred", [copy.deepcopy(h)], gen.blocks(retirement=gen.retirement_block()))])
        prep2 = prepare(ci2, old, [{"type": "roth_conversion", "account_id": "R2", "amount": 10000.0}], tables=TABLES)
        self.assertIsNone(prep2.error, prep2.error)                      # an owner at RMD age CAN convert (the RMD is taken first and is not convertible): see RmdTests
        self.assertGreater(prep2.moves_result.rmd_amount, 0.0)


class TwoStageTests(unittest.TestCase):
    def setUp(self):
        self.p = persona_tx(earned=120000.0)
        h = gen.mk_holding("R1H1", "VTI", 100000.0, [gen.mk_lot("R1L1", 100000.0, None, None, "not_applicable", "other")])
        ira = gen.mk_account("R1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=gen.retirement_block()))
        self.ci = gen.assemble_ci(self.p, [taxable_acct("A1", 120000.0), ira])
        self.moves = [{"type": "roth_conversion", "account_id": "R1", "amount": 30000.0}]

    def test_moves_are_priced_once_and_identical_across_weight_vectors(self):
        prep = prepare(self.ci, self.p, self.moves, tables=TABLES)
        r1 = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False)
        r2 = cost(prep, {"weights": {"IVV": 0.3, "BND": 0.3, "EFA": 0.4}}, bands=False)
        self.assertEqual(r1["status"], "ok", r1)
        self.assertEqual(r2["status"], "ok", r2)
        self.assertEqual(r1["moves_cost"], r2["moves_cost"])
        self.assertEqual(r1["moves"]["ledger"], r2["moves"]["ledger"])
        self.assertNotEqual(r1["total_one_off_cost"], r2["total_one_off_cost"])

    def test_moves_tax_plus_weights_tax_equals_the_combined_tax(self):
        prep = prepare(self.ci, self.p, self.moves, tables=TABLES)
        pi = {"weights": {"AGG": 0.6, "IVV": 0.4}}
        res = cost(prep, pi, bands=False)
        P = with_pi(prep.state, pi)
        plan = solve(P, [])
        gs, gl = gains(P, plan.sells)
        base = baseline_from_persona(TABLES.tp, self.p)
        combined = marginal(TABLES.tp, base, Events(ordinary=prep.moves_result.events.ordinary, st=gs, lt=gl))["total"]
        weights_tax = sum(v for k, v in res["by_category"].items() if k.startswith("tax_"))
        self.assertAlmostEqual(prep.moves_result.tax["total"] + weights_tax, combined, places=3)
        self.assertGreater(weights_tax, 0.0)

    def test_moves_tax_is_funded_and_dollars_conserve(self):
        p = copy.deepcopy(self.p)
        p["liquidity"]["cash_available_for_taxes"] = 0.0          # the conversion tax must then come out of the taxable account
        prep = prepare(self.ci, p, self.moves, tables=TABLES)
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False)
        self.assertEqual(res["status"], "ok", res)
        self.assertTrue(res["checks"]["conservation_ok"])
        self.assertGreater(res["plan"]["funding"]["accounts"]["A1"], prep.moves_result.tax["total"] * 0.99)


class FundingPolicyTests(unittest.TestCase):
    def test_outside_cash_pays_the_tax_first(self):
        p = persona_tx(earned=120000.0)
        h = gen.mk_holding("R1H1", "VTI", 100000.0, [gen.mk_lot("R1L1", 100000.0, None, None, "not_applicable", "other")])
        ira = gen.mk_account("R1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=gen.retirement_block()))
        ci = gen.assemble_ci(p, [taxable_acct("A1", 120000.0), ira])
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 30000.0}], cfg=Config(use_outside_cash_for_tax=True), tables=TABLES)     # the old path, switched on
        res = cost(prep, {"weights": {"IVV": 0.3, "BND": 0.3, "EFA": 0.4}}, bands=False, record=True)
        tax_total = prep.moves_result.tax["total"] + sum(v for k, v in res["by_category"].items() if k.startswith("tax_"))
        self.assertAlmostEqual(res["outside_cash_used"], tax_total, delta=0.05)
        self.assertAlmostEqual(res["plan"]["funding"]["accounts"].get("A1", 0.0), 0.0, delta=0.05)
        diff = res["post_transition_record"]["wealth_reconciliation"]["difference"]
        self.assertAlmostEqual(-diff, res["grand_total_cost"] - res["outside_cash_used"], delta=0.06)     # wealth in the record falls by the costs not paid from outside cash


class PostRecordTests(unittest.TestCase):
    def test_post_transition_record_validates_and_carries_lots(self):
        n = 0
        for seed in range(1, 31):
            ci, pi, persona = gen.random_case(seed)
            prep = prepare(ci, persona, [], tables=TABLES)
            res = cost(prep, pi, bands=False, record=True)
            if res["status"] != "ok":
                continue
            rec = res["post_transition_record"]
            errs = gen.validate(rec, persona)
            self.assertEqual(errs, [], (seed, errs[:3]))
            n += 1
            # dollars: record total = untouched accounts + net value of the weights stage
            P = with_pi(prep.state, pi)
            untouched = sum(a["value"] for a in prep.moves_result.ci_after["accounts"]) - P.v_base
            self.assertAlmostEqual(rec["total_value"], untouched + res["net_value_after_costs"], delta=0.06 + 1e-6 * rec["total_value"], msg=seed)
            wr = rec["wealth_reconciliation"]            # the tolerance comes from the ledger, so a lost holding would fail
            self.assertTrue(wr["pass"], seed)
            self.assertAlmostEqual(wr["tolerance"], res["grand_total_cost"] - res["outside_cash_used"] + 0.05, delta=0.08 + 1e-6 * rec["total_value"], msg=(seed, wr, res["grand_total_cost"]))
            # kept lots keep their dates; an unknown basis stays unknown
            old_lots = {l["lot_id"]: l for a in ci["accounts"] for h in a["holdings"] for l in h["lots"]}
            for a in rec["accounts"]:
                for h in a["holdings"]:
                    for l in h["lots"]:
                        if l["lot_id"] in old_lots and a["tax_bucket"] == "taxable":
                            self.assertEqual(l["acquisition_date"], old_lots[l["lot_id"]]["acquisition_date"], seed)
                            if old_lots[l["lot_id"]]["basis_status"] == "unknown":
                                self.assertIsNone(l["basis_total"], seed)
        self.assertGreater(n, 15)

    def test_record_after_moves_has_the_new_contract_and_the_roth(self):
        p = persona_tx(earned=120000.0)
        h = gen.mk_holding("R1H1", "VTI", 100000.0, [gen.mk_lot("R1L1", 100000.0, None, None, "not_applicable", "other")])
        ira = gen.mk_account("R1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=gen.retirement_block()))
        ci = gen.assemble_ci(p, [taxable_acct("A1", 120000.0), ira, gen.hand_annuity_account("AN1", 100000.0, "2023-06-01", inv=70000.0)])
        moves = [{"type": "annuity_exchange", "holding_id": "AN1H0", "product": "GUARDIAN_FTA", "guarantee_years": 5}, {"type": "roth_conversion", "account_id": "R1", "amount": 30000.0}]
        prep = prepare(ci, p, moves, tables=TABLES)
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False, record=True)
        self.assertEqual(res["status"], "ok", res)
        rec = res["post_transition_record"]
        self.assertEqual(gen.validate(rec, p), [])
        types = {a["account_id"]: a["account_type"] for a in rec["accounts"]}
        self.assertIn("roth_ira", types.values())
        self.assertTrue(any(k.startswith("AN1-X") for k in types))
        self.assertTrue(any("new holding" in x["note"] for x in rec["provenance"]))


class ReviewFixTests(unittest.TestCase):
    """tests added after the advisor's final review (14 Nov)"""

    def _ira(self, aid, value, other_firm=False):
        h = gen.mk_holding(aid + "H1", "VTI", value, [gen.mk_lot(aid + "L1", value, None, None, "not_applicable", "other")])
        return gen.mk_account(aid, "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=gen.retirement_block()), other_firm=other_firm)

    def test_a_locked_holding_in_a_base_account_is_carried_into_the_record(self):
        p = persona_tx()
        locked = gen.mk_holding("A1H2", "XLK", 30000.0, [gen.mk_lot("A1L9", 30000.0, 20000.0, "2020-01-01")])
        locked["liquidity"]["lockup_end_date"] = "2027-06-01"
        acct = taxable_acct("A1", 100000.0)
        acct["holdings"].append(locked)
        acct["value"] = 130000.0
        ci = gen.assemble_ci(p, [acct])
        self.assertEqual(gen.validate(ci, p), [])
        prep = prepare(ci, p, [], tables=TABLES)
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False, record=True)
        self.assertEqual(res["status"], "ok", res)
        self.assertTrue(any(o.get("holding_id") == "A1H2" for o in res["out_of_base"]))
        rec = res["post_transition_record"]
        self.assertEqual(gen.validate(rec, p), [])
        ids = [h["holding_id"] for a in rec["accounts"] for h in a["holdings"]]
        self.assertIn("A1H2", ids)
        kept = [h for a in rec["accounts"] for h in a["holdings"] if h["holding_id"] == "A1H2"][0]
        self.assertAlmostEqual(kept["market_value"], 30000.0, places=2)
        wr = rec["wealth_reconciliation"]
        self.assertAlmostEqual(wr["tolerance"], res["grand_total_cost"] - res["outside_cash_used"] + 0.05, delta=0.06)     # tolerance comes from the ledger
        self.assertTrue(wr["pass"])

    def test_a_lost_holding_would_fail_the_wealth_check(self):
        p = persona_tx()
        ci = gen.assemble_ci(p, [taxable_acct("A1", 100000.0)])
        prep = prepare(ci, p, [], tables=TABLES)
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False, record=True)
        rec = copy.deepcopy(res["post_transition_record"])
        a = rec["accounts"][0]
        lost = a["holdings"].pop()                                  # simulate a holding that vanished
        a["value"] = round(sum(h["market_value"] for h in a["holdings"]), 2)
        rec["total_value"] = a["value"]
        rec["value_by_scope"]["in_scope"] = a["value"]
        rec["wealth_reconciliation"]["difference"] = round(rec["total_value"] + rec["wealth_reconciliation"]["excluded_value"] - rec["wealth_reconciliation"]["persona_investable_wealth"], 2)
        rec["wealth_reconciliation"]["pass"] = abs(rec["wealth_reconciliation"]["difference"]) <= rec["wealth_reconciliation"]["tolerance"] + 0.01
        self.assertGreater(lost["market_value"], 1000.0)
        self.assertFalse(rec["wealth_reconciliation"]["pass"])
        self.assertTrue(gen.validate(rec, p))                        # the validator rejects it

    def test_roth_conversion_from_an_outside_firm_ira_pays_the_transfer_fee_once(self):
        p = persona_tx(earned=120000.0)
        ci = gen.assemble_ci(p, [taxable_acct("A1", 100000.0), self._ira("R1", 100000.0, other_firm=True)])
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 40000.0}], tables=TABLES)
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False)
        self.assertEqual(res["status"], "ok", res)
        fees = [x["amount_usd"] for x in res["moves"]["ledger"] + res["ledger"] if x["category"] == "account_fee"]
        self.assertEqual(sorted(fees), [25.0, 125.0])                 # C05 once, C03 once (on the source account in the weights stage)

    def test_full_balance_conversion_takes_the_fee_and_leaves_nothing_behind(self):
        p = persona_tx(earned=120000.0)
        ci = gen.assemble_ci(p, [taxable_acct("A1", 100000.0), self._ira("R1", 50000.0, other_firm=True)])
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 50000.0}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        accts = {a["account_id"]: a for a in prep.moves_result.ci_after["accounts"]}
        self.assertNotIn("R1", accts)                                  # the source is gone, no zero-value holding left
        self.assertAlmostEqual(accts["R1-R1"]["value"], 50000.0 - 25.0 - 125.0, places=2)
        self.assertTrue(all(h["market_value"] > 0 for a in accts.values() for h in a["holdings"]))
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False, record=True)
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(gen.validate(res["post_transition_record"], p), [])

    def test_unfundable_conversion_tax_is_named_not_generic(self):
        """a FULL conversion under 59.5 leaves only a Roth, which may not pay tax before 59.5 (basis/earnings split unknown): infeasible, with the reason named"""
        p = persona_tx(earned=120000.0)
        p["household"]["primary"]["date_of_birth"] = "1985-03-15"
        ci = gen.assemble_ci(p, [self._ira("R1", 100000.0)])
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 100000.0}], tables=TABLES)
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False)
        self.assertEqual(res["status"], "infeasible")
        self.assertIn("cannot be funded", res["infeasible_reason"])
        self.assertIn("Roth", res["infeasible_reason"])

    def test_ira_only_household_pays_the_conversion_tax_from_the_ira(self):
        """no outside cash and no taxable account: the tax comes out of the pre-tax account as a distribution (ordinary income; 10% extra under 59.5), solved to a fixed point"""
        for dob, penalty in (("1985-03-15", True), ("1960-03-15", False)):
            p = persona_tx(earned=120000.0)
            p["household"]["primary"]["date_of_birth"] = dob
            ci = gen.assemble_ci(p, [self._ira("R1", 100000.0)])
            prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 30000.0}], tables=TABLES)
            res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False, record=True)
            self.assertEqual(res["status"], "ok", (dob, res.get("infeasible_reason"), res.get("checks")))
            self.assertGreater(res["plan"]["funding"]["accounts"]["R1"], prep.moves_result.tax["total"] * 0.99)      # the IRA pays at least the moves' tax
            self.assertEqual(res["by_category"].get("tax_early_withdrawal_penalty", 0.0) > 0, penalty, dob)
            self.assertTrue(res["checks"]["tax_funded_by_the_portfolio"])
            self.assertLess(abs(res["plan"]["tax_residual"]), 0.01)
            self.assertEqual(gen.validate(res["post_transition_record"], p), [])

    def test_bands_with_moves_and_a_record_after_a_rollover(self):
        p = persona_tx()
        h = gen.mk_holding("P1H1", "VTI", 80000.0, [gen.mk_lot("P1L1", 80000.0, None, None, "not_applicable", "other")])
        rb = gen.retirement_block()
        rb["separation_date"] = "2024-05-01"
        plan = gen.mk_account("P1", "plan_401k_traditional", "tax_deferred", [h], gen.blocks(retirement=rb), other_firm=True)
        ci = gen.assemble_ci(p, [taxable_acct("A1", 100000.0), plan, gen.hand_annuity_account("AN1", 100000.0, "2023-06-01", inv=70000.0)])
        moves = [{"type": "rollover", "account_id": "P1"}, {"type": "annuity_exchange", "holding_id": "AN1H0", "product": "WS_SMARTSELECT", "guarantee_years": 4}]
        prep = prepare(ci, p, moves, tables=TABLES)
        res = cost(prep, {"weights": {"AGG": 0.4, "VTI": 0.6}}, bands=True, record=True)
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(set(res["bands"]), {"favours", "base", "against"})
        self.assertLessEqual(res["bands"]["favours"], res["bands"]["base"] + 1e-6)
        self.assertLessEqual(res["bands"]["base"], res["bands"]["against"] + 1e-6)
        self.assertIn("regret_usd", res["band_min_cost"]["against"])
        rec = res["post_transition_record"]
        self.assertEqual(gen.validate(rec, p), [])
        self.assertIn("rollover_ira", {a["account_type"] for a in rec["accounts"]})


class LossLotPremiseTests(unittest.TestCase):
    """user 14 Nov: the wash-sale rule lives in the tax engine and 'we never sell a product and buy it again'. With free placement the solver would otherwise harvest a loss and rebuy
    the same product in an IRA, so the premise is a CONSTRAINT: a loss lot is sold only if the product is bought nowhere."""

    def _ci(self):
        p = persona_tx(earned=120000.0)
        loss = gen.mk_lot("T1L1", 100000.0, 140000.0, "2021-01-01")                      # a $40,000 loss lot of VTI in the taxable account
        taxable = gen.mk_account("T1", "taxable_brokerage", "taxable", [gen.mk_holding("T1H1", "VTI", 100000.0, [loss])], gen.blocks())
        h = gen.mk_holding("I1H1", "SPAXX", 100000.0, [gen.mk_lot("I1L1", 100000.0, None, None, "not_applicable", "other")])
        ira = gen.mk_account("I1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=gen.retirement_block()))
        return p, gen.assemble_ci(p, [taxable, ira])

    def test_no_loss_harvest_with_rebuy(self):
        p, ci = self._ci()
        prep = prepare(ci, p, [], tables=TABLES)
        res = cost(prep, {"weights": {"VTI": 0.5, "BND": 0.5}}, bands=False)      # the PI keeps 50% in VTI: harvesting the loss and rebuying VTI in the IRA is exactly the wash sale
        self.assertEqual(res["status"], "ok", res.get("infeasible_reason"))
        self.assertTrue(res["checks"]["no_loss_sale_with_rebuy"])
        self.assertFalse(any(k.startswith("T1/VTI") or k.startswith("I1/VTI") for k in res["plan"]["buys"]) and res["plan"]["sells"].get("T1L1", 0) > 0)
        self.assertGreaterEqual(sum(v for k, v in res["by_category"].items() if k.startswith("tax_")), -1e-6)      # no harvested benefit

    def test_a_loss_is_recognised_in_full_when_the_product_is_left(self):
        p, ci = self._ci()
        prep = prepare(ci, p, [], tables=TABLES)
        res = cost(prep, {"weights": {"BND": 0.5, "IVV": 0.5}}, bands=False)      # VTI is not in the PI: the loss is real and nothing is rebought
        self.assertEqual(res["status"], "ok", res.get("infeasible_reason"))
        self.assertLess(sum(v for k, v in res["by_category"].items() if k.startswith("tax_")), 0.0)      # the loss lowers the tax (no guard zeroes it any more)
        self.assertGreater(res["plan"]["sells"]["T1L1"], 99999.0)

    def test_property_no_loss_sale_with_rebuy_on_random_cases(self):
        n = 0
        for seed in range(1, 40):
            ci, pi, persona = gen.random_case(seed)
            res = cost(prepare(ci, persona, [], tables=TABLES), pi, bands=False)
            if res["status"] == "infeasible":
                continue
            n += 1
            self.assertTrue(res["checks"]["no_loss_sale_with_rebuy"], seed)
            self.assertTrue(res["checks"]["tax_funded_by_the_portfolio"], seed)
        self.assertGreater(n, 15)


class RmdTests(unittest.TestCase):
    """user 14 Nov: model the RMDs. Due whatever the client does: baseline income, cash into the portfolio, conversion only of the balance after the RMD."""

    def _case(self, dob, ira=300000.0, pye=None, taken=None, earned=0.0):
        p = persona_tx(earned=earned)
        p["household"]["primary"]["date_of_birth"] = dob
        p["household"]["primary"]["employment_status"] = "retired"
        rb = gen.retirement_block()
        rb["prior_year_end_balance"], rb["rmd_taken_this_year"] = pye, taken
        h = gen.mk_holding("R1H1", "VTI", ira, [gen.mk_lot("R1L1", ira, None, None, "not_applicable", "other")])
        acc = gen.mk_account("R1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=rb))
        return p, gen.assemble_ci(p, [taxable_acct("A1", 100000.0), acc])

    def test_table_is_frozen_and_cross_checked(self):
        from transition.rmd import divisors
        d = divisors()
        self.assertEqual((d[72], d[73], d[75], d[100], d[120]), (27.4, 26.5, 24.6, 6.4, 2.0))
        import csv
        rows = list(csv.DictReader(open(os.path.join(HERE, "..", "reference", "rmd_uniform_lifetime.csv"), encoding="utf-8")))
        self.assertFalse(any("DISAGREE" in r["cross_check"] for r in rows))

    def test_start_age_by_birth_year(self):
        from transition.rmd import compute
        for dob, due in (("1955-03-15", False), ("1952-03-15", True), ("1962-03-15", False), ("1949-03-15", True)):
            p, ci = self._case(dob, pye=300000.0)
            items, _ = compute(ci, p, ci["valuation_date"])
            self.assertEqual(any(i["account_id"] == "R1" for i in items), due, dob)      # 2026: born 1952 turns 74 (>= 73); 1955 turns 71; 1962 turns 64

    def test_rmd_amount_and_cash_into_the_portfolio(self):
        p, ci = self._case("1952-03-15", pye=300000.0)           # age 74 on 31 Dec 2026: divisor 25.5
        prep = prepare(ci, p, [], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        due = 300000.0 / 25.5
        self.assertAlmostEqual(prep.moves_result.rmd_amount, due, places=2)
        self.assertAlmostEqual(prep.moves_result.baseline_add, due, places=2)
        accts = {a["account_id"]: a for a in prep.moves_result.ci_after["accounts"]}
        self.assertAlmostEqual(accts["R1"]["value"], 300000.0 - due, places=1)
        self.assertAlmostEqual(accts["A1"]["value"], 100000.0 + due, places=1)         # cash landed in the in-base taxable account
        self.assertEqual(accts["R1"]["account_facts"]["retirement"]["rmd_taken_this_year"], round(due, 2))
        self.assertEqual(prep.moves_result.tax["total"], 0.0)                         # the RMD is baseline, NOT a moves cost
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False, record=True)
        self.assertEqual(res["status"], "ok", res.get("infeasible_reason"))
        self.assertEqual(gen.validate(res["post_transition_record"], p), [])
        self.assertTrue(any("RMD" in f for f in res["flags"]))

    def test_already_taken_rmd_is_not_taken_again(self):
        p, ci = self._case("1952-03-15", pye=300000.0, taken=300000.0 / 25.5)
        prep = prepare(ci, p, [], tables=TABLES)
        self.assertEqual(prep.moves_result.rmd_amount, 0.0)
        p, ci = self._case("1952-03-15", pye=300000.0)
        p["household"]["primary"]["rmd_taken_this_year"] = 5000.0
        prep = prepare(ci, p, [], tables=TABLES)
        self.assertAlmostEqual(prep.moves_result.rmd_amount, 300000.0 / 25.5 - 5000.0, places=2)

    def test_missing_prior_year_balance_is_flagged_not_silent(self):
        p, ci = self._case("1952-03-15", pye=None)
        prep = prepare(ci, p, [], tables=TABLES)
        self.assertTrue(any("prior-year-end balance" in f for f in prep.moves_result.flags))

    def test_rmd_raises_the_marginal_tax_of_the_transition(self):
        """the RMD fills the brackets first: the same sale costs more tax with it than without"""
        p, ci = self._case("1952-03-15", ira=1000000.0, pye=1000000.0)
        p2, ci2 = self._case("1962-03-15", ira=1000000.0, pye=1000000.0)              # same assets, no RMD yet
        r1 = cost(prepare(ci, p, [], tables=TABLES), {"weights": {"AGG": 0.6, "IVV": 0.4}}, bands=False)      # VTI is left: the taxable lots are sold, their gain is stacked on the RMD
        r2 = cost(prepare(ci2, p2, [], tables=TABLES), {"weights": {"AGG": 0.6, "IVV": 0.4}}, bands=False)
        t1 = sum(v for k, v in r1["by_category"].items() if k.startswith("tax_"))
        t2 = sum(v for k, v in r2["by_category"].items() if k.startswith("tax_"))
        self.assertGreater(t1, t2)

    def test_conversion_at_rmd_age_works_on_the_balance_after_the_rmd(self):
        p, ci = self._case("1952-03-15", pye=300000.0)
        due = 300000.0 / 25.5
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 100000.0}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        roth = [a for a in prep.moves_result.ci_after["accounts"] if a["account_type"] == "roth_ira"][0]
        self.assertAlmostEqual(roth["value"], 100000.0, delta=1.0)                      # the $25 fee comes out of the source IRA
        ira = [a for a in prep.moves_result.ci_after["accounts"] if a["account_id"] == "R1"][0]
        self.assertAlmostEqual(ira["value"], 300000.0 - due - 100000.0 - 25.0, delta=1.0)
        prep2 = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 295000.0}], tables=TABLES)      # more than the balance after the RMD
        self.assertIsNotNone(prep2.error)
        self.assertIn("outside", prep2.error["infeasible_reason"])

    def test_no_taxable_account_creates_one_for_the_cash(self):
        p, ci = self._case("1952-03-15", pye=300000.0)
        ci["accounts"] = [a for a in ci["accounts"] if a["account_id"] != "A1"]
        ci = gen.assemble_ci(p, ci["accounts"])
        prep = prepare(ci, p, [], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        self.assertTrue(any(a["account_id"] == "R1-RMD" for a in prep.moves_result.ci_after["accounts"]))
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False, record=True)
        self.assertEqual(res["status"], "ok", res.get("infeasible_reason"))
        self.assertEqual(gen.validate(res["post_transition_record"], p), [])


class LiquidateAndRollTests(unittest.TestCase):
    """user 14 Nov: build liquidate-and-roll for plans that cannot move in kind"""

    def _plan(self, in_kind=False, sep="2024-05-01", extra=None, dob=None):
        p = persona_tx(earned=0.0 if dob else 100000.0, age_dob=dob)
        rb = gen.retirement_block()
        rb["separation_date"] = sep
        if extra:
            rb.update(extra)
        hs = [gen.mk_holding("P1H1", "VTI", 50000.0, [gen.mk_lot("P1L1", 50000.0, None, None, "not_applicable", "other")]),
              gen.mk_holding("P1H2", "SPHIX", 30000.0, [gen.mk_lot("P1L2", 30000.0, None, None, "not_applicable", "other")])]
        plan = gen.mk_account("P1", "plan_401k_traditional", "tax_deferred", hs, gen.blocks(retirement=rb), transferable=in_kind, other_firm=True)
        return p, gen.assemble_ci(p, [taxable_acct("A1", 100000.0), plan])

    def test_liquidate_and_roll_prices_the_sale_and_puts_cash_in_the_base(self):
        p, ci = self._plan()
        prep = prepare(ci, p, [{"type": "rollover", "account_id": "P1"}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        mr = prep.moves_result
        self.assertEqual(mr.applied[-1]["route"], "liquidate_and_roll")
        cats = {x["category"]: x["amount_usd"] for x in mr.ledger}
        self.assertAlmostEqual(cats["trade_charge"], 30.0, places=2)                  # VTI (ETF that cannot move in kind): $30; the mutual fund has no sourced cost
        self.assertEqual(cats["account_fee"], 125.0)                                  # C03, outside-firm retirement account
        self.assertTrue(any("SPHIX" in f and "not in the data" in f for f in mr.flags))     # unknown is flagged, never silently zero
        acct = [a for a in mr.ci_after["accounts"] if a["account_id"] == "P1"][0]
        self.assertEqual(acct["account_type"], "rollover_ira")
        self.assertAlmostEqual(acct["value"], 80000.0 - 30.0 - 125.0, places=2)
        self.assertEqual([h["product_ref"]["catalog_id"] for h in acct["holdings"]], ["CASH"])
        self.assertEqual(mr.tax["total"], 0.0)                                       # pre-tax to pre-tax: no tax
        res = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=True, record=True)
        self.assertEqual(res["status"], "ok", res.get("infeasible_reason"))
        self.assertAlmostEqual(res["grand_total_cost"] - res["total_one_off_cost"], 155.0, places=2)
        self.assertEqual(gen.validate(res["post_transition_record"], p), [])
        self.assertGreaterEqual(res["bands"]["against"], res["bands"]["favours"])

    def test_in_kind_plan_still_moves_in_kind_without_a_sale_charge(self):
        p, ci = self._plan(in_kind=True)
        prep = prepare(ci, p, [{"type": "rollover", "account_id": "P1"}], tables=TABLES)
        self.assertEqual(prep.moves_result.applied[-1]["route"], "in_kind")
        self.assertNotIn("trade_charge", {x["category"] for x in prep.moves_result.ledger})

    def test_separation_date_gate_employer_stock_and_locked_holdings_refuse(self):
        p, ci = self._plan(sep=None)
        prep = prepare(ci, p, [{"type": "rollover", "account_id": "P1"}], tables=TABLES)
        self.assertIn("separation date", prep.error["infeasible_reason"])
        p, ci = self._plan(extra={"employer_stock": {"cost_basis": 1000.0, "value": 5000.0}})
        prep = prepare(ci, p, [{"type": "rollover", "account_id": "P1"}], tables=TABLES)
        self.assertIn("employer stock", prep.error["infeasible_reason"])

    def test_plan_rmd_is_taken_before_the_rollover(self):
        p, ci = self._plan(dob="1950-06-01", extra={"prior_year_end_balance": 80000.0})
        prep = prepare(ci, p, [{"type": "rollover", "account_id": "P1"}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        due = 80000.0 / 23.7                                                        # age 76 on 31 Dec 2026: divisor 23.7
        self.assertAlmostEqual(prep.moves_result.rmd_amount, due, places=2)
        acct = [a for a in prep.moves_result.ci_after["accounts"] if a["account_id"] == "P1"][0]
        self.assertLess(acct["value"], 80000.0 - due + 1.0)                          # only the balance after the RMD is rolled


if __name__ == "__main__":
    unittest.main()
