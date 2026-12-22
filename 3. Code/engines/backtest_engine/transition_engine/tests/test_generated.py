"""Property tests over cases made by the optimiser team's GENERATOR (see gen_v2.py): nothing here is a hand-written CI, and no expected value is copied from an engine run.

Every property is an INVARIANT that must hold for any client:
  * intake accepts the generated CI; every PI prices with all engine checks true; the post-transition record validates; `distributions_taken_this_year` is untouched;
  * the PI that IS the CI (the generator's fee clone) costs nothing; transitioning the post-transition record to the same PI costs nothing more (idempotence);
  * MINIMALITY: no random feasible way to sell (priced by the same evaluator, buys re-solved exactly) beats the engine;
  * PRICE: the non-tax cost lines are re-computed here from the raw cost CSV, independently of CostBook;
  * METAMORPHIC: shuffling the accounts, splitting a taxable lot in two equal halves or multiplying all PI weights by 3 does not change the cost.
Seeds: GEN_TEST_SEEDS (default 10) starting at GEN_TEST_START (default 7000). A larger sweep: python tests/run_generated.py N WORKERS START. Skipped when the generator is not set up
(python tools/setup_generator.py).
"""
import copy
import csv
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen_v2  # noqa: E402
import run_generated as rgen  # noqa: E402
from transition import intake  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402
from transition.evaluate import evaluate  # noqa: E402
from transition.model import Config, Infeasible, with_pi  # noqa: E402
from transition.solve import policy_score, solve  # noqa: E402

N = int(os.environ.get("GEN_TEST_SEEDS", "10"))
START = int(os.environ.get("GEN_TEST_START", "7000"))
RAW = {r["product_id"]: r for r in csv.DictReader(open(os.path.join(HERE, "..", "reference", "costs", "COST_TABLE_BY_PRODUCT.csv"), encoding="utf-8"))}
TABLES = prepare()
CHECKS = ("conservation_ok", "pi_reached", "no_loss_sale_with_rebuy", "tax_funded_by_the_portfolio", "outside_cash_within_tax_paid")


def build_cases():
    out = []
    for seed in range(START, START + N):
        case = gen_v2.make(seed, n_pi=3, stress=True, answers=rgen.answers_for(seed))
        ci, persona = case["ci"], case["persona"]
        prep0 = prepare(ci, persona, [], Config(), tables=TABLES)
        if prep0.error:
            out.append({"seed": seed, "case": case, "prep0": prep0, "prep": prep0, "moves": []})
            continue
        moves = rgen.derive_moves(prep0, ci, persona, random.Random(seed * 31 + 7))
        prep = prepare(ci, persona, moves, Config(), tables=TABLES)
        while prep.error and moves:
            moves = moves[:-1]
            prep = prepare(ci, persona, moves, Config(), tables=TABLES)
        out.append({"seed": seed, "case": case, "prep0": prep0, "prep": prep, "moves": moves})
    return out


