"""Missing loss-limit policy applied after the current portfolio has been evaluated."""


SOURCE_DERIVED = "derived_from_current_portfolio"


def apply_current_portfolio_cap(core, ci_eval):
    """Set a missing M3 CVaR95 cap to the current portfolio's own measured CVaR95."""
    cap = float(ci_eval["CVaR95_pct"])
    core.L = cap
    core.intake.household["L"] = cap
    core.intake.flags["loss_limit_source"] = SOURCE_DERIVED
    core.intake.flags["risk_limit_note"] = "M3 loss limit L derived from current portfolio CVaR95 (%.6f)" % cap
    return cap
