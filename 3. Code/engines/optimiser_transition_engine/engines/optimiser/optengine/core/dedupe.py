"""Kind-aware de-duplication (PROMPT rule 8, spec section 7 step 7): two books are the same when
sum|v - v'| / sum v <= tol (1%). A candidate is dropped when it repeats the CI or an earlier kept candidate, except that a
staged plan is never compared with the option it stages (its `parent`): it has the same final book by construction.
"""
from __future__ import annotations

from .solver import same_book


def dedupe(candidates: list, ci_positions, tol: float) -> tuple[list, list]:
    """candidates in priority order (each with.label,.positions,.parent). Returns (kept, notes)."""
    kept, notes = [], []
    for c in candidates:
        if same_book(c.positions, ci_positions, tol):
            notes.append(f"{c.label} dropped: same book as the CI (L1 <= {tol:.0%} of value)")
            continue
        twin = next((k for k in kept if k.label != c.parent and c.label != k.parent
                     and same_book(c.positions, k.positions, tol)), None)
        if twin is not None:
            notes.append(f"{c.label} dropped: same book as {twin.label} (L1 <= {tol:.0%} of value)")
            continue
        kept.append(c)
    return kept, notes


if __name__ == "__main__":     # self-check
    from types import SimpleNamespace as N

    import pandas as pd
    ci = pd.Series({"A": 100.0})
    a = N(label="Growth", positions=pd.Series({"B": 100.0}), parent=None)
    a2 = N(label="Balanced", positions=pd.Series({"B": 99.5, "A": 0.5}), parent=None)
    st = N(label="Staged (Growth)", positions=pd.Series({"B": 100.0}), parent="Growth")
    same_ci = N(label="Minimal", positions=pd.Series({"A": 100.0}), parent=None)
    k, n = dedupe([same_ci, a, a2, st], ci, 0.01)
    assert [x.label for x in k] == ["Growth", "Staged (Growth)"], [x.label for x in k]
    print("dedupe self-check: PASS")
