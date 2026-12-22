"""Annuity as a decision inside the engine (user 14 Nov): every branch is priced, none is chosen on cost."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_moves import TABLES, persona_tx, taxable_acct  # noqa: E402
from transition.engine import annuity_branches, cost, prepare, surrenderable_annuities  # noqa: E402

PI = {"weights": {"AGG": 0.5, "VTI": 0.5}}


def case(qualified=False, annuitised=False, dob=None, value=100000.0, inv=70000.0):
    p = persona_tx(earned=100000.0, age_dob=dob)
    an = gen.hand_annuity_account("AN1", value, "2023-06-01", qualified=qualified, annuitised=annuitised, inv=inv)
    return p, gen.assemble_ci(p, [taxable_acct("A1", 100000.0), an])


class AnnuityBranchTests(unittest.TestCase):
    def test_keep_is_the_default_and_costs_nothing_for_the_annuity(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        self.assertEqual(surrenderable_annuities(prep), ["AN1H0"])
        keep = cost(prep, PI, bands=False)
        self.assertEqual(keep["status"], "ok", keep.get("infeasible_reason"))
        self.assertEqual(keep["annuity_branch"], {"surrender": [], "keep": [], "fractions": {}})          # `fractions` added with R6 (partial surrender): empty on the keep branch
        self.assertAlmostEqual(keep["kept_annuity_value"], 100000.0, places=2)

    def test_surrender_branch_prices_charge_tax_and_reinvests_the_proceeds(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        keep = cost(prep, PI, bands=False)
        sur = cost(prep, PI, bands=False, annuity="surrender_all", record=True)
        self.assertEqual(sur["status"], "ok", (sur.get("infeasible_reason"), sur.get("checks")))
        self.assertEqual(sur["annuity_branch"]["surrender"], ["AN1H0"])
        cats = sur["by_category"]
        self.assertGreater(cats["surrender_charge"], 0.0)                  # year 4 of the schedule: 5% on 90% (10% free)
        self.assertAlmostEqual(cats["surrender_charge"], 0.05 * 90000.0, delta=1.0)
        self.assertGreater(cats["tax_federal_ordinary"], 0.0)              # the gain is ordinary income
        self.assertGreater(sur["total_one_off_cost"], keep["total_one_off_cost"])
        self.assertGreater(sur["net_value_after_costs"], keep["net_value_after_costs"] + 80000.0)         # the proceeds joined the base
        self.assertLess(sur["value_incl_kept_annuities"], keep["value_incl_kept_annuities"])           # surrender never wins on cost: the back-test must justify it
        self.assertTrue(sur["checks"]["conservation_ok"])
        rec = sur["post_transition_record"]
        self.assertEqual(gen.validate(rec, p), [])
        self.assertFalse(any(h["product_type"] == "fixed_annuity" for a in rec["accounts"] for h in a["holdings"]))
        self.assertTrue(rec["wealth_reconciliation"]["pass"])

    def test_under_59_and_a_gain_adds_the_early_penalty_and_a_qualified_annuity_is_untaxed(self):
        p, ci = case(dob="1985-03-15")
        prep = prepare(ci, p, [], tables=TABLES)
        sur = cost(prep, PI, bands=False, annuity="surrender_all")
        self.assertGreater(sur["by_category"].get("tax_early_withdrawal_penalty", 0.0), 0.0)
        p, ci = case(qualified=True, dob="1985-03-15")
        prep = prepare(ci, p, [], tables=TABLES)
        sur = cost(prep, PI, bands=False, annuity="surrender_all", record=True)
        self.assertEqual(sur["status"], "ok", sur.get("infeasible_reason"))
        self.assertNotIn("tax_early_withdrawal_penalty", sur["by_category"])
        self.assertEqual(gen.validate(sur["post_transition_record"], p), [])      # proceeds went to a pre-tax account

    def test_annuitised_contract_is_not_surrenderable(self):
        p, ci = case(annuitised=True)
        prep = prepare(ci, p, [], tables=TABLES)
        self.assertEqual(surrenderable_annuities(prep), [])
        r = cost(prep, PI, bands=False, annuity="surrender_all")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["annuity_branch"]["surrender"], [])
        r = cost(prep, PI, bands=False, annuity=["AN1H0"])
        self.assertEqual(r["status"], "infeasible")
        self.assertIn("cannot be surrendered", r["infeasible_reason"])

    def test_branches_are_all_priced_and_ranked_by_extra_cost(self):
        p = persona_tx(earned=100000.0)
        ci = gen.assemble_ci(p, [taxable_acct("A1", 100000.0), gen.hand_annuity_account("AN1", 60000.0, "2023-06-01", inv=40000.0), gen.hand_annuity_account("AN2", 80000.0, "2018-01-01", inv=50000.0)])
        prep = prepare(ci, p, [], tables=TABLES)
        br = annuity_branches(prep, PI)
        self.assertEqual(len(br), 4)                                       # 2 contracts: keep, AN1, AN2, both
        self.assertTrue(all(b["status"] == "ok" for b in br))
        keep = [b for b in br if not b["annuity_branch"]["surrender"]][0]
        self.assertEqual(keep["extra_cost_vs_keep"], 0.0)
        self.assertTrue(all(b["extra_cost_vs_keep"] >= -1e-6 for b in br))
        old = [b for b in br if b["annuity_branch"]["surrender"] == ["AN2H0"]][0]          # issued 2018: out of its 7-year schedule, no surrender charge
        self.assertAlmostEqual(old["by_category"].get("surrender_charge", 0.0), 0.0, places=6)

    def test_property_branches_conserve_on_random_cases(self):
        n = 0
        for seed in range(1, 60):
            ci, pi, persona = gen.random_case(seed)
            prep = prepare(ci, persona, [], tables=TABLES)
            if not surrenderable_annuities(prep):
                continue
            for r in annuity_branches(prep, pi, record=True):
                if r["status"] == "infeasible":
                    continue
                n += 1
                self.assertEqual(r["status"], "ok", (seed, r.get("checks")))
                self.assertEqual(gen.validate(r["post_transition_record"], persona), [], seed)
        self.assertGreater(n, 5)


class RankTargetsTests(unittest.TestCase):
    def test_ranking_lists_eligible_first_best_rate_first_and_explains_refusals(self):
        from transition.engine import rank_annuity_targets
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        r = rank_annuity_targets(prep, "AN1H0")
        self.assertTrue(r[0]["eligible"])
        el = [x for x in r if x["eligible"]]
        self.assertEqual([x["base_rate"] for x in el], sorted([x["base_rate"] for x in el], reverse=True))
        self.assertTrue(all(not x["eligible"] and x["reasons"] for x in r if not x["eligible"]))
        self.assertTrue(all(abs(x["exchange_cost"] - el[0]["exchange_cost"]) < 1e-9 for x in r))        # the cost does not depend on the target
        mv = {"type": "annuity_exchange", "holding_id": "AN1H0", "product": el[0]["product"], "guarantee_years": el[0]["years"]}
        prep2 = prepare(ci, p, [mv], tables=TABLES)
        self.assertIsNone(prep2.error, prep2.error)                                                       # the top-ranked target is accepted by the move


class KeptValueTests(unittest.TestCase):
    def test_value_incl_kept_annuities_is_comparable_with_an_annuitised_contract_beside_a_surrenderable_one(self):
        p = persona_tx(earned=100000.0)
        ci = gen.assemble_ci(p, [taxable_acct("A1", 100000.0), gen.hand_annuity_account("AN1", 60000.0, "2023-06-01", inv=40000.0),
                                 gen.hand_annuity_account("AN2", 50000.0, "2018-01-01", annuitised=True, inv=30000.0)])
        prep = prepare(ci, p, [], tables=TABLES)
        br = annuity_branches(prep, PI)
        self.assertEqual(len(br), 2)                                       # the annuitised contract is not a branch
        keep = [b for b in br if not b["annuity_branch"]["surrender"]][0]
        sur = [b for b in br if b["annuity_branch"]["surrender"]][0]
        self.assertAlmostEqual(keep["kept_annuity_value"], 110000.0, places=2)
        self.assertAlmostEqual(sur["kept_annuity_value"], 50000.0, places=2)      # the annuitised one is still kept
        # the household value after costs differs between the branches by exactly the extra cost (nothing else moved)
        self.assertAlmostEqual(keep["value_incl_kept_annuities"] - sur["value_incl_kept_annuities"], sur["extra_cost_vs_keep"], delta=1.0)


class RobustnessTests(unittest.TestCase):
    def test_variable_number_of_products_1_2_and_40(self):
        import random
        from transition.model import Config
        for n, exact in ((1, True), (2, True), (40, False)):
            for seed in (1, 2):
                ci, _, persona = gen.random_case(seed)
                pi = gen.random_pi(random.Random(seed * 7 + n), ci, n=n)
                prep = prepare(ci, persona, [], cfg=Config(milp=exact), tables=TABLES)
                r = cost(prep, pi, bands=False)
                self.assertIn(r["status"], ("ok", "infeasible"), (n, seed, r.get("checks")))
                if r["status"] == "ok":
                    self.assertIn(len(pi["weights"]), (n, n + 1))      # random_pi may add a cash weight
                    self.assertTrue(r["checks"]["conservation_ok"] and r["checks"]["pi_reached"], (n, seed))

    def test_a_timeout_is_never_reported_as_infeasible(self):
        import random
        from transition.model import Config
        ci, _, persona = gen.random_case(3)
        pi = gen.random_pi(random.Random(3 * 7 + 25), ci, n=25)
        r = cost(prepare(ci, persona, [], cfg=Config(time_limit=1e-4), tables=TABLES), pi, bands=False)
        self.assertNotEqual(r["status"], "infeasible", r.get("infeasible_reason"))
        self.assertIn(r["status"], ("ok", "solver_timeout"))

    def test_liquidate_and_roll_under_every_scenario(self):
        from test_moves import LiquidateAndRollTests
        from transition.model import Config
        t = LiquidateAndRollTests()
        p, ci = t._plan()
        for scn in ("favours", "base", "against"):
            prep = prepare(ci, p, [{"type": "rollover", "account_id": "P1"}], cfg=Config(scenario=scn), tables=TABLES)
            self.assertIsNone(prep.error, (scn, prep.error))
            self.assertEqual(cost(prep, PI, bands=False)["status"], "ok", scn)

    def test_a_roth_pays_the_tax_only_when_nothing_else_can_and_only_from_59_5(self):
        """full conversion of the only IRA leaves two Roth accounts and no pre-tax or taxable money: from 59.5 the Roth pays, under 59.5 the run is infeasible"""
        for dob, ok in (("1958-03-15", True), ("1985-03-15", False)):
            p = persona_tx(earned=0.0, age_dob=dob)
            h = gen.mk_holding("R1H1", "VTI", 60000.0, [gen.mk_lot("R1L1", 60000.0, None, None, "not_applicable", "other")])
            ira = gen.mk_account("R1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=gen.retirement_block()))
            h2 = gen.mk_holding("RR1", "VTI", 80000.0, [gen.mk_lot("RR1L", 80000.0, None, None, "not_applicable", "other")])
            roth = gen.mk_account("RO", "roth_ira", "tax_free", [h2], gen.blocks(roth={"first_contribution_year": 2010, "conversions": [], "distributions_this_year": {"amount": None, "taxable_part": None}}))
            ci = gen.assemble_ci(p, [ira, roth])
            prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 60000.0}], tables=TABLES)
            res = cost(prep, PI, bands=False, record=True)
            self.assertEqual(res["status"] == "ok", ok, (dob, res.get("infeasible_reason")))
            if ok:
                self.assertGreater(sum(res["plan"]["funding"]["accounts"].values()), prep.moves_result.tax["total"] * 0.99)
                self.assertTrue(res["checks"]["conservation_ok"] and res["checks"]["tax_funded_by_the_portfolio"])
                self.assertLess(abs(res["plan"]["tax_residual"]), 0.01)
                self.assertEqual(gen.validate(res["post_transition_record"], p), [])

    def test_regression_large_pretax_distribution_reaches_a_fixed_point(self):
        """seed 6 of the IRA/Roth batch: a $180K conversion with no taxable money; the IRA pays ~$79K (tax on the tax). It once stopped after 2 iterations because stage 2 could not raise cash inside the IRA."""
        import random
        ci, pi, persona = gen.random_case(6, allow=("ira", "roth", "annuity_nq", "annuity_q"), n_accounts=random.Random(6).randint(1, 3))
        moves = [{"type": "roth_conversion", "account_id": "A2", "amount": 179462.68}]
        from transition.model import Config
        prep = prepare(ci, persona, moves, Config(roth_last_price=10.0), tables=TABLES)         # the Roth made prohibitive: this test is about the IRA path (at the default price the engine now picks the Roth here: t/(1-t) = 0.75 > 0.5)
        self.assertIsNone(prep.error, prep.error)
        r = cost(prep, pi, bands=False, record=True)
        self.assertEqual(r["status"], "ok", r.get("checks"))
        self.assertGreater(r["plan"]["pretax_distribution"], 50000.0)
        self.assertLess(abs(r["plan"]["tax_residual"]), 0.01)
        self.assertEqual(gen.validate(r["post_transition_record"], persona), [])


if __name__ == "__main__":
    unittest.main()
