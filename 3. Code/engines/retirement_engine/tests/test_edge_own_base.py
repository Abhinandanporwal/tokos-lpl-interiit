""" (21 Nov 2026): the small early-retired couple of case 4 lives in Pennsylvania. With the own-tax-base approximation (the default now) its state tax is computed from the federal AGI and the run says so; before  it was refused."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import retirement  # noqa: E402

CASE = ROOT / "test_cases" / "case_4_small_early_retired_couple_mixed_assets"


class PennsylvaniaApproximated(unittest.TestCase):
    def test_the_state_tax_is_computed_and_flagged(self):
        persona, ci = retirement.load_json(CASE / "persona.json"), retirement.load_json(CASE / "ci.json")
        on = retirement.project(persona, ci)
        off = retirement.project(persona, ci, {"state_own_base_approximation": "off"})
        self.assertEqual(on["status"], "ok")
        self.assertGreater(on["path"][0]["withdrawn_from_portfolio_gross"], off["path"][0]["withdrawn_from_portfolio_gross"])     # a state tax now has to be covered
        self.assertTrue(any("own form lines" in f for f in on["run_record"]["flags"]))
        # from age 65 a Pennsylvania filer is still refused by name (the table has no age rule for it): that is a known gap, flagged in the run
        self.assertTrue(any("state tax of PA is not computed" in f for f in off["run_record"]["flags"]))


if __name__ == "__main__":
    unittest.main()
