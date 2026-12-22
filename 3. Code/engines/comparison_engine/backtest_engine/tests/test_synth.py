""" (30 Nov 2026): the back-test's fixed annuity rate from the SYNTHETIC annuity package when the record states none or the contract is past its guarantee period (B1-lite).
Needs LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT (skipped otherwise); the last test proves that without them the back-test is."""
import os
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from btengine import intake, synth_link  # noqa: E402

KEEP = {k: os.environ.get(k) for k in ("LPL_ANNUITY_SYNTH_PKG", "LPL_ANNUITY_SYNTH_DATA_ROOT")}
HAVE = all(KEEP.values())


def setup_env(on):
    for k, v in KEEP.items():
        if on and v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    synth_link.reset()


def contract(rate, issue="2016-03-01", gp=5):
    h = {"holding_id": "H1", "product_type": "fixed_annuity", "market_value": 100000.0, "performance_source": {"kind": "crediting_rate", "series_ref": None},
         "exit_terms": {"kind": "none", "schedule": [], "anchor_date": None, "end_date": None, "applies_to": "both", "free_withdrawal_pct": None, "market_value_adjustment": False}}
    a = {"account_id": "A1", "account_type": "annuity_nonqualified", "account_facts": {"annuity": {"annuity_type": "fixed", "crediting_rate": rate, "guaranteed_minimum_crediting_rate": None,
                                                                                                 "issue_date": issue, "guarantee_period_years": gp, "annuitised": False}}}
    return h, a


class SynthV11(unittest.TestCase):
    def tearDown(self):
        setup_env(True)
        intake._VAL = None

    @unittest.skipUnless(HAVE, "needs the package")
    def test_a_contract_past_its_guarantee_uses_the_renewal_rate(self):
        setup_env(True)
        intake._VAL = "2026-11-07"
        h, a = contract(0.05)
        flags, needs = [], []
        kind, val = intake._source(h, a, None, flags, needs)
        self.assertEqual(kind, "rate")
        self.assertNotAlmostEqual(val, 0.05)                                       # not the stale stated rate
        self.assertTrue(any("past its guarantee period" in f and "synthetic" in f for f in flags), flags)

    @unittest.skipUnless(HAVE, "needs the package")
    def test_a_contract_with_no_rate_is_no_longer_missing(self):
        setup_env(True)
        intake._VAL = "2026-11-07"
        h, a = contract(None)
        flags, needs = [], []
        kind, val = intake._source(h, a, None, flags, needs)
        self.assertEqual(kind, "rate")
        self.assertGreater(val, 0.0)
        self.assertEqual(needs, [])

    @unittest.skipUnless(HAVE, "needs the package")
    def test_a_contract_inside_its_guarantee_keeps_its_stated_rate(self):
        setup_env(True)
        intake._VAL = "2026-11-07"
        h, a = contract(0.05, issue="2025-03-01", gp=5)
        kind, val = intake._source(h, a, None, [], [])
        self.assertEqual((kind, val), ("rate", 0.05))

    def test_without_the_package_the_backtest_is_v10(self):
        setup_env(False)
        intake._VAL = "2026-11-07"
        h, a = contract(None)
        flags, needs = [], []
        self.assertEqual(intake._source(h, a, None, flags, needs), ("missing", "crediting rate unknown"))
        h, a = contract(0.05)
        self.assertEqual(intake._source(h, a, None, [], []), ("rate", 0.05))


if __name__ == "__main__":
    unittest.main()
