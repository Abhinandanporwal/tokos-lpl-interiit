"""The shortlist must carry the pipeline's risk anchor."""
from app.adapters.comparison import shortlist


def _c(label, family, adv, cvar, r_net, feasible=True):
    q = lambda v: {"value": str(v)}
    return {"label": label, "family": family, "feasible": feasible,
            "allocation": {label: 1.0},
            "metrics": {"advantage_10y": q(adv), "cvar95_loss_1y": q(cvar),
                        "expected_return_net_1y": q(r_net)}}


CANDS = [
    _c("Keep the current portfolio", "retain", 0, 0.119, 0.0526),
    _c("Growth", "risk_target", 31894, 0.15, 0.060),
    _c("Balanced", "risk_target", 31510, 0.13, 0.057),
    _c("Minimal change", "risk_target", 29937, 0.12, 0.055),
    _c("Max net growth", "risk_target", 11407, 0.115, 0.0535),
    _c("A3 HRP (\u03bb5)", "diversify", -147152, 0.075, 0.040),
]


def test_anchor_survives_the_one_per_family_rule():
    labels = [c["label"] for c in shortlist(CANDS, 6)]
    assert "Growth" in labels and "Max net growth" in labels


def test_limit_is_kept():
    labels = [c["label"] for c in shortlist(CANDS, 2)]
    assert len(labels) == 2 and labels[-1] == "Max net growth"


def test_no_tail_risk_on_the_current_portfolio_means_no_anchor():
    cands = [dict(CANDS[0], metrics={})] + CANDS[1:]
    assert "Max net growth" not in [c["label"] for c in shortlist(cands, 6)]
