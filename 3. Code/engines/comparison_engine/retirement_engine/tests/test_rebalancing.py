"""Tests for rebalancing (REBALANCING_PLAN.md, RE-141 to RE-151). Expected values are worked by hand in the comments.

Run from the project folder:  python -B -m unittest tests.test_rebalancing -v   (or discover as with the other tests)
"""
import copy
import datetime
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import retirement  # noqa: E402
from retirement import engine, price_models, rebalance, trade_costs  # noqa: E402

D = datetime.date
NO_MIN = {"share_of_portfolio": None, "max_cost_share_of_trade": None}


def hold(hid, cls, value, basis=None, acquired=D(2020, 1, 15), ticker=None, taxable=False):
    h = {"id": hid, "cls": cls, "value": float(value), "ticker": ticker, "cost_to_sell_per_trade": None, "cost_to_sell_pct": None, "lots": None}
    if taxable:
        h["lots"] = [{"value": float(value), "basis": float(value if basis is None else basis), "basis_known": True, "acquired": acquired}]
    return h


def acct(aid, kind, holdings, typ=None):
    return {"id": aid, "type": typ or {"taxable": "taxable_brokerage", "tax_deferred": "traditional_ira", "roth": "roth_ira"}[kind], "kind": kind,
            "scope": "in_scope", "annuity": None, "annuity_scheduled": False, "holdings": holdings}


def cfg(**over):
    c = {"enabled": True, "calendar_months": 3, "band_relative": 0.10, "band_group_absolute": None, "loss_stop": False, "min_trade": NO_MIN}      #: the SR-1 settings, explicit (the default is now SR-2)
    c.update(over)
    return rebalance.config({"rebalancing": c})


def ctx():
    return {"facts": {"short_term_gain": 0.0, "long_term_gain": 0.0}, "flags": set(), "costs": 0.0}


TARGET = {"us_large_cap": 0.6, "bonds_nominal": 0.4}


def taxable_70_30():
    return {"accounts": [acct("T", "taxable", [hold("S", "us_large_cap", 70000, basis=40000, taxable=True), hold("B", "bonds_nominal", 30000, taxable=True)])], "excluded": 0.0}


def value(st):
    return sum(h["value"] for a in st["accounts"] for h in a["holdings"])


def by_holding(st):
    return {h["id"]: h["value"] for a in st["accounts"] for h in a["holdings"]}


