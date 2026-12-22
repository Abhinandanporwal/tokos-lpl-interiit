""" (30 Nov 2026): crypto and gold from path generator  with today's crypto volatility, the parameter uncertainty of the equity premium,
deferred income annuities priced on the valuation date. Properties, no client-specific numbers."""
import json
import math
import pathlib
import sys
import unittest

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import retirement  # noqa: E402
from retirement import path_generator as G, price_models, synth_link  # noqa: E402

CFG = price_models._load("fixed_rates.json")


class Crypto(unittest.TestCase):
    def test_expected_return_is_cash_and_no_overstated_mean(self):
        o = G.generate_monthly(12 * 5, 6000, 11, {"premium_uncertainty": False}, as_arrays=True)
        j, c = o["classes"].index("crypto"), o["classes"].index("cash_and_t_bills")
        yr = (1 + o["class_return"][:, :, j]).reshape(6000, 5, 12).prod(axis=2) - 1
        cash = price_models.resolve_anchors(price_models.table_values("equilibrium"), CFG)["cash_and_t_bills"]
        se = yr.std() / math.sqrt(yr.size)
        self.assertLess(abs(yr.mean() - cash), 4 * se + 0.01, "crypto's yearly arithmetic mean must be the cash return")

    def test_the_regime_lowers_crypto_risk_by_the_measured_ratio_and_nothing_else(self):
        reg = json.loads((ROOT / "config" / "volatility_regime.json").read_text(encoding="utf-8"))["classes"]
        self.assertEqual(set(reg), {"crypto"})
        self.assertLessEqual(reg["crypto"]["scale"], 1.0)
        on = G.generate_monthly(24, 50, 3, {"premium_uncertainty": False}, as_arrays=True)
        off = G.generate_monthly(24, 50, 3, {"premium_uncertainty": False, "volatility_regime": False}, as_arrays=True)
        for k, cl in enumerate(on["classes"]):
            if cl == "crypto":
                continue
            self.assertTrue(np.allclose(on["class_return"][:, :, k], off["class_return"][:, :, k]), cl)

    def test_gold_is_one_percent_compound(self):
        self.assertEqual(price_models.table_values("equilibrium")["gold_and_commodities"], CFG["real_return"]["gold_and_commodities"])


class PremiumUncertainty(unittest.TestCase):
    def test_spread_widens_by_the_parameter_error_and_the_median_stays(self):
        T, P = 40, 1500
        a = G.generate_monthly(12 * T, P, 5, {"premium_uncertainty": False}, as_arrays=True)
        b = G.generate_monthly(12 * T, P, 5, as_arrays=True)
        j = a["classes"].index("us_total_mid_small")
        la, lb = np.log1p(a["class_return"][:, :, j]).sum(1), np.log1p(b["class_return"][:, :, j]).sum(1)
        pu = json.loads((ROOT / "config" / "premium_uncertainty.json").read_text(encoding="utf-8"))
        se = G.load_calibration()["classes"]["us_total_mid_small"]["daily_sd"] * math.sqrt(252) / math.sqrt(pu["history_years"]["value"])
        beta = CFG["_equilibrium"]["detail"]["us_total_mid_small"]["beta"]
        added = math.sqrt(max(lb.var() - la.var(), 0.0))
        self.assertAlmostEqual(added, T * se * beta, delta=0.25 * T * se * beta)
        self.assertLess(abs(np.median(lb) - np.median(la)), 0.15 * la.std() + 0.1)

    def test_paired_across_chunks_and_off_without_volatility(self):
        a = G.generate_monthly(24, 6, 4, as_arrays=True)["class_return"]
        b = G.generate_monthly(24, 3, 4, as_arrays=True, first_path=3)["class_return"]
        self.assertTrue(np.allclose(a[3:], b))
        z = G.generate_monthly(24, 2, 4, {"volatility_scale": 0.0}, as_arrays=True)["class_return"]
        self.assertTrue(np.allclose(z[0], z[1]))

    def test_cash_never_moves(self):
        a = G.generate_monthly(24, 50, 5, {"premium_uncertainty": False}, as_arrays=True)
        b = G.generate_monthly(24, 50, 5, as_arrays=True)
        j = a["classes"].index("cash_and_t_bills")
        self.assertTrue(np.allclose(a["class_return"][:, :, j], b["class_return"][:, :, j]))


@unittest.skipUnless(synth_link.available(), "synthetic annuity package not configured")
class DeferredIncome(unittest.TestCase):
    def test_a_deferred_contract_pays_the_deferred_rate(self):
        p = json.loads((ROOT / "test_cases/case_3_early_retired_couple_with_annuity/persona.json").read_text(encoding="utf-8"))
        c = json.loads((ROOT / "test_cases/case_3_early_retired_couple_with_annuity/ci.json").read_text(encoding="utf-8"))
        from retirement import engine as E
        for a in c["accounts"]:
            an = a["account_facts"].get("annuity")
            if an:
                an.update(annuity_type="deferred_income", annual_income_amount=None, crediting_rate=None, income_start_age=80, payout_option="life_only")
        st = E.build_state(p, c)
        acc = next(x for x in st["accounts"] if x["annuity"])
        inc = acc["deferred_income_nominal"]
        value = sum(h["value"] for h in acc["holdings"])
        immediate_at_80 = synth_link.synth().income.payout_rate(p["valuation_date"], 80)
        self.assertGreater(inc, value * immediate_at_80)         # the deferral earns interest and mortality credits
        self.assertLess(inc, value)                               # and never more than the whole value a year


if __name__ == "__main__":
    unittest.main()
