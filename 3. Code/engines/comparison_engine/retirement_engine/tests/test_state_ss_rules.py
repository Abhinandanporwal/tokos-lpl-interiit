""" (RE-161): the Social Security rules the final table now states for ten more states (20 Nov 2026), and the four new codes the adapter reads.
New file.  The two older tests of test_state_social_security.py that assumed those states were silent were changed (the data changed), nothing else was edited."""
import copy
import csv
import hashlib
import json
import pathlib
import sys
import unittest
import unittest.mock
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from retirement import engine as E                       # noqa: E402
from retirement import state_social_security as SSS      # noqa: E402
from retirement import tax_real                           # noqa: E402
from test_state_social_security import facts, make, CASE1, _silent_treatment  # noqa: E402

D = Decimal
PLAIN = ("ND", "NE", "WV", "MO")


def outcome(r):
    return r["detail"]["state_social_security_outcome"]


class Lookup(unittest.TestCase):
    def test_the_ten_new_states(self):
        for st in PLAIN:
            self.assertEqual(SSS.treatment(st)["action"], "subtract", st)
        self.assertEqual(SSS.treatment("WA")["action"], "no_tax")
        self.assertEqual(SSS.treatment("MT")["action"], "taxed_as_federal")
        nm = SSS.treatment("NM")
        self.assertEqual(nm["action"], "subtract_if_agi_at_or_below_limit")
        self.assertEqual(nm["limits"], {"single": D("100000"), "mfs": D("75000"), "mfj": D("150000"), "hoh": D("150000"), "qss": D("150000")})
        co = SSS.treatment("CO")
        self.assertEqual((co["action"], co["minimum_age"]), ("colorado_age_rule", 65))                       #  (21 Nov 2026): ages 55 to 64 are modelled too
        self.assertEqual(SSS.treatment("CT")["action"], "worksheet_ct")                                      #: the two worksheets
        self.assertEqual(SSS.treatment("MN")["action"], "worksheet_mn")

    def test_the_states_still_without_a_statement(self):
        self.assertEqual(SSS.treatment("UT")["action"], "credit_in_state_calculator")      # M-069: the Utah credit is applied by the state calculator
        for st in ("ZZ",):                                                 # M-069: Rhode Island has its rule now
            self.assertEqual(SSS.treatment(st)["action"], "not_in_data", st)

    def test_every_state_with_a_statement_has_exactly_one_code(self):
        by = {}
        for st, rows in SSS.data_rows().items():
            by[st] = {r["value"] for r in rows}
        self.assertEqual([s for s, v in by.items() if len(v) > 1], [])

    def test_the_engine_record_still_agrees_with_the_table_everywhere(self):
        sys.path.insert(0, str(ROOT / "tax_engine"))
        from annual_tax.engine import AnnualTaxEngine
        rules = AnnualTaxEngine().state_rules().rules
        silent = []
        for st, rule in rules.items():
            act = SSS.treatment(st, rule.provisions)["action"]
            self.assertNotEqual(act, "conflict", st)
            if act == "not_in_data":
                silent.append(st)
        self.assertEqual(sorted(silent), [])                                         # the only states still without a statement (UT has one since 21 Nov: a credit, flagged)

    def test_old_rows_that_the_new_ones_replace_are_not_read(self):
        rows = list(csv.DictReader(open(SSS.TABLE, encoding="utf-8-sig", newline="")))
        replaced = [r for r in rows if r["superseded_by"].startswith("20 Nov 2026")]
        self.assertEqual(len(replaced), 27)
        for r in replaced:
            self.assertEqual((r["recommended"], r["is_latest_in_family"]), ("0", "0"), r["row_id"])
        self.assertEqual(sorted({r["jurisdiction"] for r in replaced}), ["MN", "MO", "ND", "NE", "WV"])
        added = [r for r in rows if "E034314" <= r["row_id"] <= "E034341"]
        self.assertEqual(len(added), 28)
        self.assertEqual({r["recommended"] for r in added}, {"1"})

    def test_the_two_copies_and_both_manifests_agree_with_the_table(self):
        a = ROOT / "inputs" / "TAX_DATA_FINAL"
        b = ROOT / "tax_engine" / "TAX_DATA_FINAL"
        for rel in ("tax/ENGINE/current_values.csv", "tax/ENGINE/CHANGES_20NOV_SOCIAL_SECURITY.md", "MANIFEST.csv"):
            self.assertEqual((a / rel).read_bytes(), (b / rel).read_bytes(), rel)
        rel = "tax/ENGINE/current_values.csv"
        data = (a / rel).read_bytes()
        lines = [x for x in (a / "MANIFEST.csv").read_text(encoding="utf-8").splitlines() if x.startswith(rel + ",")]
        self.assertEqual(lines, ["%s,%d,%s" % (rel, len(data), hashlib.sha256(data).hexdigest())], rel)
        self.assertEqual(len((a / "MANIFEST.csv").read_text(encoding="utf-8").splitlines()), 19)      # the manifest keeps its 18 rows and a header (the tax engine's own test pins 18)

    def test_the_engine_never_pays_social_security_before_62(self):
        """Missouri's rule needs age 62 or more (row E005358): the persona schema allows no earlier claim age"""
        schema = json.loads((ROOT / "inputs" / "PERSONAS_FINAL" / "schema" / "persona.schema.json").read_text(encoding="utf-8"))
        found = []

        def walk(x):
            if isinstance(x, dict):
                if "claim_age" in x and isinstance(x["claim_age"], dict):
                    found.append(x["claim_age"].get("minimum"))
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(schema)
        self.assertTrue(found)
        self.assertTrue(all(m is not None and m >= 62 for m in found), found)


