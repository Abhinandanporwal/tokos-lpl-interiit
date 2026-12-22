"""Property tests on GENERATED clients: random households (tax profiles in any state) and random portfolios drawn from the
data panel. Every expected value is derived from the inputs or from an independent oracle; nothing is a typed number.

The seed is random each run and printed on failure; replay with BT_SEED=<seed>. BT_N sets clients per test (default 6).
Run: python -m unittest discover -s tests -v"""
import copy
import json
import os
import random
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import fastsim, gen, intake, sim, tax_v2, taxes, te, windows  # noqa: E402
from btengine.api import Backtester  # noqa: E402
from btengine.report import strip_internal  # noqa: E402

SEED = int(os.environ.get("BT_SEED") or random.SystemRandom().randrange(10 ** 6))
N = int(os.environ.get("BT_N") or 6)
print(f"\n[test_properties] BT_SEED={SEED} BT_N={N}")


class Props(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bt = Backtester()
        cls.P = cls.bt.panel
        cls.states = sorted(te.gateway.state_codes())
        cls.rng = random.Random(SEED)
        cls.cases = []
        for i in range(N):
            s = cls.rng.randrange(10 ** 9)
            pf, prof, _ = gen.client(s, cls.P, cls.states)
            cls.cases.append((s, pf, prof, cls.bt.run(pf, tax_profile=prof)))

    def msg(self, s):
        return f"client seed {s} (suite BT_SEED={SEED})"

    def ok_cases(self):
        out = [c for c in self.cases if c[3]["status"] == "ok"]
        self.assertGreaterEqual(len(out), max(1, int(0.8 * len(self.cases))), "too few generated clients ran: a test that passes on nothing proves nothing")
        return out

    # ---------------------------------------------------------------- every run
    def test_runs_ok_checks_pass_json_strict(self):
        for s, pf, prof, r in self.ok_cases():
            self.assertTrue(all(c["pass"] for c in r["checks"]), (self.msg(s), r["checks"]))
            json.dumps(strip_internal(r), allow_nan=False)

    def test_window_counts_follow_from_the_span(self):
        for s, pf, prof, r in self.ok_cases():
            span = r["coverage"]["months"]
            for L in r["settings"]["lengths_years"]:
                n = 12 * L
                if n > span:
                    self.assertNotIn(f"{L}y", r["rolling"], self.msg(s))
                    continue
                self.assertEqual(r["rolling"][f"{L}y"]["windows"], span - n + 1, self.msg(s))
                self.assertEqual(len(r["nonoverlapping"][f"{L}y"]), span // n, self.msg(s))
            self.assertEqual(r["full_period"]["window"]["months"], span, self.msg(s))

    def test_value_order_cash_out_after_tax_pre_tax(self):
        for s, pf, prof, r in self.ok_cases():
            m = r["full_period"]["money"]
            if m["end_value_after_tax"] is None:
                continue
            tol = 1e-6 * m["end_value_pre_tax"] + 1
            # M-071: the back-test books the INCREMENTAL tax (with the portfolio's events minus without them); a realised loss deducts up to 3,000 a year from the other income,
            # so that tax can be NEGATIVE (a saving: seed 856282, a Minnesota couple with 26,300 earned income and about 440,000 of realised losses).  The value after tax may
            # exceed the value before tax by exactly the saving the report itself states, never by more.
            saving = max(0.0, -(m.get("tax_paid_yearly") or 0.0)) + max(0.0, -(m.get("tax_at_end_if_sold") or 0.0))
            self.assertLessEqual(m["end_value_after_tax"], m["end_value_pre_tax"] + saving + tol, self.msg(s))
            self.assertLessEqual(m["end_value_cash_out_today"], m["end_value_after_tax"] + tol, self.msg(s))
            b = m["end_value_after_tax_band"]
            self.assertGreaterEqual(b["all_unknown_qualified"] + 0.01, b["base"], self.msg(s))
            self.assertGreaterEqual(b["base"] + 0.01, b["all_unknown_ordinary"], self.msg(s))

    def test_walk_forward_folds_follow_from_the_span(self):
        for s, pf, prof, r in self.ok_cases():
            wf, span = r["walk_forward"], r["coverage"]["months"]
            cfg = wf.get("settings") or windows.WALK_FORWARD
            tr, ts = 12 * cfg["train_years"], 12 * cfg["test_years"]
            expect, t = 0, tr
            while t < span and span - t >= 6:
                expect += 1
                t += ts
            self.assertEqual(len(wf.get("folds", [])), expect, self.msg(s))
            if expect:
                self.assertEqual(wf["out_of_sample_chained"]["months"], span - tr, self.msg(s))

    # ---------------------------------------------------------------- independent oracles
    def test_gross_buy_and_hold_is_the_product_of_panel_returns(self):
        for s, pf, prof, r in self.ok_cases()[:3]:
            book, _ = intake.read(pf, self.P, tax_profile=prof)
            f, l = self.bt._coverage(book)[0]
            res = sim.simulate(book, self.P, f, l, "gross", "none")
            exp = 0.0
            for p in book.positions():
                ser = self.P.ret[self.P.idx[p.source[1]], f:l + 1] if p.source[0] == "panel" else self.P.rf[f:l + 1]
                exp += p.value * np.prod(1 + ser)
            self.assertAlmostEqual(res.values[-1] / exp, 1.0, places=10, msg=self.msg(s))

    def test_fee_closed_form_single_holding(self):
        rng = random.Random(SEED + 1)
        t = rng.choice(gen.full_history(self.P))
        fee = rng.choice([0.0025, 0.01, 0.02])
        v = rng.uniform(1e4, 1e7)
        pf = {"format": "simple", "valuation_date": gen.VALUATION_DATE, "accounts": [{"account_id": "X", "tax_bucket": "tax_free", "fee_rate": fee,
                                                                                      "holdings": [{"ticker": t, "value": v}]}]}
        book, err = intake.read(pf, self.P, tax_profile=gen.household(rng, self.states))
        self.assertIsNone(err)
        n = len(self.P.months)
        res = sim.simulate(book, self.P, 0, n - 1, "net_fees", "annual", cost_book=self.bt.cost_book)
        exp = v * np.prod((1 + self.P.ret[self.P.idx[t]]) * (1 - fee / 12))
        self.assertAlmostEqual(res.values[-1] / exp, 1.0, places=10, msg=f"{t} fee {fee}")

    def test_after_tax_equals_value_less_sale_tax_from_the_tax_model(self):
        """one taxable lot in a product that paid nothing over an 11-month window (no settlement): the after-tax value is the
        end value less the tax model's tax on selling it, computed here directly from transition.taxmodel"""
        rng = random.Random(SEED + 2)
        P = self.P
        L = 11
        cands = []
        for p in gen.full_history(P):
            i = P.idx[p]
            for st0 in range(0, len(P.months) - L, 13):
                if sum(np.nansum(P.inc[k][i, st0:st0 + L]) for k in P.inc) == 0:
                    cands.append((p, st0))
        self.assertTrue(cands, "no product without distributions in the panel")
        t, st0 = rng.choice(cands)
        v = rng.uniform(5e4, 2e6)
        basis = v * rng.uniform(0.2, 1.4)
        held = rng.choice([0, 6, 24])
        prof = gen.household(rng, self.states)
        pf = {"format": "simple", "valuation_date": gen.VALUATION_DATE, "accounts": [{"account_id": "T", "tax_bucket": "taxable", "fee_rate": 0.0,
                                                                                      "holdings": [{"ticker": t, "value": v, "basis": basis, "months_held": held}]}]}
        book, err = intake.read(pf, P, tax_profile=prof)
        self.assertIsNone(err)
        taxes.use("fast")             # the simulator's arithmetic against a formula from the same model (v2 is tested in its own tests)
        try:
            res = sim.simulate(book, P, st0, st0 + L - 1, "net_tax", "none", cost_book=self.bt.cost_book)
        finally:
            taxes.use("v2")
        end = v * np.prod(1 + P.ret[P.idx[t], st0:st0 + L])
        gain = end - basis
        lt = held + L >= 12
        tm = te.taxmodel
        b = book.baseline
        tax = tm.tax(te.tax_params(), b, tm.Events(st=0 if lt else gain, lt=gain if lt else 0))["total"] - tm.tax(te.tax_params(), b, tm.Events())["total"]
        self.assertAlmostEqual(res.end_after_tax, end - tax, places=4, msg=f"{t} from {P.months[st0]} {prof}")

    # ---------------------------------------------------------------- metamorphic
    def test_holding_order_and_lot_split_do_not_matter(self):
        for s, pf, prof, r in self.ok_cases()[:3]:
            q = copy.deepcopy(pf)
            rng = random.Random(s)
            for a in q["accounts"]:
                rng.shuffle(a["holdings"])
            rng.shuffle(q["accounts"])
            r2 = self.bt.run(q, tax_profile=prof, settings={"walk_forward": None, "tax_fallback_check": False})
            for k in ("end_value_gross", "end_value_net_fees", "end_value_after_tax"):
                self.assertAlmostEqual(r["full_period"]["money"][k] or 0, r2["full_period"]["money"][k] or 0, places=2, msg=(self.msg(s), k))

    def test_scale_invariance_where_it_must_hold(self):
        """gross and unrebalanced net_fees scale exactly with the money (no flat charges, no progressive tax involved)"""
        for s, pf, prof, r in self.ok_cases()[:3]:
            book, _ = intake.read(pf, self.P, tax_profile=prof)
            q = copy.deepcopy(pf)
            k = random.Random(s).choice([0.1, 3.0, 17.0])
            for a in q["accounts"]:
                for h in a["holdings"]:
                    h["value"] *= k
                    if "basis" in h and h["basis"] is not None:
                        h["basis"] *= k
            b2, _ = intake.read(q, self.P, tax_profile=prof)
            f, l = self.bt._coverage(book)[0]
            for lv in ("gross", "net_fees"):
                x = sim.simulate(book, self.P, f, l, lv, "none", cost_book=self.bt.cost_book).values
                y = sim.simulate(b2, self.P, f, l, lv, "none", cost_book=self.bt.cost_book).values
                self.assertTrue(np.allclose(y, k * x, rtol=1e-12), (self.msg(s), lv))

    def test_compare_is_antisymmetric_and_neutral_with_itself(self):
        cs = self.ok_cases()
        s, pf, prof, _ = cs[0]
        other = gen.portfolio(random.Random(s + 1), self.P, pid="OTHER")
        a, b, c = self.bt.run_pair(pf, other, tax_profile=prof, pi_fee=None)
        self.assertEqual(c["status"], "ok", (self.msg(s), c.get("error")))
        c2 = self.bt.compare(b, a, ("PI", "CI"))
        if c["after_tax_end"]["difference"] is not None:
            self.assertAlmostEqual(c["after_tax_end"]["difference"], -c2["after_tax_end"]["difference"], places=2)
        self.assertAlmostEqual(c["pre_tax_end"]["difference"], -c2["pre_tax_end"]["difference"], places=2)
        same = self.bt.compare(a, a)
        self.assertEqual(same["transition_cost"]["amount"], 0.0)
        self.assertAlmostEqual(same["after_tax_end"]["difference"] or 0.0, 0.0, places=2)
        if same["waterfall"]:
            self.assertAlmostEqual(same["waterfall"][-1]["amount"], 0.0, places=2)
            self.assertAlmostEqual(sum(x["amount"] for x in c["waterfall"][:-1]), c["waterfall"][-1]["amount"], places=1)
            self.assertAlmostEqual(c["waterfall"][-1]["amount"], c["after_tax_end"]["difference"], places=1)

    # ---------------------------------------------------------------- fast model = reference
    def test_batched_simulator_equals_reference_loop(self):
        rng = random.Random(SEED + 3)
        for s, pf, prof, r in self.ok_cases()[:4]:
            book, _ = intake.read(pf, self.P, tax_profile=prof)
            f, l = self.bt._coverage(book)[0]
            L = rng.choice([12, 24, 37])
            if l - f + 1 < L:
                continue
            starts = sorted(rng.sample(range(f, l - L + 2), min(5, l - L + 2 - f)))
            for lv in ("gross", "net_fees"):
                for rule in [r for r in sim.REBALANCE_RULES if r != "shared"]:      # SR-1 runs in the loop (api._batch)
                    B = fastsim.simulate_batch(book, self.P, starts, L, lv, rule, self.bt.cost_book)
                    for i, st0 in enumerate(starts):
                        R = sim.simulate(book, self.P, st0, st0 + L - 1, lv, rule, cost_book=self.bt.cost_book)
                        self.assertTrue(np.allclose(B.values[i], R.values, rtol=1e-11, atol=1e-6), (self.msg(s), lv, rule, st0))
                        self.assertAlmostEqual(B.costs[i].sum(), R.costs.sum(), places=6)
                        self.assertEqual(int(B.trades[i]), R.trades)

    # ---------------------------------------------------------------- data rules
    def test_late_start_shrinks_the_span_and_refuses_longer_windows(self):
        rng = random.Random(SEED + 4)
        late = rng.choice(gen.late_starters(self.P))
        first = self.P.coverage(late)[0]
        pf = gen.portfolio(rng, self.P, late=late, pid="LATE")
        r = self.bt.run(pf, tax_profile=gen.household(rng, self.states), settings={"walk_forward": None})
        self.assertEqual(r["status"], "ok", (late, r.get("error")))
        self.assertEqual(r["coverage"]["first"], self.P.months[first])
        span = len(self.P.months) - first
        refused = {x.get("length_years") for x in r["refused_windows"]}
        self.assertEqual(refused - {None}, {L for L in windows.LENGTHS_YEARS if 12 * L > span})

    def test_too_few_common_months_is_refused(self):
        rng = random.Random(SEED + 9)
        short = gen.late_starters(self.P, min_months=1, max_months=windows.MIN_MONTHS - 1)
        if not short:
            self.skipTest("no product in the panel has under 12 months")
        pf = gen.portfolio(rng, self.P, late=rng.choice(short), pid="SHORT")
        r = self.bt.run(pf, tax_profile=gen.household(rng, self.states))
        self.assertEqual(r["status"], "refused")
        self.assertEqual(r["error"]["code"], "span_too_short")

    def test_a_ticker_not_in_the_panel_is_refused_not_invented(self):
        rng = random.Random(SEED + 5)
        pf = gen.portfolio(rng, self.P)
        fake = "ZZ" + "".join(rng.choice("QXJ") for _ in range(4))
        self.assertFalse(self.P.has(fake))
        pf["accounts"][0]["holdings"][0]["ticker"] = fake
        r = self.bt.run(pf, tax_profile=gen.household(rng, self.states))
        self.assertEqual(r["status"], "refused")
        self.assertEqual(r["error"]["code"], "needs_input")

    def test_no_household_is_refused_never_guessed(self):
        rng = random.Random(SEED + 6)
        pf = gen.portfolio(rng, self.P)
        r = self.bt.run(pf)
        self.assertEqual(r["status"], "refused")
        self.assertEqual(r["error"]["code"], "persona_unknown")

    def test_fast_mode_cannot_see_the_holdout_months(self):
        s, pf, prof, _ = self.ok_cases()[0]
        P = self.P
        before = self.bt.run(pf, tax_profile=prof, settings={"mode": "fast"})
        h = P.month_idx[windows.HOLDOUT_START]
        saved = (P.ret.copy(), P.rf.copy(), {k: v.copy() for k, v in P.deposit.items()})
        try:
            P.ret[:, h:] = P.ret[:, h:] * -3.0 + 0.05
            P.rf[h:] = 0.02
            for v in P.deposit.values():
                v[h:] = 0.02
            after = self.bt.run(pf, tax_profile=prof, settings={"mode": "fast"})
        finally:
            P.ret[:], P.rf[:] = saved[0], saved[1]
            for k, v in saved[2].items():
                P.deposit[k][:] = v
        self.assertEqual(before["fast"], after["fast"], self.msg(s))
        self.assertEqual(before["rolling_medians"], after["rolling_medians"], self.msg(s))
        self.assertEqual(before["fast_ends_before_holdout"], P.months[h - 1])
        self.assertNotIn("holdout", strip_internal(before))

    # ---------------------------------------------------------------- household = parameters
    def test_household_parameters_move_the_tax_the_right_way(self):
        """the same portfolio for the same household in a state without income tax and in one with it"""
        rng = random.Random(SEED + 7)
        tm = te.taxmodel
        probe = {x: tm.tax(te.tax_params(), tm.Baseline(fs="single", state=x, age=50, ordinary=200000.0, deduction=16100.0), tm.Events())["state"]
                 for x in self.states}
        free = [x for x, v in probe.items() if v == 0]          # derived from the state data, not listed by hand
        taxed = [x for x, v in probe.items() if v and v > 5000]
        self.assertTrue(free and taxed)
        pf = gen.portfolio(rng, self.P, n_accounts=1)
        pf["accounts"][0]["tax_bucket"] = "taxable"
        for h in pf["accounts"][0]["holdings"]:
            h.setdefault("basis", h["value"] * 0.5)
            h.setdefault("months_held", 30)
        prof = gen.household(rng, self.states)
        prof["earned_income"] = max(prof["earned_income"], 150000.0)
        a = self.bt.run(pf, tax_profile=dict(prof, state=rng.choice(free)), settings={"walk_forward": None})
        b = self.bt.run(pf, tax_profile=dict(prof, state=rng.choice(taxed)), settings={"walk_forward": None})
        self.assertEqual(a["full_period"]["money"]["tax_state"], 0.0)
        self.assertGreater(b["full_period"]["money"]["tax_state"], 0.0)
        self.assertGreater(a["full_period"]["money"]["end_value_after_tax"], b["full_period"]["money"]["end_value_after_tax"])

    def test_deferred_money_average_rule(self):
        """IRA money: for every withdrawal length the tax is years x the tax model's extra tax on one year's withdrawal (computed
        here directly from the tax model); the plan-until age from settings is used and reported. (More years do NOT always mean
        less tax: phase-ins such as qualified dividends moving from the 0% to the 15% rate, Social Security becoming taxable, or
        the NIIT threshold make the tax non-convex. Found by this test on 4% of random households; B46.)"""
        rng = random.Random(SEED + 8)
        prof = gen.household(rng, self.states)
        p, probs = te.gateway.profile_persona(prof, {"valuation_date": gen.VALUATION_DATE})
        self.assertFalse(probs)
        b = te.baseline(p)
        bal = rng.uniform(2e5, 5e6)
        tm = te.taxmodel
        for yrs in (1, 5, 15, 30):
            rule = taxes.DeferredRule(yrs, max(b.age, 60), max(b.age, 60) + yrs, 0.0, "test")
            t, rate = taxes.deferred_tax(b, bal, 0.0, rule)
            w = bal / yrs
            one = taxes.incremental_tax(b, taxes.empty_events(), extra_ordinary=w)["total"]   # the run's provider (v2 since B52)
            self.assertGreaterEqual(rate, 0.0)
            self.assertAlmostEqual(t, yrs * max(0.0, one), delta=0.01 + 1e-9 * bal, msg=(prof, yrs))
        pf = gen.portfolio(rng, self.P, n_accounts=1)
        pf["accounts"][0]["tax_bucket"] = "tax_deferred"
        for h in pf["accounts"][0]["holdings"]:
            h.pop("basis", None)
            h.pop("months_held", None)
        pu = round(max(b.age, 60) + rng.randint(5, 30))
        r = self.bt.run(pf, tax_profile=prof, settings={"client": {"plan_until_age": pu}, "walk_forward": None, "tax_fallback_check": False})
        self.assertEqual(r["client"]["plan_until_age"], {"value": pu, "source": "settings.client"})
        self.assertIn(f"to {pu:g})", r["client"]["deferred_rule"])

    def test_risk_answer_from_settings_reaches_the_comparison(self):
        s, pf, prof, _ = self.ok_cases()[0]
        other = gen.portfolio(random.Random(s + 2), self.P, pid="OTHER")
        ans = {"change_vs_current": "less", "max_tolerable_loss": 0.25}
        a, b, c = self.bt.run_pair(pf, other, tax_profile=prof, settings={"client": {"risk_answer": ans}, "walk_forward": None, "tax_fallback_check": False})
        self.assertEqual(c["status"], "ok", c.get("error"))
        self.assertEqual(c["risk_answer_check"]["answer"], "less")
        va, vb = c["risk_answer_check"]["volatility"]["CI"], c["risk_answer_check"]["volatility"]["PI"]
        mb = c["risk_answer_check"]["max_drawdown"]["PI"]
        self.assertEqual(c["risk_answer_check"]["status"], "ok" if (vb < va and abs(mb) <= 0.25) else "breaks_answer")

    # ---------------------------------------------------------------- paths added in 0.2.0
    def test_ira_after_tax_value_equals_the_average_rule_from_the_tax_model(self):
        """one IRA holding, no fee: after-tax end = end value - years x (tax model's tax on one year's withdrawal)"""
        rng = random.Random(SEED + 10)
        t = rng.choice(gen.full_history(self.P))
        v = rng.uniform(5e4, 3e6)
        prof = gen.household(rng, self.states)
        pu = round(max(prof["age"], 60) + rng.randint(3, 30))
        pf = {"format": "simple", "valuation_date": gen.VALUATION_DATE, "accounts": [{"account_id": "I", "tax_bucket": "tax_deferred", "fee_rate": 0.0,
                                                                                      "holdings": [{"ticker": t, "value": v}]}]}
        book, err = intake.read(pf, self.P, tax_profile=prof, client={"plan_until_age": pu})
        self.assertIsNone(err)
        L = rng.choice([12, 30, 60])
        st0 = rng.randrange(0, len(self.P.months) - L)
        res = sim.simulate(book, self.P, st0, st0 + L - 1, "net_tax", "none", cost_book=self.bt.cost_book)
        end = v * np.prod(1 + self.P.ret[self.P.idx[t], st0:st0 + L])
        rule = book.deferred_rule
        w = end / rule.years
        tm = te.taxmodel
        b = book.baseline
        one = taxes.incremental_tax(b, taxes.empty_events(), early=w * rule.early_share, extra_ordinary=w)["total"]   # the run's provider (v2 since B52)
        self.assertAlmostEqual(res.end_after_tax, end - rule.years * one, delta=0.01 * rule.years + 1e-9 * end, msg=f"{t} {prof} plan until {pu}")   # v2 takes cents

    def test_surrender_charge_lowers_only_the_cash_out_value(self):
        rng = random.Random(SEED + 11)
        s, pf, prof, _ = self.ok_cases()[0]
        book, _ = intake.read(pf, self.P, tax_profile=prof)
        f, l = self.bt._coverage(book)[0]
        pos = rng.choice(book.positions())
        rate = rng.uniform(0.01, 0.08)

        class CB:                                          # the real cost book, plus one contract's exit charge
            def __init__(self, real):
                self.real = real

            def __getattr__(self, k):
                return getattr(self.real, k)

            def exit_rate(self, et, date):
                return (rate, None) if et.get("kind") == "test" else self.real.exit_rate(et, date)
        before = sim.simulate(book, self.P, f, l, "net_tax", "none", cost_book=self.bt.cost_book)
        pos.exit_terms = {"kind": "test"}
        try:
            res = sim.simulate(book, self.P, f, l, "net_tax", "none", cost_book=CB(self.bt.cost_book))
        finally:
            pos.exit_terms = None
        end_value = res.values[-1] * res.weights_end[pos.pid]
        self.assertAlmostEqual(res.end_tax_detail["surrender_charges_at_end"], rate * end_value, places=4, msg=self.msg(s))
        self.assertTrue(np.allclose(before.values, res.values))
        self.assertEqual(before.end_after_tax, res.end_after_tax)
        if before.end_after_tax_lump is not None:
            self.assertAlmostEqual(before.end_after_tax_lump - res.end_after_tax_lump, rate * end_value, places=4)

    def test_proxy_run_for_a_late_starter(self):
        rng = random.Random(SEED + 12)
        lates = gen.late_starters(self.P)
        rng.shuffle(lates)
        found = None
        for late in lates[:40]:
            if self.bt._proxy_for(late):
                found = late
                break
        self.assertIsNotNone(found, "no late-starting product has an in-folder proxy")
        pf = gen.portfolio(rng, self.P, late=found, pid="PROXY")
        r = self.bt.run(pf, tax_profile=gen.household(rng, self.states), settings={"proxy_run": True, "walk_forward": None, "tax_fallback_check": False})
        self.assertEqual(r["status"], "ok", r.get("error"))
        pr = r["proxy_run"]
        self.assertEqual(pr["status"], "ok", pr)
        self.assertEqual(pr["window"]["start"], self.P.months[0])
        self.assertTrue(pr["label"].startswith("PROXY RUN"))
        self.assertGreater(pr["window"]["months"], r["full_period"]["window"]["months"])

    def test_optimiser_walk_forward_hook_stops_before_the_holdout(self):
        rng = random.Random(SEED + 13)
        s, pf, prof, _ = self.ok_cases()[0]
        seen = []

        def build_pi(train_end):
            seen.append(train_end)
            return gen.portfolio(random.Random(hash(train_end) % 10 ** 6), self.P, pid=f"PI{train_end}")
        out = self.bt.walk_forward(pf, build_pi, tax_profile=prof)
        self.assertEqual(out["status"], "ok", out)
        self.assertLessEqual(out["ends"], self.P.months[self.P.month_idx[windows.HOLDOUT_START] - 1])
        self.assertTrue(all(m < windows.HOLDOUT_START for m in seen))
        for f in out["folds"]:
            if f["status"] == "ok":
                self.assertLess(f["PI"]["window"]["end"], windows.HOLDOUT_START)
        withh = self.bt.walk_forward(pf, build_pi, tax_profile=prof, settings={"holdout": True})
        self.assertGreater(len(withh["folds"]), len(out["folds"]))
        self.assertTrue(withh["holdout_included"])

    # ---------------------------------------------------------------- tax provider (B52)
    @unittest.skipIf(tax_v2.engine()[0] is None, "tax engine v2 not present")
    def test_tax_comes_from_v2_and_fallback_model_agrees_on_federal(self):
        for s, pf, prof, r in self.ok_cases():
            ts = r["tax_source"]
            self.assertEqual(ts["commit"], tax_v2.COMMIT, self.msg(s))
            self.assertGreater(ts["calculations_by_v2"], 0, self.msg(s))
        s, pf, prof, _ = self.ok_cases()[0]
        r = self.bt.run(pf, tax_profile=prof, settings={"walk_forward": None, "tax_fallback_check": True})
        fc = r["tax_fallback_check"]
        self.assertEqual(fc["status"], "ok")
        for row in fc["rows"]:
            if row.get("difference"):
                self.assertLessEqual(abs(row["difference"]["federal"]), tax_v2.TOL, (self.msg(s), row))
                self.assertLessEqual(abs(row["difference"]["niit"]), tax_v2.TOL, (self.msg(s), row))

    def test_absent_v2_falls_back_and_says_so(self):
        saved = dict(tax_v2._E)
        try:
            tax_v2._E["e"] = (None, "absent for the test")
            tax_v2._CACHE.clear()
            tax_v2._ALONE.clear()
            s, pf, prof, _ = self.ok_cases()[0]
            r = Backtester().run(pf, tax_profile=prof, settings={"walk_forward": None})
            self.assertEqual(r["status"], "ok")
            self.assertIn("FALLBACK", r["tax_source"]["provider"])
            self.assertIsNone(r["tax_source"]["commit"])
            self.assertGreater(r["tax_source"]["calculations_by_fallback_model"], 0)
        finally:
            tax_v2._E.clear()
            tax_v2._E.update(saved)
            tax_v2._CACHE.clear()
            tax_v2._ALONE.clear()

    def test_result_cache_reuses_the_ci_and_matches_a_fresh_run(self):
        s, pf, prof, _ = self.ok_cases()[0]
        st = {"walk_forward": None}
        bt = Backtester()
        a = bt.run(pf, tax_profile=prof, settings=st)
        b = bt.run(pf, tax_profile=prof, settings=st)
        self.assertTrue(b.get("from_cache"))
        self.assertEqual(a["full_period"]["money"], b["full_period"]["money"])
        fresh = Backtester().run(pf, tax_profile=prof, settings=st)
        self.assertFalse(fresh.get("from_cache"))
        self.assertEqual(fresh["full_period"]["money"], a["full_period"]["money"])
        c = bt.run(pf, tax_profile=prof, settings=dict(st, rebalance="none"))
        self.assertFalse(c.get("from_cache"))


if __name__ == "__main__":
    unittest.main()
