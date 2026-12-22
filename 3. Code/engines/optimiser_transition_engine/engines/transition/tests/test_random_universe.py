"""Clients FROM NOTHING (tests/random_universe.py): random state among all the tax data covers, filing status, age, income, accounts, lots, proposals; no persona record anywhere.
Each must price and be verified (or be refused with a reason), and the engine's plan must not be beaten by a feasible alternative plan. tools/fuzz_universe.py runs thousands."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), ENGINE, os.path.join(ENGINE, "tools"), HERE):
    sys.path.insert(0, p)

import fuzz_universe  # noqa: E402
import random_universe as RU  # noqa: E402


class FromNothing(unittest.TestCase):
    def test_random_clients_price_verify_and_are_not_beaten(self):
        bad = []
        for seed in range(910000, 910030):                       # a fresh range, not one used while building
            r = fuzz_universe.one(seed)
            if r["kind"] == "failure":
                bad.append((seed, r.get("reason"), r.get("state")))
        self.assertEqual(bad, [])

    def test_regressions_found_by_the_fuzz(self):
        """66 and 580: a fixed account fee forced a loss-lot sale (D131); 1436: a $345 cheaper plan behind the capital-loss offset limit (D133, the descent)"""
        for seed in (66, 580, 1436):
            r = fuzz_universe.one(seed)
            self.assertEqual(r["kind"], "ok", (seed, r.get("reason")))
            self.assertEqual(r.get("alt_beaten"), 0, seed)

    def test_the_generator_uses_no_persona_record(self):
        c = RU.make(7)
        self.assertNotIn("persona", c["request"])
        self.assertIn("tax_profile", c["request"])
        self.assertTrue(c["request"]["ci"]["persona_id"].startswith("RANDOM-"))


if __name__ == "__main__":
    unittest.main()
