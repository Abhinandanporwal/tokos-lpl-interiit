"""Tests for the shared rebalancing rule SR-1 (B55;: SR-2, the 3-point group band looked at every 6 months), on GENERATED households and portfolios (random seed each run, printed;
replay with BT_SEED). The rule's code (btengine/shared_rebalance.py) is the SAME file as the retirement engine's
(retirement/shared_rebalance.py): test_the_rule_file_is_the_shared_one checks its fingerprint.

  * money never crosses accounts: in every account sells = buys + trading costs
  * held-away accounts and untradable holdings are never traded
  * IRAs and Roths trade first: when they can fix the mix alone, the taxable account realises no gain
  * after a rebalance the asset-class mix is back inside the band
  * the gross and after-fee levels make the same trades; a run with rebalancing off equals the drift run
  * the trading cost of one leg follows the cost table (trade charge, half spread, exchange fee, floors)
  * settings: the same keys as the retirement engine; an invalid one is refused before any work
"""
import hashlib
import os
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import gen, sim, te  # noqa: E402
from btengine import shared_rebalance as SR  # noqa: E402
from btengine.api import Backtester  # noqa: E402
from btengine import intake  # noqa: E402

SEED = int(os.environ.get("BT_SEED") or random.SystemRandom().randrange(10 ** 6))
print(f"\n[test_sr1] BT_SEED={SEED}")
ST = {"walk_forward": None, "tax_fallback_check": False}
SR1_SHA256 = (ROOT / "btengine" / "shared_rebalance.sha256").read_text(encoding="utf-8").split()[0]
CLASSES = {"VTI": "us_total_mid_small", "BND": "bonds_nominal", "GLD": "gold_and_commodities", "VNQ": "real_estate_listed", "TIP": "tips", "IVV": "us_large_cap"}


def simple(accounts, pid="X"):
    return {"format": "simple", "portfolio_id": pid, "valuation_date": gen.VALUATION_DATE, "accounts": accounts}


def hold(t, v, basis=None, months=36):
    h = {"ticker": t, "value": v, "exposure_class": CLASSES[t]}
    if basis is not None:
        h.update(basis=basis, months_held=months)
    return h


