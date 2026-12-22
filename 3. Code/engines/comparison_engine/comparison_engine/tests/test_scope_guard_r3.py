"""D-025: rebalancing trades in-scope accounts only (held-away and restricted are never traded)."""
import unittest


class ScopeGuard(unittest.TestCase):
    def test_only_in_scope_is_tradable(self):
        from cmpengine import run_retirement as R
        R.apply_scope_guard()
        R.apply_scope_guard()          # idempotent
        from retirement import rebalance as rb

        def acc(scope):
            return {"scope": scope, "kind": "taxable", "annuity": None, "annuity_scheduled": False, "type": "brokerage", "id": "X1"}
        self.assertTrue(rb.tradable(acc("in_scope")))
        self.assertFalse(rb.tradable(acc("held_away")))
        self.assertFalse(rb.tradable(acc("restricted")))


if __name__ == "__main__":
    unittest.main()
