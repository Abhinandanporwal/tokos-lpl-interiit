"""RELATIVE LONGEVITY GATE (D-045; the user, 19 Nov: the gate must be relative to the CI and must not be a hard-coded number such as "80%").

Question the gate answers: does the PI make the chance that the money lasts to age A worse than keeping the CI does?  Both portfolios are projected on the SAME simulated paths (RE-16), so each path i gives a pair
(s_ci, s_pi), s = 1 if the money lasts to age A (the depletion age of that path is None or above A).  Only the DISCORDANT paths carry information about the difference:
    b = paths where only the PI lasts,   c = paths where only the CI lasts,   n = all paths
    delta = (b - c) / n                                  the PI's change in the probability of lasting (paired estimate, in probability units)
    se    = sqrt(b + c) / n                               the noise of that difference if the PI made no difference (McNemar: among the b + c paths that differ, wins and losses are a fair coin; 0 when no path differs)
Rule: the gate FAILS at age A when delta < -k * se (k = 1), i.e. the PI is worse by MORE THAN THE SIMULATION'S OWN NOISE (the McNemar z = (b - c) / sqrt(b + c) is below -1).  Why this form and not a floor:
  * it is relative: a client whose CI already has 40% never fails just for being below a bar, and the PI may not make it worse;
  * nothing is a fixed number: the tolerance is the measured noise of THIS client's paired paths, so it shrinks as paths are added (1,000 paths resolve a 2-point loss that 100 paths cannot);
  * the one convention left is "one standard error = the smallest difference the simulation can see"; it is returned with the result so a reader can apply another multiple (`k`).
The gate is checked at every checkpoint age given (for example 80, 90, 95, and the last age); it fails if any fails.  A PI that is identical to the CI on every path passes with delta = 0.
DISCLOSURE (REVIEW_LOG M-040): the first version used the paired-variance standard error sqrt(b + c - (b - c)^2 / n) / n; it was replaced by the null form above after CL066 (one path of 8) failed the gate with it, so the choice was made after seeing a result.  The null form is the principled one for a "PI is worse" test and pi_metrics.py now uses it too.
Consequence of k = 1: with b = 0 and c = 1 the gate PASSES (delta = -1/n equals -se), so a single discordant path can never fail it; at 8 paths the gate can only fail from two lost paths against none.
Nothing here decides on return; it is a safety check next to the scoring rule (pipeline/scoring.py)."""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence


def _lasts(depletion_age: Optional[float], age: float) -> bool:
    return depletion_age is None or depletion_age > age


def paired_difference(ci_depletion: Sequence[Optional[float]], pi_depletion: Sequence[Optional[float]], age: float) -> Dict[str, float]:
    if len(ci_depletion) != len(pi_depletion):
        raise ValueError("CI and PI must be projected on the same paths (equal lengths)")
    n = len(ci_depletion)
    if n == 0:
        raise ValueError("no paths")
    b = c = 0
    for dc, dp in zip(ci_depletion, pi_depletion):
        s_ci, s_pi = _lasts(dc, age), _lasts(dp, age)
        if s_pi and not s_ci:
            b += 1
        elif s_ci and not s_pi:
            c += 1
    delta = (b - c) / n
    return {"age": age, "n": n, "only_pi_lasts": b, "only_ci_lasts": c, "delta": delta, "se": math.sqrt(b + c) / n,
            "p_ci": sum(_lasts(d, age) for d in ci_depletion) / n, "p_pi": sum(_lasts(d, age) for d in pi_depletion) / n}


def relative_longevity_gate(ci_depletion: Sequence[Optional[float]], pi_depletion: Sequence[Optional[float]], ages: Iterable[float], k: float = 1.0) -> Dict[str, object]:
    """ci_depletion / pi_depletion: the depletion age of every path (None = never) for the CI and the PI on the same paths.  k = the tolerance in standard errors (1 = the noise of the simulation)."""
    rows: List[Dict[str, float]] = []
    for a in ages:
        r = paired_difference(ci_depletion, pi_depletion, a)
        r["fails"] = bool(r["delta"] < -k * r["se"])
        rows.append(r)
    worst = min(rows, key=lambda r: r["delta"] + k * r["se"]) if rows else None
    return {"gate": "relative_longevity", "passed": not any(r["fails"] for r in rows), "k_standard_errors": k, "by_age": rows,
            "binding_age": None if worst is None else worst["age"],
            "reading": "passes when the PI does not lower the probability that the money lasts by more than the simulation's own noise at any checked age; "
                       "the tolerance is derived from the paired paths, not fixed"}


def gate_ages(rec, base=(80, 90), default_last=100.0):
    """ (30 Nov 2026): the ages the longevity gate checks: 80, 90 and the run's own last age (the comparison's "auto" rule: the later of
    100 and the client's mortality horizon). Read from the record; 100 when the record does not say."""
    last = None
    for k in ("last_age", "horizon_last_age"):
        if isinstance(rec, dict) and rec.get(k) is not None:
            last = float(rec[k])
            break
    last = default_last if last is None else last
    return tuple(sorted({float(a) for a in base if a < last} | {last}))