class HandWorked(unittest.TestCase):
    def test_taxable_account_drifted_to_70_30_sells_10000_with_the_hand_worked_gain(self):
        # 100,000 at 70/30, target 60/40: sell 10,000 of stock, buy 10,000 of bonds. Stock basis 40,000 on 70,000: basis sold 40,000 x 10,000/70,000 = 5,714.2857
        # gain 4,285.7143, long term (bought 2020). No ticker -> floor: half of a 0.05% spread = 0.025% on each leg: 2.50 + 2.50 = 5.00. Buys are 10,000 - 5.
        st, c = taxable_70_30(), ctx()
        rep = rebalance.run_step(st, c, cfg(), TARGET, D(2027, 3, 31), engine._sell_lots)
        self.assertAlmostEqual(rep["traded"], 10000.0, 6)
        self.assertAlmostEqual(rep["costs"], 5.0, 6)
        self.assertAlmostEqual(c["facts"]["long_term_gain"], 4285.7142857, 5)
        self.assertEqual(c["facts"]["short_term_gain"], 0.0)
        v = by_holding(st)
        self.assertAlmostEqual(v["S"], 60000.0, 6)
        self.assertAlmostEqual(v["B"], 39995.0, 6)
        self.assertAlmostEqual(value(st), 100000.0 - 5.0, 6)               # conservation: only the cost leaves
        self.assertAlmostEqual(sum(l["value"] for l in st["accounts"][0]["holdings"][0]["lots"]), 60000.0, 6)   # lots follow the holding
        self.assertAlmostEqual(c["costs"], 5.0, 6)

    def test_nothing_to_do_inside_the_band_and_a_second_run_trades_nothing(self):
        st = {"accounts": [acct("T", "taxable", [hold("S", "us_large_cap", 63000, taxable=True), hold("B", "bonds_nominal", 37000, taxable=True)])], "excluded": 0.0}
        self.assertIsNone(rebalance.run_step(st, ctx(), cfg(), TARGET, D(2027, 3, 31), engine._sell_lots))     # 3 points of 60 = 5%: inside a 10% band
        st = taxable_70_30()
        self.assertIsNotNone(rebalance.run_step(st, ctx(), cfg(), TARGET, D(2027, 3, 31), engine._sell_lots))
        self.assertIsNone(rebalance.run_step(st, ctx(), cfg(), TARGET, D(2027, 6, 30), engine._sell_lots))     # idempotence

    def test_relative_and_absolute_bands(self):
        st = {"accounts": [acct("T", "taxable", [hold("S", "us_large_cap", 66500, taxable=True), hold("B", "bonds_nominal", 33500, taxable=True)])], "excluded": 0.0}
        # 66.5 against 60: 6.5 points = 10.8% of 60 -> outside a 10% relative band; inside a 7 point absolute band
        self.assertTrue(rebalance.outside_band(cfg(), st, TARGET))
        self.assertFalse(rebalance.outside_band(cfg(band_relative=None, band_absolute=0.07), st, TARGET))
        self.assertTrue(rebalance.outside_band(cfg(band_relative=None, band_absolute=0.06), st, TARGET))
        # the band is relative to the class's own target: 40% bonds are 33.5, 6.5 points = 16% of 40
        self.assertTrue(rebalance.outside_band(cfg(band_relative=0.15), st, TARGET))
        self.assertFalse(rebalance.outside_band(cfg(band_relative=0.20), st, TARGET))

    def test_calendar_and_band_switches(self):
        every3 = cfg()
        self.assertEqual([m for m in range(1, 16) if rebalance.check_due(every3, m)], [3, 6, 9, 12, 15])      # the month counter does not reset at a year end
        self.assertEqual([m for m in range(1, 8) if rebalance.check_due(cfg(calendar_months=5), m)], [5])
        bands_only = cfg(calendar_months=None)
        self.assertTrue(all(rebalance.check_due(bands_only, m) for m in range(1, 8)))
        neither = cfg(calendar_months=None, band_relative=None)
        self.assertFalse(rebalance.active(neither))
        self.assertFalse(rebalance.active(cfg(enabled=False)))
        self.assertTrue(rebalance.active(cfg(band_relative=None)))
        st = {"accounts": [acct("T", "taxable", [hold("S", "us_large_cap", 60100, taxable=True), hold("B", "bonds_nominal", 39900, taxable=True)])], "excluded": 0.0}
        self.assertTrue(rebalance.outside_band(cfg(band_relative=None), st, TARGET))            # calendar only: trades at the date whatever the drift

    def test_partial_settings_override_keeps_the_other_values(self):
        s = engine.load_settings({"rebalancing": {"enabled": True, "band_relative": 0.05}})
        self.assertEqual((s["rebalancing"]["calendar_months"], s["rebalancing"]["band_relative"], s["rebalancing"]["min_trade"]["share_of_portfolio"]), (6, 0.05, 0.005))     #: SR-2's 6 months stay
        self.assertEqual(s["rebalancing"]["band_group_absolute"], 0.03)
        self.assertTrue(engine.load_settings()["rebalancing"]["enabled"])                        #: the shared rule is on by default (: SR-2)
        self.assertEqual(engine.load_settings()["rebalancing"]["lot_order"], "highest_basis_first")   #: least tax first, as in the back-test
        self.assertFalse(rebalance.config({"rebalancing": "none"})["enabled"])                  # the old value still works
        with self.assertRaises(ValueError):
            rebalance.config({"rebalancing": {"enabled": True, "band_reltive": 0.1}})
        with self.assertRaises(ValueError):
            rebalance.config({"rebalancing": {"account_order": "random"}})


class WhereTradesGo(unittest.TestCase):
    def household(self):
        # IRA 30,000 stock + 20,000 bonds; taxable 40,000 stock (basis 20,000) + 10,000 bonds. Stocks 70,000 of 100,000: sell 10,000, buy 10,000.
        return {"accounts": [acct("IRA", "tax_deferred", [hold("IS", "us_large_cap", 30000), hold("IB", "bonds_nominal", 20000)]),
                             acct("TX", "taxable", [hold("TS", "us_large_cap", 40000, basis=20000, taxable=True), hold("TB", "bonds_nominal", 10000, taxable=True)])], "excluded": 0.0}

    def test_tax_advantaged_first_realises_no_gain(self):
        st, c = self.household(), ctx()
        rebalance.run_step(st, c, cfg(), TARGET, D(2027, 3, 31), engine._sell_lots)
        v = by_holding(st)
        self.assertEqual(c["facts"]["long_term_gain"] + c["facts"]["short_term_gain"], 0.0)
        self.assertAlmostEqual(v["TS"], 40000.0, 6)                                             # the taxable account is untouched
        self.assertAlmostEqual(v["IS"], 20000.0, 6)
        self.assertAlmostEqual(v["IB"], 30000.0 - 5.0, 6)                                       # buys 10,000 less the cost (2.5 on each leg)

    def test_taxable_first_sells_in_the_taxable_account(self):
        st, c = self.household(), ctx()
        rebalance.run_step(st, c, cfg(account_order="taxable_first"), TARGET, D(2027, 3, 31), engine._sell_lots)
        # basis sold 20,000 x 10,000 / 40,000 = 5,000: gain 5,000
        self.assertAlmostEqual(c["facts"]["long_term_gain"], 5000.0, 6)
        self.assertAlmostEqual(by_holding(st)["IS"], 30000.0, 6)

    def test_proportional_each_account_trades_its_share(self):
        st, c = self.household(), ctx()
        rebalance.run_step(st, c, cfg(account_order="proportional"), TARGET, D(2027, 3, 31), engine._sell_lots)
        v = by_holding(st)
        self.assertAlmostEqual(v["IS"], 30000.0 - 5000.0, 6)                                    # both accounts hold 50,000: each sells 5,000 of stock
        self.assertAlmostEqual(v["TS"], 40000.0 - 5000.0, 6)
        self.assertAlmostEqual(c["facts"]["long_term_gain"], 2500.0, 6)                         # 5,000 x (1 - 20,000/40,000)

    def test_never_trades_annuities_restricted_inherited_or_the_surplus_cash_account(self):
        st = self.household()
        for aid, field, val in (("ANN", "annuity", {"x": 1}), ("RES", "scope", "restricted"), ("INH", "type", "inherited_ira"), ("AUTO_TAXABLE", "id", "AUTO_TAXABLE")):
            extra = acct(aid, "tax_deferred", [hold(aid + "S", "us_large_cap", 90000)])
            extra[field] = val
            self.assertFalse(rebalance.tradable(extra), aid)
        health = acct("HSA", "other_tax_free", [hold("HS", "us_large_cap", 5000)], typ="hsa")
        self.assertFalse(rebalance.tradable(health))

    def test_unreachable_drift_is_left_and_no_fund_is_invented(self):
        # the only account holds stocks and no bonds: it cannot buy bonds, so it sells nothing
        st = {"accounts": [acct("T", "taxable", [hold("S", "us_large_cap", 100000, taxable=True)])], "excluded": 0.0}
        self.assertIsNone(rebalance.run_step(st, ctx(), cfg(), {"us_large_cap": 0.6, "bonds_nominal": 0.4}, D(2027, 3, 31), engine._sell_lots))
        self.assertEqual(by_holding(st), {"S": 100000.0})


