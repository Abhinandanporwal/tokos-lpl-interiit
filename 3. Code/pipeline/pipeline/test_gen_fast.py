"""Unit tests of pipeline/gen_fast.py that need no engine: the array-to-list conversion and the default-off rule.   python -m unittest test_gen_fast"""
import copy
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_fast as GF


def arrays_set(paths=3, months=4):
    rng = np.random.default_rng(1)
    cr = rng.normal(0.004, 0.03, size=(paths, months, 3))
    cr.setflags(write=False)
    infl = np.full(months, 0.002)
    infl.setflags(write=False)
    return {"model": "m", "frequency": "monthly", "paths": paths, "months": months, "seed": 5, "first_month": {"year": 2026, "month": 12}, "class_return": cr, "inflation": infl,
            "first_path": 0, "classes": ["us_large_cap", "cash_and_t_bills", "intermediate_us_treasuries"], "income_yield": {"a": 0.01}, "excluded_wealth_class": "x", "fees_already_in_returns": False,
            "notes": ["n1"], "settings": {"copula": "gaussian"}}


class Convert(unittest.TestCase):
    def test_lists_have_the_engines_layout_and_python_floats(self):
        a = arrays_set()
        L = GF.arrays_to_lists(a)
        self.assertNotIn("classes", L)
        self.assertEqual(len(L["class_return"]), 3)
        self.assertEqual(len(L["class_return"][0]), 4)
        self.assertEqual(list(L["class_return"][0][0]), a["classes"])             # class order as in the arrays
        self.assertIs(type(L["class_return"][1][2]["us_large_cap"]), float)
        self.assertEqual(L["class_return"][1][2]["cash_and_t_bills"], float(a["class_return"][1, 2, 1]))
        self.assertEqual(len(L["inflation"]), 3)
        self.assertEqual(L["inflation"][2], [0.002] * 4)
        self.assertIsNot(L["inflation"][0], L["inflation"][1])                       # each path has its own list, as the list generator makes them
        self.assertEqual(list(L)[:6], ["model", "frequency", "paths", "months", "seed", "first_month"])

    def test_the_input_is_not_changed_and_the_copy_is_independent(self):
        a = arrays_set()
        before = copy.deepcopy({k: v for k, v in a.items() if not isinstance(v, np.ndarray)})
        cr_before = a["class_return"].copy()
        L = GF.arrays_to_lists(a)
        L["class_return"][0][0]["us_large_cap"] = 999.0
        L["notes"].append("edited")
        L["settings"]["copula"] = "t"
        L["first_month"]["year"] = 1
        L["income_yield"]["a"] = 5
        self.assertTrue(np.array_equal(a["class_return"], cr_before))
        self.assertEqual({k: v for k, v in a.items() if not isinstance(v, np.ndarray)}, before)


class Defaults(unittest.TestCase):
    def test_options_without_fast_are_refused(self):
        for kw in ({"workers": 2}, {"cache": True}, {"bank": "x"}):
            with self.assertRaises(ValueError):
                GF.scenario_set(object(), {}, {}, 100, 10, 1, **kw)

    def test_default_calls_the_original_function_with_the_original_arguments(self):
        seen = {}

        class G:
            @staticmethod
            def generate_for_portfolio(ci, persona, **kw):
                seen.update(kw)
                return {"scenario_set": "S"}
        self.assertEqual(GF.scenario_set(G, {}, {}, 100, 10, 7), "S")
        self.assertEqual(seen, {"last_age": 100, "paths": 10, "seed": 7})              # nothing else: output, workers, cache and bank are not passed

    def test_fast_passes_the_options(self):
        seen = {}

        class G:
            @staticmethod
            def generate_for_portfolio(ci, persona, **kw):
                seen.update(kw)
                return {"scenario_set": arrays_set()}
        out = GF.scenario_set(G, {}, {}, 100, 3, 7, fast=True, workers=4, cache=True, bank="b")
        self.assertEqual(seen, {"last_age": 100, "paths": 3, "seed": 7, "output": "arrays", "workers": 4, "cache": True, "bank": "b"})
        self.assertIsInstance(out["class_return"], list)


if __name__ == "__main__":
    unittest.main()
