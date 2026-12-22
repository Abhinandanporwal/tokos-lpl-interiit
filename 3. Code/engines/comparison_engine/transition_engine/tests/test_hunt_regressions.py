"""Regressions found by the SECOND miss hunt (fresh seeds 2000-2299, 15 Nov). Each seed is a structure case of tests/catalogue.py (deterministic).

2116  the exact solve returned a plan that sat $53 outside the PI band and looked CHEAPER because of it ($1,400.71 against the true $1,403.86); the evaluator then said check_failed.
      Cause: an unpolished candidate is the raw MILP point and the MILP's feasibility tolerance is relative. Fix: such a candidate is kept only if the evaluator finds the band met.
2047, 2100  the default answer was $8.42 and $8.73 dearer than the maximum-accuracy answer: forbidding ONE purchase that pays a $9 fixed charge on a $46k / $18k purchase (0.02% of it, far under the
      old 0.25% filter of the automatic ban search) lets a $0-charge product fill that account. Fix: the automatic ban search considers every charged traded cell, the four with the largest charge
      against their proceeds."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", "src"), HERE):
    sys.path.insert(0, p)

import catalogue as C  # noqa: E402
from transition.engine import cost, prepare  # noqa: E402
from transition.model import Config  # noqa: E402


def price(seed, cfg=None):
    s = C.structure_case(seed)
    return cost(prepare(s.ci, s.persona, s.moves, cfg or Config()), s.weights, bands=False)


class Hunt2(unittest.TestCase):
    def test_a_plan_outside_the_band_never_wins_by_being_cheaper(self):
        r = price(2116)
        self.assertEqual(r["status"], "ok", r.get("checks"))
        self.assertTrue(r["checks"]["pi_reached"])
        self.assertAlmostEqual(r["grand_total_cost"], 1403.8579, delta=0.5)

    def test_the_default_finds_the_saving_behind_a_small_charge_ratio(self):
        # M-072 (D169): the two clients are aged 65 or over; the federal senior deduction lowers the tax that the saving is measured against (was -368.2943 and -263.2758)
        self.assertAlmostEqual(price(2047)["grand_total_cost"], -407.2943, delta=0.05)
        self.assertAlmostEqual(price(2100)["grand_total_cost"], -263.3256, delta=0.05)

    def test_a_fixed_account_fee_can_be_paid_from_another_account(self):
        """D131 (seed 3100, and random clients 66 and 580): a one-product account at another firm owes a $125 transfer fee; paid from that account it forced the sale of a loss lot that the wash
        premise then forbade buying back, and the proposal was refused. The fee may now be paid by any taxable account: the proposal prices and verifies."""
        from transition.verify import verify
        s = C.structure_case(3100)
        prep = prepare(s.ci, s.persona, s.moves, Config())
        r = cost(prep, s.weights, bands=False)
        self.assertEqual(r["status"], "ok", r.get("infeasible_reason"))
        self.assertAlmostEqual(sum(r["plan"]["fee_paid_from"].values()), 125.0, places=2)
        self.assertTrue(verify(prep, s.weights, r)["ok"])

    def test_fast_mode_is_unchanged_by_the_ban_search(self):
        r = price(2116, Config(milp=False))
        self.assertEqual(r["status"], "ok")


if __name__ == "__main__":
    unittest.main()
