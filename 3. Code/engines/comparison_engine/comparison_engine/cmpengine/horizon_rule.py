"""THE ONE PLACE of the planning-horizon and checkpoint rule of the engines (the lead's decision of 29 Nov 2026, version  and later). Every engine carries an IDENTICAL copy of this file
(the SHA-256 of the file is stated in each version's WHAT_CHANGED note; a copy whose hash differs has drifted), so the engines cannot drift apart again (the old end ages were 95 in the comparison engine, 100 elsewhere).

The rule (lead's words of 29 Nov 2026):
  * H = the client's mortality horizon: the age at which the chance that someone in the household is still alive falls to 10% (annuitant mortality basis; bands 25% / 10% / 5%),
    computed by the synthetic package `annuity_synth` (SYNTHETIC_ANNUITY_LONGEVITY v2.1, data folder data/synthetic_annuity_longevity_2026-11-29).
  * Checkpoints = 60, 70, 80, 90 and H. 100 is shown ONLY when H is below 100; when H is 100 or more, H is shown and 100 is not.
  * A checkpoint at or below the client's present age is NOT APPLICABLE (shown as such, never as a trivial 100%).
  * A projection runs to last_age = the later of H and 100. The comparison engine decides at this last age.
  * The gate checks 80, 90 and the last age.
  * Withdrawals start at the persona's mandatory field `retirement.withdrawal_start_age`; this module does not choose it.
  * Lifetime success is reported "to the last age" (survival beyond the last age is at most about 10%, so the cut-off overstates it a little).
Without the package (or if it fails) `horizon` returns None and the caller uses its own default end age (`pipeline.py` maps `auto` to 100 then); nothing here changes then.
"""
FIXED_CHECKPOINTS = (60, 70, 80, 90)
GATE_FIXED = (80, 90)
FLOOR_LAST_AGE = 100
LABEL = "synthetic (SYNTHETIC_ANNUITY_LONGEVITY v2.1)"


def horizon(synth, persona, valuation_date=None, band="base"):
    """H (an integer age) for one persona, or None when no package is available"""
    if synth is None:
        return None
    h = synth.household(persona, valuation_date)
    return int(synth.longevity.horizon(h, band))


def last_age(H):
    """the age a projection runs to and the comparison engine decides at"""
    return None if H is None else max(FLOOR_LAST_AGE, int(H))


def checkpoints(H):
    """the ages to report, ascending, WITHOUT applicability (use report to mark the ones already passed)"""
    if H is None:
        return list(FIXED_CHECKPOINTS) + [FLOOR_LAST_AGE]
    ages = set(FIXED_CHECKPOINTS) | {int(H)}
    if H < FLOOR_LAST_AGE:
        ages.add(FLOOR_LAST_AGE)
    return sorted(a for a in ages if a <= last_age(H))


def gate_ages(H):
    """the ages the gate checks: 80, 90 and the last age"""
    la = last_age(H) if H is not None else FLOOR_LAST_AGE
    return [a for a in GATE_FIXED] + [la]


def report(age, H):
    """{'horizon', 'last_age', 'ages': [...], 'not_applicable': [ages at or below the present age], 'applicable': [...]}"""
    ages = checkpoints(H)
    na = [a for a in ages if a <= age]
    return {"horizon": H, "last_age": last_age(H) if H is not None else FLOOR_LAST_AGE, "ages": ages, "not_applicable": na, "applicable": [a for a in ages if a > age], "label": LABEL}
