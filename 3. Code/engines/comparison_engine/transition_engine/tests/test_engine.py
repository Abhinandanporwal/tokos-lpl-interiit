"""Tests of the transition engine. Run from transition_engine/:  python -m unittest discover -s tests -v
All cases are seeded random and synthetic (tests/gen.py). The PS example client is not used (D10).
"""
import itertools
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from transition.costs import CostBook  # noqa: E402
from transition.engine import prepare, transition_cost  # noqa: E402
from transition.evaluate import evaluate  # noqa: E402
from transition.model import Config, Infeasible, build  # noqa: E402
from transition.solve import solve  # noqa: E402
from transition.taxmodel import Baseline, Events, TaxParams, marginal, tax  # noqa: E402

PREP = prepare()
SEEDS = range(1, 31)


def run(seed, cfg=None, **kw):
    ci, pi, persona = gen.random_case(seed, **kw)
    return ci, pi, persona, transition_cost(ci, pi, persona, cfg or Config(), prepared=PREP, bands=False)


class UnitTests(unittest.TestCase):
    cb = CostBook()
    tp = TaxParams()

    def test_percent_to_decimal_and_half_spread(self):
        # IVV 30-day median spread 0.01% (full) -> half per leg = 0.005% = 0.00005
        self.assertAlmostEqual(self.cb.half_spread("IVV", "base"), 0.00005, places=9)
        # displayed 0.00 is never zero (base 0.0025% midpoint): SPY half spread = 0.00000125... 0.0025%/2
        self.assertAlmostEqual(self.cb.half_spread("SPY", "base"), 0.0025 / 100 / 2, places=12)
        self.assertGreater(self.cb.half_spread("SPY", "favours"), 0.0)

    def test_mutual_fund_has_no_spread_but_a_charge(self):
        self.assertEqual(self.cb.half_spread("FXAIX", "base"), 0.0)
        self.assertAlmostEqual(self.cb.trade_charge("FXAIX", "base"), 26.5)
        self.assertAlmostEqual(self.cb.trade_charge("FXAIX", "favours"), 0.0)

    def test_against_commission_replaces_charge_min_30(self):
        self.assertAlmostEqual(self.cb.against_sell_commission(1000.0), 30.0)
        self.assertAlmostEqual(self.cb.against_sell_commission(100000.0), 1500.0)

    def test_exit_rate_schedule(self):
        ex = {"kind": "surrender_charge", "anchor_date": "2024-01-01", "end_date": "2031-01-01", "free_withdrawal_pct": 0.1, "market_value_adjustment": None,
              "schedule": [{"from_year": i + 1, "rate": r} for i, r in enumerate([0.07, 0.07, 0.06, 0.05, 0.04, 0.03, 0.02])], "applies_to": "both"}
        self.assertEqual(self.cb.exit_rate(ex, "2026-11-07")[0], 0.06)       # year 3
        self.assertEqual(self.cb.exit_rate(ex, "2031-06-01")[0], 0.0)        # after end date
        self.assertEqual(self.cb.exit_rate({"kind": "none"}, "2026-11-07")[0], 0.0)

    def test_tax_hand_checks(self):
        b = Baseline(fs="single", state="TX", age=40, deduction=16100.0)
        self.assertAlmostEqual(tax(self.tp, b, Events(lt=100000))["total"], 5167.5, places=4)        # (83,900-49,450)*15%
        b2 = Baseline(fs="single", state="TX", age=40, deduction=16100.0, ordinary=66100.0)
        self.assertAlmostEqual(tax(self.tp, b2, Events())["fed_ordinary"], 0.1 * 12400 + 0.12 * (50000 - 12400), places=4)

    def test_early_penalty_only_when_flagged(self):
        b = Baseline(fs="single", state="TX", age=40, deduction=16100.0, ordinary=100000.0)
        m = marginal(self.tp, b, Events(ordinary=10000.0, early_dist=10000.0))
        self.assertAlmostEqual(m["early_penalty"], 1000.0, places=6)
        self.assertEqual(marginal(self.tp, b, Events(ordinary=10000.0))["early_penalty"], 0.0)

    def test_niit_threshold(self):
        b = Baseline(fs="single", state="TX", age=40, deduction=16100.0, ordinary=250000.0)
        m = marginal(self.tp, b, Events(lt=10000.0))
        self.assertAlmostEqual(m["niit"], 0.038 * 10000.0, places=6)

    def test_marginal_is_not_an_average_rate(self):
        b = Baseline(fs="single", state="TX", age=40, deduction=16100.0)
        small = marginal(self.tp, b, Events(lt=1000.0))["total"]
        large = marginal(self.tp, b, Events(lt=200000.0))["total"]
        self.assertEqual(small, 0.0)                    # inside the 0% band
        self.assertGreater(large, 0.15 * 100000.0)


