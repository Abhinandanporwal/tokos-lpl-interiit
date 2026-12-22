"""Comparison engine  (23 Nov 2026): the dominance decider and the G1 gate on measured noise, on synthetic candidates (no engine runs).  python -m unittest discover -s tests
Hand figures: 100 shared paths; the CI fails to fund 30 of them (it runs out at age 80), the PI funds all 100: funded +30.0 points, standard error sqrt(b + c) / n = sqrt(30) / 100 = 5.5 points (McNemar's null form, as pipeline/gates.py) -> better at one standard error."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cmpengine import dominance as D  # noqa: E402
from cmpengine import suitability as scoring  # noqa  (: the gates live in suitability.py): E402

F = {"withdrawal_start_age": 67.0, "legacy_goal": 0.0, "legacy_importance": "none", "loss_limit": 0.10}
N = 100


def paths(fail_first=0, wealth=1e6, tax=2e5, short_wealth=0.0, dep_age=80.0, wealth_noise=0.0):
    pp = {}
    for i in range(N):
        ok = i >= fail_first
        pp[i] = {"funded": ok, "unfunded_share": 0.0 if ok else 0.05, "terminal": wealth + wealth_noise * ((i % 7) - 3) if ok else short_wealth,
                 "lifetime_tax": tax + 1000.0 * (i % 5), "lifetime_costs": 5e4, "depletion_age": None if ok else dep_age}
    return pp


def cand(label, kind, pp, mdd=0.08, se=None, cost=0.0):
    bt = {"status": "ok", "max_drawdown": mdd, "max_drawdown_se": se}
    return {"label": label, "kind": kind, "status": "ok", "bt": bt, "rt": {"status": "ok", "_per_path": pp}, "day0_cost": {"amount": cost, "share_of_value": cost / 1e6},
            "gate": {"pass": True, "gates": {}, "warnings": [], "violation": 0.0}}


def returns(seed=1, shift=0.0, T=119):
    r = np.random.default_rng(seed).normal(0.006, 0.03, T)
    return r + shift


def noise(**labels):
    return D.backtest_noise(labels)


class Rule(unittest.TestCase):
    def run_it(self, cands, rets=None):
        rets = rets or {c["label"]: returns() for c in cands}
        return D.decide(cands, F, D.backtest_noise(rets), 95.0)

    def test_an_identical_proposal_is_equivalent_and_the_ci_is_kept(self):
        d = self.run_it([cand("CI", "current", paths()), cand("PI", "pi", paths())])
        self.assertEqual(d["per_pi"]["PI"]["class"], "equivalent")
        self.assertEqual((d["verdict"], d["winner"]), ("keep", "CI"))
        self.assertTrue(d["robust"])

    def test_a_proposal_that_funds_more_paths_and_is_worse_nowhere_dominates(self):
        d = self.run_it([cand("CI", "current", paths(fail_first=30)), cand("PI", "pi", paths())])
        rows = {r["crit"]: r for r in d["per_pi"]["PI"]["rows"]}
        self.assertAlmostEqual(rows["funded"]["d"], 0.30, places=9)
        self.assertAlmostEqual(rows["funded"]["se"], 30 ** 0.5 / 100, places=9)
        self.assertEqual(rows["funded"]["status"], "better")
        self.assertEqual(rows["curve"]["status"], "better")
        self.assertEqual(d["per_pi"]["PI"]["class"], "dominates")
        self.assertEqual((d["verdict"], d["winner"]), ("switch", "PI"))

    def test_better_on_one_criterion_and_clearly_worse_on_another_is_a_trade_off_and_the_ci_is_kept_by_default(self):
        pi = paths()
        for i in pi:
            pi[i]["terminal"] = 6e5 + 500.0 * (i % 3)              # funds more paths but ends poorer (LOOP D-026: was "dearer")
        d = self.run_it([cand("CI", "current", paths(fail_first=30)), cand("PI", "pi", pi)])
        self.assertEqual(d["per_pi"]["PI"]["class"], "trade_off")
        self.assertEqual((d["verdict"], d["winner"], d["keep_basis"]), ("keep", "CI", "default"))      #: a proposal must earn the move
        self.assertEqual([x["label"] for x in d["flips"]], ["PI"])

    def test_a_proposal_that_is_worse_and_better_nowhere_is_dominated_and_the_ci_is_kept(self):
        d = self.run_it([cand("CI", "current", paths()), cand("PI", "pi", paths(fail_first=30))])
        self.assertEqual(d["per_pi"]["PI"]["class"], "dominated")
        self.assertEqual((d["verdict"], d["winner"]), ("keep", "CI"))

    def test_one_discordant_path_can_never_decide(self):
        d = self.run_it([cand("CI", "current", paths(fail_first=1)), cand("PI", "pi", paths())])           # the PI funds one path more: d = 1 / 100 = se
        rows = {r["crit"]: r for r in d["per_pi"]["PI"]["rows"]}
        self.assertEqual((rows["funded"]["status"], rows["curve"]["status"]), ("same", "same"))
        self.assertEqual(d["verdict"], "keep")

    def test_the_curve_is_worse_when_one_age_is_clearly_worse(self):
        ci, pi = paths(), paths()
        for i in range(40):                                                   # the PI runs out at 70 on 40 paths where the CI never does (and is funded on the same paths: only the curve sees it)
            pi[i]["depletion_age"] = 70.0
        d = self.run_it([cand("CI", "current", ci), cand("PI", "pi", pi)])
        row = next(r for r in d["per_pi"]["PI"]["rows"] if r["crit"] == "curve")
        self.assertEqual(row["status"], "worse")
        self.assertGreaterEqual(row["ages_worse"], 1)

    def test_two_dominating_proposals_that_do_not_dominate_each_other_go_to_the_ladder(self):
        ci = paths(fail_first=30)
        a = paths(fail_first=0, wealth=1e6)                                  # A: funds every path
        b = paths(fail_first=30, wealth=3e6, wealth_noise=2e5)               # B: funds like the CI but is far richer
        d = self.run_it([cand("CI", "current", ci), cand("A", "pi", a, cost=100.0), cand("B", "pi", b, cost=50.0)])
        self.assertEqual(d["per_pi"]["A"]["class"], "dominates")
        self.assertEqual(d["per_pi"]["B"]["class"], "dominates")
        self.assertIsNotNone(d["tie_break"])
        self.assertEqual((d["verdict"], d["winner"]), ("switch", "A"))        # income security comes first: A funds more paths

    def test_a_proposal_that_dominates_another_leaves_no_tie(self):
        ci = paths(fail_first=40)
        a = paths(fail_first=0)
        b = paths(fail_first=20)
        d = self.run_it([cand("CI", "current", ci), cand("A", "pi", a), cand("B", "pi", b)])
        self.assertIsNone(d["tie_break"])
        self.assertEqual(d["winner"], "A")

    def test_the_ci_that_breaks_a_gate_no_longer_forces_a_switch_to_a_trade_off_V15(self):
        ci = cand("CI", "current", paths(fail_first=30))
        ci["gate"] = {"pass": False, "gates": {"G1": {"pass": False, "text": "fall above the limit"}}, "warnings": [], "violation": 1.0}
        pi = paths()
        for i in pi:
            pi[i]["terminal"] = 6e5 + 500.0 * (i % 3)                  # funds more paths but ends poorer: a trade-off against the CI (LOOP D-026)
        d = self.run_it([ci, cand("PI", "pi", pi)])                                #  switched to it for a suitability reason; the user's decision of 24 Nov: keep by default with the red flag
        self.assertEqual((d["verdict"], d["winner"], d["keep_basis"]), ("keep", "CI", "default"))
        d = self.run_it([ci, cand("PI", "pi", paths())])                           # a PI that dominates the CI is still a switch, whatever the CI's gate says
        self.assertEqual((d["verdict"], d["winner"]), ("switch", "PI"))

    def test_no_proposal_that_passes_the_gates_and_a_ci_that_fails_one_is_kept_with_a_low_grade(self):
        c1, c2 = cand("CI", "current", paths()), cand("PI", "pi", paths())
        for c in (c1, c2):
            c["gate"] = {"pass": False, "gates": {"G1": {"pass": False, "text": "x"}}, "warnings": [], "violation": 1.0}
        d = self.run_it([c1, c2])
        self.assertEqual((d["verdict"], d["keep_basis"]), ("keep", "no_proposal_eligible"))
        self.assertEqual(D.confidence(d)["grade"], "LOW")


class BackTestNoise(unittest.TestCase):
    def test_identical_months_give_equal_statistics_and_no_difference(self):
        r = returns()
        n = D.backtest_noise({"CI": r, "PI": r.copy()})
        ev = D.Evidence([cand("CI", "current", paths()), cand("PI", "pi", paths())], F, n, 95.0)
        for c in ("maxdd", "cvar5", "growth"):
            p = ev.pair("PI", "CI", c)
            self.assertEqual(p["status"], "same", c)
            self.assertAlmostEqual(p["d"], 0.0, places=12)

    def test_a_portfolio_that_beats_the_other_every_month_has_better_growth_and_is_never_worse(self):
        r = returns()
        n = D.backtest_noise({"CI": r, "PI": r + 0.002})
        ev = D.Evidence([cand("CI", "current", paths()), cand("PI", "pi", paths())], F, n, 95.0)
        self.assertEqual(ev.pair("PI", "CI", "growth")["status"], "better")
        for c in ("maxdd", "cvar5"):
            self.assertNotEqual(ev.pair("PI", "CI", c)["status"], "worse", c)

    def test_the_standard_error_of_the_fall_is_positive_and_reproducible(self):
        n1, n2 = D.backtest_noise({"CI": returns()}), D.backtest_noise({"CI": returns()})
        self.assertGreater(D.mdd_se(n1, "CI"), 0.0)
        self.assertEqual(D.mdd_se(n1, "CI"), D.mdd_se(n2, "CI"))

    def test_too_few_months_gives_no_evidence(self):
        self.assertEqual(D.backtest_noise({"CI": returns(T=12)})["stats"], {})


class GateG1(unittest.TestCase):
    """the paired G1 (user, 23 Nov 2026): a proposal may not exceed the client's limit on more resampled histories than the current portfolio, beyond one paired standard error;
    the current portfolio is judged against the limit alone (a majority of histories); no fixed grace"""

    def setUp(self):
        self.r = returns()
        self.dd = float(D._maxdd(self.r))
        self.ci_maxdd = self.dd

    def gate(self, r_ci, r_pi, L, label="PI"):
        n = D.backtest_noise({"CI": r_ci, "PI": r_pi})
        out = {}
        for lab, r, kind in (("CI", r_ci, "current"), ("PI", r_pi, "pi")):
            c = cand(lab, kind, paths(), mdd=float(D._maxdd(r)))
            c["bt"]["g1"] = D.g1(n, lab, "CI", L)
            c["rt"].update({"success_probability": 0.9})
            out[lab] = scoring.gates(c, dict(F, loss_limit=L, risk_direction="same"))["gates"]["G1_loss_tolerance"]
        return out, n

    def test_an_identical_proposal_passes(self):
        g, _ = self.gate(self.r, self.r.copy(), self.dd)
        self.assertTrue(g["PI"]["pass"])
        self.assertEqual(g["PI"]["paired"]["d"], 0.0)

    def test_a_proposal_that_breaches_on_clearly_more_histories_fails(self):
        g, _ = self.gate(self.r, self.r * 1.6 - 0.002, self.dd)             # more volatile: breaches the limit (the CI's own worst fall) far more often
        self.assertFalse(g["PI"]["pass"])
        self.assertGreater(g["PI"]["paired"]["d"], g["PI"]["paired"]["se"])

    def test_a_calmer_proposal_passes_and_the_old_grace_is_not_involved(self):
        g, _ = self.gate(self.r, self.r * 0.5, self.dd)
        self.assertTrue(g["PI"]["pass"])
        self.assertLess(g["PI"]["paired"]["d"], 0.0)

    def test_the_current_portfolio_fails_only_when_a_majority_of_histories_exceed_the_limit(self):
        strict, _ = self.gate(self.r, self.r.copy(), 0.01)                  # a 1 percent limit: every history breaches it
        self.assertFalse(strict["CI"]["pass"])
        self.assertGreater(strict["CI"]["breach_share"], 0.5)
        loose, _ = self.gate(self.r, self.r.copy(), 0.95)                   # a 95 percent limit: none does
        self.assertTrue(loose["CI"]["pass"] and not loose["CI"]["warn"])

    def test_without_simulated_histories_the_limit_itself_applies_with_no_grace(self):
        c = cand("PI", "pi", paths(), mdd=0.12)
        c["rt"].update({"success_probability": 0.9})
        g = scoring.gates(c, dict(F, loss_limit=0.10, risk_direction="same"))["gates"]["G1_loss_tolerance"]
        self.assertFalse(g["pass"])                                          #: 0.12 <= 1.25 x 0.10 passed

    def test_when_the_ci_breaks_the_limit_a_replacing_proposal_must_respect_it(self):
        L = 0.01                                                             # everything breaches a 1 percent limit
        n = D.backtest_noise({"CI": self.r, "PI": self.r * 0.5})
        ci, pi = cand("CI", "current", paths(fail_first=30), mdd=0.2), cand("PI", "pi", paths(), mdd=0.1)
        pi["bt"]["vs_ci"] = {"risk_direction_ok": True, "volatility_ratio": 0.9}
        for c, lab in ((ci, "CI"), (pi, "PI")):
            c["bt"]["g1"] = D.g1(n, lab, "CI", L)
            c["rt"].update({"success_probability": 0.9})
            c["gate"] = scoring.gates(c, dict(F, loss_limit=L, risk_direction="same"))
        self.assertFalse(ci["gate"]["gates"]["G1_loss_tolerance"]["pass"])
        self.assertTrue(pi["gate"]["gates"]["G1_loss_tolerance"]["pass"] and not pi["gate"]["gates"]["G1_loss_tolerance"]["absolute_ok"])
        d = D.decide([ci, pi], F, n, 95.0)
        self.assertEqual((d["verdict"], d["keep_basis"]), ("keep", "default"))   #: nothing dominates -> keep by default, with the red flag
        self.assertTrue(d["limit_flag"]["every_portfolio_exceeds"])


if __name__ == "__main__":
    unittest.main()
