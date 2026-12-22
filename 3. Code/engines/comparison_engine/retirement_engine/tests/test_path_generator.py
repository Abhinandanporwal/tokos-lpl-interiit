"""Path generator  (monthly): the properties a monthly consumer relies on (hand-checkable where possible)."""
import copy
import json
import math
import pathlib
import sys
import tempfile
import unittest

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from retirement import path_generator as G, price_models  # noqa: E402


def case(name):
    d = ROOT / "test_cases" / name
    return json.loads((d / "persona.json").read_text(encoding="utf-8")), json.loads((d / "ci.json").read_text(encoding="utf-8"))


def arr(scen, c):
    return np.array([[scen["class_return"][p][t][c] for t in range(scen["months"])] for p in range(scen["paths"])])


def lag1(x):
    return float(np.corrcoef(x[:, 1:].ravel(), x[:, :-1].ravel())[0, 1])


class MonthlyGenerator(unittest.TestCase):
    def test_same_seed_same_set_and_other_seed_differs(self):
        a, b, c = G.generate_monthly(14, 4, 11), G.generate_monthly(14, 4, 11), G.generate_monthly(14, 4, 12)
        self.assertEqual(a["class_return"], b["class_return"])
        self.assertNotEqual(a["class_return"], c["class_return"])

    def test_a_longer_horizon_extends_a_path_without_changing_its_early_months_even_mid_year(self):
        short, long_ = G.generate_monthly(17, 3, 5), G.generate_monthly(30, 3, 5)
        for p in range(3):
            self.assertEqual(short["class_return"][p], long_["class_return"][p][:17])

    def test_a_path_does_not_depend_on_the_number_of_paths(self):
        few, many = G.generate_monthly(13, 2, 9), G.generate_monthly(13, 7, 9)
        self.assertEqual(few["class_return"], many["class_return"][:2])

    def test_class_paths_do_not_depend_on_the_portfolio_so_two_portfolios_are_paired(self):
        persona, ci1 = case("case_1_single_retiree")
        _, ci5 = case("case_5_rich_single_concentrated_stocks")
        a = G.generate_for_portfolio(ci1, persona, paths=2, seed=3)["scenario_set"]
        b = G.generate_for_portfolio(ci5, persona, paths=2, seed=3)["scenario_set"]
        self.assertEqual(a["class_return"], b["class_return"])

    def test_zero_volatility_twelve_months_compound_to_the_default_table_average(self):
        s = G.generate_monthly(24, 2, 1, {"volatility_scale": 0.0})
        rr = G._means(G.DEFAULTS["return_table"], None)[0]                 #: the default (equilibrium) table, crypto resolved to cash (RE-36h)
        for c in s["class_return"][0][0]:
            self.assertAlmostEqual(float(np.prod([1 + s["class_return"][1][m][c] for m in range(12)]) - 1), rr[c], places=12, msg=c)

    def test_the_path_a_case_gives_equal_monthly_rates_that_compound_to_the_annual_path(self):
        s = G.generate_monthly(24, 2, 1, {"inflation_case": "path_a"})
        infl_y = price_models.inflation_series("default", 2)[0]
        for y in range(2):
            self.assertAlmostEqual(float(np.prod([1 + s["inflation"][0][12 * y + m] for m in range(12)]) - 1), infl_y[y], places=12)
            self.assertEqual(len(set(s["inflation"][0][12 * y:12 * y + 12])), 1)          # equal monthly rates inside a year

    def test_the_default_inflation_is_the_monthly_forecast_looked_up_by_calendar_month_and_the_same_in_every_path(self):
        s = G.generate_monthly(14, 3, 1, first_month=(2027, 1))
        table, meta = G._load_path()
        forecast, _ = G._load_forecast()                                                # the path file is the fitted model's forecast written out (9 decimals)
        for i, k in enumerate(G.month_labels((2027, 1), 14)):
            self.assertEqual(s["inflation"][0][i], table[k][0])
            sa, se = forecast[k]
            self.assertAlmostEqual(table[k][0], math.exp((sa + se) / 1200) - 1, places=8)
            self.assertAlmostEqual(table[k][1], math.exp(sa / 1200) - 1, places=8)
        self.assertEqual((meta["first_month"], meta["last_month"], meta["months"]), ("2026-12", "2100-12", 889))
        self.assertEqual(s["inflation"][0], s["inflation"][2])
        self.assertTrue(any("final monthly inflation path" in n for n in s["notes"]))
        d = G.generate_monthly(3, 1, 1)                                                 # no calendar given: December 2026
        self.assertEqual(d["inflation"][0], G.generate_monthly(3, 1, 1, first_month=(2026, 12))["inflation"][0])

    def test_seasonal_factors_net_to_zero_over_a_year_so_yearly_inflation_is_unchanged(self):
        on = G.generate_monthly(24, 1, 1, {"inflation_seasonality": True}, first_month=(2027, 1))["inflation"][0]
        off = G.generate_monthly(24, 1, 1, {"inflation_seasonality": False}, first_month=(2027, 1))["inflation"][0]
        self.assertNotEqual(on[:12], off[:12])
        for y in range(2):
            self.assertAlmostEqual(float(np.prod([1 + v for v in on[12 * y:12 * y + 12]])), float(np.prod([1 + v for v in off[12 * y:12 * y + 12]])), places=3)
        table, meta = G._load_forecast()
        self.assertAlmostEqual(sum(meta["seasonal_factors_annualised_log_pct_jan_to_dec"]), 0.0, places=9)
        self.assertGreater(on[2], on[10])                                              # March runs higher than November: the pattern of the not-adjusted index

    def test_the_forecast_settles_at_the_long_run_level_of_path_a_and_starts_near_todays_inflation(self):
        table, meta = G._load_forecast()
        last12 = [table["2100-%02d" % m][0] for m in range(1, 13)]
        self.assertAlmostEqual(100 * (math.exp(sum(last12) / 1200) - 1), meta["long_run_pct_yearly_cpi_w"], delta=0.01)
        first12 = [table[k][0] for k in G.month_labels((2026, 10), 12)]
        trailing = meta["filtered_state_at_last_observation"]["trailing_12_month_log_pct"]
        self.assertAlmostEqual(sum(first12) / 12, trailing, delta=1.0)                  # the next year is close to the last year's rate, then it fades
        self.assertGreater(sum(first12) / 12, meta["long_run_log_pct"])
        yearly = [sum(table[k][0] for k in G.month_labels((2026 + y, 1), 12)) / 12 for y in range(1, 15)]
        self.assertTrue(all(a >= b - 1e-9 for a, b in zip(yearly, yearly[1:])))         # a smooth settling from above

    def test_the_forecast_file_is_hash_checked_after_line_ending_normalisation_and_its_range_is_enforced(self):
        import shutil
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            shutil.copy(ROOT / "config" / G.PATH_CSV, d / G.PATH_CSV)
            shutil.copy(ROOT / "config" / G.PATH_META, d / G.PATH_META)
            crlf = (d / G.PATH_CSV).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")   #: right on an LF and on a CRLF checkout
            (d / G.PATH_CSV).write_bytes(crlf)                                      # a Windows checkout
            G._load_path(d / G.PATH_CSV)
            (d / G.PATH_CSV).write_bytes(crlf.replace(b"2027-01,", b"2027-01,9", 1))
            with self.assertRaises(ValueError):
                G._load_path(d / G.PATH_CSV)
        with self.assertRaises(ValueError):
            G.generate_monthly(12, 1, 1, first_month=(2100, 6))                         # beyond December 2100
        with self.assertRaises(ValueError):
            G.generate_monthly(3, 1, 1, first_month=(2026, 5))                          # before the first forecast month

    def test_compound_average_matches_the_default_table_within_sampling_error(self):
        s = G.generate_monthly(240, 200, 21)
        rr = price_models.table_values(G.DEFAULTS["return_table"])
        for c in ("us_large_cap", "bonds_nominal", "tips", "international_equity"):
            lg = np.log1p(arr(s, c))
            yearly = lg.reshape(200, 20, 12).sum(axis=2)
            se = yearly.std() / math.sqrt(yearly.size) * 2.0
            self.assertAlmostEqual(float(yearly.mean()), math.log(1 + rr[c]), delta=4 * se + 1e-4, msg=c)

    def test_horizon_runs_from_the_month_after_the_valuation_date_to_december_of_the_year_last_age_is_reached(self):
        persona, _ = case("case_1_single_retiree")
        birth, vd = int(persona["household"]["primary"]["date_of_birth"][:4]), persona["valuation_date"]
        months, first = G.horizon_months(persona, 100)
        y, m = int(vd[:4]), int(vd[5:7])
        self.assertEqual(months, 12 * (birth + 100 - y) + (12 - m))
        self.assertEqual(first, (y + m // 12, m % 12 + 1))
        labels = G.month_labels(first, months)
        self.assertEqual(labels[-1], "%04d-12" % (birth + 100))
        self.assertEqual(labels[0], "%04d-%02d" % first)
        self.assertEqual(len(set(labels)), months)
        self.assertEqual(G.horizon_months(None, 100, valuation_date="2026-12-15", birth_year=1960), (12 * 34 + 0, (2027, 1)))     # December valuation: month 1 is January
        self.assertEqual(G.horizon_months(None, 100, start_age=60), (12 * 41, None))
        with self.assertRaises(ValueError):
            G.horizon_months(persona, 20)
        with self.assertRaises(ValueError):
            G.horizon_months(None, 100)

    def test_the_scenario_set_is_monthly_only_and_records_the_first_month(self):
        persona, ci = case("case_1_single_retiree")
        out = G.generate_for_portfolio(ci, persona, paths=2, seed=1)
        s = out["scenario_set"]
        self.assertEqual(s["frequency"], "monthly")
        self.assertNotIn("years", s)
        self.assertEqual(s["months"], out["horizon"]["months"])
        self.assertEqual(s["first_month"], {"year": 2026, "month": 12})
        self.assertTrue(len(s["class_return"][0]) == len(s["inflation"][0]) == s["months"])
        self.assertTrue(G.check_scenario_set(s))

    def test_classes_are_linked_and_derived_classes_share_their_parents_shocks(self):
        s = G.generate_monthly(240, 100, 4)
        lg = {c: np.log1p(arr(s, c)).ravel() for c in ("us_large_cap", "us_total_mid_small", "international_equity", "bonds_nominal")}
        self.assertGreater(np.corrcoef(lg["us_large_cap"], lg["us_total_mid_small"])[0, 1], 0.9)
        self.assertGreater(np.corrcoef(lg["us_large_cap"], lg["international_equity"])[0, 1], 0.6)
        rr = price_models.table_values(G.DEFAULTS["return_table"])
        d = np.log1p(arr(s, "bank_deposit_cd")) - math.log(1 + rr["bank_deposit_cd"]) / 12
        c = np.log1p(arr(s, "cash_and_t_bills")) - math.log(1 + rr["cash_and_t_bills"]) / 12
        self.assertTrue(np.allclose(d, c, atol=1e-12))

    def test_the_monthly_adjustment_gives_the_yearly_swing_targets_realistic_months_and_a_persistent_cash(self):
        adj = json.loads((ROOT / "config" / "monthly_adjustment.json").read_text(encoding="utf-8"))
        yadj = json.loads((ROOT / "config" / "yearly_adjustment.json").read_text(encoding="utf-8"))
        order = adj["classes_order"]
        s = G.generate_monthly(240, 500, 11)
        for c in ("bonds_nominal", "tips"):
            lg = np.log1p(arr(s, c))
            yearly = lg.reshape(500, 20, 12).sum(axis=2)
            self.assertAlmostEqual(float(yearly.std()), yadj["target_sd"][order.index(c)], delta=0.15 * yadj["target_sd"][order.index(c)], msg=c)
            self.assertAlmostEqual(float(lg.std()), adj["target_sd_monthly"][order.index(c)], delta=0.15 * adj["target_sd_monthly"][order.index(c)], msg=c)
        self.assertGreater(lag1(np.log1p(arr(s, "cash_and_t_bills"))), 0.6)                   # the real 21-day returns of cash have autocorrelation 0.96
        self.assertLess(abs(lag1(np.log1p(arr(s, "bonds_nominal")))), 0.25)                   # bonds stay without monthly persistence

    def test_the_dependence_weight_moves_the_monthly_correlation_toward_the_real_decade(self):
        corr = lambda st: np.corrcoef(np.log1p(arr(G.generate_monthly(120, 300, 11, st), "us_large_cap")).ravel(), np.log1p(arr(G.generate_monthly(120, 300, 11, st), "bonds_nominal")).ravel())[0, 1]
        self.assertGreater(corr({"dependence_weight": 1.0}), corr({"dependence_weight": 0.0}) + 0.3)

    def test_the_slow_components_never_move_the_daily_draws_or_the_classes_without_one(self):
        on, off = G.generate_monthly(36, 3, 7), G.generate_monthly(36, 3, 7, {"slow_component": False})
        for p in range(3):
            for t in range(36):
                self.assertEqual(on["class_return"][p][t]["us_large_cap"], off["class_return"][p][t]["us_large_cap"])
        self.assertNotEqual(on["class_return"][0], off["class_return"][0])
        a, _ = G.fast_shocks(24, 2, 3, {"slow_component": False})
        b, _ = G.fast_shocks(24, 2, 3, {"slow_component": True})
        self.assertTrue(np.array_equal(a, b))

    def test_the_slow_component_is_stationary_with_the_stated_variance_and_memory(self):
        cal = G.load_calibration()
        adj = json.loads((ROOT / "config" / "monthly_adjustment.json").read_text(encoding="utf-8"))
        sl = G._Slow(cal, adj, 5, 4000)
        xs = np.array([sl.block() for _ in range(6)])                                       # 6 blocks x 12 x P x n
        flat = xs.reshape(72, 4000, -1)
        for k, c in enumerate(adj["slow"]["classes"]):
            self.assertAlmostEqual(float(flat[:, :, k].std()), adj["slow"]["stationary_sd"][k], delta=0.08 * adj["slow"]["stationary_sd"][k], msg=c)
            self.assertAlmostEqual(float(np.corrcoef(flat[1:, :, k].ravel(), flat[:-1, :, k].ravel())[0, 1]), adj["slow"]["rho"][k], delta=0.03, msg=c)

    def test_recolour_map_reaches_the_target_covariance_exactly(self):
        rng = np.random.default_rng(1)
        A = rng.standard_normal((6, 6))
        C = A @ A.T + 0.5 * np.eye(6)
        d = np.sqrt(np.diag(C))
        R21 = np.corrcoef(rng.standard_normal((6, 40)))
        sd = 1.7 * d
        M = G.recolour_map(C, sd, R21, 0.5)
        R = 0.5 * R21 + 0.5 * (C / np.outer(d, d))
        self.assertTrue(np.allclose(M @ C @ M.T, np.outer(sd, sd) * R, atol=1e-9))

    def test_the_monthly_adjustment_is_skipped_with_a_note_for_a_calibration_it_was_not_built_for(self):
        path = ROOT / "config" / "calibration_corr21.json"
        if not path.exists():
            self.skipTest("config/calibration_corr21.json not built")
        s = G.generate_monthly(2, 2, 1, calibration=G.load_calibration(path))
        self.assertTrue(any("monthly adjustment not applied" in n for n in s["notes"]))
        self.assertTrue(any("monthly adjustment applied" in n for n in G.generate_monthly(2, 2, 1)["notes"]))

    def test_the_monthly_and_twelve_month_caps_bound_the_shocks(self):
        adj = json.loads((ROOT / "config" / "monthly_adjustment.json").read_text(encoding="utf-8"))
        yadj = json.loads((ROOT / "config" / "yearly_adjustment.json").read_text(encoding="utf-8"))
        st = {"monthly_cap_factor": 1.0, "yearly_cap_sd": 3.0, "premium_uncertainty": False}      #: the caps bound the shocks; the per-path premium shift is not a shock
        rr, cfg = G._means(G.DEFAULTS["return_table"], None)
        s = G.generate_monthly(120, 200, 3, st)
        off, _ = G._anchor_offsets(["us_large_cap", "crypto", "bonds_nominal"], rr, cfg, G._settings(st), G.load_calibration())       #: crypto's offset carries its arithmetic correction
        for c in ("us_large_cap", "crypto", "bonds_nominal"):
            j = adj["classes_order"].index(c)
            x = np.log1p(arr(s, c)) - off[c]
            self.assertLessEqual(float(np.abs(x).max()), 1.0 * adj["real_max_abs_21day"][j] + 1e-9, msg=c)
            ys = x.reshape(200, 10, 12).sum(axis=2)
            cal = G.load_calibration()
            ysd = max(cal["classes"][c]["daily_sd"] * math.sqrt(252), yadj["target_sd"][j])
            self.assertLessEqual(float(np.abs(ys).max()), 3.0 * ysd + 1e-9, msg=c)

    def test_single_stock_follows_method_b_exactly_when_the_shock_is_switched_off(self):
        persona, ci = case("case_5_rich_single_concentrated_stocks")
        out = G.generate_for_portfolio(ci, persona, paths=3, seed=6, settings={"widen": 0.0})
        scen, tab = out["scenario_set"], json.loads((ROOT / "config" / "calibration.json").read_text(encoding="utf-8"))["single_stock"]["table"]
        h = [x for x in out["holdings"] if x["cls"] == "individual_stock"][0]
        beta = tab[h["ticker"]][0]
        rm, rc = arr(scen, G.MARKET_CLASS), arr(scen, G.CASH_CLASS)
        self.assertTrue(np.allclose(np.array(out["holding_paths"][h["id"]]), np.maximum(rm + (beta - 1) * (rm - rc), -0.99), atol=1e-12))

    def test_the_monthly_stock_shock_is_the_yearly_size_times_widen_over_root_twelve(self):
        scen = G.generate_monthly(120, 300, 1)
        cal = G.load_calibration()
        tk = next(iter(cal["single_stock"]["table"]))
        beta, sig = cal["single_stock"]["table"][tk]
        out, _ = G.stock_paths(scen, [{"id": "H", "ticker": tk}], 1, widen=1.2)
        rm, rc = arr(scen, G.MARKET_CLASS), arr(scen, G.CASH_CLASS)
        resid = np.array(out["H"]) - (rm + (beta - 1) * (rm - rc))
        self.assertAlmostEqual(float(resid.std()), sig * 1.2 / math.sqrt(12), delta=0.05 * sig * 1.2 / math.sqrt(12))

    def test_tickerless_stocks_get_their_own_streams_and_an_unlisted_ticker_says_so(self):
        scen = G.generate_monthly(6, 4, 1)
        out, notes = G.stock_paths(scen, [{"id": "A", "ticker": None}, {"id": "B", "ticker": None}, {"id": "C", "ticker": "ZZZZ"}, {"id": "D", "ticker": "ZZZZ"}], 1)
        self.assertNotEqual(out["A"], out["B"])
        self.assertEqual(out["C"], out["D"])
        self.assertTrue(any("ZZZZ" in n for n in notes))

    def test_stock_shocks_are_identical_across_portfolios_and_capped(self):
        persona, ci = case("case_5_rich_single_concentrated_stocks")
        a = G.generate_for_portfolio(ci, persona, paths=3, seed=2)
        b = G.generate_for_portfolio(copy.deepcopy(ci), persona, paths=3, seed=2)
        self.assertEqual(a["holding_paths"], b["holding_paths"])
        for rows in a["holding_paths"].values():
            self.assertTrue((np.array(rows) >= -0.99).all())
        self.assertTrue(any("single stocks held" in n for n in a["scenario_set"]["notes"]))

    def test_contract_check_accepts_the_set_and_rejects_broken_ones(self):
        s = G.generate_monthly(5, 2, 1)
        self.assertTrue(G.check_scenario_set(s))
        for mutate in (lambda b: b["class_return"][0][0].pop("tips"), lambda b: b["class_return"][1][2].__setitem__("crypto", float("nan")),
                       lambda b: b["inflation"][0].__setitem__(0, float("inf")), lambda b: b.__setitem__("frequency", "yearly"), lambda b: b["class_return"][1][3].pop("gold_and_commodities")):
            bad = copy.deepcopy(s)
            mutate(bad)
            with self.assertRaises(ValueError):
                G.check_scenario_set(bad, {"tips"} if bad["frequency"] == "monthly" else None)

    def test_a_client_inflation_rate_replaces_the_path_and_lifts_the_74_year_limit(self):
        persona, ci = case("case_1_single_retiree")
        with self.assertRaises(ValueError):
            G.generate_for_portfolio(ci, persona, last_age=100, start_age=20, paths=1, seed=1)
        persona = copy.deepcopy(persona)
        persona.setdefault("profile", {})["client_inflation_rate"] = 0.03
        s = G.generate_for_portfolio(ci, persona, last_age=100, start_age=20, paths=1, seed=1)["scenario_set"]
        self.assertEqual(s["months"], 12 * 81)
        self.assertEqual(len(set(s["inflation"][0])), 1)
        self.assertAlmostEqual((1 + s["inflation"][0][0]) ** 12 - 1, 0.03, places=12)

    def test_bad_settings_are_rejected_with_a_clear_error(self):
        for bad in ({"volatility_scale": -1.0}, {"copula_df": 2.0}, {"widen": -1}, {"return_table": "x"}, {"dependence_weight": 1.5}, {"shock_cap": 1.0}, {"monthly_cap_factor": 0.5}, {"monthly_cap_sd": 5.0},
                    {"yearly_cap_sd": 2.0}, {"typo_setting": 1}, {"slow_component": 1}, {"yearly_top_up": True}, {"volatility_scale": float("nan")}):
            with self.assertRaises(ValueError, msg=str(bad)):
                G.generate_monthly(2, 2, 1, bad)

    def test_fees_flag_follows_the_return_table_and_notes_state_the_monthly_conventions(self):
        self.assertFalse(G.generate_monthly(2, 1, 1)["fees_already_in_returns"])
        s = G.generate_monthly(2, 1, 1, {"return_table": "ten_year_window"})
        self.assertTrue(s["fees_already_in_returns"])
        notes = " ".join(G.generate_monthly(2, 1, 1)["notes"])
        self.assertIn("ratio / 12", notes)
        self.assertIn("capped at 1.5 times", notes)

    def test_calibration_loader_rejects_an_invalid_correlation_matrix(self):
        cal = json.loads((ROOT / "config" / "calibration.json").read_text(encoding="utf-8"))
        cal["correlation"][0][1] = cal["correlation"][1][0] = 1.5
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "c.json"
            p.write_text(json.dumps(cal), encoding="utf-8")
            with self.assertRaises(ValueError):
                G.load_calibration(p)

    def test_the_monthly_adjustment_file_is_built_for_the_shipped_calibration(self):
        cal = G.load_calibration()
        adj, why = G._monthly_adjustment(cal)
        self.assertIsNotNone(adj, why)
        self.assertEqual(adj["classes_order"], cal["classes_order"])
        self.assertGreater(len(adj["slow"]["classes"]), 0)


if __name__ == "__main__":
    unittest.main()
