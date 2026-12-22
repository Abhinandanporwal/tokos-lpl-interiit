""": the current portfolio is suitable and no proposal passes a gate -> keep ( said no_suitable_candidate on CL046); the current portfolio fails too -> still no_suitable_candidate."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cmpengine import dominance as D  # noqa: E402
from test_dominance_m072 import F, cand, paths, returns  # noqa: E402


class KeepWhenOnlyTheCiIsSuitable(unittest.TestCase):
    def run_it(self, ci_pass):
        ci, pi = cand("CI", "current", paths()), cand("PI", "pi", paths())
        for c, ok in ((ci, ci_pass), (pi, False)):
            c["gate"] = {"pass": ok, "gates": {"G1_loss_tolerance": {"pass": ok, "text": "fall above the limit"}}, "warnings": [], "violation": 0.0 if ok else 1.0}
        return D.decide([ci, pi], F, D.backtest_noise({"CI": returns(), "PI": returns()}), 95.0)

    def test_suitable_ci_and_unsuitable_proposals_give_keep(self):
        d = self.run_it(True)
        self.assertEqual((d["verdict"], d["winner"]), ("keep", "CI"))

    def test_when_the_ci_fails_too_it_is_kept_with_the_no_proposal_eligible_basis_V15(self):
        d = self.run_it(False)
        self.assertEqual((d["verdict"], d["keep_basis"]), ("keep", "no_proposal_eligible"))             #: no_suitable_candidate;: keep by default + red flag


if __name__ == "__main__":
    unittest.main()
