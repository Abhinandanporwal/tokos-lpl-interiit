"""Compare two sets of candidates.csv files by (variant, household, label): the regression measure of the spec
(metrics within 1 bp, tax within $1, the same labels; books may differ because LPs have tied optima).

python tools/compare_candidates.py <dir_A> <dir_B> [--bp 1] [--usd 1]
Each dir holds <variant>/<household>/candidates.csv (tests/reference layout). Prints one row per household and a summary;
exit 1 when a label set differs or a gap is above tolerance.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

BP = ["expected_after_tax_return", "CVaR95_pct", "VaR95_pct", "prob_loss_gt_L"]   # compared in basis points
USD = ["transition_tax", "transition_cost"]                                       # compared in dollars


def _read(f: Path) -> pd.DataFrame:
    return pd.read_csv(f) if f.exists() and f.stat().st_size > 5 else pd.DataFrame({"label": pd.Series(dtype=str)})


def compare(a: Path, b: Path, bp_tol: float, usd_tol: float) -> tuple[pd.DataFrame, bool]:
    rows, ok = [], True
    for fa in sorted(a.glob("*/*/candidates.csv")):
        rel = fa.parent.relative_to(a)
        fb = b / rel / "candidates.csv"
        if not fb.exists():
            rows.append({"run": rel.as_posix(), "labels": "missing in B"})
            ok = False
            continue
        A, B = _read(fa).set_index("label"), _read(fb).set_index("label")
        only_a, only_b = sorted(set(A.index) - set(B.index)), sorted(set(B.index) - set(A.index))
        common = sorted(set(A.index) & set(B.index))
        r = {"run": rel.as_posix(), "n_A": len(A), "n_B": len(B),
             "labels": "same" if not (only_a or only_b) else f"only A {only_a}; only B {only_b}"}
        for c in BP:
            if c in A and c in B and common:
                r[f"{c}_bp"] = float((A.loc[common, c].astype(float) - B.loc[common, c].astype(float)).abs().max() * 1e4)
        for c in USD:
            if c in A and c in B and common:
                r[f"{c}_usd"] = float((A.loc[common, c].astype(float) - B.loc[common, c].astype(float)).abs().max())
        worst_bp = max([v for k, v in r.items() if k.endswith("_bp")] or [0.0])
        worst_usd = max([v for k, v in r.items() if k.endswith("_usd")] or [0.0])
        r["pass"] = r["labels"] == "same" and worst_bp <= bp_tol and worst_usd <= usd_tol
        ok &= r["pass"]
        rows.append(r)
    return pd.DataFrame(rows), ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--bp", type=float, default=1.0)
    ap.add_argument("--usd", type=float, default=1.0)
    x = ap.parse_args()
    df, ok = compare(Path(x.a), Path(x.b), x.bp, x.usd)
    with pd.option_context("display.width", 250, "display.max_columns", 30, "display.max_colwidth", 80):
        print(df.round(3).to_string(index=False))
    print("PASS" if ok else "FAIL", f"({int(df['pass'].sum()) if 'pass' in df else 0}/{len(df)} runs within {x.bp} bp / ${x.usd})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
