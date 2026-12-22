"""D168 (23 Nov 2026, round M-072): the Vermont / Minnesota pension statement PER STREAM in the float port.
A government pension that the client flags (persona 0.14.0 `covered_by_social_security` false) is its own stream `government_pension:service_without_social_security`; a layer that needs the statement reads
only such streams.  Hand figures: Minnesota, single, age 70, federal AGI 60,000: the public-pension subtraction is the lesser of the income and 13,850; Vermont, single, AGI 50,000: the lesser of the income and 10,000."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

from transition import retirement_exclusion as RX  # noqa: E402
from transition.taxmodel import Events, TaxParams, baseline_from_persona, tax  # noqa: E402
from test_state_m071 import persona, pension, interest_income  # noqa: E402

TP = TaxParams()
TAG = "service_without_social_security"
GOV, GOV_T = "government_pension", "government_pension:" + TAG


def run(state, fs, ages, streams, agi, **kw):
    return RX.retirement_exclusion(state, fs, ages, streams, agi, **kw)


def layer(out, lid):
    return dict(out["layers"])[lid]


class HandFigures(unittest.TestCase):
    def test_minnesota_only_the_flagged_pension_counts(self):
        out = run("MN", "single", [70], {GOV: {"primary": 30000.0}, GOV_T: {"primary": 10000.0}}, 60000.0)
        self.assertEqual(layer(out, "mn_public"), 10000.0)                                    # M-071 (statement for the whole household): min(40,000, 13,850) = 13,850

    def test_vermont(self):
        self.assertEqual(run("VT", "single", [70], {GOV: {"primary": 12000.0}, GOV_T: {"primary": 4000.0}}, 50000.0)["amount"], 4000.0)

    def test_nothing_flagged_nothing_excluded_and_the_flag_is_kept(self):
        out = run("MN", "single", [70], {GOV: {"primary": 30000.0}}, 60000.0)
        self.assertEqual(out["amount"], 0.0)
        self.assertIn("retirement_layer_needs_client_statement", out["assumptions"])

    def test_the_statement_for_the_whole_return_still_works(self):
        self.assertEqual(layer(run("MN", "single", [70], {GOV: {"primary": 30000.0}}, 60000.0, statements=(TAG,)), "mn_public"), 13850.0)


class ToTheCentAgainstM071(unittest.TestCase):
    KINDS = ("private_pension", "ira", "military_pension")

    def households(self):
        for fs, ages in (("single", [70]), ("mfj", [70, 66]), ("single", [58])):
            for agi in (20000.0, 60000.0, 90000.0, 140000.0, 400000.0):
                owners = ["primary"] if len(ages) == 1 else ["primary", "spouse"]
                yield fs, ages, agi, {k: {o: 9000.0 for o in owners} for k in self.KINDS}, {o: 14000.0 for o in owners}

    def test_every_state_all_flagged_equals_the_statement_for_the_return(self):
        for state in sorted(RX.rules()):
            for fs, ages, agi, base, gov in self.households():
                a = run(state, fs, ages, dict(base, **{GOV_T: gov}), agi)
                b = run(state, fs, ages, dict(base, **{GOV: gov}), agi, statements=(TAG,))
                self.assertEqual((a["amount"], a["layers"]), (b["amount"], b["layers"]), (state, fs, agi))

    def test_every_state_nothing_flagged_equals_no_statement(self):
        for state in sorted(RX.rules()):
            for fs, ages, agi, base, gov in self.households():
                a = run(state, fs, ages, dict(base, **{GOV: gov}), agi)
                b = run(state, fs, ages, dict(base, **{GOV: gov}), agi, statements=())
                self.assertEqual((a["amount"], a["layers"], a["assumptions"]), (b["amount"], b["layers"], b["assumptions"]), (state, fs, agi))

    def test_a_mixed_household_is_between_the_two(self):
        for state in ("VT", "MN"):
            for fs, ages, agi, base, gov in self.households():
                none = run(state, fs, ages, dict(base, **{GOV: gov}), agi)["amount"]
                allf = run(state, fs, ages, dict(base, **{GOV_T: gov}), agi)["amount"]
                half = {o: v / 2 for o, v in gov.items()}
                mixed = run(state, fs, ages, dict(base, **{GOV: half, GOV_T: half}), agi)["amount"]
                self.assertTrue(none - 1e-9 <= mixed <= allf + 1e-9, (state, fs, agi, none, mixed, allf))


class FromThePersona(unittest.TestCase):
    def two(self, covered_first, covered_second, state="MN"):
        p = persona(state, 0.0, 0.0, pension=pension(covered_first, 12000.0, state), other=[pension(covered_second, 12000.0, state), interest_income(60000.0, state)])        # 12,000 each + 60,000 of interest: AGI 84,000, under the Minnesota start
        return baseline_from_persona(TP, p)

    def test_the_baseline_tags_only_the_flagged_stream(self):
        b = self.two(False, True)
        self.assertEqual(b.ret_streams[GOV_T], {"primary": 12000.0})
        self.assertEqual(b.ret_streams[GOV], {"primary": 12000.0})
        self.assertEqual(b.statements, ())

    def test_one_of_two_flagged_lies_between_none_and_both(self):
        s = {c: tax(TP, self.two(*c), Events())["state"] for c in ((True, True), (False, True), (False, False))}
        self.assertGreater(s[(True, True)], s[(False, True)])
        self.assertGreater(s[(False, True)], s[(False, False)])


class TheFileIsTheTaxEnginesWhenItIsNextToThisOne(unittest.TestCase):
    def test_the_decimal_and_the_float_agree_on_mixed_households(self):
        tax_dir = os.path.join(HERE, "..", "..", "..", "tax_engine")
        if not os.path.isdir(os.path.join(tax_dir, "annual_tax")):
            self.skipTest("the annual tax engine copy is not next to this engine")
        sys.path.insert(0, tax_dir)
        from annual_tax.state_tax import retirement_exclusion as D
        n = 0
        for state in ("VT", "MN", "GA", "NY", "PA"):
            for fs, ages in (("single", [70]), ("mfj", [70, 66])):
                owners = ["primary"] if len(ages) == 1 else ["primary", "spouse"]
                for agi in (30000.0, 60000.0, 100000.0):
                    gov = {o: 7000.0 for o in owners}
                    s = {"private_pension": {o: 5000.0 for o in owners}, GOV: gov, GOV_T: {o: 9000.0 for o in owners}}
                    a = run(state, fs, ages, s, agi)["amount"]
                    d = D.retirement_exclusion(state, fs, [{"age": x} for x in ages], {k: {o: str(v) for o, v in by.items()} for k, by in s.items()}, agi)["amount"]
                    self.assertAlmostEqual(a, float(d), places=2, msg=(state, fs, agi))
                    n += 1
        self.assertEqual(n, 30)


if __name__ == "__main__":
    unittest.main()
