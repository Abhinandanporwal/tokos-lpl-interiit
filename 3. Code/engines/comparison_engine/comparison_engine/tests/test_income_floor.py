""" (30 Nov 2026): the income floor candidate is sized from the client's own data, never from a typed share. Needs the synthetic package (skipped without it)."""
import copy
import json
import os
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cmpengine import income_floor, paths  # noqa: E402

HAVE = bool(os.environ.get("LPL_ANNUITY_SYNTH_PKG") and os.environ.get("LPL_ANNUITY_SYNTH_DATA_ROOT"))
VD = "2026-11-07"


def persona(need=60000.0, share=None, ss=20000.0, claim=62.0, start=65.0, needs=(), dob="1966-03-15"):
    return {"valuation_date": VD, "household": {"primary": {"date_of_birth": dob, "social_security": {"claim_age": claim, "annual_benefit_at_claim_age": ss}}, "spouse": None},
            "retirement": {"withdrawal_start_age": start, "income_need": {"annual_amount": need, "basis": "pre_tax"}, "essential_spending_share": share, "other_income": []},
            "liquidity": {"needs": [{"amount": a, "years_from_now": 1.0, "purpose": "x"} for a in needs]}}


def ci(taxable=500000.0, ira=300000.0):
    def acct(aid, typ, v):
        return {"account_id": aid, "account_type": typ, "scope": "in_scope", "value": v, "account_facts": {"annuity": None}, "holdings": [{"holding_id": aid + "H", "product_type": "etf", "market_value": v, "product_ref": {"ticker": "VTI"}}]}
    return {"accounts": [acct("A1", "taxable_brokerage", taxable), acct("A2", "traditional_ira", ira)]}


@unittest.skipUnless(HAVE, "needs the package")
class Sizing(unittest.TestCase):
    def test_the_premium_is_the_gap_over_the_payout_rate_and_nothing_is_typed(self):
        s = income_floor.size(persona(), ci())
        self.assertTrue(s["ok"], s)
        self.assertAlmostEqual(s["gap"], 60000.0 - 20000.0, places=2)                 # the whole income need less Social Security claimed by the start age
        self.assertAlmostEqual(s["premium"], s["gap"] / s["payout_rate"], delta=1.0)
        self.assertEqual(s["move"]["kind"], "income")
        self.assertEqual(s["source"], "A1")                                              # the largest taxable account
        self.assertTrue(any("essential_spending_share is not stated" in n for n in s["notes"]))

    def test_a_stated_essential_share_lowers_the_target(self):
        a = income_floor.size(persona(share=None), ci())
        b = income_floor.size(persona(share=0.5), ci())
        self.assertLess(b["premium"], a["premium"])
        self.assertAlmostEqual(b["target"], 30000.0, places=2)

    def test_social_security_claimed_after_the_start_age_still_covers_the_floor(self):
        late = income_floor.size(persona(need=60000.0, ss=20000.0, claim=70.0, start=65.0), ci())           # claimed at 70, withdrawals from 65
        early = income_floor.size(persona(need=60000.0, ss=20000.0, claim=62.0, start=65.0), ci())
        self.assertAlmostEqual(late["covered"], 20000.0, places=2)                       # a lifetime stream counts whatever its start age
        self.assertAlmostEqual(late["premium"], early["premium"], places=2)
        self.assertTrue(any("bridge" in n for n in late["notes"]), late["notes"])         # the years 65 to 70 are a bridge the portfolio funds
        self.assertFalse(any("bridge" in n for n in early["notes"]))

    def test_a_term_pension_is_not_lifetime_income(self):
        p = persona()
        p["retirement"]["other_income"] = [{"type": "pension", "owner": "primary", "annual_amount": 12000.0, "start_age": 65.0, "end_age": 75.0}]
        s = income_floor.size(p, ci())
        self.assertAlmostEqual(s["covered"], 20000.0, places=2)                          # only Social Security
        self.assertTrue(any("term stream" in n for n in s["notes"]))

    def test_no_gap_no_candidate(self):
        s = income_floor.size(persona(need=15000.0), ci())
        self.assertFalse(s["ok"])
        self.assertIn("already covers", s["reason"])

    def test_the_listed_liquidity_needs_stay_fundable(self):
        free = income_floor.size(persona(need=400000.0), ci())
        held = income_floor.size(persona(need=400000.0, needs=(700000.0,)), ci())
        self.assertLess(held["premium"] if held["ok"] else 0.0, free["premium"])         # a 700,000 need leaves only 100,000 to annuitise (of 800,000)
        self.assertTrue(held["ok"] is False or held["premium"] <= 100000.0 + 0.01)
        self.assertTrue(any("PARTIAL" in n for n in free["notes"]) or free["premium"] <= 800000.0)

    def test_a_joint_floor_needs_a_spouse(self):
        s = income_floor.size(persona(), ci(), option="joint_and_survivor")
        self.assertFalse(s["ok"])
        self.assertIn("spouse", s["reason"])

    def test_a_client_already_withdrawing_gets_an_immediate_contract(self):
        s = income_floor.size(persona(start=60.0, dob="1966-03-15"), ci())
        self.assertTrue(s["ok"], s)
        self.assertEqual(s["defer_years"], 0)

    def test_a_deferred_start_is_in_whole_years_to_the_start_age(self):
        s = income_floor.size(persona(start=70.0), ci())
        self.assertEqual(s["defer_years"], 9)                                          # born 15 Mar 1966, valued 7 Nov 2026: age 60.65, so 9.35 years to age 70, in whole years 9


class WithoutThePackage(unittest.TestCase):
    def test_refused_with_the_reason(self):
        keep = {k: os.environ.pop(k, None) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
        try:
            paths.backtest()
            from btengine import synth_link
            synth_link.reset()
            s = income_floor.size(persona(), ci())
            self.assertFalse(s["ok"])
            self.assertIn("package", s["reason"])
        finally:
            for k, v in keep.items():
                if v:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main()