class PropertyTests(unittest.TestCase):
    def test_pi_equals_ci_costs_nothing(self):
        """PI = CI: no trades and $0 when no account transfer fee is triggered; with outside-firm accounts the cost is the fee plus the small
        sale needed to fund it (a fully invested account has no cash to pay the fee with)"""
        n = 0
        for seed in SEEDS:
            ci, _, persona = gen.random_case(seed)
            n_ann = sum(1 for a in ci["accounts"] for h in a["holdings"] if h["product_type"] in ("fixed_annuity", "variable_annuity"))
            fee_case = any(a["custodian_other_firm"] and a["scope"] == "in_scope" and a["transferable_in_kind"] is not False for a in ci["accounts"])
            for a in ci["accounts"]:
                a["custodian_other_firm"] = False
            pi = gen.pi_equal_ci(prepare(ci, persona, [], tables=PREP).moves_result.ci_after)      # after the RMD (its cash lands in the portfolio): the CI the weights stage trades
            r = transition_cost(ci, pi, persona, Config(pi_tolerance_usd=1000.0), prepared=PREP, bands=False, annuity_exit=[False] * n_ann)
            if r["status"] == "infeasible":
                continue
            n += 1
            self.assertEqual(r["status"], "ok", (seed, r.get("checks")))
            self.assertLess(r["total_one_off_cost"], 0.5, (seed, r["by_category"]))
            if "trade_charge" in r["by_category"]:                          # a trade is allowed only when it PAYS for itself: a harvested loss whose tax refund exceeds the charges (the solver now sees refunds)
                self.assertLess(r["total_one_off_cost"], 0.0, (seed, r["by_category"]))
                self.assertLess(r["by_category"].get("tax_federal_ordinary", 0.0) + r["by_category"].get("tax_federal_capital_gain", 0.0) + r["by_category"].get("tax_state", 0.0), 0.0, seed)
        self.assertGreater(n, 15)

    def test_pi_equals_ci_with_transfer_fees_is_small(self):
        for seed in list(SEEDS)[:12]:
            ci, _, persona = gen.random_case(seed)
            pi = gen.pi_equal_ci(ci)
            n_ann = sum(1 for a in ci["accounts"] for h in a["holdings"] if h["product_type"] in ("fixed_annuity", "variable_annuity"))
            r = transition_cost(ci, pi, persona, Config(), prepared=PREP, bands=False, annuity_exit=[False] * n_ann)
            if r["status"] != "ok":
                continue
            fees = r["by_category"].get("account_fee", 0.0)
            self.assertLessEqual(r["total_one_off_cost"], fees + 80.0 * max(1, int(fees // 125)) + 1.0, (seed, r["by_category"]))

    def test_conservation_and_pi_reached(self):
        n = 0
        for seed in SEEDS:
            ci, pi, persona, r = run(seed)
            if r["status"] == "infeasible":
                continue
            n += 1
            self.assertEqual(r["status"], "ok", (seed, r["checks"]))
            self.assertTrue(r["checks"]["conservation_ok"], seed)
            self.assertTrue(r["checks"]["pi_reached"], (seed, r["checks"]))
            self.assertTrue(r["checks"]["no_negative_holdings"], seed)
        self.assertGreater(n, 20)

    def test_never_worse_than_forced_liquidation(self):
        n = 0
        for seed in SEEDS:
            ci, pi, persona = gen.random_case(seed)
            try:
                P = build(ci, pi, persona, Config(), PREP["cost"], PREP["tp"])
                ann = [True] * len(P.annuities)
                best = evaluate(P, solve(P, ann))["total_one_off_cost"]
                naive = evaluate(P, solve(P, ann, force_sell_all=True))["total_one_off_cost"]
            except Infeasible:
                continue
            n += 1
            self.assertLessEqual(best, naive + 0.5, seed)
        self.assertGreater(n, 15)

    def test_scenario_order_for_the_same_plan(self):
        for seed in list(SEEDS)[:15]:
            ci, pi, persona = gen.random_case(seed)
            try:
                P = build(ci, pi, persona, Config(), PREP["cost"], PREP["tp"])
                plan = solve(P, [True] * len(P.annuities))
            except Infeasible:
                continue
            c = {s: evaluate(P, plan, scn=s, check=False)["total_one_off_cost"] for s in ("favours", "base", "against")}
            self.assertLessEqual(c["favours"], c["base"] + 1e-6, seed)
            self.assertLessEqual(c["base"], c["against"] + 1e-6, seed)

    def test_more_outside_cash_never_costs_more(self):
        for seed in list(SEEDS)[:12]:
            ci, pi, persona = gen.random_case(seed)
            persona["liquidity"]["cash_available_for_taxes"] = 0.0
            r0 = transition_cost(ci, pi, persona, prepared=PREP, bands=False)
            persona["liquidity"]["cash_available_for_taxes"] = 1e6
            r1 = transition_cost(ci, pi, persona, prepared=PREP, bands=False)
            if r0["status"] != "ok" or r1["status"] != "ok":
                continue
            self.assertLessEqual(r1["total_one_off_cost"], r0["total_one_off_cost"] + 1.0, seed)

    def test_determinism(self):
        ci, pi, persona = gen.random_case(7)
        a = transition_cost(ci, pi, persona, prepared=PREP, bands=False)
        b = transition_cost(ci, pi, persona, prepared=PREP, bands=False)
        a.pop("seconds", None), b.pop("seconds", None)
        self.assertEqual(json.dumps(a, sort_keys=True, default=str), json.dumps(b, sort_keys=True, default=str))

    def test_scope_rules(self):
        """held-away accounts, annuitised contracts and non-transferable accounts are never touched"""
        seen = set()
        for seed in SEEDS:
            ci, pi, persona, r = run(seed)
            if r["status"] == "infeasible":
                continue
            sold = set(r["plan"]["sells"]) | {k.split("/")[0] for k in r["plan"]["buys"]}
            for a in ci["accounts"]:
                touched = a["account_id"] in sold or any(l["lot_id"] in sold for h in a["holdings"] for l in h["lots"])
                bad = a["scope"] != "in_scope" or a["transferable_in_kind"] is False or any(
                    h["product_type"] in ("fixed_annuity",) and (a["account_facts"]["annuity"] or {}).get("annuitised") for h in a["holdings"])
                if bad:
                    seen.add(a["account_id"])
                    self.assertFalse(touched and a["scope"] != "in_scope", (seed, a["account_id"]))
                    self.assertFalse(any(l["lot_id"] in r["plan"]["sells"] for h in a["holdings"] for l in h["lots"]), (seed, a["account_id"]))
            for hid, ex in r["plan"]["annuity_exit"].items():
                for a in ci["accounts"]:
                    for h in a["holdings"]:
                        if h["holding_id"] == hid:
                            self.assertFalse((a["account_facts"]["annuity"] or {}).get("annuitised"), (seed, hid))
        self.assertGreater(len(seen), 3)

    def test_no_silent_zero_for_unknown_basis(self):
        hit = 0
        for seed in SEEDS:
            ci, pi, persona, r = run(seed)
            if r["status"] == "infeasible":
                continue
            has_unknown = any(l["basis_status"] == "unknown" for a in ci["accounts"] if a["scope"] == "in_scope" for h in a["holdings"] for l in h["lots"])
            sold_unknown = has_unknown and any("range:basis unknown" in f for f in r["flags"])
            if has_unknown:
                hit += 1
                self.assertTrue(sold_unknown, seed)
        self.assertGreater(hit, 0)


class OracleTests(unittest.TestCase):
    """small cases: no sell vector on a grid (completed by the exact buy solver and priced by the evaluator) beats the engine"""
    def test_engine_not_beaten_by_grid(self):
        n = 0
        for seed in range(100, 160):
            if n >= 6:
                break
            try:
                ci, pi, persona = gen.random_case(seed, n_accounts=2, allow=("taxable", "ira"), max_holdings=2)
            except RuntimeError:
                continue
            try:
                P = build(ci, pi, persona, Config(), PREP["cost"], PREP["tp"])
            except Infeasible:
                continue
            free = [i for i, l in enumerate(P.lots) if l.sym in P.pi]
            if not (1 <= len(free) <= 4):
                continue
            ann = [True] * len(P.annuities)
            best = evaluate(P, solve(P, ann))["total_one_off_cost"]
            grid_min = float("inf")
            for combo in itertools.product((0.0, 0.5, 1.0), repeat=len(free)):
                fs = {i: P.lots[i].v for i, l in enumerate(P.lots) if l.sym not in P.pi}
                fs.update({i: f * P.lots[i].v for i, f in zip(free, combo)})
                try:
                    c = evaluate(P, solve(P, ann, fixed_sells=fs), check=False)["total_one_off_cost"]
                except Infeasible:
                    continue
                grid_min = min(grid_min, c)
            n += 1
            self.assertLessEqual(best, grid_min + 1.0, (seed, best, grid_min))
        self.assertGreaterEqual(n, 3)


class AdvisorReviewTests(unittest.TestCase):
    """tests added after the advisor's final review of v0.1 (14 Nov)"""
    tp = TaxParams()

    def test_social_security_taxability_is_recomputed_with_the_events(self):
        from transition.taxmodel import baseline_from_persona
        persona = [p for p in gen.PERSONAS if p["persona_id"] == "P02"][0]
        b = baseline_from_persona(self.tp, persona)
        self.assertEqual(b.ss, 93000.0)
        base_ss = tax(self.tp, b, Events())["ss_taxable"]
        with_gain = tax(self.tp, b, Events(lt=50000.0))
        self.assertAlmostEqual(base_ss, 8125.0, places=2)                 # hand: min(.85*93000,.85*(46500-44000) + min(46500,.5*12000))
        self.assertAlmostEqual(with_gain["ss_taxable"], 50625.0, places=2)
        m = marginal(self.tp, b, Events(lt=50000.0))
        self.assertAlmostEqual(m["fed_ordinary"], 312.5, places=1)         # M-072 (D169): was 1,512.5 (10% of 15,125) before the federal senior deduction; the two filers take 6,000 each (the independent recomputation  agrees)
        self.assertGreater(m["total"], 1200.0)                              # M-072 (D169): was 1,500 before the federal senior deduction (the total is 1,290.05 now)
        # D116 (the team's state parameters): NC is a flat 3.99% on federal AGI less the state's own standard deduction (mfj 25,500). Benefits are not state-taxed (assumption, flagged): the state AGI of the
        # events = 50,000 (the gain) with a baseline state AGI of 0, so the state base rises by 50,000 - 25,500 = 24,500 (the unused part of the deduction absorbs 25,500): 3.99% x 24,500 = 977.55
        self.assertAlmostEqual(m["state"], 0.0399 * 24500.0, places=1)
        self.assertNotIn("state_social_security", m["flag"] or "")                    # D159: North Carolina exempts it (a data row), so no flag any more

    def test_employer_plan_without_separation_date_stays_out_of_the_base(self):
        n = 0
        for seed in SEEDS:
            ci, pi, persona = gen.random_case(seed, allow=("plan", "taxable", "ira"))
            try:
                P = build(ci, pi, persona, Config(), PREP["cost"], PREP["tp"])
            except Infeasible:
                continue
            ids_in = {P.accounts[l.acct].aid for l in P.lots}
            for a in ci["accounts"]:
                if a["account_type"] == "plan_401k_traditional" and not a["account_facts"]["retirement"]["separation_date"]:
                    n += 1
                    self.assertNotIn(a["account_id"], ids_in, seed)
                    self.assertTrue(any(o["account_id"] == a["account_id"] for o in P.out_of_base), seed)
        self.assertGreater(n, 3)

    def test_conservation_and_pi_reached_under_favours_and_against(self):
        for scn in ("favours", "against"):
            n = 0
            for seed in list(SEEDS)[:14]:
                ci, pi, persona = gen.random_case(seed)
                r = transition_cost(ci, pi, persona, Config(scenario=scn), prepared=PREP, bands=False)
                if r["status"] == "infeasible":
                    continue
                n += 1
                self.assertEqual(r["status"], "ok", (scn, seed, r["checks"]))
            self.assertGreater(n, 8, scn)

    def test_all_sheltered_ci_has_zero_tax(self):
        n = 0
        for seed in SEEDS:
            ci, pi, persona = gen.random_case(seed, allow=("ira", "roth"))
            r = transition_cost(ci, pi, persona, prepared=PREP, bands=False)
            if r["status"] == "infeasible":
                continue
            n += 1
            self.assertFalse([k for k in r["by_category"] if k.startswith("tax_")], (seed, r["by_category"]))
        self.assertGreater(n, 10)

    def test_higher_basis_never_raises_the_cost(self):
        n = 0
        for seed in list(SEEDS)[:16]:
            ci, pi, persona = gen.random_case(seed, allow=("taxable", "ira"))
            r0 = transition_cost(ci, pi, persona, prepared=PREP, bands=False)
            for a in ci["accounts"]:
                if a["tax_bucket"] == "taxable":
                    for h in a["holdings"]:
                        for l in h["lots"]:
                            if l["basis_status"] == "known":
                                l["basis_total"] = round(l["basis_total"] + 0.15 * l["market_value"], 2)
            r1 = transition_cost(ci, pi, persona, prepared=PREP, bands=False)
            if r0["status"] != "ok" or r1["status"] != "ok":
                continue
            n += 1
            self.assertLessEqual(r1["total_one_off_cost"], r0["total_one_off_cost"] + 1.0, seed)
        self.assertGreater(n, 6)

    def test_lot_selection_against_an_independent_grid(self):
        """hand-built case: one taxable ETF in three lots (high basis LT, low basis LT, short-term); PI halves it. Independent grid of lot mixes priced with the tax model only."""
        import copy
        persona = copy.deepcopy([p for p in gen.PERSONAS if p["persona_id"] == "P17"][0])
        persona["household"]["state"] = "TX"
        persona["household"]["primary"]["earned_income"]["annual_gross"] = 200000.0
        persona["wealth"]["investable_wealth"] = 100000.0
        persona["liquidity"]["cash_available_for_taxes"] = 100000.0
        val = persona["valuation_date"]
        lots = [gen.mk_lot("LA", 40000.0, 38000.0, "2020-01-01"), gen.mk_lot("LB", 40000.0, 8000.0, "2019-01-01"), gen.mk_lot("LC", 20000.0, 12000.0, "2026-06-01")]
        acct = gen.mk_account("A1", "taxable_brokerage", "taxable", [gen.mk_holding("H1", "SPY", 100000.0, lots)], gen.blocks())
        ci = {"schema_version": "0.1.0", "ci_id": "CI-HAND", "persona_id": persona["persona_id"], "persona_schema_version": persona["schema_version"], "variant_id": "hand", "origin": "curated",
              "generation": {"tier": "hand_specified", "seed": None, "generator_version": None, "plausibility_score": None, "plausibility_percentile": None, "coverage_cell": None},
              "valuation_date": val, "tax_year": 2026, "dollar_basis": "2026_usd", "total_value": 100000.0,
              "wealth_reconciliation": {"persona_investable_wealth": 100000.0, "excluded_value": 0.0, "difference": 0.0, "tolerance": 0.0, "pass": True},
              "value_by_scope": {"in_scope": 100000.0, "held_away": 0.0, "restricted": 0.0}, "aggregates": {"prior_year_end_traditional_balance": {"primary": None, "spouse": None}},
              "accounts": [acct], "derived": {**{k: None for k in ["after_tax_liquidation_value", "embedded_gain_short_term", "embedded_gain_long_term", "exit_charges_total", "max_position_share",
                                                                "blended_expense_ratio", "effective_fee_drag", "equity_share", "income_yield", "guaranteed_income_at_start_age", "annualised_volatility",
                                                                "worst_backtest_fall"]}, "tax_bucket_shares": None},
              "provenance": [{"field": "/accounts", "source_type": "synthetic", "confidence": "low", "source": "hand case", "note": "hand-built test case"}], "unknown_fields": []}
        self.assertEqual(gen.validate(ci, persona), [])
        r = transition_cost(ci, {"weights": {"SPY": 0.5, "AGG": 0.5}}, persona, Config(use_outside_cash_for_tax=True), prepared=PREP, bands=False)     # outside cash pays the tax, so the grid (sales of exactly $50,000) is comparable
        self.assertEqual(r["status"], "ok", r)
        tax_engine = sum(v for k, v in r["by_category"].items() if k.startswith("tax_"))
        from transition.taxmodel import baseline_from_persona
        b = baseline_from_persona(self.tp, persona)
        best = float("inf")
        step = 2500.0
        total = 50000.0
        a = 0.0
        while a <= 40000.0:
            bb = 0.0
            while bb <= 40000.0:
                c = total - a - bb
                if 0.0 <= c <= 20000.0:
                    t = marginal(self.tp, b, Events(st=0.4 * c, lt=0.05 * a + 0.8 * bb))["total"]
                    best = min(best, t)
                bb += step
            a += step
        self.assertLessEqual(tax_engine, best + 25.0, (tax_engine, best))     # the engine is not beaten by any lot mix on the grid (tolerance: $100 of PI slack)
        self.assertAlmostEqual(r["plan"]["sells"].get("LA", 0.0), 40000.0, delta=1.0)   # the low-gain lot goes first


if __name__ == "__main__":
    unittest.main()