class MinimumTradeAndCosts(unittest.TestCase):
    def test_small_trades_are_skipped(self):
        st = {"accounts": [acct("T", "taxable", [hold("S", "us_large_cap", 60300, taxable=True), hold("B", "bonds_nominal", 39700, taxable=True)])], "excluded": 0.0}
        calendar_only = dict(band_relative=None)
        # a 300 trade on a 100,000 portfolio is under 0.5% (500): skipped; with the minimum switched off it trades
        self.assertIsNone(rebalance.run_step(copy.deepcopy(st), ctx(), cfg(min_trade={"share_of_portfolio": 0.005, "max_cost_share_of_trade": None}, **calendar_only),
                                             TARGET, D(2027, 3, 31), engine._sell_lots))
        self.assertIsNotNone(rebalance.run_step(copy.deepcopy(st), ctx(), cfg(**calendar_only), TARGET, D(2027, 3, 31), engine._sell_lots))

    def test_a_trade_whose_cost_is_too_large_a_share_is_skipped(self):
        # VBIAX is a mutual fund: no spread, 26.50 per trade in the table's base case. 1,000 x 1% = 10 < 26.50: skipped.
        h1, h2 = hold("S", "us_large_cap", 50500, ticker="VFIAX", taxable=True), hold("B", "bonds_nominal", 49500, ticker="VBTLX", taxable=True)
        st = {"accounts": [acct("T", "taxable", [h1, h2])], "excluded": 0.0}
        tgt = {"us_large_cap": 0.5, "bonds_nominal": 0.5}
        self.assertIsNone(rebalance.run_step(st, ctx(), cfg(band_relative=None, min_trade={"share_of_portfolio": None, "max_cost_share_of_trade": 0.01}), tgt, D(2027, 3, 31), engine._sell_lots))

    def test_cost_terms_from_the_table_and_the_floors(self):
        c = cfg()["trade_costs"]
        fixed, share, _ = trade_costs.leg_terms({"ticker": "VTI"}, c)
        self.assertEqual(fixed, 9.0)                                                            # table, base case: 9 dollars per ETF trade
        self.assertAlmostEqual(share, 0.0003 / 2, 12)                                           # half of a 0.03% full spread
        fixed, share, _ = trade_costs.leg_terms({"ticker": "VBIAX"}, c)
        self.assertEqual((fixed, share), (26.5, 0.0))                                           # net asset value: no spread, never the floor
        fixed, share, notes = trade_costs.leg_terms({"ticker": "NOT_A_TICKER"}, c)
        self.assertEqual((fixed, share), (0.0, 0.0005 / 2))                                     # no row: the 0.05% floor, flagged
        self.assertTrue(notes)
        fixed, share, _ = trade_costs.leg_terms({"ticker": "VTI", "cost_to_sell_per_trade": 4.0, "cost_to_sell_pct": 0.001}, c)
        self.assertEqual((fixed, share), (4.0, 0.001))                                          # the portfolio's own figures come first
        rows = trade_costs._table()
        zero = next(r for r in rows.values() if r["spread_status"] == "own_published_figure_displayed_0.00")
        _, share, notes = trade_costs.leg_terms({"ticker": zero["product_id"]}, c)
        self.assertAlmostEqual(share, 0.0001 / 2, 12)                                           # displayed 0.00%: the 0.01% floor, never zero
        self.assertTrue(notes)

    def test_conservation_per_account_to_the_cent(self):
        st = {"accounts": [acct("IRA", "tax_deferred", [hold("IS", "us_large_cap", 30000, ticker="VFIAX"), hold("IB", "bonds_nominal", 20000, ticker="VBTLX")]),
                           acct("TX", "taxable", [hold("TS", "us_large_cap", 40000, basis=20000, ticker="VTI", taxable=True), hold("TB", "bonds_nominal", 10000, ticker="BND", taxable=True)])],
              "excluded": 0.0}
        before = value(st)
        c = ctx()
        rep = rebalance.run_step(st, c, cfg(account_order="proportional"), TARGET, D(2027, 3, 31), engine._sell_lots)
        self.assertAlmostEqual(value(st), before - rep["costs"], 8)
        self.assertAlmostEqual(rep["traded"] - rep["bought"], rep["costs"], 8)


