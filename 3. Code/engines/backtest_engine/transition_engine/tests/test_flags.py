"""R5: bonus recapture and a forfeited rider/guarantee are FLAGGED (never costed, never silent) on every surrender and every exchange. Q36 cases L and M."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

from test_annuity_branches import PI  # noqa: E402
from test_moves import TABLES  # noqa: E402
from test_unknowns import EXCH, build  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402


def facts(**kw):
    return lambda a, h: a["account_facts"]["annuity"].update(**kw)


def flags_of(p, ci, how):
    if how == "surrender":
        return cost(prepare(ci, p, [], tables=TABLES), PI, bands=False, annuity="surrender_all")
    prep = prepare(ci, p, [EXCH], tables=TABLES)
    assert prep.error is None, prep.error
    return {"flags": prep.moves_result.flags, "moves_cost": prep.moves_result.nontax_cost + prep.moves_result.tax["total"]}


def has(r, prefix, needle=""):
    return any(f.startswith(prefix) and needle in f for f in r["flags"])


class BonusRecapture(unittest.TestCase):
    def test_case_l_true_is_flagged_on_both_paths_and_costs_nothing_extra(self):
        for how in ("surrender", "exchange"):
            p0, ci0 = build(facts(bonus_recapture=False))
            p1, ci1 = build(facts(bonus_recapture=True))
            r0, r1 = flags_of(p0, ci0, how), flags_of(p1, ci1, how)
            self.assertTrue(has(r1, "unpriced:bonus recapture may apply", "NOT counted"), (how, r1["flags"]))
            self.assertFalse(has(r0, "unpriced:bonus recapture"), how)                                     # false: nothing to flag
            c = "total_one_off_cost" if how == "surrender" else "moves_cost"
            self.assertAlmostEqual(r0[c], r1[c], places=6, msg=how)                                        # flagged, not costed

    def test_unknown_bonus_recapture_is_flagged_not_assumed_false(self):
        p, ci = build(facts(bonus_recapture=None))
        for how in ("surrender", "exchange"):
            self.assertTrue(has(flags_of(p, ci, how), "unpriced:bonus recapture is unknown"), how)


class ForfeitedGuarantee(unittest.TestCase):
    def test_case_m_a_rider_value_is_flagged_on_both_paths(self):
        for how in ("surrender", "exchange"):
            p, ci = build(facts(income_rider_value=42000.0, guaranteed_payout_rate=0.055, bonus_recapture=False))
            r = flags_of(p, ci, how)
            self.assertTrue(has(r, "unpriced:forfeited guarantee", "income rider value $42000"), (how, r["flags"]))
            self.assertTrue(has(r, "unpriced:forfeited guarantee", "guaranteed payout rate 5.50%"))
            p0, ci0 = build(facts(bonus_recapture=False))
            r0 = flags_of(p0, ci0, how)
            self.assertFalse(has(r0, "unpriced:forfeited guarantee"), how)
            c = "total_one_off_cost" if how == "surrender" else "moves_cost"
            self.assertAlmostEqual(r[c], r0[c], places=6, msg=how)

    def test_a_rider_charge_alone_shows_a_rider_exists(self):
        p, ci = build(lambda a, h: a["account_facts"]["annuity"].update(annual_charges={"mortality_and_expense": None, "administrative": None, "rider": 0.012, "subaccount": None}, bonus_recapture=False))
        self.assertTrue(has(flags_of(p, ci, "surrender"), "unpriced:forfeited guarantee", "rider charge 1.20%"))

    def test_the_new_contract_does_not_inherit_the_old_bonus_or_rider(self):
        p, ci = build(facts(income_rider_value=42000.0, guaranteed_payout_rate=0.055, bonus_recapture=True))
        prep = prepare(ci, p, [EXCH], tables=TABLES)
        new = [a for a in prep.moves_result.ci_after["accounts"] if a["account_id"].startswith("AN1-X")][0]["account_facts"]["annuity"]
        self.assertIsNone(new["income_rider_value"])
        self.assertIsNone(new["guaranteed_payout_rate"])
        self.assertIsNone(new["bonus_recapture"])
        self.assertEqual(new["guarantee_period_years"], 5)


if __name__ == "__main__":
    unittest.main()
