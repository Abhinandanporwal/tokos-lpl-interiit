"""LOOP D-043 (r10): the risk-only route needs a risk improvement of at least one percentage point as well as two standard errors; it can only remove switches."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cmpengine import dominance as D  # noqa: E402
from test_dominance_m072 import F, cand, paths, returns  # noqa: E402

FW = dict(F, investable_wealth=1e6, risk_direction="less")


def run(rpi):
    return D.decide([cand("CI", "current", paths()), cand("PI", "pi", paths(wealth=1.0e6))], FW, D.backtest_noise({"CI": returns(), "PI": rpi}), 95.0)


class RiskRouteSize(unittest.TestCase):
    def tamed(self):
        r = returns()
        return np.where(r < -0.03, r * 0.3, r)

    def test_a_clear_risk_cut_still_switches(self):
        d = run(self.tamed())
        self.assertEqual((d["verdict"], d["winner"]), ("switch", "PI"))
        rows = {r["crit"]: r for r in d["per_pi"]["PI"]["rows"]}
        self.assertGreaterEqual(max(rows["maxdd"]["d"], rows["cvar5"]["d"]), D.RISK_ROUTE_MIN)

    def test_a_risk_cut_under_a_point_is_immaterial(self):
        old = D.RISK_ROUTE_MIN
        try:
            D.RISK_ROUTE_MIN = 0.99          # the same data, a bar no cut can reach
            d = run(self.tamed())
        finally:
            D.RISK_ROUTE_MIN = old
        self.assertEqual((d["verdict"], d["keep_basis"]), ("keep", "immaterial"))


if __name__ == "__main__":
    unittest.main()
