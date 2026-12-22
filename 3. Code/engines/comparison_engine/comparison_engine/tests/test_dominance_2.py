""" (24 Nov 2026): keep by default with what would flip it, the red flag of the stated loss limit, the stricter G1 (a Monte-Carlo-sized breach difference no longer fails a proposal), the grade of a default keep."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cmpengine import dominance as D  # noqa: E402
from cmpengine import suitability as scoring  # noqa  (: the gates live in suitability.py): E402
from test_dominance_m072 import F, cand, paths, returns  # noqa: E402


def trade_off_case():
    pi = paths()
    for i in pi:
        pi[i]["terminal"] = 6e5 + 500.0 * (i % 3)                                  # ends poorer on every path: clearly worse on end wealth (LOOP D-026)
    return [cand("CI", "current", paths(fail_first=30)), cand("PI", "pi", pi)]


class KeepByDefault(unittest.TestCase):
    def test_the_flip_sentence_names_what_is_gained_and_what_is_given_up(self):
        d = D.decide(trade_off_case(), F, D.backtest_noise({"CI": returns(), "PI": returns()}), 95.0)
        s = d["flips"][0]["sentence"]
        self.assertIn("The PI is clearly better on income security but clearly worse on end wealth", s)
        self.assertIn("matters more to you than end wealth, the PI is the alternative", s)

    def test_a_single_gain_uses_the_singular_verb(self):
        self.assertEqual(D.flip_sentence("Optimiser PI", ["downside risk"], ["end wealth"]),
                         "The Optimiser PI is clearly better on downside risk but clearly worse on end wealth. If downside risk matters more to you than end wealth, the Optimiser PI is the alternative.")

    def test_a_default_keep_is_never_graded_high(self):
        d = D.decide(trade_off_case(), F, D.backtest_noise({"CI": returns(), "PI": returns()}), 95.0)
        self.assertEqual(d["keep_basis"], "default")
        self.assertIn(D.confidence(d)["grade"], ("MEDIUM", "LOW"))

    def test_a_proven_keep_can_be_graded_high(self):
        d = D.decide([cand("CI", "current", paths()), cand("PI", "pi", paths())], F, D.backtest_noise({"CI": returns(), "PI": returns()}), 95.0)
        self.assertEqual((d["verdict"], d["keep_basis"]), ("keep", "proven"))
        self.assertEqual(D.confidence(d)["grade"], "HIGH")

    def test_a_dominating_proposal_is_still_a_switch(self):
        d = D.decide([cand("CI", "current", paths(fail_first=30)), cand("PI", "pi", paths())], F, D.backtest_noise({"CI": returns(), "PI": returns()}), 95.0)
        self.assertEqual((d["verdict"], d["winner"], d["keep_basis"]), ("switch", "PI", None))

    def test_the_ci_without_evidence_gives_no_recommendation(self):
        ci = cand("CI", "current", paths())
        ci["rt"] = {"status": "failed"}
        ci["gate"] = {"pass": False, "gates": {"G4_evidence": {"pass": False, "text": "missing evidence"}}, "warnings": [], "violation": 10.0}
        d = D.decide([ci, cand("PI", "pi", paths())], F, D.backtest_noise({"CI": returns(), "PI": returns()}), 95.0)
        self.assertEqual(d["verdict"], "no_suitable_candidate")


class RedFlag(unittest.TestCase):
    def flag(self, L, r_pi_scale):
        r = returns()
        n = D.backtest_noise({"CI": r, "PI": r * r_pi_scale})
        out = []
        for lab, kind in (("CI", "current"), ("PI", "pi")):
            c = cand(lab, kind, paths(fail_first=30 if lab == "CI" else 0), mdd=0.1)
            c["bt"]["g1"] = D.g1(n, lab, "CI", L)
            c["rt"]["success_probability"] = 0.9
            c["gate"] = scoring.gates(c, dict(F, loss_limit=L, risk_direction="same"))
            out.append(c)
        return D.decide(out, F, n, 95.0)

    def test_every_portfolio_over_the_limit_gives_the_red_flag_and_no_ranking_on_the_limit(self):
        d = self.flag(0.01, 0.5)
        fl = d["limit_flag"]
        self.assertTrue(fl["ci_exceeds_limit"] and fl["every_portfolio_exceeds"])
        self.assertIn("exceeded by every portfolio, including your current one", D.limit_text(d, "CI"))

    def test_a_limit_that_no_portfolio_exceeds_gives_no_flag(self):
        d = self.flag(0.95, 0.5)
        self.assertFalse(d["limit_flag"]["ci_exceeds_limit"])
        self.assertIsNone(D.limit_text(d, "CI"))


class StricterG1(unittest.TestCase):
    """a proposal fails only if it breaches on more histories AND its real fall is deeper beyond the bootstrap error"""

    def gate(self, d, se, deeper):
        c = cand("PI", "pi", paths(), mdd=0.2)
        c["rt"]["success_probability"] = 0.9
        c["bt"]["g1"] = {"limit": 0.3, "breach_share": 0.02, "absolute_ok": True, "ci_breach_share": 0.0175,
                         "paired": {"d": d, "se": se, "only_proposal": 30, "only_ci": 20, "fall": {"d": 0.01, "se": 0.02, "deeper_beyond_noise": deeper}}}
        return scoring.gates(c, dict(F, loss_limit=0.3, risk_direction="same"))["gates"]["G1_loss_tolerance"]

    def test_a_monte_carlo_sized_breach_difference_alone_no_longer_fails(self):
        self.assertTrue(self.gate(0.0032, 0.001, False)["pass"])                  # CL046 of the first read: 0.3 points of breach probability, real fall not deeper

    def test_more_breaches_and_a_clearly_deeper_fall_fails(self):
        self.assertFalse(self.gate(0.0032, 0.001, True)["pass"])

    def test_a_deeper_fall_without_more_breaches_does_not_fail(self):
        self.assertTrue(self.gate(0.0, 0.001, True)["pass"])

    def test_the_real_fall_condition_comes_from_the_bootstrap_of_the_difference(self):
        r = returns()
        n = D.backtest_noise({"CI": r, "PI": r * 1.6 - 0.002})
        g = D.g1(n, "PI", "CI", float(D._maxdd(r)))
        self.assertTrue(g["paired"]["fall"]["deeper_beyond_noise"])
        n2 = D.backtest_noise({"CI": r, "PI": r.copy()})
        self.assertFalse(D.g1(n2, "PI", "CI", float(D._maxdd(r)))["paired"]["fall"]["deeper_beyond_noise"])


if __name__ == "__main__":
    unittest.main()
