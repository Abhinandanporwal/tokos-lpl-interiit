""" (3 Dec 2026): fastcopy.deepcopy gives the same result as copy.deepcopy (values, order, sharing of sub-objects, no sharing with the original), and the engine's results do not change when the copies are checked against copy.deepcopy.
Run from the project folder:  python -B -m unittest discover -s tests -p test_fastcopy.py -v"""
import collections
import copy
import datetime
import decimal
import json
import pathlib
import random
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import retirement  # noqa: E402
from retirement import fastcopy  # noqa: E402

CASES = ("case_1_single_retiree", "case_2_working_couple", "case_3_early_retired_couple_with_annuity")


def rnd(r, depth, pool):
    """a random nested structure of the types the projection copies, with sub-objects reused (sharing) from a pool"""
    kind = r.random()
    if depth <= 0 or kind < 0.35:
        return r.choice([None, True, False, r.randint(-5, 10 ** 12), r.random() * 1e6, "s%d" % r.randint(0, 9), datetime.date(2026, 1, 1) + datetime.timedelta(days=r.randint(0, 9000)), float("nan"), 0, 0.0])
    if pool and r.random() < 0.2:
        return r.choice(pool)                                       # the same object appears twice
    if kind < 0.65:
        x = {("k%d" % i if r.random() < 0.8 else (i, "t")): rnd(r, depth - 1, pool) for i in range(r.randint(0, 5))}
    elif kind < 0.9:
        x = [rnd(r, depth - 1, pool) for _ in range(r.randint(0, 5))]
    elif kind < 0.95:
        x = tuple(rnd(r, depth - 1, pool) for _ in range(r.randint(0, 4)))
    else:
        x = {r.randint(0, 9), "a", (1, 2)}
    if isinstance(x, (dict, list)):
        pool.append(x)
    return x


def mutable_ids(x, seen=None):
    seen = set() if seen is None else seen
    if isinstance(x, (dict, list, set)):
        if id(x) in seen:
            return seen
        seen.add(id(x))
        for v in (x.values() if isinstance(x, dict) else x):
            mutable_ids(v, seen)
    elif isinstance(x, tuple):
        for v in x:
            mutable_ids(v, seen)
    return seen


class Copier(unittest.TestCase):
    def test_random_structures_equal_copy_deepcopy_and_share_nothing_with_the_original(self):
        r = random.Random(20261203)
        for n in range(400):
            pool = []
            x = rnd(r, 5, pool)
            y, z = fastcopy.deepcopy(x), copy.deepcopy(x)
            self.assertTrue(fastcopy.shape_equal(y, z), "case %d" % n)
            self.assertFalse(mutable_ids(x) & mutable_ids(y), "case %d: the copy shares a container with the original" % n)

    def test_mutating_the_copy_leaves_the_original_alone(self):
        x = {"a": [1, 2, {"b": [3]}], "c": {"d": datetime.date(2026, 1, 1)}}
        before = copy.deepcopy(x)
        y = fastcopy.deepcopy(x)
        y["a"][2]["b"].append(4)
        y["c"]["e"] = 1
        self.assertEqual(x, before)

    def test_sharing_cycles_and_tuples_behave_like_copy_deepcopy(self):
        a = [1, 2]
        x = {"p": a, "q": a, "t": (a, 3), "u": ("x", 1), "e": ()}
        x["self"] = x
        y, z = fastcopy.deepcopy(x), copy.deepcopy(x)
        self.assertTrue(fastcopy.shape_equal(y, z))
        self.assertIs(y["p"], y["q"])                      # shared inside the copy
        self.assertIsNot(y["p"], a)
        self.assertIs(y["self"], y)                        # the cycle is a cycle of the copy
        self.assertIs(y["u"], x["u"])                      # a tuple of immutables is the same object, as copy.deepcopy does
        self.assertIs(y["t"][0], y["p"])                   # a list inside a tuple is copied once and shared

    def test_other_types_go_to_the_standard_library(self):
        x = {"d": decimal.Decimal("1.50"), "od": collections.OrderedDict(a=1), "dd": collections.defaultdict(list, {"k": [1]}), "fs": frozenset({1, 2}), "td": datetime.timedelta(days=2)}
        y = fastcopy.deepcopy(x)
        self.assertEqual(y, copy.deepcopy(x))
        self.assertIsNot(y["od"], x["od"])
        self.assertIsNot(y["dd"], x["dd"])
        self.assertIs(type(y["dd"]), collections.defaultdict)

    def test_memo_argument_is_kept_like_copy_deepcopy(self):
        a = [1]
        memo = {}
        y1 = fastcopy.deepcopy(a, memo)
        y2 = fastcopy.deepcopy(a, memo)
        self.assertIs(y1, y2)


class Engine(unittest.TestCase):
    def test_results_are_identical_with_the_copies_checked_against_copy_deepcopy(self):
        for name in CASES:
            p, c = retirement.load_json(ROOT / "test_cases" / name / "persona.json"), retirement.load_json(ROOT / "test_cases" / name / "ci.json")
            settings = {"tax_part": "real", "last_age": 86}
            fastcopy.CHECK = False
            a = retirement.project(p, c, settings)
            fastcopy.CHECK = True
            try:
                b = retirement.project(p, c, settings)               # every copy the engine makes is compared with copy.deepcopy; an AssertionError would stop here
            finally:
                fastcopy.CHECK = False
            self.assertEqual(json.dumps(a["path"], sort_keys=True, default=str), json.dumps(b["path"], sort_keys=True, default=str), name)


if __name__ == "__main__":
    unittest.main()
