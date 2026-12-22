"""Phase 2 gate: optengine's steps 1-5 vs the frozen v4.3 reference, file by file.

python tools/compare_steps.py [household...] [--variant main]   (default: every household of the variant)

optengine's objects are written with the reference's own Dumper (same layout: r/intake, r/screen, r/market, tree.json), then
every CSV is compared (numbers within rtol 1e-9, text exactly), every array by hash (allclose fallback), and every scalar
leaf of tree.json. Prints one line per household and the first differences; exit 1 on any difference not in EXPECTED.
Never imports v4.3 (the Dumper import does not load it).
"""
from __future__ import annotations

import argparse
import re
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = Path(__import__("os").environ.get("OPTENGINE_DATA_ROOT") or ROOT.parents[1])   #: the folder holding the *_FINAL data packages (: $OPTENGINE_DATA_ROOT first, as tests/_paths.py)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from _dumper import Dumper  # noqa: E402  (the v4.3 reference's serialiser, no v4.3 import)
from optengine import Engine  # noqa: E402
from optengine.config import from_v43  # noqa: E402

#: the oracle is the frozen v4.3 reference kept in  (old data); the inputs are the same households upgraded to the
# FINAL schemas (tools/upgrade_inputs.py, tests/fixtures_final). Run with D9 off (from_v43 of the main reference).
REF = ROOT.parent / "Optimization_Engine_V1.0" / "tests" / "reference"
FINAL_INPUTS = ROOT / "tests" / "fixtures_final"
# owner-approved data changes (15 Nov 2026) that move these households' tax (and so screening / market inputs): reported
TAX_CHANGED = {"GEN_4306": "AR top rate 3.9% -> 3.7% (S1)", "GEN_4307": "DC std 15,000/30,000 -> 16,100/32,200 (S1)",
               "GEN_4309": "WI std 13,930/25,890 -> 13,960/25,840 (S1)"}
NEW_ANNUITY_LEAF = (r"^/intake/annuities/[^/]+/(annuitant|income_start_age|annual_income_amount|payout_option|"
                    r"period_certain_years|survivor_percent|income_cola(/.*)?|rider_rollup_rate|rider_rollup_end_age|"
                    r"payout_rate_by_age(/.*)?|guaranteed_minimum_crediting_rate|premium_bonus_rate|indexed_terms(/.*)?)$")
NEW_COLUMNS = {"r/intake/accounts.csv": {"plan_fee_rate", "plan_fee_amount", "plan_fee_known"},
               "r/intake/pi_accounts.csv": {"plan_fee_rate", "plan_fee_amount", "plan_fee_known"}}
RTOL, ATOL = 1e-9, 1e-12
# documented, expected differences: (household or "*", file or tree path prefix) -> reason
EXPECTED = {
    ("FIX_4302", "r/intake/lots.csv:exit_flags"): "optengine drops the obsolete 'lot not sold' flag once the annuity default "
                                                   "prices the lot (CHANGES.md, v4.3 issue)",
}


# owner decision Q3 (16 Nov 2026): the emergency reserve is the LARGER of the persona's stated value and the 3/6-month rule (v4.3 let the
# rule overwrite a larger stated value). So these four leaves may differ from v4.3 only by a HIGHER reserve, nothing else changing.
RESERVE_LEAVES = {"/intake/household/emergency_reserve", "/intake/household/near_liquidity_need"}
RESERVE_TEXT_LEAF = re.compile(r"^/intake/checks/\d+/\d+$")


def _first_amount(s) -> float | None:
    m = re.match(r"^(?:need )?([\d,]+(?:\.\d+)?)(?= (?:due|vs))", s) if isinstance(s, str) else None
    return float(m.group(1).replace(",", "")) if m else None


