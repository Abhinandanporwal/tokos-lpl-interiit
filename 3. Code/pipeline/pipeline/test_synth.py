""" (30 Nov 2026): the fail-fast check of the synthetic annuity package, the gate ages and the shared horizon rule. Run:  python -m unittest pipeline.test_synth   (from the folder end_to_end_pipeline_V2)
The tests that need the package are skipped without LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT; LPL_ANNUITY_SYNTH_PERSONAS may point to a JSON list of personas."""
import json
import os
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import gate_ages  # noqa: E402
import horizon_rule as hr  # noqa: E402
import synth_check  # noqa: E402
import synth_link  # noqa: E402

KEEP = {k: os.environ.get(k) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
HAVE = all(KEEP.values())
PERSONAS = os.environ.get("LPL_ANNUITY_SYNTH_PERSONAS")


def setup_env(on):
    for k, v in KEEP.items():
        if on and v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    synth_link.reset()


class Rule(unittest.TestCase):
    def test_checkpoints_and_gate_ages(self):
        self.assertEqual(hr.checkpoints(102), [60, 70, 80, 90, 102])
        self.assertEqual(hr.checkpoints(93), [60, 70, 80, 90, 93, 100])
        self.assertEqual(hr.checkpoints(100), [60, 70, 80, 90, 100])
        self.assertEqual(hr.gate_ages(102), [80, 90, 102])
        self.assertEqual(hr.gate_ages(95), [80, 90, 100])
        self.assertEqual(hr.last_age(95), 100)

    def test_ages_already_passed_are_not_applicable(self):
        r = hr.report(75, 102)
        self.assertEqual(r["not_applicable"], [60, 70])
        self.assertEqual(r["applicable"], [80, 90, 102])


class FailFast(unittest.TestCase):
    def tearDown(self):
        setup_env(True)

    def test_without_the_package_the_check_fails_with_a_reason(self):
        setup_env(False)
        r = synth_check.check()
        self.assertFalse(r["ok"])
        self.assertIn("LPL_ANNUITY_SYNTH_PKG", r["why"])

    def test_the_old_gate_ages_without_the_package(self):
        setup_env(False)
        self.assertEqual(gate_ages.gate_ages({"valuation_date": "2026-11-07"}), [80, 90, 95])

    @unittest.skipUnless(HAVE, "needs the package")
    def test_with_the_package_the_check_passes_and_records_the_hashes(self):
        setup_env(True)
        r = synth_check.check()
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(r["package_sha256"]), 64)
        self.assertEqual(r["horizon_rule_sha256"], "5a48ed99a798714ae8221318939d3356542ff08fd9586468a5d912eb12ea6429")

    @unittest.skipUnless(HAVE and PERSONAS, "needs the package and a persona file")
    def test_gate_ages_follow_the_mortality_horizon(self):
        setup_env(True)
        d = json.loads(pathlib.Path(PERSONAS).read_text(encoding="utf-8"))
        d = d if isinstance(d, list) else list(d.values())
        p = d[0].get("persona", d[0])
        ages = gate_ages.gate_ages(p)
        self.assertEqual(ages[:2], [80, 90])
        self.assertGreaterEqual(ages[2], 100)


if __name__ == "__main__":
    unittest.main()
