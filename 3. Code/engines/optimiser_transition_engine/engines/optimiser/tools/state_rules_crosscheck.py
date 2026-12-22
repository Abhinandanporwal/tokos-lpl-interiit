""" decision S1 (owner, 15 Nov 2026): keep the compiled state rules, report every value that differs from the new
official rows in TAX_DATA_FINAL current_values.csv. Read-only; changes go through the owner.

python tools/state_rules_crosscheck.py [--data-root <root>]   -> docs/STATE_RULES_CROSSCHECK.md + tests/state_rules_crosscheck.csv

Compared per state and filing status (single, mfj, hoh):
  brackets: the ordinary schedule's rates and thresholds (surtax rows excluded; compiled 'surtax' is separate)
  std: the standard deduction (compiled 'federal' = the federal amount, not compared)
New rows: not evidence-only, not superseded, not blank; the 2026 rows, else the latest earlier year; one source family
(recommended first, then the best tier); rows filed under 'all' / 'not_applicable' / 'n/a' apply to every filing status.
Result: match / DIFFERENT / not comparable (with the reason) / no row.
"""
from __future__ import annotations

import argparse
import re
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "optengine" / "data" / "reference" / "state_rules" / "rules"
FS = ("single", "mfj", "hoh")
ANY_FS = ("all", "not_applicable", "n/a")


def usable(cv: pd.DataFrame) -> pd.DataFrame:
    u = cv[(cv.evidence_only != "1") & (cv.superseded_by == "") & ~cv.value.isin(["", "null"])].copy()
    u["tier_n"] = pd.to_numeric(u.tier, errors="coerce").fillna(99)
    u["num"] = pd.to_numeric(u.value, errors="coerce")
    return u


def latest_one_family(x: pd.DataFrame) -> pd.DataFrame:
    if x.empty:
        return x
    years = sorted({y for y in x.tax_year if y.isdigit() and y <= "2026"}, reverse=True)
    x = x[x.tax_year == years[0]] if years else x
    fam = x.groupby("source_family").agg(rec=("recommended", lambda v: (v == "1").mean()), tier=("tier_n", "min"),
                                         n=("row_id", "size"))
    best = fam.sort_values(["rec", "tier", "n"], ascending=[False, True, False]).index[0]
    return x[x.source_family == best]


def fs_rows(u: pd.DataFrame, st: str, topic: str, params, fs: str) -> pd.DataFrame:
    x = u[(u.jurisdiction == st) & (u.topic_id == topic) & u.param.isin(params)]
    own = x[x.filing_status == fs]
    return own if len(own) else x[x.filing_status.isin(ANY_FS)]


def check_brackets(u, st, fs, compiled):
    x = fs_rows(u, st, "ST-01", ("bracket_rate", "bracket_lower", "bracket_upper"), fs)
    x = x[~x.condition.str.contains("surtax|surcharge|additional", case=False)]
    x = latest_one_family(x)
    if x.empty:
        return "no row", "", ""
    rates = sorted(set(x[x.param == "bracket_rate"].num.dropna().round(6)))
    lows = sorted(set(x[x.param == "bracket_lower"].num.dropna().round(2)) - {0.0})
    ups = sorted(set(x[x.param == "bracket_upper"].num.dropna().round(2)))
    thr = lows or ups[:max(len(rates) - 1, 0)]
    c_rates = sorted({round(float(r), 6) for _, r in compiled})
    c_thr = sorted({round(float(lo), 2) for lo, _ in compiled} - {0.0})
    new = f"rates {rates} thresholds {thr} ({x.source_family.iloc[0]}, {x.tax_year.iloc[0]}, tier {int(x.tier_n.max())})"
    ids = ",".join(x.row_id)
    if not rates or (len(thr) != len(rates) - 1):
        return "not comparable", new + " (incomplete schedule)", ids
    same = rates == c_rates and thr == c_thr
    return ("match" if same else "DIFFERENT"), new + f" vs compiled rates {c_rates} thresholds {c_thr}", ids


TOP_PARAMS = ("flat_rate", "ordinary_income_max_rate")
SURTAX_THR = ("surtax_threshold", "surtax_threshold_taxable_income", "surcharge_threshold")
SURTAX_RATE = ("surtax_rate", "surtax_rate_on_income_over_threshold")


def _official(x):
    """2026 rows of tier 1-2 only (the strength the owner acts on); one source family."""
    x = x[(x.tax_year == "2026") & (x.tier_n <= 2)]
    return latest_one_family(x) if len(x) else x


def check_top_rate(u, st, compiled_brackets):
    """ (advisor review): flat-rate and top-rate rows (Arkansas's approved change came from ordinary_income_max_rate)."""
    x = _official(u[(u.jurisdiction == st) & (u.topic_id == "ST-01") & u.param.isin(TOP_PARAMS)])
    if x.empty:
        return "no row", "", ""
    new = sorted(set(x.num.dropna().round(6)))
    tops = {fs: round(float(b[-1][1]), 6) for fs, b in compiled_brackets.items() if b}
    det = f"{', '.join(f'{v:.4%}' for v in new)} ({x.source_family.iloc[0]}, 2026, tier {int(x.tier_n.max())}) vs compiled top {tops}"
    if len(new) != 1:
        return "not comparable", det + " (several values)", ",".join(x.row_id)
    return ("match" if all(abs(t - new[0]) < 1e-9 for t in tops.values()) else "DIFFERENT"), det, ",".join(x.row_id)