def _reserve_rise_only(a, b) -> bool:
    """True when b differs from a only by a higher reserve amount (a number, or the leading amount of the liquidity text)."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return b >= a
    fa, fb = _first_amount(a), _first_amount(b)
    if fa is None or fb is None or fb < fa:
        return False
    mask = lambda s: re.sub(r"^(need )?[\d,]+(?:\.\d+)?", r"\1#", s)
    return mask(a) == mask(b)


def inputs_of(household: str) -> tuple[Path, Path]:
    d = FINAL_INPUTS / household
    return next(d.glob("persona_*.json")), next(d.glob("current_investment_*.json"))


def dump_ctx(ctx, out: Path) -> dict:
    d = Dumper(out)
    t = ctx.models.tax
    keep = {"intake": ctx.profile.intake, "screen": ctx.universe.screen, "market": ctx.market.mi,
            "tax": {"base_income": t.base_income(), "base_tax": t.base_tax, "fed_rate": t.federal_bracket_rate(), "rates": t.marginal_rates(),
                    "retirement": t.retirement, "retirement_year": t.retirement_year},
            "price_repairs": ctx.data.repairs, "weekly": ctx.market.weekly}
    return d.plain(keep, "r")


def _cmp_csv(a: Path, b: Path, new_cols: set = frozenset()) -> list[str]:
    A, B = pd.read_csv(a, index_col=0, low_memory=False), pd.read_csv(b, index_col=0, low_memory=False)
    B = B[[c for c in B.columns if c not in new_cols]]      #  columns the v4.3 oracle cannot have
    out = []
    if list(A.columns) != list(B.columns):
        out.append(f"columns differ: only ref {sorted(set(A.columns) - set(B.columns))}, only optengine "
                   f"{sorted(set(B.columns) - set(A.columns))}")
    if A.shape[0] != B.shape[0] or not A.index.astype(str).equals(B.index.astype(str)):
        out.append(f"rows differ: ref {A.shape[0]} vs optengine {B.shape[0]}")
        return out
    for c in [c for c in A.columns if c in B.columns]:
        x, y = A[c], B[c]
        if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
            xv, yv = x.to_numpy(float), y.to_numpy(float)
            bad = ~(np.isclose(xv, yv, rtol=RTOL, atol=ATOL) | (np.isnan(xv) & np.isnan(yv)))
        else:
            bad = ~((x.astype(str) == y.astype(str)) | (x.isna() & y.isna())).to_numpy()
        if bad.any():
            i = int(np.flatnonzero(bad)[0])
            out.append(f"{c}: {int(bad.sum())} rows differ, e.g. row {A.index[i]}: ref {x.iloc[i]!r} vs optengine {y.iloc[i]!r}")
    return out


def _leaves(x, p=""):
    if isinstance(x, dict):
        if "$frame" in x or "$array" in x or "$unserialised" in x:
            return
        for k, v in x.items():
            yield from _leaves(v, f"{p}/{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _leaves(v, f"{p}/{i}")
    else:
        yield p, x


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return bool(np.isclose(a, b, rtol=RTOL, atol=ATOL)) or (a != a and b != b)
    return a == b


def compare_household(h: str, variant: str = "main", eng: Engine | None = None) -> tuple[int, list[str]]:
    """eng: reuse an Engine (step 2 cached) whose config equals this reference's; default: a fresh Engine."""
    R = REF / variant / h
    v43 = json.loads((R / "reference.json").read_text(encoding="utf-8"))
    cfg, notes = from_v43(v43["config"])
    per, ci = inputs_of(h)
    if eng is None:
        eng = Engine(DATA_ROOT, full_config=cfg)
    elif eng.config != cfg:
        raise ValueError(f"{h}: the shared Engine's config differs from the reference's")
    ctx = eng.prepare(per, ci)
    diffs = []
    with tempfile.TemporaryDirectory() as tmp:
        T = Path(tmp)
        tree_b = dump_ctx(ctx, T)
        tree_a = json.loads((R / "tree.json").read_text(encoding="utf-8"))
        n = 0
        for sub in ("intake", "screen", "market", "tax", "price_repairs.csv", "weekly.csv"):
            for fa in sorted((R / "r").glob(f"{sub}/**/*.*")) + ([R / "r" / sub] if sub.endswith(".csv") else []):
                if not fa.is_file() or fa.suffix not in (".csv", ".npy"):
                    continue
                rel = fa.relative_to(R).as_posix()
                fb = T / rel
                n += 1
                if not fb.exists():
                    diffs.append(f"{rel}: missing in optengine")
                    continue
                if fa.suffix == ".npy":
                    a, b = np.load(fa), np.load(fb)
                    if a.shape != b.shape or not np.allclose(a, b, rtol=RTOL, atol=ATOL, equal_nan=True):
                        diffs.append(f"{rel}: array differs (shape {a.shape} vs {b.shape})")
                    continue
                for d in _cmp_csv(fa, fb, NEW_COLUMNS.get(rel, set())):
                    col = d.split(":")[0]
                    if (h, f"{rel}:{col}") in EXPECTED or ("*", f"{rel}:{col}") in EXPECTED:
                        continue
                    if rel == "r/screen/criteria.csv" and col == "persona_value":      # Q3: the liquidity line shows the higher reserve
                        m = re.search(r"ref '(.*)' vs optengine '(.*)'", d)
                        if m and _reserve_rise_only(m.group(1), m.group(2)):
                            continue
                    diffs.append(f"{rel}: {d}")
        la = dict(_leaves({k: tree_a[k] for k in ("intake", "screen", "market", "tax")}))
        lb = dict(_leaves({k: tree_b[k] for k in ("intake", "screen", "market", "tax")}))
        for k in sorted(set(la) | set(lb)):
            if k not in la and re.match(NEW_ANNUITY_LEAF, k):    # CI_FINAL annuity fields v4.3 never had (null in the inputs)
                continue
            if k in la and k in lb and (k in RESERVE_LEAVES or RESERVE_TEXT_LEAF.match(k)) and not _same(la[k], lb[k]) \
                    and _reserve_rise_only(la[k], lb[k]):
                continue
            if k not in lb or k not in la or not _same(la[k], lb[k]):
                diffs.append(f"tree{k}: ref {la.get(k, '<absent>')!r} vs optengine {lb.get(k, '<absent>')!r}")
    return n, diffs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("households", nargs="*")
    ap.add_argument("--variant", default="main")
    a = ap.parse_args()
    hs = a.households or sorted(p.name for p in (REF / a.variant).iterdir() if (p / "reference.json").exists())
    bad = 0
    for h in hs:
        n, diffs = compare_household(h, a.variant)
        exp = h in TAX_CHANGED and bool(diffs)
        bad += bool(diffs) and not exp
        print(f"{'PASS' if not diffs else ('EXPECTED' if exp else 'FAIL')} {a.variant}/{h}: {n} files compared, {len(diffs)} differences"
              + (f" ({TAX_CHANGED[h]})" if exp else ""))
        for d in diffs[:12]:
            print("   ", d[:300])
    print(f"{len(hs) - bad}/{len(hs)} households identical or differing only by an approved data change (steps 1-5)")
    if TAX_CHANGED:
        print("Households with an approved tax-data change differ by design: " + "; ".join(f"{k}: {v}" for k, v in TAX_CHANGED.items()))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