class SR1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bt = Backtester()
        cls.P = cls.bt.panel
        cls.states = sorted(te.gateway.state_codes())
        cls.tickers = [t for t in CLASSES if cls.P.has(t) and (cls.P.coverage(t) or (1, 0))[0] == 0]

    def household(self, rng):
        return gen.household(rng, self.states)

    def book(self, rec, prof):
        b, err = intake.read(rec, self.P, tax_profile=prof)
        self.assertIsNone(err)
        return b

    def two_classes(self, rng):
        """a stock fund and a bond or gold fund: classes that drift apart (two stock funds can move together for years)"""
        a = rng.choice([t for t in ("VTI", "IVV") if t in self.tickers])
        b = rng.choice([t for t in ("BND", "GLD", "TIP") if t in self.tickers])
        return a, b

    # ---------------------------------------------------------------- the file itself
    def test_the_rule_file_is_the_shared_one(self):
        got = hashlib.sha256((ROOT / "btengine" / "shared_rebalance.py").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        self.assertEqual(got, SR1_SHA256, "shared_rebalance.py changed: change it in BOTH engines and update shared_rebalance.sha256 in both")
        self.assertEqual(SR.RULE_ID, "SR-2")

    # ---------------------------------------------------------------- planning properties (on the rule's own data shapes)
    def test_plan_keeps_money_inside_accounts_and_fixes_the_mix(self):
        rng = random.Random(SEED)
        for _ in range(60):
            accounts = []
            for i in range(rng.randint(1, 4)):
                kind = rng.choice(["taxable", "tax_deferred", "roth"])
                hs = [{"id": f"A{i}H{j}", "cls": rng.choice(["eq", "bd", "gold", "intl"]), "value": rng.uniform(1e3, 5e5), "ticker": None, "product_type": "etf"}
                      for j in range(rng.randint(1, 5))]
                accounts.append({"id": f"A{i}", "kind": kind, "type": kind, "scope": "in_scope", "annuity": None, "holdings": hs})
            cfg = SR.config({"min_trade": None})
            tgt = SR.targets(accounts, cfg)
            for acc in accounts:                     # drift
                for h in acc["holdings"]:
                    h["value"] *= rng.uniform(0.5, 1.8)
            if not SR.outside_band(cfg, accounts, tgt):
                continue
            flags = set()
            plan = SR.filter_and_cost(SR.plan_lines(accounts, tgt, cfg), cfg, SR.class_values(accounts, tgt)[1], lambda h, a, f=None: 0.0005 * abs(a), flags)
            for aid, d in plan.items():
                sells, buys = sum(a for _, a in d["sells"]), sum(a for _, a in d["buys"])
                self.assertAlmostEqual(sells, buys + d["costs"], delta=1e-6 * max(1.0, sells), msg=(SEED, aid))
                ids = {h["id"] for h in next(a for a in accounts if a["id"] == aid)["holdings"]}
                self.assertTrue(all(h["id"] in ids for h, _ in d["sells"] + d["buys"]), (SEED, aid))

    def test_tax_advantaged_accounts_trade_first(self):
        """an IRA that can fix the household's mix alone leaves the taxable account untouched (no gain realised)"""
        rng = random.Random(SEED + 1)
        for _ in range(40):
            ira = {"id": "IRA", "kind": "tax_deferred", "type": "traditional_ira", "scope": "in_scope", "annuity": None,
                   "holdings": [{"id": "I1", "cls": "eq", "value": rng.uniform(4e5, 8e5)}, {"id": "I2", "cls": "bd", "value": rng.uniform(4e5, 8e5)}]}
            tx = {"id": "TX", "kind": "taxable", "type": "taxable_brokerage", "scope": "in_scope", "annuity": None,
                  "holdings": [{"id": "T1", "cls": "eq", "value": rng.uniform(5e4, 1e5)}, {"id": "T2", "cls": "bd", "value": rng.uniform(5e4, 1e5)}]}
            cfg = SR.config("shared")
            tgt = SR.targets([ira, tx], cfg)
            g = rng.uniform(1.15, 1.4)              # stocks run up everywhere
            for a in (ira, tx):
                a["holdings"][0]["value"] *= g
            lines = SR.plan_lines([ira, tx], tgt, cfg)
            self.assertTrue(any(k[0] == "IRA" for k in lines))
            self.assertFalse(any(k[0] == "TX" and abs(v[2]) > 1e-6 for k, v in lines.items()), "the taxable account traded although the IRA could fix the mix")

    def test_held_away_restricted_inherited_and_annuity_accounts_are_never_traded(self):
        base = {"kind": "tax_deferred", "type": "traditional_ira", "scope": "in_scope", "annuity": None, "holdings": []}
        self.assertTrue(SR.tradable(dict(base, id="A")))
        self.assertFalse(SR.tradable(dict(base, id="A", scope="held_away")))
        self.assertFalse(SR.tradable(dict(base, id="A", scope="restricted")))
        self.assertFalse(SR.tradable(dict(base, id="A", type="inherited_ira")))
        self.assertFalse(SR.tradable(dict(base, id="A", annuity={"x": 1})))
        self.assertFalse(SR.tradable(dict(base, id="A", kind="other_tax_free")))

    # ---------------------------------------------------------------- inside the simulator
    def drifting_household(self, rng):
        a, b = self.two_classes(rng)
        rec = simple([{"account_id": "IRA", "tax_bucket": "tax_deferred", "account_type": "traditional_ira", "fee_rate": 0.0,
                       "holdings": [hold(a, rng.uniform(1e5, 6e5)), hold(b, rng.uniform(1e5, 6e5))]},
                      {"account_id": "TX", "tax_bucket": "taxable", "fee_rate": 0.0,
                       "holdings": [hold(a, rng.uniform(5e4, 3e5), basis=rng.uniform(2e4, 2e5)), hold(b, rng.uniform(5e4, 3e5), basis=rng.uniform(2e4, 2e5))]},
                      {"account_id": "AWAY", "tax_bucket": "taxable", "scope": "held_away", "fee_rate": 0.0,
                       "holdings": [hold(a, rng.uniform(5e4, 3e5), basis=1e4), hold(b, rng.uniform(5e4, 3e5), basis=1e4)]}])
        return rec

    def test_held_away_money_follows_the_drift_path_exactly(self):
        rng = random.Random(SEED + 2)
        prof = self.household(rng)
        book = self.book(self.drifting_household(rng), prof)
        n = len(self.P.months)
        r_sh = sim.simulate(book, self.P, 0, n - 1, "gross", "shared", cost_book=self.bt.cost_book)
        r_no = sim.simulate(book, self.P, 0, n - 1, "gross", "none", cost_book=self.bt.cost_book)
        self.assertGreater(r_sh.trades, 0, SEED)
        away = [p.pid for p in book.positions() if p.account_id == "AWAY"]
        for pid in away:
            self.assertAlmostEqual(r_sh.weights_end[pid] * r_sh.values[-1], r_no.weights_end[pid] * r_no.values[-1], delta=1e-6 * r_no.values[-1])

    def test_gross_and_after_fee_levels_make_the_same_trades_and_off_equals_drift(self):
        rng = random.Random(SEED + 3)
        prof = self.household(rng)
        book = self.book(self.drifting_household(rng), prof)
        n = len(self.P.months)
        g = sim.simulate(book, self.P, 0, n - 1, "gross", "shared", cost_book=self.bt.cost_book)
        f = sim.simulate(book, self.P, 0, n - 1, "net_fees", "shared", cost_book=self.bt.cost_book)
        self.assertEqual(g.trades, f.trades)
        self.assertEqual(g.costs.sum(), 0.0)
        off = sim.simulate(book, self.P, 0, n - 1, "net_fees", "shared", cost_book=self.bt.cost_book, rb_cfg=SR.config("none"))
        no = sim.simulate(book, self.P, 0, n - 1, "net_fees", "none", cost_book=self.bt.cost_book)
        self.assertEqual(off.trades, 0)
        self.assertTrue((off.values == no.values).all())

    def test_after_a_rebalance_the_mix_is_back_inside_the_band(self):
        rng = random.Random(SEED + 4)
        prof = self.household(rng)
        book = self.book(self.drifting_household(rng), prof)
        S = [{"p": p, "lots": [sim._Lot(p.value, p.value, 24)], "tradable": p.managed, "taxable": p.bucket == "taxable"} for p in book.positions()]
        acc = sim._sr_view(book, S)
        sim._sr_refresh(acc)
        cfg = SR.config({"min_trade": None, **SR.SR1_SETTINGS})          #: the SR-1 class band; a 40% jump of a small class can stay inside SR-2's 3-point group band
        tgt = SR.targets(acc, cfg)
        for s in S:                                  # one class jumps 40%
            if s["p"].exposure_class == S[0]["p"].exposure_class:
                for l in s["lots"]:
                    l.v *= 1.4
        sim._sr_refresh(acc)
        self.assertTrue(SR.outside_band(cfg, acc, tgt))
        plan = SR.filter_and_cost(SR.plan_lines(acc, tgt, cfg), cfg, SR.class_values(acc, tgt)[1], lambda h, a, f=None: 0.0, set())
        for d in plan.values():
            for h, a in d["sells"]:
                h["_s"]["lots"][0].v -= a
            for h, a in d["buys"]:
                h["_s"]["lots"][0].v += a
        sim._sr_refresh(acc)
        self.assertLess(SR.max_drift(acc, tgt), 1e-6)
        away = [s for s in S if not s["p"].managed]
        self.assertTrue(all(abs(s["lots"][0].v - s["p"].value * (1.4 if s["p"].exposure_class == S[0]["p"].exposure_class else 1.0)) < 1e-6 for s in away))

    # ---------------------------------------------------------------- trading cost of one leg
    def test_leg_cost_follows_the_cost_table(self):
        tc = SR.config("shared")["trade_costs"]
        prod = self.bt.cost_book.book.prod if hasattr(self.bt.cost_book, "book") else self.bt.cost_book.prod
        for t, row in list(prod.items())[:400]:
            if row.get("instrument_kind") == "price_series_not_tradable":
                self.assertEqual(SR.leg_terms({"ticker": t}, row, tc)[1], 0.0005 / 2)      # not tradable: the no-data floor
                continue
            h = {"ticker": t, "product_type": "etf"}
            fixed, share, _ = SR.leg_terms(h, row, tc)
            self.assertGreaterEqual(fixed, 0.0)
            self.assertGreaterEqual(share, 0.0)
            exch = float(row.get("exchange_fee_percent_per_leg_base") or 0) / 100
            if row.get("spread_status") == "not_applicable":
                self.assertAlmostEqual(share, exch)
            if row.get("spread_status") == "own_published_figure_displayed_0.00":
                self.assertAlmostEqual(share, 0.0001 / 2 + exch)
        self.assertEqual(SR.leg_terms({"ticker": None, "product_type": "bank_deposit"}, None, tc)[:2], (0.0, 0.0))
        self.assertEqual(SR.leg_terms({"ticker": None, "product_type": "individual_treasury"}, None, tc)[:2], (0.0, 0.0005 / 2))
        self.assertEqual(SR.leg_terms({"ticker": "X", "cost_to_sell_per_trade": 5.0, "cost_to_sell_pct": 0.002}, None, tc)[:2], (5.0, 0.002))
        crypto = [r for r in prod.values() if float(r.get("exchange_fee_percent_per_leg_base") or 0) > 0]
        if crypto:
            self.assertGreaterEqual(SR.leg_terms({"ticker": crypto[0]["product_id"]}, crypto[0], tc)[1], 0.001)

    # ---------------------------------------------------------------- settings
    def test_settings_same_keys_as_the_retirement_engine_and_refused_when_wrong(self):
        rng = random.Random(SEED + 5)
        rec, prof = self.drifting_household(rng), self.household(rng)
        r = self.bt.run(rec, tax_profile=prof, settings=ST)
        self.assertEqual(r["status"], "ok", r.get("error"))
        self.assertEqual(r["rebalancing_rule"]["rule_id"], "SR-2")
        self.assertEqual((r["rebalancing_rule"]["settings"]["calendar_months"], r["rebalancing_rule"]["settings"]["band_group_absolute"]), (6, 0.03))
        self.assertEqual(r["settings"]["rebalance"], "shared")
        for bad in ({"calendar_months": 0}, {"band_relative": -1}, {"lot_order": "random"}, {"nope": 1}, {"targets": {"eq": 0.7}}, {"band_group_absolute": 0}, {"group_map": {}}, {"group_map": {"us_large_cap": ""}}):
            x = self.bt.run(rec, tax_profile=prof, settings=dict(ST, rebalancing=bad))
            self.assertEqual(x["status"], "refused", bad)
            self.assertEqual(x["error"]["code"], "bad_settings", bad)
        y = self.bt.run(rec, tax_profile=prof, settings=dict(ST, rebalancing={"calendar_months": 12, "band_relative": None}))
        self.assertEqual(y["status"], "ok")
        self.assertIn("every 12 months", y["rebalancing_rule"]["in_words"])
        z = self.bt.run(rec, tax_profile=prof, settings=dict(ST, rebalancing={"calendar_months": 3, "band_relative": 0.10, "band_group_absolute": None, "loss_stop": False}))     # the rollback
        self.assertEqual(z["status"], "ok")
        self.assertIn("every 3 months", z["rebalancing_rule"]["in_words"])
        self.assertIn("SR-1 settings", z["rebalancing_rule"]["in_words"])

    # ---------------------------------------------------------------- SR-2: the group band (, 2 Dec 2026)
    def test_sr2_group_band_trigger_on_the_rule_own_data_shapes(self):
        def acct(holds):
            return [{"id": "T", "type": "taxable_brokerage", "kind": "taxable", "scope": "in_scope", "annuity": None, "annuity_scheduled": False,
                     "holdings": [{"id": i, "cls": c, "value": float(v), "ticker": None, "cost_to_sell_per_trade": None, "cost_to_sell_pct": None, "lots": None}
                                  for i, (c, v) in enumerate(holds)]}]
        tgt = {"us_large_cap": 0.30, "international_equity": 0.30, "bonds_nominal": 0.40}
        cfg = SR.config("shared")
        self.assertEqual((cfg["calendar_months"], cfg["band_group_absolute"], cfg["band_relative"]), (6, 0.03, None))
        inside = acct([("us_large_cap", 40000), ("international_equity", 20000), ("bonds_nominal", 40000)])      # equity 60% = target, one class 10 points off
        self.assertFalse(SR.outside_band(cfg, inside, tgt))
        self.assertTrue(SR.outside_band(SR.config({"calendar_months": 3, "band_relative": 0.10, "band_group_absolute": None}), inside, tgt))
        edge = acct([("us_large_cap", 31500), ("international_equity", 31500), ("bonds_nominal", 37000)])         # exactly 3 points: inside
        self.assertFalse(SR.outside_band(cfg, edge, tgt))
        over = acct([("us_large_cap", 31600), ("international_equity", 31500), ("bonds_nominal", 36900)])
        self.assertTrue(SR.outside_band(cfg, over, tgt))
        self.assertEqual([m for m in range(1, 20) if SR.check_due(cfg, m)], [6, 12, 18])

    def test_sr2_loss_stop_in_the_back_test_needs_a_model_handed_in(self):
        import numpy as np
        rng = np.random.default_rng(3)
        A = np.column_stack([rng.normal(0.06, 0.18, 300), rng.normal(0.02, 0.05, 300)])
        model = SR.model_from_annual_returns(A, ["us_large_cap", "bonds_nominal"], None)
        tgt = {"us_large_cap": 0.5, "bonds_nominal": 0.5}
        acc = [{"id": "T", "type": "taxable_brokerage", "kind": "taxable", "scope": "in_scope", "annuity": None, "annuity_scheduled": False,
                "holdings": [{"id": 0, "cls": "us_large_cap", "value": 52500.0, "ticker": None, "cost_to_sell_per_trade": None, "cost_to_sell_pct": None, "lots": None},
                             {"id": 1, "cls": "bonds_nominal", "value": 47500.0, "ticker": None, "cost_to_sell_per_trade": None, "cost_to_sell_pct": None, "lots": None}]}]
        base = SR.risk_from_model(dict(model, limit=1.0), tgt)["baseline"]
        risk = SR.risk_from_model(dict(model, limit=base + 0.004), tgt)
        cfg = SR.config("shared")
        self.assertFalse(SR.outside_band(cfg, acc, tgt))                           # 2.5 points: inside the band, and no model given
        self.assertTrue(SR.outside_band(cfg, acc, tgt, risk=risk))                 # the stop
        self.assertFalse(SR.outside_band(SR.config({"loss_stop": False}), acc, tgt, risk=risk))
        # a whole back-test with a model in the settings runs, says nothing about a missing model, and one without says so
        rng2 = random.Random(SEED + 9)
        rec, prof = self.drifting_household(rng2), self.household(rng2)
        full = dict(model, classes=["us_total_mid_small", "us_large_cap", "bonds_nominal", "gold_and_commodities", "real_estate_listed", "tips"],
                    mu=[0.06, 0.06, 0.02, 0.01, 0.05, 0.015], cov=np.diag([0.03, 0.03, 0.002, 0.04, 0.04, 0.003]).tolist(), limit=0.2)
        ok = self.bt.run(rec, tax_profile=prof, settings=dict(ST, rebalancing={"loss_stop": full}))
        self.assertEqual(ok["status"], "ok", ok.get("error"))
        none = self.bt.run(rec, tax_profile=prof, settings=ST)
        self.assertEqual(none["status"], "ok", none.get("error"))
        self.assertIn(SR.STOP_NOT_APPLIED_FLAG, str(none))
        self.assertNotIn(SR.STOP_NOT_APPLIED_FLAG, str(ok))


if __name__ == "__main__":
    unittest.main()
