"""LOOP D-045 (r11): a back-test with no downside months has no Sharpe / Sortino ratio: the metric is missing, the comparison does not crash."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cmpengine import scoring  # noqa: E402


RT = {"status": "ok", "success_probability": 0.9, "unfunded_share_mean": 0.0, "depletion_age_p10": 95, "last_age": 95, "legacy_probability": None, "lifetime_tax_and_costs_median": 1000.0, "terminal_wealth_median": 1.0e6, "terminal_wealth_p10": 8.0e5}


def bt(sortino, sharpe):
    return {"status": "ok", "max_drawdown": -0.0, "cvar_95_monthly": 0.0, "worst_12m": 0.01, "months_to_recover": None, "after_tax_cagr_real": 0.01, "sharpe": sharpe, "sortino": sortino,
            "tax_drag": 0.0, "fee_and_cost_drag": 0.001, "vs_ci": {}, "m2": None}


class NoDownsideMonths(unittest.TestCase):
    def test_missing_sharpe_and_sortino_do_not_crash(self):
        c = {"label": "CI", "kind": "current", "bt": bt(None, None), "rt": RT}
        out = scoring.metric_values(c, c, [c], {"loss_limit": 0.1, "investable_wealth": 1.0e6, "withdrawal_start_age": 65})
        self.assertIsNone(out["sortino"]["value"])
        self.assertIsNone(out["sharpe"]["value"])

    def test_present_values_are_scored_as_before(self):
        c = {"label": "CI", "kind": "current", "bt": bt(1.5, 1.0), "rt": RT}
        out = scoring.metric_values(c, c, [c], {"loss_limit": 0.1, "investable_wealth": 1.0e6, "withdrawal_start_age": 65})
        self.assertEqual(out["sortino"]["value"], 1.0)
        self.assertEqual(out["sharpe"]["value"], 1.0)


if __name__ == "__main__":
    unittest.main()
