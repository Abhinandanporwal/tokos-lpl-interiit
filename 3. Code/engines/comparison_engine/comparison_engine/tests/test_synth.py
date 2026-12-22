""" (30 Nov 2026): the comparison engine's end age from the client's mortality horizon (the lead's rule of 29 Nov 2026) and the reported lifetime success. The decider is NOT changed.
Needs LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT for the tests marked so; the others prove that without them the end age is 100 (; it was 95 in)."""
import json
import os
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cmpengine import horizon_rule as hr, pipeline, synth_link  # noqa: E402

KEEP = {k: os.environ.get(k) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
HAVE = all(KEEP.values())
_BUNDLED = ROOT.parent / "retirement_engine" / "inputs" / "PERSONAS_FINAL" / "records" / "all_personas.json"      #: the records shipped in this bundle by default
PERSONAS = os.environ.get("LPL_ANNUITY_SYNTH_PERSONAS") or (str(_BUNDLED) if _BUNDLED.exists() else None)          # a JSON list of persona records (for example client_sets/CLIENTS_100_2026-11-16/all_personas.json)


def setup_env(on):
    for k, v in KEEP.items():
        if on and v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    synth_link.reset()


def persona():
    d = json.loads(pathlib.Path(PERSONAS).read_text(encoding="utf-8"))
    d = d if isinstance(d, list) else list(d.values())
    return d[0].get("persona", d[0])


class EndAge(unittest.TestCase):
    def tearDown(self):
        setup_env(True)

    def test_without_the_package_auto_is_100(self):
        setup_env(False)
        st = {"last_age": "auto"}
        self.assertIsNone(pipeline.resolve_end_age({"valuation_date": "2026-11-07"}, st))
        self.assertEqual(st["last_age"], 100)

    def test_a_number_is_kept(self):
        setup_env(False)
        st = {"last_age": 90}
        pipeline.resolve_end_age({}, st)
        self.assertEqual(st["last_age"], 90)

    @unittest.skipUnless(HAVE and PERSONAS, "needs the package and a persona file")
    def test_auto_is_the_later_of_100_and_the_mortality_horizon(self):
        setup_env(True)
        p = persona()
        st = {"last_age": "auto"}
        H = pipeline.resolve_end_age(p, st)
        self.assertTrue(90 <= H <= 105, H)
        self.assertEqual(st["last_age"], max(100, H))
        self.assertEqual(hr.gate_ages(H), [80, 90, max(100, H)])


if __name__ == "__main__":
    unittest.main()