@unittest.skipUnless(gen_v2.available(), "generator not set up: python tools/setup_generator.py")
class GeneratedInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = build_cases()
        cls.solved = [c for c in cls.cases if not c["prep"].error]

    def pis(self, c):
        for k, p in enumerate(c["case"]["pis"]):
            w = gen_v2.base_weights(c["prep"], p["pi"])
            if w:
                yield k, p, w

    def test_intake_accepts_every_generated_ci(self):
        for c in self.cases:
            errs, _ = intake.validate_ci(c["case"]["ci"], c["case"]["persona"])
            self.assertEqual(errs, [], c["seed"])

    def test_every_pi_prices_with_all_checks_true_a_valid_record_and_untouched_distributions(self):
        import gen
        n = 0
        for c in self.solved:
            for k, p, w in self.pis(c):
                r = cost(c["prep"], w, bands=False, record=True)
                self.assertIn(r["status"], ("ok", "infeasible"), (c["seed"], k, r["status"], r.get("checks")))
                if r["status"] != "ok":
                    continue
                n += 1
                self.assertTrue(all(r["checks"].get(x, True) for x in CHECKS), (c["seed"], k, r["checks"]))
                self.assertEqual(gen.validate(r["post_transition_record"], c["case"]["persona"]), [], (c["seed"], k))
                before = {a["account_id"]: (a["account_facts"].get("retirement") or {}).get("distributions_taken_this_year") for a in c["case"]["ci"]["accounts"]}
                for a in r["post_transition_record"]["accounts"]:
                    ret = (a["account_facts"] or {}).get("retirement")
                    if ret is not None and a["account_id"] in before:
                        self.assertEqual(ret.get("distributions_taken_this_year"), before[a["account_id"]], (c["seed"], a["account_id"]))
        self.assertGreater(n, 5)

    def test_the_pi_that_is_the_ci_costs_nothing_and_the_post_record_is_a_fixed_point(self):
        done = 0
        for c in self.solved:
            prep = prepare(c["case"]["ci"], c["case"]["persona"], [], Config(), tables=TABLES)               # no moves, so only the PI differs from the CI
            if prep.error or prep.moves_result.rmd_items:
                continue
            clone = [p for p in c["case"]["pis"] if p["stress"] == "fee_clone"]
            if not clone:
                continue
            w = gen_v2.base_weights(prep, clone[0]["pi"])
            if not w:
                continue
            r = cost(prep, w, bands=False, record=True)
            self.assertEqual(r["status"], "ok", (c["seed"], r.get("infeasible_reason")))
            self.assertLessEqual(r["grand_total_cost"], 1.0, (c["seed"], r["by_category"]))                   # a loss can be harvested for a profit, but nothing is spent
            done += 1
            for k, p, w2 in [(0, None, None)]:
                pass
            for p in c["case"]["pis"]:
                w3 = gen_v2.base_weights(prep, p["pi"])
                if not w3 or p["stress"]:
                    continue
                r1 = cost(prep, w3, bands=False, record=True)
                if r1["status"] != "ok":
                    continue
                prep2 = prepare(r1["post_transition_record"], c["case"]["persona"], [], Config(), tables=TABLES)
                self.assertIsNone(prep2.error, (c["seed"], prep2.error))
                r2 = cost(prep2, w3, bands=False)
                self.assertEqual(r2["status"], "ok", (c["seed"], r2.get("infeasible_reason")))
                self.assertLessEqual(r2["grand_total_cost"], 2.0 + 1e-4 * r1["net_value_after_costs"], (c["seed"], r2["by_category"]))
                break
        self.assertGreater(done, 1)

    def test_no_random_feasible_plan_beats_the_engine(self):
        """sells are drawn at random (a non-PI lot is sold in full, any other lot sold or not, a random fraction); buys are re-solved exactly with those sells FIXED and priced by the
        same evaluator. The engine's minimum must be at or below every one of them."""
        tried = beaten = 0
        worst = 0.0
        for c in self.solved:
            for k, p, w in list(self.pis(c))[:2]:
                P = with_pi(c["prep"].state, w)
                try:
                    best = solve(P, [])
                except Infeasible:
                    continue
                best_cost = policy_score(P, best, evaluate(P, best)["total_one_off_cost"])          # the solver minimises cost + the Roth-last policy price (D63): compare on THAT
                rg = random.Random(c["seed"] * 13 + k)
                for _ in range(5):
                    sells = {}
                    for i, l in enumerate(P.lots):
                        if l.sym not in P.pi:
                            sells[i] = l.v
                        elif rg.random() < 0.35:
                            sells[i] = l.v * rg.choice([0.2, 0.5, 1.0])
                    try:
                        alt = solve(P, [], fixed_sells=sells)
                    except Infeasible:
                        continue
                    ev = evaluate(P, alt)
                    if not all(ev["checks"].get(x, True) for x in CHECKS):
                        continue
                    tried += 1
                    gap = best_cost - policy_score(P, alt, ev["total_one_off_cost"])
                    if gap > 1.0 + 1e-4 * abs(best_cost):
                        beaten += 1
                        worst = max(worst, gap)
        self.assertGreater(tried, 10)
        self.assertEqual(beaten, 0, "the engine was beaten by a random plan %d of %d times, by up to $%.2f" % (beaten, tried, worst))

    def test_the_non_tax_cost_lines_equal_an_independent_reprice_from_the_raw_cost_csv(self):
        def half(t):
            v = RAW[t]["spread_full_percent_base"]
            return float(v) / 100.0 / 2.0 if v else 0.0

        def fixed(t):
            return float(RAW[t]["sam_trade_charge_usd_base"])
        checked = 0
        for c in self.solved:
            for k, p, w in list(self.pis(c))[:2]:
                P = with_pi(c["prep"].state, w)
                try:
                    plan = solve(P, [])
                except Infeasible:
                    continue
                ev = evaluate(P, plan)
                spread = charge = 0.0
                sold = {}
                for i, s in plan.sells.items():
                    l = P.lots[i]
                    if l.sym == "CASH":
                        continue
                    spread += s * half(l.sym)
                    sold[(l.acct, l.sym)] = sold.get((l.acct, l.sym), 0.0) + s
                charge += sum(fixed(sym) for (a, sym), v in sold.items() if v > 0)
                for (a, sym), v in plan.buys.items():
                    if sym == "CASH" or v <= 0:
                        continue
                    spread += v * half(sym)
                    charge += fixed(sym)
                self.assertAlmostEqual(ev["by_category"].get("spread", 0.0), spread, delta=0.02, msg=(c["seed"], k))
                self.assertAlmostEqual(ev["by_category"].get("trade_charge", 0.0), charge, delta=0.02, msg=(c["seed"], k))
                checked += 1
        self.assertGreater(checked, 5)

    def test_shuffling_accounts_splitting_a_lot_and_scaling_the_weights_do_not_change_the_cost(self):
        def total(ci, persona, w, moves):
            prep = prepare(ci, persona, moves, Config(), tables=TABLES)
            if prep.error:
                return None
            r = cost(prep, w, bands=False)
            return r["grand_total_cost"] if r["status"] == "ok" else None
        n = 0
        for c in self.solved:
            ci, persona = c["case"]["ci"], c["case"]["persona"]
            got = list(self.pis(c))
            if not got:
                continue
            k, p, w = got[0]
            base = total(ci, persona, w, c["moves"])
            if base is None:
                continue
            tol = 2.0 + 2e-3 * abs(base)
            ci2 = copy.deepcopy(ci)
            random.Random(c["seed"]).shuffle(ci2["accounts"])
            v = total(ci2, persona, w, c["moves"])
            self.assertIsNotNone(v, c["seed"])
            self.assertAlmostEqual(v, base, delta=tol, msg=("shuffle", c["seed"]))
            w3 = {"weights": {t: 3.0 * x for t, x in w["weights"].items()}}
            self.assertAlmostEqual(total(ci, persona, w3, c["moves"]), base, delta=tol, msg=("scale", c["seed"]))
            ci3 = copy.deepcopy(ci)
            for a in ci3["accounts"]:
                if a["tax_bucket"] != "taxable" or a["account_type"] != "taxable_brokerage":
                    continue
                for h in a["holdings"]:
                    if h["lots"] and h["lots"][0]["market_value"] >= 2000 and h["lots"][0]["basis_total"] is not None:
                        l0 = h["lots"][0]
                        l1 = dict(l0, lot_id=l0["lot_id"] + "-S", market_value=round(l0["market_value"] / 2, 2), basis_total=round(l0["basis_total"] / 2, 2))
                        l0["market_value"] = round(l0["market_value"] - l1["market_value"], 2)
                        l0["basis_total"] = round(l0["basis_total"] - l1["basis_total"], 2)
                        h["lots"].append(l1)
                        break
                else:
                    continue
                break
            if intake.validate_ci(ci3, persona)[0] == []:
                self.assertAlmostEqual(total(ci3, persona, w, c["moves"]), base, delta=tol, msg=("split", c["seed"]))
            n += 1
        self.assertGreater(n, 3)


if __name__ == "__main__":
    unittest.main()
