"""Path generator  (30 Nov 2026): the SYNTHETIC anchors of gold (RE-36g) and crypto (RE-36h).  python -m unittest tests.test_anchor
  gold   = +1.0% a year compound (real)
  crypto = its yearly ARITHMETIC mean equals the cash return (a zero risk premium); the correction that turns this into a compound rate is measured on the model itself
Nothing else may move: every other class must equal the unchanged  generator exactly."""
import json
import pathlib
import sys
import unittest

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from retirement import path_generator as G  # noqa: E402
from retirement import price_models  # noqa: E402

FIX = np.load(HERE / "fixtures" / "small.npz")
CLASSES = list(FIX["classes"])
V3 = FIX["class_return"]                                    # (20 paths, 24 months, classes), the unchanged  generator, seed 5
CFG = price_models._load("fixed_rates.json")


BORROWED = {"return_table": "borrowed_long_run", "volatility_regime": False, "premium_uncertainty": False}             #: the fixture is 's borrowed table; the anchor mechanism is tested against it (the default is now equilibrium)


def v4():
    return G.generate_monthly(24, 20, 5, BORROWED, as_arrays=True)


class OtherClassesDoNotMove(unittest.TestCase):
    def test_every_class_except_gold_and_crypto_equals_v3_exactly(self):
        o = v4()
        self.assertEqual(list(o["classes"]), CLASSES)
        for j, c in enumerate(CLASSES):
            if c in ("gold_and_commodities", "crypto"):
                continue
            self.assertTrue(np.allclose(o["class_return"][:, :, j], V3[:, :, j], rtol=0, atol=1e-10), msg=c)     #: equal up to float rounding (the equilibrium code path)


class Gold(unittest.TestCase):
    def test_gold_is_the_v3_series_with_one_percent_a_year_compound_added(self):
        j = CLASSES.index("gold_and_commodities")
        rate = CFG["real_return"]["gold_and_commodities"]
        self.assertEqual(rate, 0.01)
        np.testing.assert_allclose(1 + v4()["class_return"][:, :, j], (1 + V3[:, :, j]) * (1 + rate) ** (1 / 12), rtol=0, atol=1e-10)      #: float rounding of the equilibrium code path

    def test_with_no_volatility_twelve_months_compound_to_exactly_the_table_rate(self):
        s = G.generate_monthly(12, 2, 1, {"volatility_scale": 0.0}, as_arrays=True)
        j = list(s["classes"]).index("gold_and_commodities")
        self.assertAlmostEqual(float(np.prod(1 + s["class_return"][0, :, j]) - 1), 0.01, places=12)


class Crypto(unittest.TestCase):
    def cash(self):
        return G._means("borrowed_long_run", None)[0]["cash_and_t_bills"]

    def test_the_table_holds_no_second_copy_of_the_cash_number(self):
        self.assertIsNone(CFG["real_return"]["crypto"])
        self.assertEqual(CFG["arithmetic_anchor"]["crypto"]["equals"], "cash_and_t_bills")
        self.assertEqual(G._means("borrowed_long_run", None)[0]["crypto"], self.cash())

    def test_crypto_is_the_v3_series_shifted_by_the_measured_correction(self):
        j = CLASSES.index("crypto")
        corr = G.arithmetic_correction(G.load_calibration(), G._settings(BORROWED), ["crypto"])[0]["crypto"]      #: the correction for THESE settings (the stored file is built for the default, regime on)
        np.testing.assert_allclose(1 + v4()["class_return"][:, :, j], (1 + V3[:, :, j]) * np.exp((np.log(1 + self.cash()) - corr) / 12), rtol=0, atol=1e-10)      #: float rounding

    def test_the_yearly_arithmetic_mean_of_crypto_is_the_cash_return(self):
        """5 years x 6,000 paths. Tolerance: 5 standard errors of the sampling and of the stored correction (about 0.6 and 0.3 points) and the drift between years (about 1 point)."""
        o = G.generate_monthly(60, 6000, 11, BORROWED, as_arrays=True)
        j = list(o["classes"]).index("crypto")
        yearly = np.prod(1 + o["class_return"][:, :, j].reshape(6000, 5, 12), axis=2) - 1
        self.assertAlmostEqual(float(yearly.mean()), self.cash(), delta=0.03)
        self.assertGreater(float(yearly.std()), 0.5)                       # still a very volatile asset: the anchor moved the mean, not the risk

    def test_the_notes_say_the_assumption_is_synthetic_and_where_the_correction_came_from(self):
        n = " | ".join(G.generate_monthly(12, 2, 1)["notes"])
        self.assertIn("SYNTHETIC", n)
        self.assertIn(G.ANCHOR_FILE, n)

    def test_with_no_volatility_the_arithmetic_and_compound_anchors_coincide(self):
        s = G.generate_monthly(12, 2, 1, {"volatility_scale": 0.0}, as_arrays=True)
        j = list(s["classes"]).index("crypto")
        self.assertAlmostEqual(float(np.prod(1 + s["class_return"][0, :, j]) - 1), self.cash(), places=12)


