"""LOOP D-031 (r6): the 1% materiality floor is measured against the LARGER of today's investable wealth and the current portfolio's projected after-tax wealth at the last age."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cmpengine import dominance as D  # noqa: E402
from test_dominance_m072 import F, cand, paths, returns  # noqa: E402


def run(ci, pi, investable):
    facts = dict(F, investable_wealth=investable, risk_direction="same")
    return D.decide([cand("CI", "current", ci), cand("PI", "pi", pi)], facts, D.backtest_noise({"CI": returns(), "PI": returns()}), 95.0)


def varied(wealth):
    pp = paths(wealth=wealth, wealth_noise=5000.0)
    for i in pp:
        pp[i]["terminal_after_tax"] = pp[i]["terminal"]
    return pp


class FloorUnits(unittest.TestCase):
    def test_a_near_copy_with_large_terminal_wealth_is_immaterial(self):     # 0.4% of a 10M projected end wealth: 0.4% of today's 1M would have passed the old floor only if it were 1% of 1M = 10k, so use a 40k gain
        ci = varied(10.0e6)
        pi = varied(10.0e6 + 40000.0)
        d_old_base = run(ci, pi, investable=1.0e6)                             # 40k is 4% of today's 1M, but 0.4% of 10M
        self.assertEqual(d_old_base["verdict"], "keep")
        self.assertEqual(d_old_base["keep_basis"], "immaterial")

    def test_a_gain_above_one_percent_of_terminal_wealth_still_switches(self):
        ci = varied(10.0e6)
        pi = varied(10.0e6 + 150000.0)                                        # 1.5% of the end wealth
        d = run(ci, pi, investable=1.0e6)
        self.assertEqual((d["verdict"], d["winner"]), ("switch", "PI"))

    def test_a_spend_down_client_keeps_todays_base(self):                      # end wealth far below today's investable wealth: the bar must not fall below 1% of today's
        ci = varied(0.2e6)
        pi = varied(0.2e6 + 5000.0)                                           # 2.5% of the end wealth, but only 0.5% of today's 1M
        d = run(ci, pi, investable=1.0e6)
        self.assertEqual(d["verdict"], "keep")
        self.assertEqual(d["keep_basis"], "immaterial")


if __name__ == "__main__":
    unittest.main()
