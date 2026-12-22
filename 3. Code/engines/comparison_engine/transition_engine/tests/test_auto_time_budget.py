"""D153 (17 Nov 2026, the user: 'it should'): clients with many tax lots get a longer MILP budget; an explicit setting of the request is never changed."""
import dataclasses
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from transition import gateway as G  # noqa: E402
from transition.model import Config, auto_time  # noqa: E402


class Rule(unittest.TestCase):
    def test_the_steps(self):
        self.assertEqual(auto_time(0), (6.0, 4.0))
        self.assertEqual(auto_time(299), (6.0, 4.0))
        self.assertEqual(auto_time(300), (12.0, 8.0))
        self.assertEqual(auto_time(599), (12.0, 8.0))
        self.assertEqual(auto_time(600), (40.0, 24.0))
        self.assertEqual(auto_time(5000), (40.0, 24.0))

    def test_the_gateway_turns_it_off_when_the_request_sets_a_budget(self):
        cfg, mode, err = G._config({"config": {"time_budget": 3.0}}, [])
        self.assertIsNone(err)
        self.assertFalse(cfg.time_budget_auto)
        cfg, mode, err = G._config({}, [])
        self.assertTrue(cfg.time_budget_auto)
        cfg, mode, err = G._config({"config": {"time_budget": 3.0, "time_budget_auto": True}}, [])
        self.assertTrue(cfg.time_budget_auto)


class OnAClient(unittest.TestCase):
    def test_many_lots_raise_the_budget_and_say_so(self):
        import random_universe as RU
        from transition.model import build_state
        req = RU.make(5)["request"]
        ci = req["ci"]
        persona, probs = G.profile_persona(req["tax_profile"], ci)
        self.assertFalse(probs, probs)
        P = build_state(ci, persona, Config())
        n = len(P.lots)
        want = auto_time(n)
        self.assertEqual((P.cfg.time_budget, P.cfg.time_limit), (max(6.0, want[0]), max(4.0, want[1])))
        P2 = build_state(ci, persona, Config(time_budget_auto=False, time_budget=2.0))
        self.assertEqual(P2.cfg.time_budget, 2.0)
        P3 = build_state(ci, persona, Config(milp=False))
        self.assertEqual(P3.cfg.time_budget, 6.0)


if __name__ == "__main__":
    unittest.main()
