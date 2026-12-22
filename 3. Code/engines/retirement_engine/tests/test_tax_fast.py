""" (1 Dec 2026): the exact fast path of the federal tax call (tax_engine_10x) must give the SAME answer as the reference engine.
The same projection (same paths, 4 paths) is run twice in one process, once with the fast path on and once with the reference engine only (retirement.tax_real.USE_FAST), on the test cases of this folder
(a single retiree, a working couple, a couple with an annuity, a couple with crypto and gold): every output row, the run flags and the number of tax calls must be equal.
The large checks (19,307 real calls, 56,000 random household-years, 14 projections) are in tools/tax_engine_10x/; their author ran them on retirement  (and again with tax engine 's two files merged), NOT on. On  the checks are this test, a three-arm projection check on the laptop and a decision-level check on Param, and the tools are re-run later (see WHAT_CHANGED.md).
Run from the project folder:  python -B -m unittest tests.test_tax_fast
"""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import retirement  # noqa: E402
from retirement import path_generator as G, rebalance as _rb, tax_real as TR  # noqa: E402

CASES = ("case_1_single_retiree", "case_2_working_couple", "case_3_early_retired_couple_with_annuity", "case_7_early_retired_couple_crypto_gold_529_annuity")


def project(case, fast, paths=4):
    persona, ci = retirement.load_json(ROOT / "test_cases" / case / "persona.json"), retirement.load_json(ROOT / "test_cases" / case / "ci.json")
    scen = G.generate_for_portfolio(ci, persona, last_age=100, paths=paths, seed=20261120)["scenario_set"]
    keep, TR.USE_FAST = TR.USE_FAST, fast
    orig = _rb.tradable
    _rb.tradable = lambda acc: acc.get("scope", "in_scope") == "in_scope" and orig(acc)
    try:
        res = retirement.project(persona, ci, {"last_age": 100, "rebalancing": {"enabled": True}}, scenario_set=scen)
    finally:
        TR.USE_FAST, _rb.tradable = keep, orig
    assert res["status"] == "ok", res.get("reason")
    rr = res.get("run_record") or {}
    dump = lambda o: json.dumps(o, sort_keys=True, default=str)  # noqa: E731
    return dump(res["path"]), dump(sorted(rr.get("flags") or [])), int((rr.get("tax_engine_latency") or {}).get("calls") or 0)


class FastPathEqualsReference(unittest.TestCase):
    def test_the_fast_path_changes_nothing_on_the_test_cases(self):
        for case in CASES:
            with self.subTest(case=case):
                fast, ref = project(case, True), project(case, False)
                self.assertEqual(fast[0], ref[0], "output rows differ")
                self.assertEqual(fast[1], ref[1], "run flags differ")
                self.assertEqual(fast[2], ref[2], "number of tax calls differs")

    def test_the_switch_exists(self):
        self.assertIsInstance(TR.USE_FAST, bool)


if __name__ == "__main__":
    unittest.main()
