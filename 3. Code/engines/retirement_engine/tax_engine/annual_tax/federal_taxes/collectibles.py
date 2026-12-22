"""Collectibles ("28% rate gain") for the annual federal calculation (added 18 Nov 2026).

The rule (26 U.S.C. 1(h)): a long-term gain on a collectible (section 1(h)(5): any work of art, rug, antique, metal or gem, stamp, coin,...) is taxed at the filer's ORDINARY rate, but never above 28%.
The 28% is a cap, not a flat rate; a short-term gain on a collectible is ordinary income and is not touched here. Our data holds the cap (`collectibles_max_rate` 0.28, FED-03, 2026, evidence tier 6; also 2025, tier 3)
and the worksheet step rates, but NOT the worksheet's stacking logic or the statute text: the structure below is the statute's (1)(A) to (1)(F), written from the law, and every result says so (assumption code `collectibles_rule_from_statute_structure`).

Two pieces live here:
  * `collectibles_28pct_gain(...)`: the "28% rate gain" of the Schedule D worksheet: the net collectibles gain, reduced by the long-term capital loss carryover and by any net short-term capital loss, never below zero and never more than the net long-term gain.
  * (the tax itself is `federal.capital_gain_tax_with_collectibles`, called by the bounded federal calculation)
"""
from __future__ import annotations

from decimal import Decimal

ZERO = Decimal(0)


def collectibles_28pct_gain(collectibles_net, prior_long_loss, short_net, preferential_gain):
    """The 28% rate gain, Schedule D worksheet logic.

    collectibles_net   sum of the year's long-term collectibles gains and losses (signed)
    prior_long_loss    long-term capital loss carryover, a positive number
    short_net          net short-term result INCLUDING its own carryover (Schedule D line 7), signed
    preferential_gain  the net long-term gain after all netting (>= 0): the 28% gain can never be more than this
    """
    for name, value in (('collectibles_net', collectibles_net), ('prior_long_loss', prior_long_loss), ('short_net', short_net), ('preferential_gain', preferential_gain)):
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValueError(name + ' must be a finite Decimal')
    if prior_long_loss < ZERO or preferential_gain < ZERO:
        raise ValueError('prior_long_loss and preferential_gain must be nonnegative')
    reduced = collectibles_net - prior_long_loss - max(ZERO, -short_net)
    return max(ZERO, min(reduced, preferential_gain))