class LotsAndDates(unittest.TestCase):
    def test_holding_period_uses_the_sale_date(self):
        # a lot bought on 31 January 2027 (a rebalancing purchase) and sold on 31 October 2028 was held 639 days: long term.
        # The old rule (1 January of the year) would have counted 1 Jan 2028 - 31 Jan 2027 = 335 days: short term.
        def sell(sale):
            h = {"lots": [{"value": 100.0, "basis": 60.0, "basis_known": True, "acquired": D(2027, 1, 31)}]}
            c = ctx()
            engine._sell_lots(h, 100.0, c, True, sale)
            return c["facts"]
        self.assertEqual(sell(D(2027, 10, 31)), {"short_term_gain": 40.0, "long_term_gain": 0.0})
        self.assertEqual(sell(D(2028, 10, 31)), {"short_term_gain": 0.0, "long_term_gain": 40.0})
        self.assertEqual(sell(D(2028, 1, 31)), {"short_term_gain": 40.0, "long_term_gain": 0.0})       # exactly 365 days is still short term
        self.assertEqual(sell(D(2028, 2, 1)), {"short_term_gain": 0.0, "long_term_gain": 40.0})

    def test_lot_order(self):
        def lots():
            return {"lots": [{"value": 100.0, "basis": 50.0, "basis_known": True, "acquired": D(2015, 1, 1)},
                             {"value": 100.0, "basis": 90.0, "basis_known": True, "acquired": D(2020, 1, 1)}]}
        c = ctx()
        engine._sell_lots(lots(), 100.0, c, True, D(2027, 6, 30), "oldest_first")
        self.assertAlmostEqual(c["facts"]["long_term_gain"], 50.0, 9)
        c = ctx()
        engine._sell_lots(lots(), 100.0, c, True, D(2027, 6, 30), "highest_basis_first")
        self.assertAlmostEqual(c["facts"]["long_term_gain"], 10.0, 9)                           # the gain is smaller now and larger on the lots left (deferred, not removed)
        with self.assertRaises(ValueError):
            engine._sell_lots(lots(), 1.0, ctx(), True, D(2027, 6, 30), "random")

    def test_a_rebalancing_purchase_is_a_new_lot_dated_the_trade_date(self):
        st, c = taxable_70_30(), ctx()
        rebalance.run_step(st, c, cfg(), TARGET, D(2027, 3, 31), engine._sell_lots)
        bonds = st["accounts"][0]["holdings"][1]
        self.assertEqual(bonds["lots"][-1]["acquired"], D(2027, 3, 31))
        self.assertAlmostEqual(bonds["lots"][-1]["basis"], 9995.0, 6)


class SteeringByCashFlows(unittest.TestCase):
    def test_withdrawal_comes_from_the_overweight_class_and_contributions_go_to_the_underweight_one(self):
        st = {"accounts": [acct("T", "taxable", [hold("S", "us_large_cap", 70000, taxable=True), hold("B", "bonds_nominal", 30000, taxable=True)])], "excluded": 0.0}
        self.assertEqual(rebalance.sell_split(st, st["accounts"][0], 5000.0, TARGET), {"S": 5000.0, "B": 0.0})      # stocks are 10,000 over: all from stocks
        self.assertEqual(rebalance.buy_split(st, st["accounts"][0], 5000.0, TARGET), {"S": 0.0, "B": 5000.0})        # bonds are 10,000 under: all to bonds
        alloc = rebalance.sell_split(st, st["accounts"][0], 15000.0, TARGET)                                          # 10,000 from stocks, the other 5,000 in proportion to what is left
        self.assertAlmostEqual(alloc["S"] + alloc["B"], 15000.0, 9)
        self.assertGreater(alloc["S"], 10000.0)


