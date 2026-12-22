"""Where the sibling engines live (all in the same repository folder). No absolute paths."""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                      # comparison_engine/
REPO = ROOT.parent                      # the repository root holding every engine
BACKTEST = REPO / "backtest_engine"
RETIREMENT = REPO / "retirement_engine"
TRANSITION = REPO / "transition_engine"
TAX_ENGINE = RETIREMENT / "tax_engine"      # tax engine v2 (branch tax-engine-v2-latest): ONE copy, used by the back-test (B52) and the projection


def add(path: Path):
    p = str(path)
    if p not in sys.path:
        sys.path.insert(0, p)


def backtest():
    if TAX_ENGINE.exists():
        os.environ.setdefault("BT_TAX_ENGINE", str(TAX_ENGINE))   # the back-test looks here first (btengine/tax_v2.py)
    add(BACKTEST)


def retirement():
    add(RETIREMENT)
