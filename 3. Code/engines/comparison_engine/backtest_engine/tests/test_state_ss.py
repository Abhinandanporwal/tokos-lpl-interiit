""" (RE-161): the back-test's state tax subtracts the federally taxed Social Security only where the project's data says the state exempts it ( subtracted it in every state).
New file; no older test was edited.  The tests need the tax engine (v2) and its final tax table; without them they are skipped, like the other tax-provider tests."""
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import state_social_security as sss  # noqa: E402
from btengine import tax_v2, te  # noqa: E402

BL = te.taxmodel.Baseline
HAVE = tax_v2.engine()[0] is not None


def household(mode, **kw):
    """tax_v2.household_tax of a Baseline, in the given Social Security mode (data | always)"""
    saved = tax_v2.STATE_SS
    tax_v2.STATE_SS = mode
    try:
        return tax_v2.household_tax(BL(**kw))
    finally:
        tax_v2.STATE_SS = saved


@unittest.skipIf(not HAVE, "tax engine v2 not present")
class StateSocialSecurity(unittest.TestCase):
    def test_default_mode_is_the_data(self):
        self.assertEqual(tax_v2.STATE_SS, "data")

    def test_a_state_that_exempts_it_gives_the_same_tax_as_v2(self):
        kw = dict(fs="single", state="OR", age=70.0, ordinary=20000.0, ss=36000.0, n65=1)
        a, b = household("data", **kw), household("always", **kw)
        self.assertEqual(a["state_status"], "ok")
        self.assertEqual(a["state"], b["state"])
        self.assertEqual((a["state_ss_outcome"], b["state_ss_outcome"]), ("subtracted", "always"))
        self.assertEqual(a["federal"], b["federal"])                       # the federal figures are not touched

    def test_montana_taxes_it_as_the_federal_return_does(self):
        kw = dict(fs="single", state="MT", age=60.0, ordinary=30000.0, ss=24000.0, n65=0)
        a, b = household("data", **kw), household("always", **kw)
        self.assertEqual((a["state_status"], b["state_status"]), ("ok", "ok"))
        self.assertEqual(a["state_ss_outcome"], "taxed_as_federal")
        self.assertGreater(a["taxable_ss"], 0)
        self.assertGreater(a["state"], b["state"])                         #  took the federally taxed part out; Montana does not

    def test_new_mexico_limit(self):
        low = dict(fs="single", state="NM", age=60.0, ordinary=30000.0, ss=24000.0, n65=0)
        high = dict(fs="single", state="NM", age=60.0, ordinary=120000.0, ss=24000.0, n65=0)
        a, b = household("data", **low), household("always", **low)
        self.assertEqual((a["state_ss_outcome"], a["state"]), ("subtracted", b["state"]))
        self.assertLess(a["agi"], 100000.0)
        c, d = household("data", **high), household("always", **high)
        self.assertGreater(c["agi"], 100000.0)
        self.assertEqual(c["state_ss_outcome"], "agi_above_limit")
        self.assertGreater(c["state"], d["state"])                         # above the limit nothing is exempt

    def test_connecticut_worksheet_below_and_above_its_limit(self):                #  (21 Nov 2026): the Line 41 worksheet is modelled
        low = dict(fs="single", state="CT", age=60.0, ordinary=30000.0, ss=24000.0, n65=0)
        a, b = household("data", **low), household("always", **low)
        self.assertLess(a["agi"], 75000.0)
        self.assertEqual((a["state_ss_outcome"], a["state"]), ("subtracted", b["state"]))      # below 75,000 all of it is subtracted: equal to 
        high = dict(low, ordinary=120000.0)
        c, d = household("data", **high), household("always", **high)
        self.assertGreater(c["agi"], 75000.0)
        self.assertEqual(c["state_ss_outcome"], "partial")
        if c["state"] is not None and d["state"] is not None:
            self.assertGreater(c["state"], d["state"])                       # above it the worksheet leaves 25 percent of the benefits taxed

    def test_colorado_needs_every_filer_at_or_above_65(self):
        base = dict(state="CO", age=70.0, ordinary=20000.0, ss=36000.0)
        self.assertEqual(household("data", fs="single", n65=1, **base)["state_ss_outcome"], "subtracted")
        self.assertEqual(household("data", fs="mfj", n65=2, **base)["state_ss_outcome"], "subtracted")
        self.assertEqual(household("data", fs="mfj", n65=1, **base)["state_ss_outcome"], "age_condition_not_met")
        self.assertEqual(household("data", fs="single", n65=0, **base)["state_ss_outcome"], "age_condition_not_met")

    def test_the_report_says_what_was_done(self):
        tax_v2.reset_stats()
        household("data", fs="single", state="OR", age=70.0, ordinary=20000.0, ss=36000.0, n65=1)
        rep = tax_v2.source_report("v2")["state_social_security"]
        self.assertEqual(rep["mode"], "data")
        self.assertIn("OR/single", rep["calculations_by_state_and_outcome"])
        self.assertIn("subtracted", rep["calculations_by_state_and_outcome"]["OR/single"])

    def test_a_missing_table_is_never_read_as_no_rule(self):
        original = sss.TABLE
        try:
            with tempfile.TemporaryDirectory() as d:
                sss.use_table(Path(d) / "absent.csv")
                with self.assertRaises(FileNotFoundError):
                    sss.treatment("OR")
        finally:
            sss.use_table(original)

    def test_the_module_is_the_retirement_engines_module_when_that_is_next_to_it(self):
        other = ROOT.parent / "retirement_engine" / "retirement" / "state_social_security.py"
        if not other.exists():
            self.skipTest("the retirement engine is not next to the back-test")
        self.assertEqual((ROOT / "btengine" / "state_social_security.py").read_bytes(), other.read_bytes())


class PureDecision(unittest.TestCase):
    """no tax engine needed"""
    def test_a_bad_mode_is_refused(self):
        self.assertEqual(sss.decide({"action": "taxed_as_federal"}, "single", Decimal(1), Decimal(1), [65]), (Decimal(0), "taxed_as_federal"))
        with self.assertRaises(ValueError):
            sss.decide({"action": "something_new"}, "single", Decimal(1), Decimal(1), [65])


if __name__ == "__main__":
    unittest.main()
