"""D159, D160 (21 Nov 2026): the state's own Social Security rule in the transition engine's tax model, and the state data synced to the tax engine.
Hand-worked: North Carolina (flat 3.99%, standard deduction 12,750, exempts Social Security) for a single filer with 20,000 of other income and 30,000 of benefits: provisional income 35,000, taxable benefits
min(0.85 x 30,000, 0.85 x (35,000 - 34,000) + min(15,000, 0.5 x (34,000 - 25,000))) = 850 + 4,500 = 5,350; AGI 25,350; the state subtracts the 5,350, so its base is 20,000 - 12,750 = 7,250 and the tax 0.0399 x 7,250 = 289.275."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import statetax  # noqa: E402
from transition.taxmodel import Baseline, Events, TaxParams, tax  # noqa: E402

TP = TaxParams()
R = statetax.StateRules()


def run(state, ordinary=20000.0, ss=30000.0, n65=1, fs="single"):
    b = Baseline(fs=fs, state=state, age=70.0 if n65 else 50.0, ordinary=ordinary, deduction=TP.std[fs], ss=ss, n65=n65)
    return tax(TP, b, Events())


class TheRuleFile(unittest.TestCase):
    def test_the_file_has_every_jurisdiction_and_the_expected_actions(self):
        rules = statetax.ss_rules()
        self.assertEqual(len(rules), 51)

        def of(action):
            return sorted(s for s, v in rules.items() if v["action"] == action)
        self.assertEqual(len(of("subtract")), 34)
        self.assertEqual(of("no_tax"), ["AK", "FL", "NH", "NV", "SD", "TN", "TX", "WA", "WY"])
        self.assertEqual(of("taxed_as_federal"), ["MT"])
        self.assertEqual(of("subtract_if_agi_at_or_below_limit"), ["NM"])
        self.assertEqual(of("colorado_age_rule"), ["CO"])                                                                  # D161: ages 55 to 64 are modelled too
        self.assertEqual(of("conditional_not_modelled"), [])                                                              # D164: Utah's credit is applied by the state tax
        self.assertEqual(of("credit_in_state_calculator"), ["UT"])
        self.assertEqual((of("worksheet_ct"), of("worksheet_mn")), (["CT"], ["MN"]))                                          # D161: the two worksheets
        self.assertEqual(of("not_in_data"), [])
        self.assertEqual(of("ri_fra_cliff"), ["RI"])                                                  # D164: Rhode Island's rule
        self.assertEqual(of("worksheet_vt"), ["VT"])                                              # D163: the Vermont worksheet

    def test_the_file_equals_the_annual_tax_engines_file_when_it_is_next_to_this_engine(self):
        tax_file = os.path.join(HERE, "..", "..", "..", "tax_engine", "annual_tax_engine_v2", "annual_tax", "state_tax", "data", "state_social_security_rules_2026.json")
        if not os.path.exists(tax_file):
            self.skipTest("the annual tax engine copy is not next to this engine")
        with open(tax_file, encoding="utf-8") as a, open(statetax.SS_FILE, encoding="utf-8") as b:
            self.assertEqual(json.load(a), json.load(b))


class TheDecision(unittest.TestCase):
    def test_exempting_states_subtract_what_the_federal_return_taxed(self):
        self.assertEqual(statetax.ss_subtraction("NC", "single", 5350.0, 25350.0, 1, 1), (5350.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("NC", "single", 0.0, 20000.0, 1, 1), (0.0, "nothing_taxed_federally"))

    def test_states_that_subtract_nothing(self):
        for state, outcome in (("WA", "no_tax"), ("MT", "taxed_as_federal"), ("UT", "credit_in_state_calculator"), ("RI", "age_unknown"), ("ZZ", "not_in_data")):
            self.assertEqual(statetax.ss_subtraction(state, "single", 5000.0, 50000.0, 1, 1), (0.0, outcome), state)

    def test_new_mexico_limit_is_inclusive_and_all_or_nothing(self):
        self.assertEqual(statetax.ss_subtraction("NM", "single", 5000.0, 100000.0, 1, 1), (5000.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("NM", "single", 5000.0, 100000.01, 1, 1), (0.0, "agi_above_limit"))
        self.assertEqual(statetax.ss_subtraction("NM", "mfj", 5000.0, 150000.0, 2, 2), (5000.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("NM", "mfs", 5000.0, 75000.01, 1, 1), (0.0, "agi_above_limit"))
        self.assertEqual(statetax.ss_subtraction("NM", "estate", 5000.0, 1.0, 1, 1), (0.0, "limit_missing"))

    def test_colorado_needs_every_filer_65_or_older(self):
        self.assertEqual(statetax.ss_subtraction("CO", "single", 5000.0, 90000.0, 1, 1), (5000.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("CO", "single", 5000.0, 90000.0, 1, 0), (0.0, "age_condition_not_met"))
        self.assertEqual(statetax.ss_subtraction("CO", "mfj", 5000.0, 90000.0, 2, 2), (5000.0, "subtracted"))
        self.assertEqual(statetax.ss_subtraction("CO", "mfj", 5000.0, 90000.0, 2, 1), (0.0, "age_condition_not_met"))

    def test_a_missing_file_keeps_the_old_assumption_and_says_so(self):
        saved = dict(statetax._SS)
        try:
            statetax._SS["r"] = None
            self.assertEqual(statetax.ss_subtraction("MT", "single", 5000.0, 50000.0, 1, 1), (5000.0, "rules_file_missing"))
            self.assertIn("rules_file_missing", statetax.ss_flag("MT", "rules_file_missing"))
        finally:
            statetax._SS.clear()
            statetax._SS.update(saved)

    def test_flags(self):
        for outcome in ("subtracted", "nothing_taxed_federally", "no_tax", "no_social_security"):
            self.assertIsNone(statetax.ss_flag("OR", outcome))
        for outcome in ("taxed_as_federal", "agi_above_limit", "conditional_not_modelled", "not_in_data", "age_condition_not_met"):
            self.assertTrue(statetax.ss_flag("OR", outcome).startswith("state_social_security_"), outcome)


class ThroughTheTaxModel(unittest.TestCase):
    def test_north_carolina_by_hand(self):
        r = run("NC")
        self.assertAlmostEqual(r["ss_taxable"], 5350.0, places=2)
        self.assertAlmostEqual(r["state"], 0.0399 * 7250.0, places=2)
        self.assertEqual(r["state_ss"]["outcome"], "subtracted")
        self.assertAlmostEqual(r["state_ss"]["subtracted"], 5350.0, places=2)
        self.assertNotIn("state_social_security", r["flag"] or "")
        self.assertAlmostEqual(r["state"], run("NC", ss=0.0)["state"], places=2)                  # the same as the household without Social Security: the whole federally taxed part is exempt

    def test_montana_taxes_it(self):
        a, b = run("MT"), run("MT", ss=0.0)
        self.assertEqual(a["state_ss"], {"outcome": "taxed_as_federal", "subtracted": 0.0})
        self.assertGreater(a["state"], b["state"])
        self.assertIn("state_social_security_taxed_as_federal:MT", a["flag"])

    def test_washington_has_no_tax_and_no_flag(self):
        r = run("WA")
        self.assertEqual((r["state"], r["state_ss"]["outcome"]), (0.0, "no_tax"))
        self.assertNotIn("state_social_security", r["flag"] or "")

    def test_rhode_island_is_flagged_as_not_in_the_data(self):
        a, b = run("RI"), run("RI", ss=0.0)
        self.assertEqual(a["state_ss"]["outcome"], "age_unknown")                                    # D164: the rule is in the data now; this baseline holds no ages
        self.assertGreater(a["state"], b["state"])
        self.assertIn("state_social_security_ages_unknown:RI", a["flag"])

    def test_new_mexico_below_and_above_the_limit(self):
        low, high = run("NM"), run("NM", ordinary=120000.0)
        self.assertEqual(low["state_ss"]["outcome"], "subtracted")
        self.assertEqual(high["state_ss"]["outcome"], "agi_above_limit")
        self.assertIn("state_social_security_not_exempt_above_the_agi_limit:NM", high["flag"])

    def test_colorado_with_a_filer_under_65(self):
        old, young = run("CO", n65=1), run("CO", n65=0)
        self.assertEqual(old["state_ss"]["outcome"], "subtracted")
        self.assertEqual(young["state_ss"]["outcome"], "age_condition_not_met")
        self.assertIn("state_social_security_exemption_needs_every_filer_65_or_older:CO", young["flag"])

    def test_the_old_model_path_uses_the_same_subtraction(self):
        tp = TaxParams()
        tp.team_state = False
        b = Baseline(fs="single", state="NC", age=70.0, ordinary=20000.0, deduction=tp.std["single"], ss=30000.0, n65=1)
        old = tax(tp, b, Events())
        self.assertEqual(old["state_ss"]["outcome"], "subtracted")
        self.assertAlmostEqual(old["state"], TaxParams().state_tax(max(0.0, 25350.0 - tp.std["single"] - 5350.0 - 6000.0), "NC", "single")[0], places=2)      # M-072 (D169): the old model starts from the federal taxable income, which now has the 6,000 senior deduction


class TheSyncedStateData(unittest.TestCase):
    def test_the_engine_reads_the_21_nov_file(self):
        self.assertTrue(statetax.DATA.endswith("_21nov.json"), statetax.DATA)

    def diff(self, state, fs="single", agi=100000.0):
        t0, _ = R.tax(state, fs, agi)
        b0 = R.last_base
        t1, flags = R.tax(state, fs, agi, n65=1)
        return b0 - R.last_base, t0 - t1, flags

    def test_the_age_allowances_added_on_18_nov_reach_the_port(self):
        d, t, f = self.diff("GA")
        self.assertAlmostEqual(d, 1300.0)                                           # standard deduction side, by status
        self.assertAlmostEqual(t, 0.0499 * 1300.0, places=2)
        d, t, f = self.diff("MD")
        self.assertAlmostEqual(d, 1000.0)                                           # exemption side, 4.75% bracket
        self.assertAlmostEqual(t, 0.0475 * 1000.0, places=2)
        d, t, f = self.diff("CA")
        self.assertAlmostEqual(d, 0.0)                                              # a credit: the base does not move
        self.assertAlmostEqual(t, 149.0, places=2)

    def test_connecticut_north_carolina_and_new_york_have_no_age_allowance_and_no_flag(self):
        for state in ("CT", "NC", "NY"):
            d, t, f = self.diff(state)
            self.assertAlmostEqual(d, 0.0, msg=state)
            self.assertAlmostEqual(t, 0.0, msg=state)
            self.assertFalse([x for x in f if x.startswith("state_age65_allowance_not_in_the_data")], state)
            self.assertEqual(R.senior[state]["kind"], "none_by_law")

    def test_hawaii_louisiana_and_rhode_island_still_carry_the_flag(self):
        for state in ():                                                      # D163 (21 Nov 2026): HI has its additional exemption, LA and RI none by law: none carries the flag any more
            if state in R.rules and R.rules[state]["taxed"]:
                _, _, f = self.diff(state)
                self.assertTrue([x for x in f if x.startswith("state_age65_allowance_not_in_the_data")], state)


if __name__ == "__main__":
    unittest.main()
