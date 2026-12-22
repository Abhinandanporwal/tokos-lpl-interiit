"""26 USC 1(h): the tax on income with qualified dividends / long-term gains is the SMALLER of the worksheet tax (preferential rates) and the regular tax on ALL taxable income.
Found by the differential check against the team's annual tax engine (tools/audit_federal_vs_tax_engine.py): a thin band just above the 0% limit, where 15% on the preferential amount is more than the
ordinary rate. HAND-WORKED, 2026 married-joint (the numbers are the frozen reference/tax_params_2026.csv: standard deduction 32,200; 10% to 24,800; 12% to 100,800; 22% above; 0% gain limit 98,900)."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition.taxmodel import Baseline, Events, TaxParams, tax  # noqa: E402

TP = TaxParams()


class TheTaxIsTheSmallerOfTheTwo(unittest.TestCase):
    def test_thin_band_above_the_zero_percent_limit_is_taxed_as_ordinary_when_that_is_less(self):
        # wages 131,164.06 + 2,000 qualified dividends: AGI 133,164.06, taxable 100,964.06 (the dividends sit between 98,964 and 100,964, above the 0% limit 98,900)
        b = Baseline(fs="mfj", state="TX", age=45.0, ordinary=131164.06, pref=2000.0, nii=2000.0, deduction=TP.std["mfj"])
        t = tax(TP, b, Events())
        worksheet = 2480.0 + 0.12 * (98964.06 - 24800.0) + 0.15 * 2000.0                  # 10% x 24,800 + 12% x the rest of 98,964.06 + 15% x 2,000 = 11,679.69
        regular_on_all = 2480.0 + 0.12 * (100800.0 - 24800.0) + 0.22 * (100964.06 - 100800.0)       # 11,636.09: the smaller
        self.assertAlmostEqual(worksheet, 11679.69, places=2)
        self.assertAlmostEqual(regular_on_all, 11636.09, places=2)
        self.assertAlmostEqual(t["fed_ordinary"] + t["fed_preferential"], regular_on_all, places=2)

    def test_the_preferential_rates_still_apply_when_they_are_smaller(self):
        b = Baseline(fs="mfj", state="TX", age=45.0, ordinary=60000.0, pref=50000.0, nii=50000.0, deduction=TP.std["mfj"])
        t = tax(TP, b, Events())
        taxable = 110000.0 - 32200.0                                                      # 77,800: ordinary 27,800... the 50,000 of preferential income all sits below 98,900
        self.assertAlmostEqual(taxable, 77800.0, places=2)
        ord_ti = 77800.0 - 50000.0
        self.assertAlmostEqual(t["fed_ordinary"], 0.10 * min(ord_ti, 24800.0) + 0.12 * max(0.0, ord_ti - 24800.0), places=2)
        self.assertAlmostEqual(t["fed_preferential"], 0.0, places=2)                      # every preferential dollar is inside the 0% zone
        all_ordinary = 2480.0 + 0.12 * (77800.0 - 24800.0)
        self.assertLess(t["fed_ordinary"] + t["fed_preferential"], all_ordinary - 1000.0)  # far below the cap: the cap does not touch it

    def test_the_total_never_exceeds_the_regular_tax_on_all_taxable_income(self):
        for ordinary, pref in ((131164.06, 2000.0), (98000.0, 5000.0), (150000.0, 1000.0), (30000.0, 20000.0), (300000.0, 90000.0)):
            b = Baseline(fs="mfj", state="TX", age=45.0, ordinary=ordinary, pref=pref, nii=pref, deduction=TP.std["mfj"])
            t = tax(TP, b, Events())
            ti = ordinary + pref - TP.std["mfj"]
            self.assertLessEqual(t["fed_ordinary"] + t["fed_preferential"], TP.fed_ordinary(ti, "mfj") + 1e-6, (ordinary, pref))


if __name__ == "__main__":
    unittest.main()
