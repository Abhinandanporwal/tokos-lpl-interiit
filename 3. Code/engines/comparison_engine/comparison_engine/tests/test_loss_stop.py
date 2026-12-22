""": the loss stop of the shared rebalancing rule (SR-2) needs ONE risk model for the whole run. The comparison engine builds it from the full scenario set and the client's
loss limit and hands the same dict to the projection and to the back-test of every candidate (the projection runs in small chunks of paths and could not pool them)."""
import pathlib
import random
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from cmpengine import run_retirement as RR  # noqa: E402


def fake_scen(paths=6, years=8, monthly=False):
    rng = random.Random(7)
    if monthly:
        cr = [[{"us_large_cap": rng.gauss(0.005, 0.04), "bonds_nominal": rng.gauss(0.002, 0.01)} for _ in range(years * 12)] for _ in range(paths)]
        return {"frequency": "monthly", "paths": paths, "class_return": cr}
    return {"paths": paths, "class_return": [[{"us_large_cap": rng.gauss(0.05, 0.16), "bonds_nominal": rng.gauss(0.02, 0.05)} for _ in range(years)] for _ in range(paths)]}


PERSONA = {"risk": {"max_tolerable_loss": 0.15}}


class WithLossStop(unittest.TestCase):
    def test_a_model_with_the_clients_limit_is_added_for_the_default_and_for_a_partial_override(self):
        for rb in (None, {}, {"calendar_months": 6}, {"loss_stop": True}):
            st = RR.with_loss_stop({"paths": 100, "rebalancing": rb}, PERSONA, fake_scen())
            m = st["rebalancing"]["loss_stop"]
            self.assertEqual(sorted(m), ["classes", "cov", "limit", "mu"])
            self.assertEqual(m["limit"], 0.15)
            self.assertEqual(m["classes"], ["us_large_cap", "bonds_nominal"])
            if rb:
                self.assertEqual({k: v for k, v in st["rebalancing"].items() if k != "loss_stop"}, {k: v for k, v in rb.items() if k != "loss_stop"})

    def test_a_monthly_set_is_cut_into_blocks_of_twelve_months(self):
        m = RR.with_loss_stop({}, PERSONA, fake_scen(monthly=True))["rebalancing"]["loss_stop"]
        self.assertEqual(len(m["mu"]), 2)
        self.assertGreater(m["cov"][0][0], m["cov"][1][1])                      # equities swing more than bonds

    def test_the_callers_own_choice_is_left_alone(self):
        for st in ({"rebalancing": {"loss_stop": False}}, {"rebalancing": {"enabled": False}}, {"rebalancing": "none"},
                   {"rebalancing": {"loss_stop": {"classes": ["a"], "mu": [0.0], "cov": [[1.0]], "limit": 0.3}}}):
            self.assertEqual(RR.with_loss_stop(st, PERSONA, fake_scen()), st)

    def test_no_limit_in_the_persona_means_no_model(self):
        st = {"paths": 10}
        self.assertEqual(RR.with_loss_stop(st, {"risk": {}}, fake_scen()), st)


if __name__ == "__main__":
    unittest.main()
