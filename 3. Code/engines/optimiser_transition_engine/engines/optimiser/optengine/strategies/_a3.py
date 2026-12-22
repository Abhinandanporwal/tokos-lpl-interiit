"""A3 weights (v4.3 allocators.py, copied): hierarchical risk parity and equal risk contribution on the market model's
shrunk covariance of the buyable funds; fund weights summed per sleeve and tracked with lambda in {5, 25, 100}."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ._common import buyable_funds, lambdas, sleeves, track


def hrp_weights(cov: pd.DataFrame) -> pd.Series:
    """Single-linkage clustering on sqrt((1 - rho) / 2), quasi-diagonal order, recursive bisection with inverse-variance
    cluster weights (Lopez de Prado 2016)."""
    from scipy.cluster.hierarchy import leaves_list, linkage
    from scipy.spatial.distance import squareform
    sd = np.sqrt(np.diag(cov.values))
    corr = cov.values / np.outer(sd, sd)
    dist = np.sqrt(np.clip((1 - corr) / 2, 0, None))
    np.fill_diagonal(dist, 0.0)
    order = leaves_list(linkage(squareform(dist, checks=False), method="single"))
    names = list(cov.index[order])
    w = pd.Series(1.0, index=names)

    def cvar(items):
        c = cov.loc[items, items].values
        iv = 1 / np.diag(c)
        iv = iv / iv.sum()
        return float(iv @ c @ iv)

    stack = [names]
    while stack:
        items = stack.pop()
        if len(items) < 2:
            continue
        half = len(items) // 2
        a, b = items[:half], items[half:]
        va, vb = cvar(a), cvar(b)
        alpha = 1 - va / (va + vb)
        w[a] *= alpha
        w[b] *= 1 - alpha
        stack += [a, b]
    return w / w.sum()


def erc_weights(cov: pd.DataFrame) -> pd.Series:
    """min 1/2 x' S x - (1/n) sum log x, then normalise (Maillard, Roncalli & Teiletche 2010)."""
    import cvxpy as cp
    n = len(cov)
    S = cov.values
    S = (S + S.T) / 2 + 1e-10 * np.eye(n)
    x = cp.Variable(n, pos=True)
    pr = cp.Problem(cp.Minimize(0.5 * cp.quad_form(x, cp.psd_wrap(S)) - cp.sum(cp.log(x)) / n))
    pr.solve(solver=cp.CLARABEL)
    w = np.maximum(np.asarray(x.value).ravel(), 0)
    return pd.Series(w / w.sum(), index=cov.index)


def build_a3(ctx, deps, strategy: str, name: str, fn, kind: str) -> list:
    core = deps.core
    funds = buyable_funds(core.prob, core.screen)
    if len(funds) < 2:
        return deps.skip(f"A3 {name} skipped: fewer than 2 buyable funds")
    try:
        w = fn(core.mi.sigma.loc[funds, funds])
    except Exception as e:  # noqa: BLE001  (v4.3: a failed weight solve skips the allocator with a note)
        return deps.skip(f"A3 {name} skipped: {type(e).__name__}: {e}")
    sl = sleeves(core.screen)
    ws = w.groupby(sl.reindex(w.index).fillna("other")).sum()
    out, notes = track(core, deps.ci_eval, strategy, kind, f"A3 {name}", {"by": "sleeve", "w": ws.to_dict()},
                       lambdas(ctx, strategy), flags=[f"{name} on {len(funds)} buyable funds, tracked as {len(ws)} sleeve weights"],
                       finisher=deps.finisher, allocator=f"A3-{name}")
    deps.notes += notes
    return out
