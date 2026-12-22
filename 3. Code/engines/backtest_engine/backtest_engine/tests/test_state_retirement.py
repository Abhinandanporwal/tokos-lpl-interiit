""" (21 Nov 2026): the state's exclusion of pension and retirement income in the back-test's state tax (typed streams of the baseline, tax engine  beside it) and the exact ages for the Social Security decision.
New file. The tests need the tax engine  and its final tax table; without them they are skipped."""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import tax_v2, te  # noqa: E402

BL = te.taxmodel.Baseline
GOT = tax_v2.engine()[0]
try:
    from annual_tax.state_tax import retirement_exclusion  # noqa: F401
    HAVE = GOT is not None
except ImportError:
    HAVE = False


def household(rx, **kw):
    saved = tax_v2.STATE_RX
    tax_v2.STATE_RX = rx
    try:
        return tax_v2.household_tax(BL(**kw))
    finally:
        tax_v2.STATE_RX = saved


@unittest.skipIf(not HAVE, "tax engine V6 not beside the back-test")
class Exclusion(unittest.TestCase):
    def test_illinois_excludes_the_pension_and_the_off_switch_gives_v4(self):
        kw = dict(fs="single", state="IL", age=70.0, ordinary=40000.0, ss=0.0, n65=1, ages=(70.0,), ret_streams={"private_pension": {"primary": 20000.0}})
        on, off = household("on", **kw), household("off", **kw)
        self.assertEqual((on["state_status"], off["state_status"]), ("ok", "ok"))
        self.assertAlmostEqual(off["state"] - on["state"], 20000.0 * 0.0495, places=2)          # 4.95 percent flat; the base stays positive
        self.assertAlmostEqual(on["state_retirement_exclusion"], 20000.0, places=2)
        self.assertEqual(on["federal"], off["federal"])                                         # federal tax not touched

    def test_no_streams_means_no_change(self):
        kw = dict(fs="single", state="IL", age=70.0, ordinary=40000.0, ss=0.0, n65=1, ages=(70.0,))
        self.assertEqual(household("on", **kw)["state"], household("off", **kw)["state"])

    def test_the_cache_key_holds_the_streams(self):
        a = tax_v2._hkey(BL(fs="single", state="IL", age=70.0, ordinary=1.0, ret_streams={"ira": {"primary": 5.0}}, ages=(70.0,)))
        b = tax_v2._hkey(BL(fs="single", state="IL", age=70.0, ordinary=1.0, ret_streams={"ira": {"primary": 6.0}}, ages=(70.0,)))
        self.assertNotEqual(a, b)

    def test_exact_ages_reach_the_colorado_rule(self):
        kw = dict(fs="single", state="CO", age=60.0, ordinary=30000.0, ss=24000.0, n65=0, ages=(60.0,))
        a = tax_v2.STATE_SS
        tax_v2.STATE_SS = "data"
        try:
            r = tax_v2.household_tax(BL(**kw))
        finally:
            tax_v2.STATE_SS = a
        self.assertEqual(r["state_ss_outcome"], "subtracted")                                   # 55 to 64 and an AGI under 75,000: all of it


if __name__ == "__main__":
    unittest.main()