class TheCorrectionFile(unittest.TestCase):
    """the file is only used for the calibration and settings it was measured under"""

    def setUp(self):
        self.cal = G.load_calibration()
        self.s = G._settings(None)
        self.saved = (G.derive_corrections, G.ANCHOR_FILE, dict(G._ARITH_CACHE))
        G._ARITH_CACHE.clear()
        self.calls = []

        def stub(cal, s, classes, paths, years, seed, chunk=4000):
            self.calls.append((paths, years))
            return {c: {"log_mean_exp": 0.25, "mean_exp": 1.284, "se_mean_exp": 0.01, "chunks": 4} for c in classes}
        G.derive_corrections = stub

    def tearDown(self):
        G.derive_corrections, G.ANCHOR_FILE = self.saved[0], self.saved[1]
        G._ARITH_CACHE.clear()
        G._ARITH_CACHE.update(self.saved[2])

    def test_a_valid_file_is_used_and_no_pilot_is_run(self):
        c, notes = G.arithmetic_correction(self.cal, self.s, ["crypto"])
        self.assertEqual(self.calls, [])
        self.assertNotEqual(c["crypto"], 0.25)
        self.assertIn("from config/" + G.ANCHOR_FILE, notes[0])

    def test_other_settings_make_the_file_unusable_and_a_pilot_is_measured_instead(self):
        c, notes = G.arithmetic_correction(self.cal, dict(self.s, volatility_scale=0.5), ["crypto"])
        self.assertEqual(c["crypto"], 0.25)
        self.assertEqual(self.calls, [(G.PILOT["paths"], G.PILOT["years"])])
        self.assertIn("on the fly", notes[0])
        self.assertIn("other settings", notes[0])

    def test_a_missing_file_gives_the_pilot_too(self):
        G.ANCHOR_FILE = "does_not_exist.json"
        c, notes = G.arithmetic_correction(self.cal, self.s, ["crypto"])
        self.assertEqual(c["crypto"], 0.25)
        self.assertIn("does not exist", notes[0])

    def test_another_calibration_makes_the_file_unusable(self):
        cal = dict(self.cal, meta=dict(self.cal["meta"], sha256="0" * 64))
        c, notes = G.arithmetic_correction(cal, self.s, ["crypto"])
        self.assertEqual(c["crypto"], 0.25)
        self.assertIn("another calibration", notes[0])

    def test_the_pilot_is_measured_once_per_settings(self):
        s = dict(self.s, volatility_scale=0.5)
        G.arithmetic_correction(self.cal, s, ["crypto"])
        G.arithmetic_correction(self.cal, s, ["crypto"])
        self.assertEqual(len(self.calls), 1)


class ResolveAnchors(unittest.TestCase):
    def test_a_defined_class_follows_its_source(self):
        rr = price_models.resolve_anchors({"cash_and_t_bills": 0.03, "crypto": None}, CFG)
        self.assertEqual(rr["crypto"], 0.03)

    def test_a_value_the_caller_gives_wins_and_is_still_an_arithmetic_value(self):
        rr = price_models.resolve_anchors({"cash_and_t_bills": 0.03, "crypto": 0.07}, CFG, "borrowed_long_run", given=("cash_and_t_bills", "crypto"))
        self.assertEqual(rr["crypto"], 0.07)
        self.assertIn("crypto", price_models.arithmetic_spec(CFG, "borrowed_long_run"))

    def test_the_ten_year_window_table_has_no_arithmetic_classes(self):
        self.assertEqual(price_models.arithmetic_spec(CFG, "ten_year_window"), {})

    def test_a_missing_source_is_refused(self):
        with self.assertRaises(ValueError):
            price_models.resolve_anchors({"crypto": None}, CFG)

    def test_the_fixed_rate_path_gives_crypto_the_cash_return(self):
        s = price_models.fixed_rate(3)
        self.assertEqual(s["class_return"][0][0]["crypto"], s["class_return"][0][0]["cash_and_t_bills"])


if __name__ == "__main__":
    unittest.main()