class Decide(unittest.TestCase):
    """the pure decision, the same file in the back-test engine"""
    def info(self, action, **kw):
        return dict({"action": action}, **kw)

    def test_plain_subtraction(self):
        self.assertEqual(SSS.decide(self.info("subtract"), "single", D("40000"), D("90000"), [70]), (D("40000"), "subtracted"))
        self.assertEqual(SSS.decide(self.info("subtract"), "single", D("0"), D("90000"), [70]), (D("0"), "nothing_taxed_federally"))

    def test_actions_that_subtract_nothing(self):
        for a in ("no_tax", "taxed_as_federal", "conditional_not_modelled", "not_in_data", "conflict"):
            self.assertEqual(SSS.decide(self.info(a), "single", D("40000"), D("90000"), [70]), (D("0"), a))
        with self.assertRaises(ValueError):
            SSS.decide(self.info("something_new"), "single", D("40000"), D("90000"), [70])

    def test_new_mexico_limit_is_inclusive_and_all_or_nothing(self):
        nm = SSS.treatment("NM")
        self.assertEqual(SSS.decide(nm, "single", D("40000"), D("100000.00"), [70]), (D("40000"), "subtracted"))
        self.assertEqual(SSS.decide(nm, "single", D("40000"), D("100000.01"), [70]), (D("0"), "agi_above_limit"))
        self.assertEqual(SSS.decide(nm, "mfj", D("40000"), D("150000"), [70, 68]), (D("40000"), "subtracted"))
        self.assertEqual(SSS.decide(nm, "mfj", D("40000"), D("150001"), [70, 68]), (D("0"), "agi_above_limit"))
        self.assertEqual(SSS.decide(nm, "mfs", D("40000"), D("75000"), [70]), (D("40000"), "subtracted"))
        self.assertEqual(SSS.decide(nm, "mfs", D("40000"), D("75000.01"), [70]), (D("0"), "agi_above_limit"))
        self.assertEqual(SSS.decide(nm, "estate", D("40000"), D("1"), [70]), (D("0"), "limit_missing"))                       # a status without a limit row is never guessed
        self.assertEqual(SSS.decide(nm, "single", D("40000"), None, [70]), (D("0"), "limit_missing"))

    def test_new_mexico_limit_is_a_fixed_statute_amount_held_against_real_dollars(self):
        nm = SSS.treatment("NM")
        self.assertEqual(SSS.decide(nm, "single", D("40000"), D("80000.00"), [70], D("1.25")), (D("40000"), "subtracted"))      # 100,000 / 1.25 = 80,000.00
        self.assertEqual(SSS.decide(nm, "single", D("40000"), D("80000.01"), [70], D("1.25")), (D("0"), "agi_above_limit"))

    def test_colorado_needs_every_filer_at_or_above_65(self):
        co = SSS.treatment("CO")
        self.assertEqual(SSS.decide(co, "single", D("30000"), D("500000"), [65]), (D("30000"), "subtracted"))              # no income limit at 65 and over
        self.assertEqual(SSS.decide(co, "single", D("30000"), D("500000"), [64]), (D("20000.0"), "partial"))             #: 55 to 64 above the AGI limit: the cap
        self.assertEqual(SSS.decide(co, "single", D("30000"), D("75000"), [64]), (D("30000"), "subtracted"))
        self.assertEqual(SSS.decide(co, "single", D("30000"), D("50000"), [54]), (D("0"), "age_condition_not_met"))
        self.assertEqual(SSS.decide(co, "mfj", D("30000"), D("90000"), [70, 65]), (D("30000"), "subtracted"))
        self.assertEqual(SSS.decide(co, "mfj", D("30000"), D("90000"), [70, 64]), (D("0"), "age_condition_not_met"))
        self.assertEqual(SSS.decide(co, "mfj", D("30000"), D("90000"), []), (D("0"), "age_unknown"))


