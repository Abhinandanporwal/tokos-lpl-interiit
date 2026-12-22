"""D100 (user, 14 Nov): NO partial surrender, like no partial exchange (D89): a contract is surrendered whole or kept. `annuity={hid: fraction}` still takes True / 1 / 1.0 (whole) and False / 0 (keep);
a fraction strictly between 0 and 1 is refused with the reason, and a bad value is refused, never clamped."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import gen  # noqa: E402
from test_annuity_branches import PI, case  # noqa: E402
from test_moves import TABLES  # noqa: E402
from test_unknowns import build  # noqa: E402
from transition.engine import annuity_branches, cost, prepare  # noqa: E402

HID = "AN1H0"


def run(f, p=None, ci=None, record=False, bands=False):
    if p is None:
        p, ci = case()
    prep = prepare(ci, p, [], tables=TABLES)
    return cost(prep, PI, bands=bands, annuity={HID: f}, record=record), prep, p


class WholeSurrenderStillWorks(unittest.TestCase):
    def test_true_one_and_one_float_equal_surrender_all_to_the_cent(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        full = cost(prep, PI, bands=False, annuity="surrender_all")
        for f in (1.0, True, 1):
            r = cost(prep, PI, bands=False, annuity={HID: f})
            self.assertEqual(r["status"], "ok")
            self.assertEqual(r["total_one_off_cost"], full["total_one_off_cost"])
            self.assertEqual(r["by_category"], full["by_category"])
            self.assertEqual(r["net_value_after_costs"], full["net_value_after_costs"])
            self.assertEqual(r["plan"]["buys"], full["plan"]["buys"])
            self.assertEqual(r["kept_annuity_value"], 0.0)
            self.assertEqual(r["annuity_branch"]["fractions"], {HID: 1.0})
        self.assertAlmostEqual(full["by_category"]["surrender_charge"], 4500.0, places=2)
        self.assertAlmostEqual(full["by_category"]["tax_early_withdrawal_penalty"], 0.10 * 25500.0, places=2)        # whole: received less basis

    def test_a_qualified_whole_surrender_is_an_untaxed_transfer_and_the_record_validates(self):
        p, ci = case(qualified=True, dob="1985-03-15")
        r, prep, _ = run(True, p, ci, record=True)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        self.assertNotIn("tax_early_withdrawal_penalty", r["by_category"])
        self.assertEqual(gen.validate(r["post_transition_record"], p), [])

    def test_zero_and_false_are_the_keep_branch(self):
        for f in (0, 0.0, False):
            r, _, _ = run(f)
            self.assertEqual(r["status"], "ok")
            self.assertEqual(r["annuity_branch"]["surrender"], [])

    def test_the_branch_list_is_unchanged_and_two_contracts_mix_whole_and_keep(self):
        p = case()[0]
        t = gen.mk_account("T1", "taxable_brokerage", "taxable", [gen.mk_holding("T1H1", "VTI", 100000.0, [gen.mk_lot("T1L1", 100000.0, 90000.0, "2019-01-01")])], gen.blocks())
        ci = gen.assemble_ci(p, [t, gen.hand_annuity_account("AN1", 100000.0, "2023-06-01", inv=70000.0), gen.hand_annuity_account("AN2", 80000.0, "2018-01-01", inv=50000.0)])
        prep = prepare(ci, p, [], tables=TABLES)
        r = cost(prep, PI, bands=False, annuity={"AN1H0": False, "AN2H0": True})
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        self.assertEqual(r["annuity_branch"]["fractions"], {"AN2H0": 1.0})
        self.assertAlmostEqual(r["kept_annuity_value"], 100000.0, places=2)
        self.assertTrue(r["checks"]["conservation_ok"])
        self.assertEqual(len(annuity_branches(prep, PI)), 4)


class PartialSurrenderIsRefused(unittest.TestCase):
    def test_any_fraction_strictly_between_zero_and_one_is_refused_with_the_reason(self):
        for f in (0.5, 0.9999, 0.01, 0.2):
            r, _, _ = run(f)
            self.assertEqual(r["status"], "infeasible", f)
            self.assertIn("partial surrender", r["infeasible_reason"])
            self.assertIn("D100", r["infeasible_reason"])

    def test_bad_values_are_refused_never_clamped(self):
        for bad in (1.5, -0.2, "half"):
            r, _, _ = run(bad)
            self.assertEqual(r["status"], "infeasible", bad)
            self.assertIn("must be True/False or 0 or 1", r["infeasible_reason"])

    def test_an_annuitised_or_unknown_contract_is_still_refused_for_a_whole_surrender(self):
        p, ci = case(annuitised=True)
        r, _, _ = run(True, p, ci)
        self.assertEqual(r["status"], "infeasible")
        self.assertIn("cannot be surrendered", r["infeasible_reason"])
        p, ci = build(lambda a, h: a["account_facts"]["annuity"].update(annuitised=None))
        self.assertEqual(run(True, p, ci)[0]["status"], "infeasible")

    def test_a_refused_partial_next_to_a_whole_one_refuses_the_whole_call(self):
        p, ci = case()
        prep = prepare(ci, p, [], tables=TABLES)
        r = cost(prep, PI, bands=False, annuity={HID: 0.5})
        self.assertEqual(r["status"], "infeasible")


if __name__ == "__main__":
    unittest.main()
