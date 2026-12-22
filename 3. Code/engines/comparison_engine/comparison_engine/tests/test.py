""" (30 Nov 2026): no weights anywhere, the gates on their own, money outcomes on the median path."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cmpengine import dominance, pipeline, suitability  # noqa: E402

F = {"loss_limit": 0.20, "withdrawal_start_age": 67.0, "risk_direction": "same", "max_lockup_years": None, "valuation_date": "2026-11-07", "investable_wealth": 1e6}


def bt(direction_ok=True, sharpe=0.6, kind="optimiser"):
    return {"status": "ok", "max_drawdown": -0.15, "g1": None, "sharpe": sharpe, "sortino": None if sharpe is None else sharpe * 1.4, "locked_share": 0.0,
            "vs_ci": None if kind == "current" else {"risk_direction_ok": direction_ok, "risk_level": "same"}}


def per_path(wealth):
    return {i: {"funded": True, "unfunded_share": 0.0, "terminal": float(w), "terminal_after_tax": float(w), "lifetime_tax": 1e5, "lifetime_costs": 1e4, "depletion_age": None}
            for i, w in enumerate(wealth)}


class NoWeights(unittest.TestCase):
    def test_the_pipeline_has_no_weighted_mode(self):
        self.assertNotIn("backtest_weight", pipeline.DEFAULTS)
        self.assertEqual(pipeline.DEFAULTS["mode"], "dominance")
        self.assertFalse((Path(pipeline.__file__).parent / "scoring.py").exists())

    def test_every_convention_states_its_value_and_reason(self):
        conv = dominance.conventions()
        self.assertGreaterEqual(len(conv), 5)
        for c in conv:
            self.assertTrue(c["name"] and c["value"] and len(c["reason"]) > 30, c)


class Gates(unittest.TestCase):
    def test_direction_gate_and_missing_ratios(self):
        ok = suitability.gates({"kind": "optimiser", "status": "ok", "bt": bt(True, sharpe=None), "rt": {"status": "ok"}}, F)
        bad = suitability.gates({"kind": "optimiser", "status": "ok", "bt": bt(False), "rt": {"status": "ok"}}, F)
        self.assertTrue(ok["pass"])
        self.assertFalse(bad["pass"])
        self.assertFalse(bad["gates"]["G2_risk_direction"]["pass"])

    def test_missing_projection_fails_the_evidence_gate(self):
        g = suitability.gates({"kind": "optimiser", "status": "ok", "bt": bt(), "rt": {"status": "failed"}}, F)
        self.assertFalse(g["gates"]["G4_evidence"]["pass"])


class MedianWealth(unittest.TestCase):
    def evidence(self, a, b):
        cands = [{"label": "CI", "kind": "current", "rt": {"status": "ok", "_per_path": per_path(a)}},
                 {"label": "PI", "kind": "optimiser", "rt": {"status": "ok", "_per_path": per_path(b)}}]
        return dominance.Evidence(cands, F, {}, 95)

    def test_a_few_extreme_paths_cannot_create_a_gain(self):
        rng = np.random.default_rng(1)
        base = 1e6 * np.exp(rng.normal(0, 0.5, 200))
        lucky = base.copy()
        lucky[:3] *= 1000.0                                   # three crypto-like paths end a thousand times richer
        r = self.evidence(base, lucky).pair("PI", "CI", "wealth")
        self.assertEqual(r["status"], "same", r)              # the mean would call this a large gain
        self.assertGreater(lucky.mean() - base.mean(), 10 * base.mean())

    def test_a_real_shift_of_the_whole_distribution_is_found(self):
        rng = np.random.default_rng(2)
        base = 1e6 * np.exp(rng.normal(0, 0.5, 200))
        r = self.evidence(base, base * 1.05).pair("PI", "CI", "wealth")
        self.assertEqual(r["status"], "better", r)


if __name__ == "__main__":
    unittest.main()