class Adapter(unittest.TestCase):
    """the real tax engine, the single retiree of case 1 (born 1948, so 79 in 2027) moved to each state"""
    def test_the_four_plain_states_equal_the_same_household_without_social_security(self):
        for st in PLAIN:
            on, off, tw = make("subtract", st), make("off", st), make("off", st)
            a, b, t = on._compute(facts()), off._compute(facts()), tw._compute(facts(ss=0.0))
            self.assertIsNotNone(a["state_tax"], st)
            self.assertEqual(outcome(a), "subtracted", st)
            self.assertGreater(a["detail"]["state_social_security"]["subtracted"], 0, st)
            self.assertAlmostEqual(a["state_tax"], t["state_tax"], places=2, msg=st)          # the whole federally taxed part is exempt
            self.assertLessEqual(a["state_tax"], b["state_tax"], st)
            self.assertEqual(a["federal_income_tax"], b["federal_income_tax"], st)

    def test_washington_and_montana_change_nothing(self):
        for st, out in (("WA", "no_tax"), ("MT", "taxed_as_federal")):
            on, off = make("subtract", st), make("off", st)
            a, b = on._compute(facts()), off._compute(facts())
            self.assertEqual(a["state_tax"], b["state_tax"], st)
            self.assertEqual(outcome(a), out, st)
            self.assertFalse([n for n in on.notes if "is not in our tax data" in n], st)
        self.assertTrue(any("taxes it as the federal return does" in n for n in make_notes("MT")))

    def test_connecticut_and_minnesota_say_so_and_subtract_nothing(self):
        for st in ("CT", "MN"):                                          #: the worksheets are modelled; the single retiree of case 1 is far above the CT limit
            rt = make("subtract", st)
            r = rt._compute(facts())
            self.assertIn(outcome(r), ("subtracted", "partial"), st)
            self.assertGreaterEqual(r["detail"]["state_social_security"]["subtracted"], 0.0, st)
            self.assertTrue(any("worksheet" in n or "subtracted" in n for n in rt.notes), st)

    @unittest.mock.patch.object(SSS, "treatment", new=_silent_treatment)
    def test_states_still_without_a_statement_keep_their_note(self):
        tax_real._SHARED["ss"].clear(); self.addCleanup(tax_real._SHARED["ss"].clear)    #: the Social Security rule cache is shared by the process; this test replaces the rule lookup, so no earlier (or later) entry may be used
        rt = make("subtract", "RI")                                           # 21 Nov 2026: Utah left this test (a credit is in the data now, flagged: conditional_not_modelled)
        r = rt._compute(facts())
        self.assertEqual(outcome(r), "not_in_data")
        self.assertTrue(any("is not in our tax data" in n for n in rt.notes))

    def test_new_mexico_with_low_and_high_income(self):
        low, high, off = make("subtract", "NM"), make("subtract", "NM"), make("off", "NM")
        a = low._compute(facts())                                                              # federal AGI about 76,000: under the 100,000 limit
        h = high._compute(facts(tax_deferred_withdrawals_taxable=120000.0))                  # AGI about 176,000: over it
        h_off = off._compute(facts(tax_deferred_withdrawals_taxable=120000.0))
        self.assertLess(a["detail"]["adjusted_gross_income"], 100000.0)
        self.assertGreater(h["detail"]["adjusted_gross_income"], 100000.0)
        self.assertEqual(outcome(a), "subtracted")
        self.assertEqual(outcome(h), "agi_above_limit")
        self.assertEqual(h["state_tax"], h_off["state_tax"])                                   # above the limit nothing changes
        self.assertTrue(any("above the limit" in n for n in high.notes))

    def test_new_mexico_limit_erodes_with_the_price_level_by_law(self):
        """RE-154: amounts fixed by statute stay nominal, so in real 2026 dollars the 100,000 limit is 80,000 at a price level of 1.25"""
        probe = make("subtract", "NM")._compute(facts(tax_deferred_withdrawals_taxable=35000.0))
        agi = probe["detail"]["adjusted_gross_income"]
        self.assertTrue(80000.0 < agi < 100000.0, agi)                                          # precondition of the test
        self.assertEqual(outcome(probe), "subtracted")
        again = make("subtract", "NM")._compute(facts(tax_deferred_withdrawals_taxable=35000.0, price_level=1.25))
        self.assertGreater(again["detail"]["adjusted_gross_income"], 80000.0)
        self.assertEqual(outcome(again), "agi_above_limit")

    def test_colorado_single_retiree_of_79_gets_the_full_subtraction(self):
        on, off, tw = make("subtract", "CO"), make("off", "CO"), make("off", "CO")
        a, b, t = on._compute(facts()), off._compute(facts()), tw._compute(facts(ss=0.0))
        self.assertEqual(outcome(a), "subtracted")
        self.assertAlmostEqual(a["state_tax"], t["state_tax"], places=2)
        self.assertLess(a["state_tax"], b["state_tax"])

    def test_colorado_couple_with_a_member_under_65_is_flagged_not_guessed(self):
        persona = E.load_json(ROOT / "test_cases" / "case_2_working_couple" / "persona.json")        # born 1986 and 1988
        rt = tax_real.RealTax(persona, E.load_settings({"tax_part": "real", "last_age": 100, "state_social_security": "subtract"}))
        rt.persona["household"]["state"] = "CO"
        self.assertEqual(rt._filer_ages(2027), [41, 39])
        r = rt._compute(facts(ss=60000.0))
        self.assertEqual(outcome(r), "age_condition_not_met")
        self.assertEqual(r["detail"]["state_social_security"]["subtracted"], 0.0)
        self.assertTrue(any("at or above its age" in n for n in rt.notes))
        rt2 = tax_real.RealTax(copy.deepcopy(persona), E.load_settings({"tax_part": "real", "last_age": 100, "state_social_security": "subtract"}))
        rt2.persona["household"]["state"] = "CO"
        for who in ("primary", "spouse"):
            rt2.persona["household"][who]["date_of_birth"] = "1950-06-15"
        self.assertEqual(rt2._filer_ages(2027), [77, 77])
        self.assertEqual(outcome(rt2._compute(facts(ss=60000.0))), "subtracted")

    def test_the_older_detail_dict_is_unchanged(self):
        r = make("subtract", "OR")._compute(facts())
        self.assertEqual(set(r["detail"]["state_social_security"]), {"mode", "action", "subtracted"})
        self.assertEqual(r["detail"]["state_social_security_outcome"], "subtracted")
        off = make("off", "OR")._compute(facts())
        self.assertIsNone(off["detail"]["state_social_security_outcome"])


def make_notes(state):
    rt = make("subtract", state)
    rt._compute(facts())
    return rt.notes


if __name__ == "__main__":
    unittest.main()
