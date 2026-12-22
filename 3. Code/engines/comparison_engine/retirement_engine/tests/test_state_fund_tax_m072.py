"""Retirement engine  (23 Nov 2026, round M-072): the state tax of the income of funds, from the sponsors' own tax-year-2025 documents (DATA_STATE_FUND_TAX_2026-11-23).
Hand figures: Fidelity FUAMX (Intermediate Treasury Bond Index) 99.69 percent US government obligations, meets the California / Connecticut / New York test: 10,000 of interest -> 9,969 exempt in every state.
Fidelity FXNAX (U.S. Bond Index) 43.56 percent, did NOT meet the test: 10,000 -> 4,356 exempt in Georgia, nothing in California, Connecticut or New York.  Vanguard BND 44.06 percent, not starred -> the same rule.
Vanguard High-Yield Tax-Exempt Fund VWAHX: California share 10.04 percent, territories 3.28 percent: a California resident adds 10,000 x (1 - 0.1004 - 0.0328) = 8,668 of its tax-exempt interest;
an Illinois resident (Illinois taxes in-state bonds too) adds 10,000 x (1 - 0.0328) = 9,672; Texas (no income tax) adds nothing."""
import copy
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import retirement  # noqa: E402
from retirement import state_fund_tax as SFT  # noqa: E402
from retirement import tax_real  # noqa: E402
from test_engine import load  # noqa: E402


class Data(unittest.TestCase):
    def test_the_tables_are_loaded(self):
        self.assertEqual(SFT.usgo("FUAMX"), (0.9969, True))
        self.assertEqual(SFT.usgo("FXNAX"), (0.4356, False))
        self.assertEqual(SFT.usgo("BND"), (0.4406, False))
        self.assertIsNone(SFT.usgo("AGG"))                                     # iShares: stay-out rule, not collected
        self.assertEqual(len(SFT._C["s"]), 52)                                  # 50 states, DC, New York City

    def test_the_usgo_hand_figures(self):
        self.assertAlmostEqual(SFT.exempt_usgo("FUAMX", "CA", 10000.0), 9969.0, places=6)
        self.assertAlmostEqual(SFT.exempt_usgo("FXNAX", "GA", 10000.0), 4356.0, places=6)
        for st in ("CA", "CT", "NY"):
            self.assertEqual(SFT.exempt_usgo("FXNAX", st, 10000.0), 0.0)
            self.assertEqual(SFT.exempt_usgo("BND", st, 10000.0), 0.0)
        self.assertEqual(SFT.exempt_usgo("AGG", "GA", 10000.0), 0.0)

    def test_the_municipal_hand_figures(self):
        self.assertAlmostEqual(SFT.muni_added("VWAHX", "CA", 10000.0)[0], 8668.0, places=6)
        self.assertAlmostEqual(SFT.muni_added("VWAHX", "IL", 10000.0)[0], 9672.0, places=6)
        self.assertEqual(SFT.muni_added("VWAHX", "TX", 10000.0), (0.0, False))
        self.assertEqual(SFT.muni_added("MUB", "CA", 10000.0), (0.0, True))     # no split by state in the data: left exempt and flagged

    def test_the_no_tax_states_are_the_ones_without_a_wage_tax_in_the_guide(self):
        none = sorted(n for n, (o, i) in SFT._C["s"].items() if not o)
        self.assertEqual(none, ["Alaska", "Florida", "Nevada", "New Hampshire", "North Dakota", "South Dakota", "Texas", "Washington", "Wyoming"])


class InTheProjection(unittest.TestCase):
    def run_state(self, state, ticker):
        p, c = load("case_2_working_couple")
        p, c = copy.deepcopy(p), copy.deepcopy(c)
        p["household"]["state"] = state
        done = False
        for a in c["accounts"]:
            if a["account_type"] in ("taxable_brokerage", "taxable") or a.get("tax_status") == "taxable":
                for h in a["holdings"]:
                    h["product_ref"] = dict(h.get("product_ref") or {}, ticker=ticker)
                    h["exposure_class"] = "bonds_nominal"
                    h["income"] = dict(h["income"], trailing_yield=0.04, ordinary_interest=1.0, ordinary_dividend=None, qualified_dividend=None, tax_exempt_interest=None, treasury_interest=None,
                                       reit_dividend=None, capital_gain_distribution=None)
                    done = True
        self.assertTrue(done, "no taxable holding in the case")
        seen = []
        orig = tax_real.RealTax.__call__

        def spy(self, f):
            seen.append((float(f.get("state_exempt_income") or 0.0), float(f.get("interest") or 0.0)))
            return orig(self, f)

        tax_real.RealTax.__call__ = spy
        try:
            r = retirement.project(p, c, {"tax_part": "real", "last_age": 70}, check_inputs=False)
        finally:
            tax_real.RealTax.__call__ = orig
        self.assertEqual(r["status"], "ok", r.get("problems") or r.get("missing"))
        return seen

    def test_a_treasury_fund_gives_a_state_exemption_in_georgia_and_in_california(self):
        for st in ("GA", "CA"):
            seen = self.run_state(st, "FUAMX")
            ex = [e for e, i in seen if i > 0]
            self.assertTrue(ex and all(abs(e - 0.9969 * i) < 0.01 * max(i, 1) for e, i in seen if i > 0), (st, seen[:3]))

    def test_a_fund_that_failed_the_test_gives_none_in_california(self):
        ca = self.run_state("CA", "FXNAX")
        ga = self.run_state("GA", "FXNAX")
        self.assertTrue(all(e == 0.0 for e, _ in ca))
        self.assertTrue(any(e > 0.0 for e, _ in ga))


if __name__ == "__main__":
    unittest.main()
