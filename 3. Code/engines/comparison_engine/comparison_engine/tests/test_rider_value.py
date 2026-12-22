""" (1 Dec 2026): the value of an income rider a proposal gives up is computed for EVERY kind of proposal (record or weights), shown beside the cost, never inside it. Needs the package (skipped without)."""
import copy
import os
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cmpengine import report_html, rider_value  # noqa: E402

HAVE = bool(os.environ.get("LPL_ANNUITY_SYNTH_PKG") and os.environ.get("LPL_ANNUITY_SYNTH_DATA_ROOT"))
PERSONA = {"valuation_date": "2026-11-07", "household": {"primary": {"date_of_birth": "1962-05-01"}, "spouse": None}}


def ci(value=200000.0, rider=0.011, ben=250000.0):
    h = {"holding_id": "H1", "product_type": "variable_annuity", "market_value": value, "exit_terms": {"kind": "surrender_charge", "schedule": [{"from_year": 1, "rate": 0.05}], "free_withdrawal_pct": 0.1, "anchor_date": "2024-01-01", "end_date": "2031-01-01", "applies_to": "both", "market_value_adjustment": False},
         "performance_source": {"kind": "labelled_proxy", "proxy_label": "x"}}
    a = {"account_id": "A1", "account_type": "annuity_nonqualified", "value": value, "holdings": [h],
         "account_facts": {"annuity": {"annuity_type": "variable", "qualified": False, "issue_date": "2024-01-01", "annuitised": False, "income_rider_value": ben, "rider_rollup_rate": 0.05,
                                       "annual_charges": {"mortality_and_expense": 0.0115, "administrative": 0.0015, "rider": rider, "subaccount": 0.007}, "payout_rate_by_age": []}}}
    return {"valuation_date": "2026-11-07", "accounts": [a]}


class RiderValue(unittest.TestCase):
    @unittest.skipUnless(HAVE, "needs the package")
    def test_a_surrendered_contract_gives_up_its_rider_and_a_kept_one_does_not(self):
        c = ci()
        gone = {"accounts": []}
        kept = copy.deepcopy(c)
        part = copy.deepcopy(c)
        part["accounts"][0]["holdings"][0]["market_value"] = 100000.0
        g = rider_value.given_up(PERSONA, c, gone)
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]["share_given_up"], 1.0)
        self.assertEqual(rider_value.given_up(PERSONA, c, kept), [])
        p = rider_value.given_up(PERSONA, c, part)
        self.assertEqual(len(p), 1)
        self.assertAlmostEqual(p[0]["share_given_up"], 0.5, places=3)
        if g[0]["value"]:
            self.assertAlmostEqual(p[0]["value"], 0.5 * g[0]["value"], places=2)
        self.assertIn("synthetic", g[0]["label"])

    @unittest.skipUnless(HAVE, "needs the package")
    def test_a_contract_without_a_rider_gives_up_nothing(self):
        c = ci(rider=0.0, ben=None)
        self.assertEqual(rider_value.given_up(PERSONA, c, {"accounts": []}), [])

    def test_without_a_record_or_the_package_nothing_is_invented(self):
        self.assertEqual(rider_value.given_up(PERSONA, ci(), None), [])
        self.assertIsNone(rider_value.total({"value_given_up": []}))
        self.assertEqual(rider_value.total({"value_given_up": [{"value": 3.0}, {"value": 4.5}]}), 7.5)

    def test_the_report_shows_it_beside_the_cost_not_inside(self):
        src = (ROOT / "cmpengine" / "report_html.py").read_text(encoding="utf-8")
        self.assertIn("Income rider given up", src)
        self.assertIn("NOT in the cost", src)
        self.assertIn("NOT part of the cost above", src)


if __name__ == "__main__":
    unittest.main()
