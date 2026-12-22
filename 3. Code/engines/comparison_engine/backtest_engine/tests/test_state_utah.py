""" (21 Nov 2026, M-069): Utah is audited through the tax engine 's special rule (credits). New file; needs the tax engine  beside the back-test (skipped otherwise).
Hand figure: single, 100,000 of ordinary income, age 50, no Social Security: Utah tax 4.5 percent x 100,000 = 4,500; taxpayer credit 6 percent x the federal standard deduction less 1.3 percent x (100,000 - 18,213)
= 0 (the phase-out is larger than the credit), so the tax is 4,500."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import tax_v2, te  # noqa: E402

BL = te.taxmodel.Baseline
GOT = tax_v2.engine()[0]
try:
    from annual_tax.state_tax.special import special_rules  # noqa: F401
    HAVE = GOT is not None
except ImportError:
    HAVE = False


@unittest.skipIf(not HAVE, "tax engine V8 not beside the back-test")
class Utah(unittest.TestCase):
    def test_utah_is_audited_with_its_credits(self):
        r = tax_v2.household_tax(BL(fs="single", state="UT", age=50.0, ordinary=100000.0, ss=0.0, n65=0, ages=(50.0,)))
        self.assertEqual(r["state_status"], "ok")
        self.assertAlmostEqual(r["state"], 4500.0, places=2)

    def test_a_low_income_retiree_gets_the_credits(self):
        hi = tax_v2.household_tax(BL(fs="single", state="UT", age=76.0, ordinary=30000.0, ss=0.0, n65=1, ages=(76.0,)))
        self.assertEqual(hi["state_status"], "ok")
        self.assertLess(hi["state"], 0.045 * 30000.0 - 300.0)                       # the taxpayer credit and the retirement credit (born 1950)

    def test_alabama_stays_not_auditable(self):
        r = tax_v2.household_tax(BL(fs="single", state="AL", age=50.0, ordinary=100000.0, ss=0.0, n65=0, ages=(50.0,)))
        self.assertTrue(r["state_status"].startswith("not_auditable"))


if __name__ == "__main__":
    unittest.main()
