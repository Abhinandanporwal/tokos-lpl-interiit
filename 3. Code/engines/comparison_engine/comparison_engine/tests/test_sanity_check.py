"""tools/sanity_check.py finds planted impossible numbers and passes a clean result."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sanity_check as S  # noqa: E402


def doc(**over):
    d = {"settings": {"last_age": 100}, "client": {"age": 60},
         "candidates": [{"label": "CI", "rt": {"status": "ok", "success_probability": 0.9, "terminal_wealth_median": 1e6}, "bt": {"status": "ok", "after_tax_cagr": 0.06}},
                        {"label": "PI", "rt": {"status": "ok", "success_probability": 0.92, "terminal_wealth_median": 1.1e6}, "bt": {"status": "ok", "after_tax_cagr": 0.065},
                         "gate": {"pass": True}, "moved_value": 50000.0}],
         "decision": {"selected": {"verdict": "keep", "per_pi": {"PI": {"rows": [{"crit": "wealth", "d": 1e4, "status": "same"}]}}}}}
    d.update(over)
    return d


class Sanity(unittest.TestCase):
    def test_clean_result_passes(self):
        e, w = S.check(doc())
        self.assertEqual((e, w), ([], []))

    def test_planted_errors_are_found(self):
        d = doc()
        d["candidates"][1]["rt"]["success_probability"] = 1.4
        d["candidates"][1]["rt"]["terminal_wealth_median"] = -5.0
        d["candidates"][0]["bt"]["after_tax_cagr"] = float("nan")
        e, _ = S.check(d)
        self.assertEqual(len(e), 3, e)

    def test_implausible_switch_and_low_end_age_warn(self):
        d = doc(settings={"last_age": 95})
        d["decision"]["selected"] = {"verdict": "switch", "winner": "PI", "per_pi": {"PI": {"rows": [{"crit": "wealth", "d": 1e9, "status": "better"}]}}}
        e, w = S.check(d)
        self.assertEqual(e, [])
        self.assertTrue(any("below 100" in x for x in w) and any("exceeds what" in x for x in w), w)


if __name__ == "__main__":
    unittest.main()
