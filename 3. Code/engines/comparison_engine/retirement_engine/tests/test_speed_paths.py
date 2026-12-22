"""Tests of the speed features: path offset (first_path), array output, parallel generation, the array stock layer, the class-path cache and the array contract check."""
import json
import pathlib
import unittest

import numpy as np

from retirement import path_generator as G

ROOT = pathlib.Path(__file__).resolve().parent.parent
CASE5 = ROOT / "test_cases" / "case_5_rich_single_concentrated_stocks"


def _case5():
    return json.loads((CASE5 / "ci.json").read_text(encoding="utf-8")), json.loads((CASE5 / "persona.json").read_text(encoding="utf-8"))


class SpeedPathTests(unittest.TestCase):
    def test_path_p_is_the_same_in_any_chunk(self):
        whole = G.generate_monthly(24, 6, 3)["class_return"]
        tail = G.generate_monthly(24, 3, 3, first_path=3)["class_return"]
        self.assertEqual(whole[3:], tail)                                              # exactly equal, not nearly

    def test_array_output_holds_the_same_numbers_as_the_lists(self):
        lists = G.generate_monthly(24, 4, 5, first_month=(2027, 1))
        arr = G.generate_monthly(24, 4, 5, first_month=(2027, 1), as_arrays=True)
        self.assertEqual(arr["class_return"].shape, (4, 24, len(arr["classes"])))
        for j, c in enumerate(arr["classes"]):
            for p in range(4):
                for t in range(24):
                    self.assertAlmostEqual(arr["class_return"][p, t, j], lists["class_return"][p][t][c], places=14)
        self.assertEqual(arr["inflation"].shape, (24,))
        self.assertTrue(np.allclose(arr["inflation"], lists["inflation"][0], rtol=0, atol=1e-15))

    def test_parallel_generation_equals_serial_exactly(self):
        serial = G.generate_monthly(24, 24, 7, as_arrays=True, first_month=(2027, 1))
        par = G.generate_parallel(24, 24, 7, first_month=(2027, 1), workers=2, min_chunk=10)
        self.assertTrue(np.array_equal(serial["class_return"], par["class_return"]))
        self.assertTrue(np.array_equal(serial["inflation"], par["inflation"]))
        self.assertEqual(par["paths"], 24)

    def test_the_array_stock_layer_gives_the_same_paths_as_the_list_stock_layer(self):
        ci, persona = _case5()
        a = G.generate_for_portfolio(ci, persona, 100, None, 6, 2, output="arrays")
        b = G.generate_for_portfolio(ci, persona, 100, None, 6, 2)
        self.assertTrue(a["holding_paths"])
        for hid, arr in a["holding_paths"].items():
            self.assertTrue(np.allclose(arr, np.array(b["holding_paths"][hid]), rtol=0, atol=1e-14))

    def test_cache_keeps_the_last_two_sets_read_only_and_does_not_mutate_notes(self):
        ci, persona = _case5()
        G._PATH_CACHE.clear()
        a = G.generate_for_portfolio(ci, persona, 100, None, 4, 9, output="arrays", cache=True)
        b = G.generate_for_portfolio(ci, persona, 100, None, 4, 9, output="arrays", cache=True)      # a proposed portfolio of the same client: a hit
        self.assertTrue(np.shares_memory(a["scenario_set"]["class_return"], b["scenario_set"]["class_return"]))     # a hit hands out a view of the same read-only array
        self.assertEqual(len(G._PATH_CACHE), 1)
        self.assertFalse(a["scenario_set"]["class_return"].flags.writeable)
        self.assertEqual(len(a["scenario_set"]["notes"]), len(b["scenario_set"]["notes"]))
        G.generate_for_portfolio(ci, persona, 100, None, 4, 10, output="arrays", cache=True)
        G.generate_for_portfolio(ci, persona, 100, None, 4, 11, output="arrays", cache=True)
        self.assertEqual(len(G._PATH_CACHE), 2)                                       # the oldest was dropped

    def test_lists_cannot_be_cached_or_made_in_parallel_and_bad_output_is_refused(self):
        ci, persona = _case5()
        with self.assertRaises(ValueError):
            G.generate_for_portfolio(ci, persona, 100, None, 4, 1, workers=2)
        with self.assertRaises(ValueError):
            G.generate_for_portfolio(ci, persona, 100, None, 4, 1, cache=True)
        with self.assertRaises(ValueError):
            G.generate_for_portfolio(ci, persona, 100, None, 4, 1, output="frame")

    def test_the_array_contract_check_catches_bad_sets(self):
        s = G.generate_monthly(12, 3, 1, as_arrays=True)
        self.assertTrue(G.check_scenario_set(s))
        bad = dict(s, class_return=s["class_return"].copy())
        bad["class_return"][1, 2, 3] = np.nan
        with self.assertRaises(ValueError):
            G.check_scenario_set(bad)
        bad = dict(s, class_return=s["class_return"][:, :, :5], classes=s["classes"][:5])
        with self.assertRaises(ValueError):
            G.check_scenario_set(bad, {"us_large_cap", "crypto"} | {s["excluded_wealth_class"]})
        with self.assertRaises(ValueError):
            G.check_scenario_set(dict(s, inflation=np.zeros(5)))

    def test_negative_first_path_is_refused(self):
        with self.assertRaises(ValueError):
            G.generate_monthly(12, 2, 1, first_path=-1)


if __name__ == "__main__":
    unittest.main()
