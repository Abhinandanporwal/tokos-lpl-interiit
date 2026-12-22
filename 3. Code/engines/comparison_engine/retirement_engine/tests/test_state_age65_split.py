""" (RE-160): the adapter tells the state calculator how many of the aged-or-blind conditions are age 65 and how many are blindness, so the state senior rules (AZ KY MT NM OH SC WV) apply.
New file; no older test was edited."""
import copy
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from retirement import engine as E                      # noqa: E402
from retirement import tax_real                          # noqa: E402
from test_state_social_security import facts, Spy        # noqa: E402

SENIOR_REFUSED_BEFORE = ("AZ", "KY", "MT", "OH", "SC", "WV")           # refused by the calculator for a household with a member aged 65 or more until  passes the split (the sweep of 20 Nov)
CASE1 = ROOT / "test_cases" / "case_1_single_retiree" / "persona.json"           # single, born about 1947: aged 65 or more in every projected year
CASE2 = ROOT / "test_cases" / "case_2_working_couple" / "persona.json"           # married joint, still working


def make(split="on", state=None, persona=None):
    persona = persona or E.load_json(CASE1)
    rt = tax_real.RealTax(persona, E.load_settings({"tax_part": "real", "last_age": 100, "state_age65_split": split}))
    if state is not None:
        rt.persona["household"]["state"] = state
    return rt


class Split(unittest.TestCase):
    def test_default_is_on_and_a_bad_value_is_refused(self):
        self.assertEqual(E.load_settings({})["state_age65_split"], "on")
        with self.assertRaises(ValueError):
            make(split="maybe")

    def test_the_split_adds_up_to_the_bridge_count(self):
        rt = make()
        for n, blind, expect in ((0, 0, (None, None)), (1, 0, (1, 0)), (2, 1, (1, 1))):
            hh = rt.persona["household"]
            hh["primary"]["is_blind"] = bool(blind)
            self.assertEqual(rt._age_blind_split(n), expect if n else (None, None))
        rt.age_split = "off"
        self.assertEqual(rt._age_blind_split(1), (None, None))

    def test_the_state_pipeline_receives_the_split(self):
        rt = make(state="AZ")
        seen = []
        orig = rt._state.calculate_state

        def spy(engine, group, filing, annual, attested=None, **kw):                    #: the adapter also passes light=... (tax_engine_10x)
            seen.append(dict(group))
            return orig(engine, group, filing, annual, attested, **kw)
        rt._state.calculate_state = spy
        rt._compute(facts())
        self.assertEqual((seen[0]["age65_count"], seen[0]["blind_count"], seen[0]["age65_or_blind_count"]), (1, 0, 1))

    def test_a_senior_in_a_senior_rule_state_is_no_longer_refused(self):
        for st in SENIOR_REFUSED_BEFORE:
            on, off = make("on", st), make("off", st)
            a, b = on._compute(facts()), off._compute(facts())
            self.assertIsNotNone(a["state_tax"], "%s: still refused with the split on" % st)
            self.assertIsNone(b["state_tax"], "%s: V5 behaviour (split off) changed" % st)
            self.assertEqual(a["federal_income_tax"], b["federal_income_tax"])                   # the federal tax is not touched

    def test_a_state_without_a_senior_rule_is_unchanged(self):
        for st in ("OR", "CA", "TX", "CT", "NY"):
            on, off = make("on", st), make("off", st)
            a, b = on._compute(facts()), off._compute(facts())
            self.assertEqual(a["state_tax"], b["state_tax"], st)

    def test_no_age_claim_nothing_changes(self):
        persona = E.load_json(CASE2)
        on, off = make("on", "AZ", copy.deepcopy(persona)), make("off", "AZ", copy.deepcopy(persona))
        a, b = on._compute(facts(2027, 0.0, wages=90000.0)), off._compute(facts(2027, 0.0, wages=90000.0))
        self.assertEqual(a["state_tax"], b["state_tax"])


if __name__ == "__main__":
    unittest.main()
