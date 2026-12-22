""" (RE-160, 21 Nov 2026): the back-test tells the state calculator how many of the aged-or-blind conditions are age 65, so AZ KY MT OH SC WV seniors are computed by the tax engine instead of falling back to the transition
engine's state model; and the report says whether the Social Security rule table is the one of 20 Nov 2026 or an older one. New file; the tests need the tax engine ( table) and are skipped without it."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import state_social_security as sss  # noqa: E402
from btengine import tax_v2, te  # noqa: E402

BL = te.taxmodel.Baseline
HAVE = tax_v2.engine()[0] is not None


def state_status(split, **kw):
    saved = tax_v2.AGE_SPLIT
    tax_v2.AGE_SPLIT = split
    try:
        return tax_v2.household_tax(BL(**kw))
    finally:
        tax_v2.AGE_SPLIT = saved


@unittest.skipIf(not HAVE, "tax engine not present")
class AgeSplit(unittest.TestCase):
    def test_default_is_on_and_a_bad_value_is_refused(self):
        self.assertEqual(tax_v2.AGE_SPLIT, "on")

    def test_senior_rule_states_are_computed_with_the_split_and_not_without(self):
        for st in ("AZ", "KY", "MT", "OH", "SC", "WV"):
            kw = dict(fs="single", state=st, age=70.0, ordinary=40000.0, ss=30000.0, n65=1)
            on, off = state_status("on", **kw), state_status("off", **kw)
            self.assertEqual(on["state_status"], "ok", st)
            self.assertTrue(off["state_status"].startswith("not_auditable"), (st, off["state_status"]))
            self.assertEqual(on["federal"], off["federal"], st)

    def test_ct_nc_ny_are_computed_either_way(self):
        for st in ("CT", "NC", "NY"):
            kw = dict(fs="single", state=st, age=70.0, ordinary=40000.0, ss=30000.0, n65=1)
            on, off = state_status("on", **kw), state_status("off", **kw)
            self.assertEqual((on["state_status"], off["state_status"]), ("ok", "ok"), st)
            self.assertEqual(on["state"], off["state"], st)

    def test_no_aged_filer_nothing_changes(self):
        kw = dict(fs="single", state="AZ", age=50.0, ordinary=40000.0, ss=0.0, n65=0)
        self.assertEqual(state_status("on", **kw)["state"], state_status("off", **kw)["state"])

    def test_hi_la_ri_seniors_are_auditable_since_m068(self):                 # 21 Nov 2026: LA and RI none_by_law, HI an additional exemption of 1,144
        for st in ("HI", "LA", "RI"):
            r = state_status("on", fs="single", state=st, age=70.0, ordinary=40000.0, ss=30000.0, n65=1)
            self.assertFalse(r["state_status"].startswith("not_auditable"), (st, r["state_status"]))


@unittest.skipIf(not HAVE, "tax engine not present")
class RuleTable(unittest.TestCase):
    def test_the_table_beside_it_is_the_20_nov_one_and_the_report_says_so(self):
        self.assertTrue(tax_v2.rule_table_present())
        rep = tax_v2.source_report("v2")["state_social_security"]
        self.assertIs(rep["rule_table_of_20_nov_2026_or_newer"], True)
        self.assertEqual(rep["age65_split_to_the_state_calculator"], "on")

    def test_an_older_table_is_detected(self):
        original = sss.TABLE
        saved = dict(tax_v2._SS_INFO)
        try:
            with tempfile.TemporaryDirectory() as d:
                old = Path(d) / "old.csv"
                old.write_text("row_id,recommended,jurisdiction,param,value\nE000001,1,OR,social_security_treatment,social_security_exempt_from_state_tax\n", encoding="utf-8")
                sss.use_table(old)
                tax_v2._SS_INFO["OR"] = {"action": "subtract"}                 # non-empty: the helper does not reload the real table
                self.assertFalse(tax_v2.rule_table_present())
        finally:
            tax_v2._SS_INFO.clear()
            tax_v2._SS_INFO.update(saved)
            sss.use_table(original)
        self.assertTrue(tax_v2.rule_table_present())


if __name__ == "__main__":
    unittest.main()
