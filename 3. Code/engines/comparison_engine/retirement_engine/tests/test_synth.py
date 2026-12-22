""" (30 Nov 2026): the projection end age and checkpoints from the client's mortality horizon, and an income estimate for a started annuity with no stated amount
(the synthetic annuity and longevity package, the lead's decision of 29 Nov 2026). The package is optional: the tests marked "needs the package" are skipped without
LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT; the others prove that  without the package is."""
import copy
import os
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import retirement  # noqa: E402
from retirement import synth_link  # noqa: E402
from test_engine import flat_market  # noqa: E402

CASE = ROOT / "test_cases" / "case_3_early_retired_couple_with_annuity"
KEEP = {k: os.environ.get(k) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
HAVE = all(KEEP.values())


def setup_env(on):
    for k, v in KEEP.items():
        if on and v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    synth_link.reset()


def run(settings=None, mutate=None):
    p, ci = retirement.load_json(CASE / "persona.json"), copy.deepcopy(retirement.load_json(CASE / "ci.json"))
    if mutate:
        for a in ci["accounts"]:
            an = (a.get("account_facts") or {}).get("annuity")
            if an:
                mutate(a, an)
    s = {"tax_part": "none"}
    s.update(settings or {})
    return retirement.project(p, ci, s, flat_market())


class WithoutThePackageIsV14(unittest.TestCase):
    def setUp(self):
        setup_env(False)

    def tearDown(self):
        setup_env(True)

    def test_the_default_last_age_is_100_and_auto_without_the_package_is_100(self):
        self.assertEqual(run()["summary"]["last_age"], 100)
        r = run({"last_age": "auto"})
        self.assertEqual(r["status"], "ok", r)
        self.assertEqual(r["summary"]["last_age"], 100)
        self.assertIsNone(r["summary"]["horizon"]["H"])
        self.assertEqual(r["summary"]["horizon"]["checkpoints"], [])

    def test_a_number_given_by_the_caller_is_kept(self):
        self.assertEqual(run({"last_age": 80})["summary"]["last_age"], 80)


@unittest.skipUnless(HAVE, "needs the package")
class WithThePackage(unittest.TestCase):
    def setUp(self):
        setup_env(True)

    def tearDown(self):
        setup_env(True)

    def test_auto_last_age_is_the_later_of_100_and_the_mortality_horizon(self):
        r = run({"last_age": "auto"})
        self.assertEqual(r["status"], "ok", r)
        h = r["summary"]["horizon"]
        self.assertIsNotNone(h["H"])
        self.assertEqual(r["summary"]["last_age"], max(100, h["H"]))
        self.assertEqual(h["checkpoints"][:4], [60, 70, 80, 90])
        self.assertEqual(100 in h["checkpoints"], h["H"] < 100)
        self.assertIn("SYNTHETIC_ANNUITY_LONGEVITY", h["label"])

    def test_checkpoints_already_passed_are_marked_not_applicable(self):
        h = run({"last_age": "auto"})["summary"]["horizon"]
        self.assertTrue(all(a in h["checkpoints"] for a in h["not_applicable"]))

    def test_a_started_annuity_without_an_income_amount_pays_an_estimate(self):
        def started(a, an):
            an["annuity_type"] = "fixed"
            an["annuitised"] = False
            an["annual_income_amount"] = None
            an["income_start_age"] = 50                                             # already reached: the contract starts paying in the first year (the CI rule needs an amount or a start)
        r_on = run({"last_age": 85}, started)
        self.assertEqual(r_on["status"], "ok", r_on)
        self.assertTrue(any("V15 R3" in f for f in r_on["run_record"]["flags"]), r_on["run_record"]["flags"][:6])
        setup_env(False)
        r_off = run({"last_age": 85}, started)
        setup_env(True)
        inc = lambda r: sum(row.get("annuity_income", 0.0) for row in r["path"][:200])
        self.assertGreater(inc(r_on), inc(r_off))


if __name__ == "__main__":
    unittest.main()
