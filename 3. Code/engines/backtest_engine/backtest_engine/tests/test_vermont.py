""" (21 Nov 2026, M-068): the back-test's copy of the Social Security module has the Vermont worksheet (Schedule IN-112): a Vermont retiree's taxable Social Security is exempt in full below a federal AGI of 55,000 (single), partly up to 65,000 and not at all above. New file."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import state_social_security as sss  # noqa: E402


class VermontWorksheet(unittest.TestCase):
    def test_the_module_has_the_vermont_action(self):
        self.assertTrue(hasattr(sss, "vermont"))
        self.assertIn("VT", sss.WS_PARAMS)

    def test_the_decision_of_a_worksheet_vt_entry(self):
        from decimal import Decimal as D
        entry = {"action": "worksheet_vt", "full_below": {"single": "55000", "mfj": "70000"}, "zero_at": {"single": "65000", "mfj": "80000"}, "width": "10000"}
        self.assertEqual(sss.decide(entry, "single", D(20000), D(50000), (70,))[0], D(20000))
        self.assertEqual(sss.decide(entry, "single", D(20000), D(60000), (70,))[0], D(10000))
        self.assertEqual(sss.decide(entry, "single", D(20000), D(65000), (70,))[0], D(0))
        self.assertEqual(sss.decide(entry, "mfj", D(10000), D(75000), (70, 68))[0], D(5000))


if __name__ == "__main__":
    unittest.main()
