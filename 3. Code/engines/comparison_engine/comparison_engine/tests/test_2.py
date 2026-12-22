""": the suitability route. A current portfolio that breaks the client's loss limit is replaced by a gate-passing proposal that is not worse
on any forward-looking or risk criterion; worse back-test growth alone does not stop it. Anything else stays a default keep."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cmpengine import dominance as D  # noqa: E402

CRITS = [c[0] for c in D.CRITERIA]


class FakeEvidence:
    def __init__(self, status):           # status: {crit: better|same|worse} of the PI against the CI
        self.status = status

    def has(self, label):
        return True

    def rows(self, a, b, k=1.0):
        st = self.status if b == "CI" else {c: "same" for c in CRITS}
        return [{"crit": c, "d": {"better": 1.0, "same": 0.0, "worse": -1.0}[st.get(c, "same")], "se": 0.1, "status": st.get(c, "same"), "b": 1e6} for c in CRITS]


def cands(ci_exceeds=True):
    g1 = lambda ok, share: {"pass": ok, "absolute_ok": ok, "breach_share": share, "limit": 0.2}     # noqa: E731
    return [{"label": "CI", "gate": {"pass": not ci_exceeds, "gates": {"G1_loss_tolerance": g1(not ci_exceeds, 0.7 if ci_exceeds else 0.2), "G4_evidence": {"pass": True}}}},
            {"label": "PI", "gate": {"pass": True, "gates": {"G1_loss_tolerance": g1(True, 0.2), "G4_evidence": {"pass": True}}}}]


F = {"investable_wealth": 1e6, "risk_direction": "same"}


class SuitabilityRoute(unittest.TestCase):
    def test_only_backtest_growth_worse_switches(self):
        d = D._decide_at(cands(), FakeEvidence({"growth": "worse", "maxdd": "better"}), F, 1.0)
        self.assertEqual((d["verdict"], d.get("switch_basis")), ("switch", "suitability"))

    def test_worse_income_security_keeps(self):
        d = D._decide_at(cands(), FakeEvidence({"growth": "worse", "funded": "worse", "maxdd": "better"}), F, 1.0)
        self.assertEqual(d["verdict"], "keep")

    def test_worse_fall_keeps(self):
        d = D._decide_at(cands(), FakeEvidence({"maxdd": "worse"}), F, 1.0)
        self.assertEqual(d["verdict"], "keep")

    def test_a_suitable_current_portfolio_is_not_switched_by_this_route(self):
        d = D._decide_at(cands(ci_exceeds=False), FakeEvidence({"growth": "worse", "maxdd": "better"}), F, 1.0)
        self.assertEqual(d["verdict"], "keep")


if __name__ == "__main__":
    unittest.main()
