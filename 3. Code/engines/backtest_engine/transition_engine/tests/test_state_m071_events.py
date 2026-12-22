"""D166 part 2 (22 Nov 2026, round M-071): the TYPE and the OWNER of the income that the transition creates, for a state's exclusion of retirement income.
  * the RMD and the pre-tax distribution that pays the tax are `ira` income (the tax engine's rules file: taxable distributions of IRAs and defined-contribution plans);
  * the taxable part of a Roth conversion is its OWN kind `roth_conversion` (only Illinois, Mississippi and Pennsylvania name it): a state that excludes IRA distributions is not assumed to exclude conversions;
  * the RMD and the conversion know whose account it is; the funding distribution does not ('unassigned'): it is excluded only when EVERY filer qualifies for the layer.
Hand figures: Georgia, married joint, ages 70 and 58: the exclusion is 65,000 a person from age 65 (62 to 64: 35,000): only the 70-year-old qualifies."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_moves import TABLES, persona_tx, taxable_acct  # noqa: E402
from transition import gateway as G  # noqa: E402
from transition import retirement_exclusion as RX  # noqa: E402
from transition.engine import prepare  # noqa: E402
from transition.taxmodel import Events, TaxParams, baseline_from_persona, tax  # noqa: E402

CI = {"valuation_date": "2026-11-07", "persona_id": "X", "total_value": 1000000.0}
TP = TaxParams()


def couple(state="GA", a=70, b=58):
    prof = {"state": state, "filing_status": "married_joint", "age": a, "earned_income": 0.0, "spouse": {"age": b, "earned_income": 0.0}}
    p, probs = G.profile_persona(prof, CI)
    assert not probs, probs
    return baseline_from_persona(TP, p)


class OwnerOfTheEventIncome(unittest.TestCase):
    def excluded(self, base, kinds):
        return tax(TP, base, Events(ordinary=20000.0, ret_kinds=kinds))["state_retirement"]["excluded"]

    def test_only_the_person_who_qualifies_by_age_gets_the_exclusion(self):
        b = couple("GA", 70, 58)
        self.assertEqual(self.excluded(b, {"ira": {"primary": 20000.0}}), 20000.0)
        self.assertEqual(self.excluded(b, {"ira": {"spouse": 20000.0}}), 0.0)

    def test_an_unassigned_amount_is_excluded_only_when_every_filer_qualifies(self):
        self.assertEqual(self.excluded(couple("GA", 70, 58), {"ira": 20000.0}), 0.0)
        self.assertEqual(self.excluded(couple("GA", 70, 68), {"ira": 20000.0}), 20000.0)
        r = tax(TP, couple("GA", 70, 58), Events(ordinary=20000.0, ret_kinds={"ira": 20000.0}))
        self.assertIn("retirement_event_owner_unknown_not_excluded", r["flag"] or "")

    def test_an_unassigned_amount_does_not_use_up_the_cap_of_a_stream_with_an_owner(self):
        b = couple("GA", 70, 68)
        b.ret_streams = {"private_pension": {"primary": 50000.0}}
        # cap 65,000 each = 130,000 for two qualifying filers: 50,000 of pension (primary) + 20,000 unassigned are all excluded
        self.assertEqual(self.excluded(b, {"ira": 20000.0}), 70000.0)

    def test_a_named_owner_over_the_cap_does_not_take_the_other_persons_cap_through_an_unassigned_amount(self):
        """advisor review of 22 Nov: Georgia, 70 and 68, cap 65,000 a person.  A pension of 100,000 of the primary alone is excluded up to 65,000.  One dollar of unassigned income must add ONE dollar
        (it may be the spouse's, who has room), not 35,000: the first build pooled the named and the unassigned amounts under 130,000"""
        b = couple("GA", 70, 68)
        b.ret_streams = {"private_pension": {"primary": 100000.0}}
        self.assertEqual(self.excluded(b, {}), 65000.0)
        self.assertEqual(self.excluded(b, {"ira": 1.0}), 65001.0)
        self.assertEqual(self.excluded(b, {"ira": 40000.0}), 105000.0)
        self.assertEqual(self.excluded(b, {"ira": 90000.0}), 130000.0)                       # both caps are full: nothing more

    def test_two_full_named_owners_leave_no_room_for_an_unassigned_amount(self):
        b = couple("GA", 70, 68)
        b.ret_streams = {"private_pension": {"primary": 65000.0, "spouse": 65000.0}}
        self.assertEqual(self.excluded(b, {"ira": 10000.0}), 130000.0)

    def test_without_an_unassigned_amount_nothing_changes(self):
        b = couple("GA", 70, 68)
        b.ret_streams = {"private_pension": {"primary": 100000.0}, "ira": {"household": 20000.0}}
        self.assertEqual(self.excluded(b, {}), 120000.0)                                      # the household amounts of the persona keep their pooled treatment (M-070 behaviour)

    def test_the_function_adds_without_changing_its_input(self):
        base = {"ira": {"primary": 1000.0}}
        out = RX.add_kinds(base, {"ira": {"primary": 500.0, "spouse": 7.0}, "roth_conversion": 9.0})
        self.assertEqual(out, {"ira": {"primary": 1500.0, "spouse": 7.0}, "roth_conversion": {"unassigned": 9.0}})
        self.assertEqual(base, {"ira": {"primary": 1000.0}})


class KindOfTheEventIncome(unittest.TestCase):
    def test_a_conversion_is_excluded_only_where_the_rules_name_it(self):
        ga, il = couple("GA", 70, 70), couple("IL", 70, 70)
        conv = {"roth_conversion": {"primary": 20000.0}}
        self.assertEqual(tax(TP, ga, Events(ordinary=20000.0, ret_kinds=conv))["state_retirement"]["excluded"], 0.0)        # Georgia names IRA distributions, not conversions
        self.assertEqual(tax(TP, il, Events(ordinary=20000.0, ret_kinds=conv))["state_retirement"]["excluded"], 20000.0)    # Illinois names the conversion
        self.assertEqual(tax(TP, ga, Events(ordinary=20000.0, ret_kinds={"ira": {"primary": 20000.0}}))["state_retirement"]["excluded"], 20000.0)


class MovesCarryTheOwner(unittest.TestCase):
    def conversion(self, state):
        p = persona_tx(earned=120000.0)
        p["household"]["state"] = state
        h = gen.mk_holding("R1H1", "VTI", 100000.0, [gen.mk_lot("R1L1", 100000.0, None, None, "not_applicable", "other")])
        ira = gen.mk_account("R1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=gen.retirement_block()))
        ci = gen.assemble_ci(p, [taxable_acct(), ira])
        prep = prepare(ci, p, [{"type": "roth_conversion", "account_id": "R1", "amount": 40000.0}], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        return prep

    def test_the_conversion_is_typed_with_its_owner(self):
        prep = self.conversion("IL")
        self.assertEqual(prep.moves_result.events.ret_kinds, {"roth_conversion": {"primary": 40000.0}})

    def test_illinois_excludes_the_conversion_georgia_does_not(self):
        self.assertAlmostEqual(self.conversion("IL").moves_result.tax["state"], 0.0, places=4)
        self.assertGreater(self.conversion("GA").moves_result.tax["state"], 1000.0)

    def test_the_rmd_is_typed_ira_income_of_its_owner(self):
        p = persona_tx(earned=0.0)
        p["household"]["state"] = "GA"
        p["household"]["primary"]["date_of_birth"] = "1952-03-15"
        p["household"]["primary"]["employment_status"] = "retired"
        rb = gen.retirement_block()
        rb["prior_year_end_balance"], rb["rmd_taken_this_year"] = 300000.0, None
        h = gen.mk_holding("R1H1", "VTI", 300000.0, [gen.mk_lot("R1L1", 300000.0, None, None, "not_applicable", "other")])
        acc = gen.mk_account("R1", "traditional_ira", "tax_deferred", [h], gen.blocks(retirement=rb))
        prep = prepare(gen.assemble_ci(p, [taxable_acct("A1", 100000.0), acc]), p, [], tables=TABLES)
        self.assertIsNone(prep.error, prep.error)
        due = 300000.0 / 25.5
        self.assertEqual(list(prep.moves_result.events.rmd_taxable), ["primary"])
        self.assertAlmostEqual(prep.moves_result.events.rmd_taxable["primary"], due, places=2)


if __name__ == "__main__":
    unittest.main()
