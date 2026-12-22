""" (30 Nov 2026): a band run differs from the base run ONLY by what it varies. SR-1 is a threshold rule; before  a few dollars of
tax cash could tip one extra trade, and the 'all unknown dividends ordinary' band ended ABOVE the base (generated client 308043567:
7,068,821 against 7,062,058). Every band run now repeats the base run's rebalancing months and legs."""
import os
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from btengine import gen, te  # noqa: E402
from btengine.api import Backtester  # noqa: E402

SEED = int(os.environ.get("BT_SEED") or random.SystemRandom().randrange(10 ** 6))
print(f"\n[test_bands] BT_SEED={SEED}")


class Bands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bt = Backtester()
        states = sorted(te.gateway.state_codes())
        rng = random.Random(SEED)
        seeds = [308043567] + [rng.randrange(10 ** 9) for _ in range(3)]       # the client that broke the order, plus random ones
        cls.cases = []
        for s in seeds:
            pf, prof, _ = gen.client(s, cls.bt.panel, states)
            cls.cases.append((s, cls.bt.run(pf, tax_profile=prof)))

    def test_dividend_band_is_in_order(self):
        for s, r in self.cases:
            if r["status"] != "ok" or r["full_period"]["money"]["end_value_after_tax"] is None:
                continue
            b = r["full_period"]["money"]["end_value_after_tax_band"]
            self.assertGreaterEqual(b["all_unknown_qualified"] + 0.01, b["base"], s)
            self.assertGreaterEqual(b["base"] + 0.01, b["all_unknown_ordinary"], s)

    def test_cost_band_is_in_order(self):
        for s, r in self.cases:
            if r["status"] != "ok":
                continue
            c = r["full_period"]["money"].get("trade_cost_band")
            if not c:
                continue
            self.assertLessEqual(c["low_cost"]["trade_costs"], c["base"]["trade_costs"] + 1e-6, s)
            self.assertLessEqual(c["base"]["trade_costs"], c["high_cost"]["trade_costs"] + 1e-6, s)
            self.assertGreaterEqual(c["low_cost"]["end_value_net_fees"] + 0.01, c["base"]["end_value_net_fees"], s)
            self.assertGreaterEqual(c["base"]["end_value_net_fees"] + 0.01, c["high_cost"]["end_value_net_fees"], s)


if __name__ == "__main__":
    unittest.main()
