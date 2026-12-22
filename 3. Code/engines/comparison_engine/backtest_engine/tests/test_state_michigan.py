""" (22 Nov 2026, M-070): Michigan is audited through the tax engine 's special rule. New file; needs the tax engine  beside the back-test (skipped otherwise).
Hand figure: Michigan single: tax = 4.25 percent x (federal AGI - 5,800), no standard deduction."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import tax_v2, te  # noqa: E402

BL = te.taxmodel.Baseline
GOT = tax_v2.engine()[0]
try:
    from annual_tax.state_tax.special import michigan_allowance  # noqa: F401
    HAVE = GOT is not None
except ImportError:
    HAVE = False


@unittest.skipIf(not HAVE, "tax engine V9 not beside the back-test")
class Michigan(unittest.TestCase):
    def test_michigan_is_audited(self):
        r = tax_v2.household_tax(BL(fs="single", state="MI", age=50.0, ordinary=100000.0, ss=0.0, n65=0, ages=(50.0,)))
        self.assertEqual(r["state_status"], "ok")
        self.assertAlmostEqual(r["state"], (r["agi"] - 5800.0) * 0.0425, places=2)

    def test_joint_with_dependents(self):
        r = tax_v2.household_tax(BL(fs="mfj", state="MI", age=50.0, ordinary=200000.0, ss=0.0, n65=0, ages=(50.0, 48.0), dependents=2))
        self.assertEqual(r["state_status"], "ok")
        self.assertAlmostEqual(r["state"], (r["agi"] - 4 * 5800.0) * 0.0425, places=2)


if __name__ == "__main__":
    unittest.main()
