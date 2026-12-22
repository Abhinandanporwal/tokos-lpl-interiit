"""D164 (21 Nov 2026, round M-069): the float port of the tax engine 's Alabama and Utah rules, Rhode Island's Social Security modification and the new retirement layers.
Hand figures are the same as the tax engine's tests/test_special_states_m069.py:
  Alabama single, AGI 100,000, federal tax 15,000: 100,000 - 15,000 - 2,500 (chart) - 1,500 = 81,000; tax 10 + 100 + 78,000 x 5% = 4,010
  Utah single, income 60,000, 20,000 taxable Social Security: 2,700 - 401.769 (taxpayer credit) - 750 (Social Security credit) = 1,548.231
  Vermont military 20,000 at AGI 150,000: share 0.50 -> 10,000;  Minnesota public pension 20,000 at AGI 90,000 with the statement: 2 steps -> 80 percent of 13,850 = 11,080"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import retirement_exclusion as RX  # noqa: E402
from transition import statetax  # noqa: E402

R = statetax.StateRules()
STATEMENT = ("service_without_social_security",)


def ex(state, fs, ages, streams, agi, **kw):
    return RX.retirement_exclusion(state, fs, ages, streams, agi, **kw)["amount"]


class Alabama(unittest.TestCase):
    CTX = {"fed_tax": 15000.0, "federal_deduction": 15750.0, "federal_agi": 100000.0, "ss_taxable": 0.0, "ages": [50], "military": 0.0, "tax_year": 2026}

    def test_single_with_the_federal_tax_deduction(self):
        t, flags = R.tax("AL", "single", 100000.0, special_ctx=self.CTX)
        self.assertAlmostEqual(t, 4010.0, places=6)
        self.assertTrue(any(f.startswith("state_al_standard_deduction_chart") for f in flags))

    def test_without_the_context_the_old_behaviour_stays(self):
        t, _ = R.tax("AL", "single", 100000.0)
        self.assertAlmostEqual(t, 10 + 100 + (100000.0 - 3000.0 - 1500.0 - 3000.0) * 0.05, places=6)

    def test_the_chart_and_the_dependent_bands(self):
        al = R.special["AL"]
        for fs, agi, want in (("single", 26000.0, 2975.0), ("mfj", 35000.0, 5175.0), ("mfs", 13000.0, 4162.0), ("hoh", 30000.0, 3985.0), ("single", 60000.0, 2500.0)):
            self.assertEqual(statetax._al_chart(al, fs, agi), want, (fs, agi))
        self.assertEqual([statetax._al_dependent(al, a) for a in (50000.0, 50001.0, 100001.0)], [1000.0, 500.0, 300.0])

    def test_a_missing_federal_tax_keeps_the_old_model(self):
        ctx = dict(self.CTX)
        ctx.pop("fed_tax")
        t, flags = R.tax("AL", "single", 100000.0, special_ctx=ctx)
        self.assertIsNone(t)


class Utah(unittest.TestCase):
    CTX = {"fed_tax": 0.0, "federal_deduction": 15750.0, "federal_agi": 60000.0, "ss_taxable": 20000.0, "ages": [70], "military": 0.0, "tax_year": 2026}

    def test_credits(self):
        t, flags = R.tax("UT", "single", 60000.0, special_ctx=self.CTX)
        self.assertAlmostEqual(t, 1548.231, places=6)
        self.assertTrue(any(f.startswith("state_ut_credits_tax_year_2025") for f in flags))

    def test_retirement_credit_and_exempt_filer(self):
        ctx = dict(self.CTX, ss_taxable=0.0, ages=[76], federal_agi=30000.0)
        t, _ = R.tax("UT", "single", 30000.0, special_ctx=ctx)
        self.assertAlmostEqual(t, 233.231, places=6)                           # 1,350 - 791.769 - 325
        t, flags = R.tax("UT", "single", 15750.0, special_ctx=dict(ctx, federal_agi=15750.0))
        self.assertEqual(t, 0.0)
        self.assertIn("state_ut_qualified_exempt_taxpayer", flags)

    def test_a_direct_call_still_returns_none(self):
        t, flags = R.tax("UT", "single", 100000.0)
        self.assertIsNone(t)


class RhodeIsland(unittest.TestCase):
    def test_social_security_modification(self):
        self.assertEqual(statetax.ss_subtraction("RI", "single", 20000.0, 100000.0, 1, 1, ages=[68]), (20000.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("RI", "single", 20000.0, 107000.0, 1, 1, ages=[68]), (0.0, "agi_above_limit"))
        self.assertEqual(statetax.ss_subtraction("RI", "single", 20000.0, 100000.0, 1, 1, ages=[66]), (0.0, "age_condition_not_met"))
        self.assertEqual(statetax.ss_subtraction("RI", "mfj", 30000.0, 120000.0, 2, 2, ages=[68, 60]), (15000.0, "partial"))
        self.assertEqual(statetax.ss_subtraction("RI", "single", 20000.0, 100000.0, 1, 1), (0.0, "age_unknown"))

    def test_pension_modification_excludes_iras(self):
        self.assertEqual(ex("RI", "single", [67], {"employer_plan": {"primary": 70000.0}}, 107000.0), 50000.0)
        self.assertEqual(ex("RI", "single", [67], {"ira": {"primary": 70000.0}}, 90000.0), 0.0)
        self.assertEqual(ex("RI", "qss", [67], {"private_pension": {"primary": 70000.0}}, 120000.0), 50000.0)


class VermontMinnesota(unittest.TestCase):
    def test_vermont_military(self):
        m = {"military_pension": {"primary": 20000.0}}
        self.assertEqual([ex("VT", "single", [66], m, a) for a in (125000.0, 150000.0, 174000.0, 175000.0)], [20000.0, 10000.0, 400.0, 0.0])

    def test_vermont_government_pension_needs_the_statement_and_is_the_alternative_to_social_security(self):
        g = {"government_pension": {"primary": 15000.0}}
        self.assertEqual(ex("VT", "single", [66], g, 60000.0), 0.0)
        self.assertEqual(ex("VT", "single", [66], g, 60000.0, statements=STATEMENT), 5000.0)
        self.assertEqual(ex("VT", "single", [66], g, 60000.0, ss_subtracted=3000.0, statements=STATEMENT), 2000.0)

    def test_minnesota_public_pension(self):
        g = {"government_pension": {"primary": 20000.0}}
        self.assertEqual(ex("MN", "single", [66], g, 90000.0), 0.0)
        self.assertAlmostEqual(ex("MN", "single", [66], g, 90000.0, statements=STATEMENT), 11080.0, places=6)
        self.assertAlmostEqual(ex("MN", "mfj", [66, 64], {"government_pension": {"primary": 40000.0}}, 120000.0, statements=STATEMENT), 13845.0, places=6)
        self.assertEqual(ex("MN", "single", [66], g, 105000.0, statements=STATEMENT), 0.0)


if __name__ == "__main__":
    unittest.main()
