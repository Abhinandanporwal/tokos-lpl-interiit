"""Make the comparison engine honour the advisor's spending question.

THE PROBLEM

The retirement engine has had two spending modes since RE-172 (1 Dec 2026),
and only the figure the active one names is read:

    withdrawal_rate  the yearly amount is `withdrawal_rate x wealth`;
                     income_need is REPORTED and never spent to
    income_need      the yearly amount is `income_need.annual_amount`;
                     withdrawal_rate is never read

`missing_inputs()` checks only the figure the mode uses, so the other may be
absent entirely as far as the projection is concerned.

The comparison engine does not expose it. `cmpengine.run_retirement`
builds its settings in `projection_settings()`, a fixed dict of four keys:

    {"last_age": ..., "rebalancing": ..., "fee_for_unstated": ...,
     "inflation_case": ...}

Anything a caller adds is dropped on the floor, so every stage-B projection
falls back to the engine's `config/settings.json` default,
`spending_mode: "withdrawal_rate"`. An advisor who answered "$148,000 a year"
had that silently converted into a rate and the rate spent; their answer came
back to them in the report without ever having been simulated. CP33 is $8,550
a year under the default and $148,000 under the mode they asked for.

WHY A WRAPPER AND NOT A PATCH

`projection_settings` is another team's function on their own branch. The
rule here is that we never edit engine code -- a local edit is invisible to
them, survives no re-vendor, and makes our numbers unreproducible from their
tree. So the function is replaced at runtime, from our own runner, for the
life of our process only, exactly as `cmpengine` itself wraps
`retirement.rebalance.tradable` in its `apply_scope_guard`.

The wrap is additive and idempotent: it calls the original, adds one key, and
refuses to stack if applied twice.

WHAT IT DELIBERATELY DOES NOT DO

It does not validate the mode. `retirement.project()` already refuses an
unknown one with `spending_mode must be one of ('withdrawal_rate',
'income_need'), got ...`, and that sentence names the engine's own vocabulary.
Checking here as well would give the same mistake two different messages.
"""

from __future__ import annotations

MODES = ("withdrawal_rate", "income_need")


def apply(mode: str) -> bool:
    """Point stage B's retirement projections at `mode`. True when applied.

    False means the comparison engine is not importable from here -- the
    caller is running a lane that has no stage B, and there is nothing to
    wrap. That is not an error, so it is reported rather than raised.
    """
    try:
        from cmpengine import run_retirement  # noqa: PLC0415
    except ImportError:
        return False

    if getattr(run_retirement, "_lpl_spending_mode", None) == mode:
        return True                      # already pointed there

    original = getattr(run_retirement, "_lpl_spending_mode_original", None)
    if original is None:
        original = run_retirement.projection_settings
        run_retirement._lpl_spending_mode_original = original

    def with_spending_mode(settings: dict, last_age: int) -> dict:
        s = original(settings, last_age)
        # The caller's own value wins if they ever start passing one: the day
        # `projection_settings` learns about this key, this wrapper must stop
        # overriding it rather than quietly outrank the engine's own plumbing.
        s.setdefault("spending_mode", mode)
        return s

    run_retirement.projection_settings = with_spending_mode
    run_retirement._lpl_spending_mode = mode
    return True
