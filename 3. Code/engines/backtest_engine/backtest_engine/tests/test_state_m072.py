""" (23 Nov 2026, M-072): the persona's federal tax-exempt interest reaches the audit: the taxable part of the Social Security (provisional income) and Utah's credit phase-outs.  New file; needs the tax engine  or newer beside the back-test.
Hand figures: single, age 70, 15,000 of pension and 20,000 of benefits: provisional income 25,000 -> no benefit is taxed; with 10,000 of tax-exempt interest 35,000 -> 5,350 of the benefits are taxed
(0.85 x (35,000 - 34,000) + 4,500), so the federal AGI rises by 5,350."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import tax_v2, te  # noqa: E402

BL = te.taxmodel.Baseline
GOT = tax_v2.engine()[0]


@unittest.skipIf(GOT is None, "tax engine not beside the back-test")
class TaxExemptInterest(unittest.TestCase):
    def run_it(self, exempt, state="GA"):
        return tax_v2.household_tax(BL(fs="single", state=state, age=70.0, ordinary=15000.0, ss=20000.0, n65=1, ages=(70.0,), tax_exempt=exempt))

    def test_it_is_in_the_provisional_income(self):
        a, b = self.run_it(0.0), self.run_it(10000.0)
        self.assertEqual(a["status"], "ok")
        self.assertAlmostEqual(float(b["agi"]) - float(a["agi"]), 5350.0, places=2)

    def test_it_changes_the_household_cache_key(self):
        self.assertNotEqual(tax_v2._hkey(BL(fs="single", state="UT", age=70.0, tax_exempt=0.0)), tax_v2._hkey(BL(fs="single", state="UT", age=70.0, tax_exempt=500.0)))

    def test_utah_is_audited_with_it(self):
        a, b = self.run_it(0.0, "UT"), self.run_it(10000.0, "UT")
        self.assertEqual(a["state_status"], "ok")
        self.assertGreaterEqual(float(b["state"]), float(a["state"]))


if __name__ == "__main__":
    unittest.main()
