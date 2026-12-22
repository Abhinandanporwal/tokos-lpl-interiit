"""Tests for what 0.3.0 added, on GENERATED clients (random seed each run, printed; replay with BT_SEED). Every expected
value is derived from the inputs or an independent computation; nothing is a typed number.

  cost basis not given (B40): estimated from the price history, and the band's other end equals an explicit run
  trade costs (B42): exchange fee per leg, scenario band in order
  rebalanced vs drift (B41): drift = no trades, weights drift as the product of returns
  same risk (B39): resampling test, no tolerance: identical portfolios are 'same', a half-cash copy is 'lower'
  both HTML reports build for every generated client and pair
"""
import copy
import os
import random
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import gen, intake, sim, te  # noqa: E402
from btengine.api import Backtester  # noqa: E402
from btengine.report_html import render, render_compare  # noqa: E402

SEED = int(os.environ.get("BT_SEED") or random.SystemRandom().randrange(10 ** 6))
print(f"\n[test] BT_SEED={SEED}")
ST = {"walk_forward": None, "tax_fallback_check": False}


class V03(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bt = Backtester()
        cls.P = cls.bt.panel
        cls.states = sorted(te.gateway.state_codes())
        cls.full = gen.full_history(cls.P)

    def taxable_one(self, rng, h):
        return {"format": "simple", "portfolio_id": "T", "valuation_date": gen.VALUATION_DATE,
                "accounts": [{"account_id": "T1", "tax_bucket": "taxable", "fee_rate": 0.0, "holdings": [h]}]}

    # ---------------------------------------------------------------- B40 cost basis
    def test_basis_from_an_acquisition_date_is_value_times_the_price_ratio(self):
        rng = random.Random(SEED)
        for _ in range(5):
            t = rng.choice(self.full)
            v = rng.uniform(1e3, 1e6)
            y, mo = rng.randint(2017, 2025), rng.randint(1, 12)
            book, err = intake.read(self.taxable_one(rng, {"ticker": t, "value": v, "acquired": f"{y}-{mo:02d}"}), self.P, tax_profile=gen.household(rng, self.states))
            self.assertIsNone(err)
            lot = book.positions()[0].lots[0]
            pr = self.P.price[self.P.idx[t]]
            labels = ["2016-11"] + list(self.P.months)
            ok = [i for i in range(len(pr)) if not np.isnan(pr[i]) and pr[i] > 0]
            j = next(i for i in ok if labels[i] >= f"{y}-{mo:02d}")
            self.assertAlmostEqual(lot.basis, v * pr[j] / pr[ok[-1]], places=6, msg=f"{t} {y}-{mo} seed {SEED}")
            self.assertEqual(lot.alt_basis, v)
            self.assertTrue(any("estimated" in f for f in book.flags))

    def test_no_basis_band_other_end_equals_an_explicit_run(self):
        """bought today is the base; the other end must equal the same holding given that basis and holding period explicitly"""
        rng = random.Random(SEED + 1)
        for _ in range(3):
            t = rng.choice(self.full)
            v = round(rng.uniform(5e4, 2e6), 2)
            prof = gen.household(rng, self.states)
            r = self.bt.run(self.taxable_one(rng, {"ticker": t, "value": v}), tax_profile=prof, settings=ST)
            self.assertEqual(r["status"], "ok", r.get("error"))
            band = r["full_period"]["money"]["end_value_after_tax_basis_band"]
            ratio, held, _ = intake.price_ratio(self.P, t, None)
            r2 = self.bt.run(self.taxable_one(rng, {"ticker": t, "value": v, "basis": v * ratio, "months_held": held}), tax_profile=prof, settings=ST)
            self.assertAlmostEqual(band["other_end"], r2["full_period"]["money"]["end_value_after_tax"], places=1, msg=f"{t} seed {SEED}")
            r3 = self.bt.run(self.taxable_one(rng, {"ticker": t, "value": v, "basis": v}), tax_profile=prof, settings=ST)
            self.assertAlmostEqual(band["base"], r3["full_period"]["money"]["end_value_after_tax"], places=1)

    def test_unrealized_gain_is_value_minus_basis(self):
        rng = random.Random(SEED + 2)
        t = rng.choice(self.full)
        v, g = 1e5, rng.uniform(-4e4, 8e4)
        book, _ = intake.read(self.taxable_one(rng, {"ticker": t, "value": v, "unrealized_gain": g}), self.P, tax_profile=gen.household(rng, self.states))
        self.assertAlmostEqual(book.positions()[0].lots[0].basis, v - g, places=6)

    # ---------------------------------------------------------------- B42 trade costs
    def test_exchange_fee_is_added_per_leg(self):
        cb = self.bt.cost_book
        tick = [t for t, p in cb.book.prod.items() if p.get("exchange_fee_percent_per_leg_base")]
        self.assertTrue(tick, "no product with an exchange fee in the cost data")
        for t in tick:
            fee = float(cb.book.prod[t]["exchange_fee_percent_per_leg_base"]) / 100
            self.assertAlmostEqual(cb.half_spread(t), cb.book.half_spread(t) + fee, places=12)
        plain = [t for t, p in cb.book.prod.items() if not p.get("exchange_fee_percent_per_leg_base")][:20]
        for t in plain:
            self.assertEqual(cb.half_spread(t), cb.book.half_spread(t))

    def test_trade_cost_band_is_in_order(self):
        rng = random.Random(SEED + 3)
        for _ in range(3):
            pf, prof, _ = gen.client(rng.randrange(10 ** 9), self.P, self.states)
            r = self.bt.run(pf, tax_profile=prof, settings=ST)
            if r["status"] != "ok":
                continue
            b = r["full_period"]["money"]["trade_cost_band"]
            self.assertLessEqual(b["low_cost"]["trade_costs"], b["base"]["trade_costs"] + 1e-6)
            self.assertLessEqual(b["base"]["trade_costs"], b["high_cost"]["trade_costs"] + 1e-6)
            # 30 Nov 2026: the bands now price the SAME trades (decided at base costs). The end value can still differ by a hair the
            # wrong way, because a cent of cost moves the date a later band check trips (path dependence); 0.1% of the value is far
            # below any real ordering error (the old defect was +92%: a 'high cost' band that skipped every trade).
            self.assertGreaterEqual(b["low_cost"]["end_value_net_fees"] * 1.001 + 1e-6, b["high_cost"]["end_value_net_fees"])

    # ---------------------------------------------------------------- B41 drift
    def test_drift_is_the_untraded_portfolio(self):
        rng = random.Random(SEED + 4)
        for _ in range(3):
            pf, prof, _ = gen.client(rng.randrange(10 ** 9), self.P, self.states)
            for a in pf["accounts"]:
                a["fee_rate"] = 0.0
            r = self.bt.run(pf, tax_profile=prof, settings=ST)
            if r["status"] != "ok":
                continue
            re_ = r["full_period"]["rebalancing_effect"]
            self.assertEqual(re_["drift"]["trade_costs"], 0.0)
            self.assertEqual(re_["drift"]["trades"], 0)
            # weights left alone = start weight x the holding's own growth, renormalised
            book, _ = intake.read(pf, self.P, tax_profile=prof)
            f, l = self.bt._coverage(book)[0]
            v0 = {p.pid: p.value for p in book.positions()}
            grow = {}
            for p in book.positions():
                s = sim.simulate(type(book)(**{**book.__dict__, "accounts": [type(book.accounts[0])(p.account_id, "x", p.bucket, "in_scope", 0.0, [p])]}),
                                 self.P, f, l, "gross", "none", cost_book=self.bt.cost_book)
                grow[p.pid] = s.values[-1] / v0[p.pid]
            tot = sum(v0[k] * grow[k] for k in v0)
            for x in re_["weight_drift"]["largest_moves"]:
                self.assertAlmostEqual(x["weight_end_if_left"], v0[x["holding_id"]] * grow[x["holding_id"]] / tot, places=3)
            d = re_["difference_rebalanced_minus_drift"]
            self.assertAlmostEqual(d["end_value_after_tax"], re_["rebalanced"]["end_value_after_tax"] - re_["drift"]["end_value_after_tax"], places=1)

    # ---------------------------------------------------------------- B39 same risk
    def test_same_risk_test_identical_and_half_cash(self):
        rng = random.Random(SEED + 5)
        prof = gen.household(rng, self.states)
        stocks = [t for t in self.full if (self.P.meta.get(t) or {}).get("folder", "").lower().startswith(("01", "equit"))] or self.full
        t = rng.choice(stocks)
        pf = {"format": "simple", "portfolio_id": "A", "valuation_date": gen.VALUATION_DATE,
              "accounts": [{"account_id": "R", "tax_bucket": "tax_free", "fee_rate": 0.0, "holdings": [{"ticker": t, "value": 1e5}]}]}
        a, b, c = self.bt.run_pair(pf, copy.deepcopy(pf), tax_profile=prof, settings=ST, pi_fee=None)
        self.assertEqual(c["risk_level"]["verdict"], "same", c["risk_level"])
        self.assertAlmostEqual(c["risk_level"]["volatility_ratio"], 1.0, places=6)
        half = copy.deepcopy(pf)
        half["accounts"][0]["holdings"] = [{"ticker": t, "value": 5e4}, {"ticker": "CASH", "value": 5e4}]
        half["accounts"][0]["fee_rate"] = 0.0
        a, b, c = self.bt.run_pair(pf, half, tax_profile=prof, settings=dict(ST, rebalance="annual"), pi_fee=None)
        self.assertEqual(c["risk_level"]["verdict"], "lower", (t, c["risk_level"]))
        lo, hi = c["risk_level"]["interval"]
        self.assertLess(hi, 1.0)
        self.assertLessEqual(lo, c["risk_level"]["volatility_ratio"])
        self.assertLessEqual(c["risk_level"]["volatility_ratio"], hi)

    # ---------------------------------------------------------------- B46 holding swaps
    def test_holding_swaps_add_up_to_the_better_markets_step(self):
        """with no rebalancing the gross path is the sum of each product's own growth, so the swap effects must add up to the
        'better markets' step exactly (other = 0); with rebalancing they still add up once `other` is included"""
        rng = random.Random(SEED + 7)
        for rule in ("none", "annual"):
            pf, prof, _ = gen.client(rng.randrange(10 ** 9), self.P, self.states)
            other = gen.portfolio(rng, self.P, pid="OTHER")
            a, b, c = self.bt.run_pair(pf, other, tax_profile=prof, settings=dict(ST, rebalance=rule))
            if c.get("status") != "ok":
                continue
            hs = c["holding_swaps"]
            self.assertAlmostEqual(hs["sum_of_effects"] + hs["other"], hs["better_markets_step"], places=1)
            if rule == "none":
                # growth figures are stored to 6 decimals: allow that rounding (a millionth of the start value) and no more
                self.assertAlmostEqual(hs["other"], 0.0, delta=0.5 + 1e-6 * a["full_period"]["money"]["start_value"], msg=f"seed {SEED}")

    # ---------------------------------------------------------------- reports
    def test_both_reports_build(self):
        rng = random.Random(SEED + 6)
        pf, prof, _ = gen.client(rng.randrange(10 ** 9), self.P, self.states)
        other = gen.portfolio(rng, self.P, pid="OTHER")
        a, b, c = self.bt.run_pair(pf, other, tax_profile=prof, settings={"tax_fallback_check": False})
        if c.get("status") != "ok":
            self.skipTest(f"pair refused: {c.get('error')}")
        page = render_compare(a, b, c)
        for sec in ("The answer", "Where the difference comes from", "Every measure, side by side", "Rebalanced or left to drift", "Does the answer hold?"):
            self.assertIn(sec, page)
        one = render(a)
        for sec in ("Where the money went", "Return and risk", "Rebalanced or left to drift", "Every start month", "Words used in this report"):
            self.assertIn(sec, one)


if __name__ == "__main__":
    unittest.main()