def check_surtax(u, st, compiled_surtax):
    xt = _official(u[(u.jurisdiction == st) & (u.topic_id == "ST-01") & u.param.isin(SURTAX_THR)])
    xr = _official(u[(u.jurisdiction == st) & (u.topic_id == "ST-01") & u.param.isin(SURTAX_RATE)])
    if xt.empty and xr.empty:
        return "no row", f"compiled {compiled_surtax}", ""
    thr = sorted(set(xt.num.dropna().round(2)))
    rate = sorted(set(xr.num.dropna().round(6)))
    c_thr = sorted({float(v) for s_ in compiled_surtax for v in (s_.get("over") or {}).values()})
    c_rate = sorted({round(float(s_["rate"]), 6) for s_ in compiled_surtax if "rate" in s_})
    det = f"threshold {thr} rate {rate} (2026, tier 1-2) vs compiled threshold {c_thr} rate {c_rate}"
    ok = (not thr or thr == c_thr) and (not rate or rate == c_rate)
    return ("match" if ok else "DIFFERENT"), det, ",".join(list(xt.row_id) + list(xr.row_id))


def check_std(u, st, fs, compiled_std):
    if compiled_std in (None, "federal") or (isinstance(compiled_std, dict) and compiled_std.get(fs) is None):
        return "not compared", f"compiled {compiled_std!r}", ""
    c = float(compiled_std[fs] if isinstance(compiled_std, dict) else compiled_std)
    x = latest_one_family(fs_rows(u, st, "ST-02", ("standard_deduction",), fs))
    x = x[x.num.notna()]
    if x.empty:
        return "no row", f"compiled {c:,.0f}", ""
    vals = sorted(set(x.num.round(2)))
    new = f"{', '.join(f'{v:,.0f}' for v in vals)} ({x.source_family.iloc[0]}, {x.tax_year.iloc[0]}, tier {int(x.tier_n.max())})"
    if len(vals) > 1:
        return "not comparable", new + f" (several values) vs compiled {c:,.0f}", ",".join(x.row_id)
    return ("match" if abs(vals[0] - c) < 0.5 else "DIFFERENT"), new + f" vs compiled {c:,.0f}", ",".join(x.row_id)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", default=__import__("os").environ.get("OPTENGINE_DATA_ROOT") or str(ROOT.parents[1]))   #: $OPTENGINE_DATA_ROOT first
    a = ap.parse_args()
    cv = pd.read_csv(Path(a.data_root) / "TAX_DATA_FINAL" / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv",
                     dtype=str, keep_default_na=False)
    u = usable(cv)
    rows = []
    for f in sorted(RULES.glob("*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        st = r["state"]
        if not r.get("income_tax", True):
            rows.append({"state": st, "fs": "all", "item": "income tax", "result": "not compared", "detail": "no income tax", "rows": ""})
            continue
        res, det, ids = check_top_rate(u, st, r.get("brackets") or {})
        rows.append({"state": st, "fs": "all", "item": "top / flat rate", "result": res, "detail": det, "rows": ids})
        res, det, ids = check_surtax(u, st, r.get("surtax") or [])
        rows.append({"state": st, "fs": "all", "item": "surtax", "result": res, "detail": det, "rows": ids})
        for fs in FS:
            br = (r.get("brackets") or {}).get(fs)
            if br:
                res, det, ids = check_brackets(u, st, fs, br)
                rows.append({"state": st, "fs": fs, "item": "brackets", "result": res, "detail": det, "rows": ids})
            res, det, ids = check_std(u, st, fs, r.get("std"))
            rows.append({"state": st, "fs": fs, "item": "std", "result": res, "detail": det, "rows": ids})
    d = pd.DataFrame(rows)
    # strength of the new row: an official 2026 row (tier 1-2) is actionable; an older or weaker row is information only
    def strength(det):
        m = re.search(r"\(([a-z_0-9]+), (\d{4}|undated), tier (\d+)\)", det or "")
        return "official 2026 (tier 1-2)" if m and m.group(2) == "2026" and int(m.group(3)) <= 2 else "older / weaker row"
    d["new_row"] = [strength(x) if r == "DIFFERENT" else "" for x, r in zip(d.detail, d.result)]
    d.to_csv(ROOT / "tests" / "state_rules_crosscheck.csv", index=False)
    diff = d[d.result == "DIFFERENT"].sort_values(["new_row", "state", "item", "fs"])
    summ = d.groupby(["item", "result"]).size().unstack(fill_value=0)
    lines = ["# State rules cross-check (V1.1, TAX_DATA_FINAL)", "",
             "Generated by `tools/state_rules_crosscheck.py`: the compiled state rules against the new official rows. "
             "Read-only; changes need the owner's decision.", "", "## Summary", "", "| item | " + " | ".join(summ.columns) + " |",
             "|---|" + "---|" * len(summ.columns)]
    lines += [f"| {i} | " + " | ".join(str(v) for v in summ.loc[i]) + " |" for i in summ.index]
    for grp, g in diff.groupby("new_row", sort=False):
        lines += ["", f"## Differences, new row {grp} ({len(g)})", "", "| state | fs | item | new vs compiled | rows |", "|---|---|---|---|---|"]
        lines += [f"| {r.state} | {r.fs} | {r.item} | {r.detail} | {r.rows[:80]} |" for r in g.itertuples()]
    nc = d[d.result == "not comparable"]
    lines += ["", f"## Not comparable ({len(nc)})", "", "| state | fs | item | detail |", "|---|---|---|---|"]
    lines += [f"| {r.state} | {r.fs} | {r.item} | {r.detail} |" for r in nc.itertuples()]
    (ROOT / "docs" / "STATE_RULES_CROSSCHECK.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(summ.to_string())
    print(f"{len(diff)} differences; see docs/STATE_RULES_CROSSCHECK.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
