"""D165 (22 Nov 2026, round M-070): the float port of the tax engine 's Michigan rule and Alabama's self-employment add-back (same hand figures as the tax engine's tests/test_michigan_m070.py):
  Michigan single, AGI 100,000: (100,000 - 5,800) x 4.25% = 4,003.50;  married joint, 2 dependents, AGI 200,000: (200,000 - 23,200) x 4.25% = 7,514;  single blind: 3,859
  Alabama single, AGI 100,000, federal tax 15,000: 4,010 (tests/test_state_m069.py); with 5,000 added back: 4,260"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import retirement_exclusion as RX  # noqa: E402
from transition import statetax  # noqa: E402

R = statetax.StateRules()


def ctx(**kw):
    c = {"fed_tax": 15000.0, "federal_deduction": 15750.0, "federal_agi": 100000.0, "ss_taxable": 0.0, "ages": [50], "military": 0.0, "tax_year": 2026, "n_blind": 0, "se_deduction": 0.0}
    c.update(kw)
    return c


class Michigan(unittest.TestCase):
    def test_single_joint_blind(self):
        t, flags = R.tax("MI", "single", 100000.0, special_ctx=ctx())
        self.assertAlmostEqual(t, 4003.5, places=6)
        self.assertTrue(any(f.startswith("state_mi_no_standard_deduction") for f in flags))
        t, _ = R.tax("MI", "mfj", 200000.0, n_dependents=2, special_ctx=ctx())
        self.assertAlmostEqual(t, 7514.0, places=6)
        t, _ = R.tax("MI", "single", 100000.0, special_ctx=ctx(n_blind=1))
        self.assertAlmostEqual(t, 3859.0, places=6)

    def test_a_direct_call_still_returns_none(self):
        t, _ = R.tax("MI", "single", 100000.0)
        self.assertIsNone(t)

    def test_retirement_layers(self):
        ex = lambda *a, **k: RX.retirement_exclusion(*a, **k)["amount"]                # noqa: E731
        self.assertEqual(ex("MI", "single", [66], {"private_pension": {"primary": 80000.0}}, 90000.0), 65897.0)
        self.assertEqual(ex("MI", "mfj", [66, 64], {"ira": {"primary": 200000.0}}, 90000.0), 131794.0)
        self.assertEqual(ex("MI", "single", [66], {"military_pension": {"primary": 30000.0}}, 90000.0), 30000.0)
        # Worksheet 3.3 (Section D, applied to every birth year, 2026 phase-in 100 percent): public and private TOGETHER under one cap, reduced by the military amount
        self.assertEqual(ex("MI", "single", [66], {"private_pension": {"primary": 40000.0}, "military_pension": {"primary": 30000.0}}, 90000.0), 65897.0)
        self.assertEqual(ex("MI", "single", [66], {"private_pension": {"primary": 20000.0}, "military_pension": {"primary": 30000.0}, "government_pension": {"primary": 10000.0}}, 90000.0), 60000.0)
        self.assertEqual(ex("MI", "single", [66], {"government_pension": {"primary": 100000.0}}, 90000.0), 65897.0)
        self.assertEqual(ex("MI", "mfj", [66, 64], {"government_pension": {"primary": 90000.0}, "private_pension": {"primary": 90000.0}}, 90000.0), 131794.0)


class Alabama(unittest.TestCase):
    def test_the_self_employment_add_back(self):
        a, _ = R.tax("AL", "single", 100000.0, special_ctx=ctx())
        b, _ = R.tax("AL", "single", 100000.0, special_ctx=ctx(se_deduction=5000.0))
        self.assertAlmostEqual(a, 4010.0, places=6)
        self.assertAlmostEqual(b - a, 250.0, places=6)


if __name__ == "__main__":
    unittest.main()