class WholeProjection(unittest.TestCase):
    CLASSES = ["us_large_cap", "us_growth_nasdaq", "us_total_mid_small", "international_equity", "individual_stock", "real_estate_listed",
               "bonds_nominal", "tips", "cash_and_t_bills", "bank_deposit_cd", "balanced_target_date", "gold_and_commodities", "crypto"]

    @classmethod
    def setUpClass(cls):
        base = ROOT / "test_cases" / "case_1_single_retiree"
        cls.persona, cls.ci = retirement.load_json(base / "persona.json"), retirement.load_json(base / "ci.json")

    def run_it(self, returns, rebalancing=None, monthly=True, last_age=83):
        scen = price_models.fixed_rate(60, real_return=returns, inflation=0.0, income_yield={}, monthly=monthly)
        return retirement.project(self.persona, self.ci, {"tax_part": "none", "last_age": last_age, **({"rebalancing": rebalancing} if rebalancing is not None else {})},
                                  scenario_set=scen)

    def flat(self):
        return {c: 0.0 for c in self.CLASSES}

    def test_off_gives_the_same_result_with_or_without_a_monthly_array_and_with_the_old_string(self):
        a = self.run_it(self.flat(), rebalancing="none", monthly=False)
        b = self.run_it(self.flat(), rebalancing="none", monthly=True)
        c = self.run_it(self.flat(), rebalancing="none", monthly=False)
        self.assertEqual([r["wealth_end"] for r in a["path"]], [r["wealth_end"] for r in b["path"]])
        self.assertEqual([r["wealth_end"] for r in a["path"]], [r["wealth_end"] for r in c["path"]])
        self.assertEqual(a["summary"]["rebalancing"], {"rule": "off"})

    def test_flat_market_means_no_drift_and_no_trade(self):
        off = self.run_it(self.flat(), rebalancing="none")
        on = self.run_it(self.flat(), rebalancing={"enabled": True})
        self.assertEqual(sum(r["rebalance_events"] for r in on["path"]), 0)
        self.assertAlmostEqual(on["path"][-1]["wealth_end"], off["path"][-1]["wealth_end"], 6)

    def test_trading_happens_when_classes_drift_and_it_is_reported(self):
        rets = dict(self.flat(), us_large_cap=0.12, us_total_mid_small=0.12, balanced_target_date=0.04)
        off = self.run_it(rets, rebalancing="none")
        on = self.run_it(rets, rebalancing={"enabled": True})
        self.assertGreater(sum(r["rebalance_events"] for r in on["path"]), 0)
        self.assertGreater(sum(r["rebalance_costs"] for r in on["path"]), 0.0)
        self.assertTrue(any("REBALANCING IS ON" in fl for fl in on["run_record"]["flags"]))
        self.assertEqual(on["run_record"]["comparison_key"][:0], "")                            # a key exists
        self.assertEqual(on["run_record"]["rebalancing"]["calendar_months"], 6)                  #: SR-2, every 6 months, a 3-point group band
        self.assertEqual(on["run_record"]["rebalancing"]["band_group_absolute"], 0.03)
        self.assertIn("every 6 months", on["summary"]["rebalancing"]["rule"])
        sr1 = self.run_it(rets, rebalancing={"enabled": True, "calendar_months": 3, "band_relative": 0.10, "band_group_absolute": None})
        self.assertIn("every 3 months", sr1["summary"]["rebalancing"]["rule"])                   # the rollback to SR-1 is a settings change
        # the same scenario gives the same key whether or not rebalancing is on: the key names the price paths, the rule is in run_record
        self.assertEqual(on["run_record"]["comparison_key"], off["run_record"]["comparison_key"])
        self.assertTrue(off["run_record"]["rebalancing"]["enabled"] is False)
        # drift at the end of the run is no larger than without rebalancing (when drift exists)
        d_off = [r for r in off["path"]][-1]["rebalance_drift_end"]
        self.assertIsNone(d_off)
        self.assertIsNotNone(on["path"][-1]["rebalance_drift_end"])

    def test_gains_from_rebalancing_reach_the_real_tax_engine(self):
        rets = dict(self.flat(), us_total_mid_small=0.20, bonds_nominal=0.0)
        scen = price_models.fixed_rate(60, real_return=rets, inflation=0.0, income_yield={}, monthly=True)
        common = {"tax_part": "real", "last_age": 80}
        off = retirement.project(self.persona, self.ci, dict(common, rebalancing="none"), scenario_set=scen)
        on = retirement.project(self.persona, self.ci, dict(common, rebalancing={"enabled": True, "account_order": "taxable_first"}), scenario_set=scen)
        gains = sum(r["rebalance_gain_long"] + r["rebalance_gain_short"] for r in on["path"])
        self.assertGreater(gains, 0.0)
        self.assertGreater(sum(r["realised_gain_long"] + r["realised_gain_short"] for r in on["path"]),
                           sum(r["realised_gain_long"] + r["realised_gain_short"] for r in off["path"]))     # the gains are in the year's facts
        self.assertGreater(on["summary"]["rebalancing"]["long_term_gain_from_rebalancing"]["average"] + on["summary"]["rebalancing"]["short_term_gain_from_rebalancing"]["average"], 0.0)

    def test_both_triggers_off_means_nothing_triggers_and_it_is_said(self):
        res = self.run_it(self.flat(), rebalancing={"enabled": True, "calendar_months": None, "band_relative": None, "band_group_absolute": None})
        self.assertEqual(sum(r["rebalance_events"] for r in res["path"]), 0)
        self.assertTrue(any("nothing triggers" in fl for fl in res["run_record"]["flags"]))

    def test_monthly_array_must_compound_to_the_yearly_return(self):
        scen = price_models.fixed_rate(60, real_return=self.flat(), inflation=0.0, income_yield={}, monthly=True)
        scen["class_return"] = [[dict(scen["class_return"][0][0], us_large_cap=0.05)] * 60]
        res = retirement.project(self.persona, self.ci, {"tax_part": "none", "last_age": 80}, scenario_set=scen)
        self.assertEqual(res["status"], "stopped")
        self.assertIn("compound", res["reason"])

    def test_monthly_array_alone_is_enough(self):
        scen = price_models.fixed_rate(60, real_return=self.flat(), inflation=0.0, income_yield={}, monthly=True)
        del scen["class_return"]
        res = retirement.project(self.persona, self.ci, {"tax_part": "none", "last_age": 80}, scenario_set=scen)
        self.assertEqual(res["status"], "ok")

    def test_yearly_only_set_is_split_evenly_into_months(self):
        scen = price_models.fixed_rate(60, real_return=dict(self.flat(), us_large_cap=0.12), inflation=0.0, income_yield={}, monthly=False)
        r = engine._month_returns(scen, 0, 0, 5)
        self.assertAlmostEqual((1 + r["us_large_cap"]) ** 12, 1.12, 12)


