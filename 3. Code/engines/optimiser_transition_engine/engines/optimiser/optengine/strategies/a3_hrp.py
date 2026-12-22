"""A3 HRP: hierarchical risk parity sleeve weights, tracked with lambda in {5, 25, 100} (see _a3.py)."""
from __future__ import annotations

from ._a3 import build_a3, hrp_weights

NAME = "a3_hrp"
KIND = "allocator"
NEEDS = "the covariance of at least 2 buyable funds"


def applies(ctx):
    return True, ""


def build(ctx, deps) -> list:
    return build_a3(ctx, deps, NAME, "HRP", hrp_weights, KIND)
