"""D170 (23 Nov 2026, round M-072): the slopes of the weights search see the pre-tax distribution as typed `ira` income.
Georgia, single, age 70: the exclusion for age 65 and over (65,000) is far above a 20,000 distribution, so the state slope of that distribution is zero when typed and the full state rate when untyped.
Texas has no income tax: typing changes nothing there."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

from transition import gateway as G  # noqa: E402
from transition.taxmodel import Events, TaxParams, baseline_from_persona, marginal_rates3, marginal_rates4, tax  # noqa: E402

CI = {"valuation_date": "2026-11-07", "persona_id": "X", "total_value": 1000000.0}
TP = TaxParams()


def base(state, age=70):
    p, probs = G.profile_persona({"state": state, "filing_status": "single", "age": age, "earned_income": 0.0}, CI)
    assert not probs, probs
    return baseline_from_persona(TP, p)


class TypedSlopes(unittest.TestCase):
    D = 20000.0

    def slopes(self, b, typed):
        return marginal_rates3(TP, b, 0.0, 0.0, self.D, 0.0, 0.0, typed_ira=self.D if typed else None)[2]

    def test_a_state_that_excludes_the_distribution_has_a_lower_slope_when_typed(self):
        b = base("GA")
        untyped, typed = self.slopes(b, False), self.slopes(b, True)
        self.assertLess(typed, untyped)
        self.assertGreater(untyped - typed, 0.04)                       # Georgia's 5.19 percent rate, the whole of it is excluded

    def test_the_typed_slope_is_the_slope_of_the_exact_typed_price(self):
        b = base("GA")
        h = 1000.0
        f = lambda o: tax(TP, b, Events(ordinary=o, ret_kinds={"ira": o}))["total"]      # noqa: E731
        self.assertAlmostEqual(self.slopes(b, True), (f(self.D + h) - f(self.D - h)) / (2 * h), places=9)

    def test_a_state_without_income_tax_does_not_change(self):
        b = base("TX")
        self.assertEqual(self.slopes(b, True), self.slopes(b, False))

    def test_the_four_rate_version_follows(self):
        b = base("GA")
        a = marginal_rates4(TP, b, 0.0, 0.0, self.D, 0.0, 0.0, 0.0)
        t = marginal_rates4(TP, b, 0.0, 0.0, self.D, 0.0, 0.0, 0.0, typed_ira=self.D)
        self.assertLess(t[2], a[2])
        self.assertEqual(len(t), 4)


if __name__ == "__main__":
    unittest.main()