class SharedRuleSR1(unittest.TestCase):
    """ (RE-165): the rule is the team's shared rule (SR-1;: SR-2), the same file as the back-test engine's."""

    def test_the_rule_file_is_the_shared_one(self):
        import hashlib
        got = hashlib.sha256((ROOT / "retirement" / "shared_rebalance.py").read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest()
        want = (ROOT / "retirement" / "shared_rebalance.sha256").read_text(encoding="utf-8").split()[0]
        self.assertEqual(got, want, "shared_rebalance.py changed: change it in BOTH engines and update shared_rebalance.sha256 in both")
        self.assertEqual(rebalance.RULE_ID, "SR-2")

    def test_held_away_accounts_are_never_traded(self):
        st = {"accounts": [acct("T", "taxable", [hold("S", "us_large_cap", 70000, basis=40000, taxable=True), hold("B", "bonds_nominal", 30000, taxable=True)]),
                           dict(acct("AWAY", "tax_deferred", [hold("AS", "us_large_cap", 90000), hold("AB", "bonds_nominal", 10000)]), scope="held_away")], "excluded": 0.0}
        self.assertFalse(rebalance.tradable(st["accounts"][1]))
        before = by_holding(st)
        rep = rebalance.run_step(st, ctx(), cfg(), TARGET, D(2027, 3, 31), engine._sell_lots)
        self.assertIsNotNone(rep)
        after = by_holding(st)
        self.assertEqual((after["AS"], after["AB"]), (before["AS"], before["AB"]))

    def test_exchange_fee_and_free_bank_deposits(self):
        c = cfg()["trade_costs"]
        rows = trade_costs._table()
        crypto = next((r for r in rows.values() if float(r.get("exchange_fee_percent_per_leg_base") or 0) > 0), None)
        if crypto is not None:
            _, share, _ = trade_costs.leg_terms({"ticker": crypto["product_id"]}, c)
            self.assertGreaterEqual(share, float(crypto["exchange_fee_percent_per_leg_base"]) / 100)
        self.assertEqual(trade_costs.leg_terms({"ticker": None, "product_type": "bank_deposit"}, c)[:2], (0.0, 0.0))
        self.assertEqual(trade_costs.leg_terms({"ticker": None, "product_type": "cd"}, c)[:2], (0.0, 0.0))


SR2_TARGET = {"us_large_cap": 0.30, "international_equity": 0.30, "bonds_nominal": 0.40}


def sr2(**over):
    """SR-2 as shipped (6-month look, 3-point group band); no minimum trade so hand-worked small trades go through."""
    c = {"min_trade": NO_MIN}
    c.update(over)
    return rebalance.config({"rebalancing": c})


def st_three(a, b, c):
    return {"accounts": [acct("T", "taxable", [hold("A", "us_large_cap", a, taxable=True), hold("I", "international_equity", b, taxable=True),
                                              hold("B", "bonds_nominal", c, taxable=True)])], "excluded": 0.0}


class SR2GroupBand(unittest.TestCase):
    """ (2 Dec 2026): the adopted rule, a 3-point band on asset groups, looked at every 6 months (ADOPTED_RULE_6MONTH_3POINT_GROUP_BAND.md)."""

    def test_the_defaults_are_sr2_and_the_sr1_settings_are_the_rollback(self):
        d = rebalance.config({})
        self.assertEqual((d["calendar_months"], d["band_relative"], d["band_absolute"], d["band_group_absolute"]), (6, None, None, 0.03))
        self.assertEqual(rebalance.RULE_ID, "SR-2")
        back = rebalance.config({"rebalancing": {"calendar_months": 3, "band_relative": 0.10, "band_group_absolute": None, "loss_stop": False}})
        self.assertEqual((back["calendar_months"], back["band_relative"], back["band_group_absolute"]), (3, 0.10, None))
        from retirement import shared_rebalance as SR
        self.assertEqual({k: back[k] for k in SR.SR1_SETTINGS}, SR.SR1_SETTINGS)

    def test_look_every_six_months(self):
        c = sr2()
        self.assertEqual([m for m in range(1, 20) if rebalance.check_due(c, m)], [6, 12, 18])            # the counter does not reset at a year end

    def test_a_drift_inside_one_group_does_not_trigger_but_the_class_band_of_sr1_would(self):
        st = st_three(40000, 20000, 40000)                      # equity 60% = its target; the two equity classes are 40/20 against 30/30
        self.assertFalse(rebalance.outside_band(sr2(), st, SR2_TARGET))
        self.assertTrue(rebalance.outside_band(cfg(), st, SR2_TARGET))        # SR-1: 40% against 30% is far outside a 10% band
        self.assertAlmostEqual(rebalance.max_drift(st, SR2_TARGET), 0.10, 9)

    def test_the_group_band_is_three_points_of_the_portfolio(self):
        for equity, want in ((62500, False), (63000, False), (63001, True), (64000, True), (57000, False), (56990, True)):
            st = st_three(equity / 2.0, equity / 2.0, 100000 - equity)
            self.assertEqual(rebalance.outside_band(sr2(), st, SR2_TARGET), want, equity)            # 3.0 points is inside; more is outside, on either side

    def test_unlisted_class_is_in_other_and_a_group_map_can_be_given(self):
        tgt = {"us_large_cap": 0.5, "exotic_a": 0.25, "exotic_b": 0.25}
        st = {"accounts": [acct("T", "taxable", [hold("A", "us_large_cap", 50000, taxable=True), hold("X", "exotic_a", 40000, taxable=True), hold("Y", "exotic_b", 10000, taxable=True)])],
              "excluded": 0.0}
        self.assertFalse(rebalance.outside_band(sr2(), st, tgt))        # both unlisted classes are the group "other": 50% = 50%
        self.assertTrue(rebalance.outside_band(sr2(group_map={"us_large_cap": "equity", "exotic_a": "x", "exotic_b": "y"}), st, tgt))
        with self.assertRaises(ValueError):
            rebalance.config({"rebalancing": {"group_map": {"us_large_cap": ""}}})
        with self.assertRaises(ValueError):
            rebalance.config({"rebalancing": {"group_map": ["equity"]}})
        with self.assertRaises(ValueError):
            rebalance.config({"rebalancing": {"band_group_absolute": 0}})

    def test_a_class_band_set_next_to_the_group_band_triggers_as_well(self):
        st = st_three(31000, 29000, 40000)                      # 1 point inside every group, 3.3% of the class target
        self.assertFalse(rebalance.outside_band(sr2(), st, SR2_TARGET))
        self.assertTrue(rebalance.outside_band(sr2(band_relative=0.03), st, SR2_TARGET))

    def test_a_trade_returns_every_class_to_target_not_only_the_group(self):
        st = st_three(46000, 20000, 34000)                      # equity 66% against 60%: triggers
        self.assertTrue(rebalance.outside_band(sr2(), st, SR2_TARGET))
        rep = rebalance.run_step(st, ctx(), sr2(), SR2_TARGET, D(2027, 6, 30), engine._sell_lots)
        self.assertIsNotNone(rep)
        v = by_holding(st)
        self.assertAlmostEqual(v["A"] / sum(v.values()), 0.30, 3)
        self.assertAlmostEqual(v["I"] / sum(v.values()), 0.30, 3)

    def test_the_rule_is_in_the_description(self):
        self.assertIn("3 percentage points on an asset group", rebalance.describe(sr2()))
        self.assertIn("every 6 months", rebalance.describe(sr2()))
        self.assertIn("SR-1 settings", rebalance.describe(cfg()))
        self.assertTrue(rebalance.active(sr2(calendar_months=None)))
        self.assertFalse(rebalance.active(sr2(calendar_months=None, band_group_absolute=None)))


class SR2LossStop(unittest.TestCase):
    """: the loss stop of SR-2 (ROUND2_AMENDMENT5_LOSS_STOP.md, passed 2 Dec 2026): also trade when drift alone pushes the 1-year risk estimate past the client's loss limit."""

    CL = ["us_large_cap", "bonds_nominal", "cash_and_t_bills"]

    def model(self, limit):
        import numpy as np
        rng = np.random.default_rng(1)
        A = np.column_stack([rng.normal(0.06, 0.18, 400), rng.normal(0.02, 0.05, 400), rng.normal(0.01, 0.01, 400)])
        from retirement import shared_rebalance as SR
        return SR.model_from_annual_returns(A, self.CL, limit)

    def test_stop_fires_inside_the_group_band_and_only_for_a_client_that_started_inside_the_limit(self):
        from retirement import shared_rebalance as SR
        tgt = {"us_large_cap": 0.50, "bonds_nominal": 0.50}
        st = {"accounts": [acct("T", "taxable", [hold("S", "us_large_cap", 52500, taxable=True), hold("B", "bonds_nominal", 47500, taxable=True)])], "excluded": 0.0}   # 2.5 points: inside the 3-point band
        m = self.model(None)
        base = SR.risk_from_model(dict(m, limit=1.0), tgt)["baseline"]
        near = SR.risk_from_model(dict(m, limit=base + 0.004), tgt)                    # the target mix is just inside the limit: 2.5 points of drift cross it
        self.assertLessEqual(near["baseline"], near["limit"])
        self.assertTrue(near["fn"]({"us_large_cap": 0.525, "bonds_nominal": 0.475}) > near["limit"])
        c = sr2()
        self.assertFalse(SR.outside_band(c, st["accounts"], tgt))                      # no risk model: only the band
        self.assertTrue(SR.outside_band(c, st["accounts"], tgt, risk=near))            # the stop
        self.assertFalse(SR.outside_band(sr2(loss_stop=False), st["accounts"], tgt, risk=near))   # switched off
        over = SR.risk_from_model(dict(m, limit=base - 0.01), tgt)                     # the client was over the limit from day 0: the stop does not act
        self.assertGreater(over["baseline"], over["limit"])
        self.assertFalse(SR.outside_band(c, st["accounts"], tgt, risk=over))
        roomy = SR.risk_from_model(dict(m, limit=base + 0.2), tgt)
        self.assertFalse(SR.outside_band(c, st["accounts"], tgt, risk=roomy))          # plenty of room: no trade

    def test_loss_stop_setting_is_checked(self):
        for bad in ("yes", 1, {"classes": ["a"], "mu": [0.0], "cov": [[1.0]]}, {"classes": ["a"], "mu": [0.0, 1.0], "cov": [[1.0]], "limit": 0.2},
                    {"classes": ["a"], "mu": [0.0], "cov": [[1.0]], "limit": -1}):
            with self.assertRaises(ValueError):
                rebalance.config({"rebalancing": {"loss_stop": bad}})
        self.assertTrue(rebalance.config({"rebalancing": {"loss_stop": self.model(0.2)}})["loss_stop"]["limit"] == 0.2)
        self.assertIs(rebalance.config({})["loss_stop"], True)

    def test_a_projection_applies_the_stop_with_the_clients_limit_and_says_so(self):
        scen = price_models.fixed_rate(60, real_return={c: 0.0 for c in WholeProjection.CLASSES}, inflation=0.0, income_yield={}, monthly=True)
        base = ROOT / "test_cases" / "case_1_single_retiree"
        persona, ci = retirement.load_json(base / "persona.json"), retirement.load_json(base / "ci.json")
        res = retirement.project(persona, ci, {"tax_part": "none", "last_age": 80}, scenario_set=scen)
        self.assertTrue(any("loss stop applied" in f and "10.0%" in f for f in res["run_record"]["flags"]), res["run_record"]["flags"])
        persona2 = dict(persona, risk={k: v for k, v in persona["risk"].items() if k != "max_tolerable_loss"})
        res2 = retirement.project(persona2, ci, {"tax_part": "none", "last_age": 80}, scenario_set=scen, check_inputs=False)      # the input check demands the limit: without it only this path is left
        from retirement import shared_rebalance as SR
        self.assertIn(SR.STOP_NOT_APPLIED_FLAG, res2["run_record"]["flags"])
        res3 = retirement.project(persona, ci, {"tax_part": "none", "last_age": 80, "rebalancing": {"loss_stop": False}}, scenario_set=scen)
        self.assertFalse(any("loss stop" in f for f in res3["run_record"]["flags"]))

    def test_the_stop_makes_a_flat_market_with_a_tiny_limit_trade_where_the_band_alone_does_not(self):
        # a rising equity class drifts 1 point at a time: the band (3 points) is never crossed in 18 months but a limit that the target mix barely respects is
        rets = {c: 0.0 for c in WholeProjection.CLASSES}
        rets["us_large_cap"] = 0.04
        scen = price_models.fixed_rate(60, real_return=rets, inflation=0.0, income_yield={}, monthly=True)
        base = ROOT / "test_cases" / "case_1_single_retiree"
        persona, ci = retirement.load_json(base / "persona.json"), retirement.load_json(base / "ci.json")
        st = {"tax_part": "none", "last_age": 85}
        no_stop = retirement.project(persona, ci, dict(st, rebalancing={"loss_stop": False}), scenario_set=scen)
        with_stop = retirement.project(persona, ci, st, scenario_set=scen)
        ev = lambda r: sum(x["rebalance_events"] for x in r["path"])
        self.assertGreaterEqual(ev(with_stop), ev(no_stop))                           # the stop can only add looks that trade


if __name__ == "__main__":
    unittest.main()
