""": apply the owner-approved state-rule updates (15 Nov 2026) to the compiled rules, from TAX_DATA_FINAL rows.

python tools/apply_state_updates.py            -> writes optengine/data/reference/state_rules/updates.json (the declared
                                                  changes, with row ids) and applies them to rules/<ST>.json (idempotent)
Approved (AskUserQuestion, 15 Nov 2026):
  S1  AR top rate 3.9% -> 3.7% (E016774); DC std 16,100 / 32,200; WI std 13,960 / 25,840
  S2  2026 indexing: CA std 5,900 / 11,800; ME std 15,700 / 31,400; OR std 2,910 / 5,820 / 4,650; VT brackets (all fs)
  S3  hoh schedules: OK, OR (joint schedule), NE (own schedule), WI (2026 single schedule), VT (official 2026)
  S5  (second round, after the extended cross-check) UT flat rate 4.5% -> 4.45% (E017057); MA surtax threshold
      1,083,150 -> 1,107,750 (E015832); ME new 2% surcharge from 2026 (E004682-E004686)
A1  (third round) Arkansas: keep 2% to 4,600 then 3.7% for everyone; under-100k table not modelled, flagged.
Not applied (owner: report only): MN $1 convention, MS exemption row, OH tier-2 3.125% band, older / weaker rows.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from state_rules_crosscheck import fs_rows, latest_one_family, usable  # noqa: E402

RULES = ROOT / "optengine" / "data" / "reference" / "state_rules" / "rules"
OUT = RULES.parent / "updates.json"
STD = {("CA", "single"), ("CA", "mfj"), ("DC", "single"), ("DC", "mfj"), ("ME", "single"), ("ME", "mfj"),
       ("OR", "single"), ("OR", "mfj"), ("OR", "hoh"), ("WI", "single"), ("WI", "mfj")}
SCHEDULES = {("VT", "single"), ("VT", "mfj"), ("VT", "hoh"), ("OK", "hoh"), ("OR", "hoh"), ("NE", "hoh"), ("WI", "hoh")}
DECISION = {"AR": "S1", "DC": "S1", "WI": "S1 (std) / S3 (hoh schedule)", "CA": "S2", "ME": "S2", "OR": "S2 (std) / S3 (hoh)",
            "VT": "S2 (all fs) / S3 (hoh)", "OK": "S3", "NE": "S3", "UT": "S5", "MA": "S5", "ME": "S2 (std) / S5 (surcharge)"}


def schedule(u, st, fs):
    x = fs_rows(u, st, "ST-01", ("bracket_rate", "bracket_lower", "bracket_upper"), fs)
    x = latest_one_family(x[~x.condition.str.contains("surtax|surcharge|additional", case=False)])
    rates = sorted(set(x[x.param == "bracket_rate"].num.dropna().round(6)))
    lows = sorted(set(x[x.param == "bracket_lower"].num.dropna().round(2)) - {0.0})
    ups = sorted(set(x[x.param == "bracket_upper"].num.dropna().round(2)))
    thr = lows or ups[:len(rates) - 1]
    if len(thr) != len(rates) - 1 or any(b <= a for a, b in zip(rates, rates[1:])):
        raise ValueError(f"{st} {fs}: schedule not assembled ({rates} / {thr})")
    return [[0.0, rates[0]]] + [[t, r] for t, r in zip(thr, rates[1:])], list(x.row_id), int(x.tier_n.max())


def build(u) -> list:
    ch = []
    for st, fs in sorted(STD):
        x = latest_one_family(fs_rows(u, st, "ST-02", ("standard_deduction",), fs))
        x = x[x.num.notna()]
        vals = sorted(set(x.num.round(2)))
        if len(vals) != 1:
            raise ValueError(f"{st} {fs} std: {vals}")
        ch.append({"state": st, "path": ["std", fs], "value": vals[0], "rows": list(x.row_id), "tier": int(x.tier_n.max()),
                   "decision": DECISION[st]})
    for st, fs in sorted(SCHEDULES):
        sched, rows, tier = schedule(u, st, fs)
        ch.append({"state": st, "path": ["brackets", fs], "value": sched, "rows": rows, "tier": tier, "decision": DECISION[st]})
    row = lambda rid: u[u.row_id == rid].iloc[0]
    ut = round(float(row("E017057").num), 6)
    for fs in ("single", "mfj", "hoh"):
        ch.append({"state": "UT", "path": ["brackets", fs], "value": [[0.0, ut]], "rows": ["E017057"], "tier": 1, "decision": "S5"})
    ma = float(row("E015832").num)
    for fs in ("single", "mfj"):
        ch.append({"state": "MA", "path": ["surtax", 0, "over", fs], "value": ma, "rows": ["E015832"], "tier": 1, "decision": "S5"})
    me = u[u.row_id.isin(["E004683", "E004684", "E004685", "E004686"])]
    over = {r.filing_status: float(r.num) for r in me.itertuples()}
    if set(over) != {"single", "mfj", "hoh", "mfs"}:
        raise ValueError(f"ME surcharge thresholds incomplete: {over}")
    ch.append({"state": "ME", "path": ["surtax"], "value": [{"over": over, "rate": round(float(row("E004682").num), 6),
                                                             "base": "taxable"}],
               "rows": ["E004682", "E004683", "E004684", "E004685", "E004686"], "tier": 1, "decision": "S5",
               "note": "new 2% surcharge on Maine taxable income above the threshold, tax years from 1 Jan 2026"})
    # S6 (21 Nov 2026): Minnesota's Social Security subtraction is whole below these federal AGI amounts (Schedule M1M line 14, 2026 draft; final-table rows E034337 single, E034339 joint); they were the 2025 figures
    for fs, rid in ((("single", "E034337"), ("mfj", "E034339")) if u.row_id.isin(["E034337", "E034339"]).sum() == 2 else ()):      # a table copy without these rows leaves the declared Minnesota entries as they are
        r = row(rid)
        ch.append({"state": "MN", "path": ["ss", "agi_below", fs], "value": float(r.num), "rows": [rid], "tier": int(r.tier_n), "decision": "S6",
                   "clears": "SS thresholds 2026", "approved": "owner request 21 Nov 2026", "note": "Schedule M1M 2026 draft line 14: the whole subtraction below this AGI; the 10 percent per 4,000 reduction above it is the simplified method of the same form"})
    ar = u[u.row_id == "E016774"]
    top = round(float(ar.num.iloc[0]), 6)
    for fs in ("single", "mfj", "hoh"):
        ch.append({"state": "AR", "path": ["brackets", fs, -1, 1], "value": top, "rows": ["E016774"], "tier": 1,
                   "decision": "S1", "note": "the record states the top rate for net taxable income of 100,000 and over; the "
                                             "compiled schedule's top band starts at 4,600 (tier-7 rows): rate applied to the "
                                             "existing band as approved; the band start is unchanged (mismatch logged). Owner A1 (15 Nov 2026): this is the "
                                             "100k-and-over schedule, kept for everyone; the under-100k table (0% below 5,599, "
                                             "E000101, then 2/3/3.4% bands not in the data) is not modelled: tax overstated by up "
                                             "to about $300 below 100k (estimate); marginal 3.7% above about $26k either way"})
    return ch


def implausible(ch: list) -> list:
    """ (30 Nov 2026): every value is checked BEFORE anything is written. A tax rate must be a share in [0, 1) and a dollar amount
    positive. Run against a table whose row ids moved (the final table: see --only), the full run read Utah's flat rate from a row that is
    now another parameter (20.2, i.e. 2,020%) and wrote it into the shipped rules."""
    bad = []

    def rate(x):
        return isinstance(x, (int, float)) and 0.0 <= x < 1.0

    for c in ch:
        v, path = c["value"], c["path"]
        if path[0] == "brackets":
            rows = v if isinstance(v, list) and v and isinstance(v[0], list) else [[0.0, v]]
            ok = all(len(b) == 2 and b[0] >= 0 and rate(b[1]) for b in rows)
        elif path[0] == "surtax" and isinstance(v, list):
            ok = all(rate(x.get("rate")) and all(t > 0 for t in x.get("over", {}).values()) for x in v)
        elif isinstance(v, (int, float)):
            ok = v > 0
        else:
            ok = True
        if not ok:
            bad.append(f"{c['state']} {'/'.join(map(str, path))} = {v} (rows {','.join(c['rows'])})")
    return bad


def _set(d, path, v):
    for k in path[:-1]:
        d = d[k]
    old = d[path[-1]]
    d[path[-1]] = v
    return old


def apply(ch: list) -> list:
    log = []
    for st in sorted({c["state"] for c in ch}):
        p = RULES / f"{st}.json"
        r = json.loads(p.read_text(encoding="utf-8"))
        notes = [n for n in r.get("notes", []) if not n.startswith("V1.1 update")]
        for c in (c for c in ch if c["state"] == st):
            old = _set(r, c["path"], c["value"])
            if c.get("clears"):
                r["unverified"] = [x for x in r.get("unverified", []) if c["clears"] not in x]
            if old != c["value"]:
                log.append(f"{st} {'/'.join(map(str, c['path']))}: {old} -> {c['value']} (rows {','.join(c['rows'][:6])}, tier {c['tier']})")
            notes.append(f"V1.1 update ({c['decision']}, {c.get('approved', 'owner 15 Nov 2026')}): {'/'.join(map(str, c['path']))} = {c['value']} from "
                         f"TAX_DATA_FINAL rows {','.join(c['rows'])} (tier {c['tier']})" + (f"; {c['note']}" if c.get("note") else ""))
        r["notes"] = notes
        r.setdefault("src", {})["updates"] = ["TAX_DATA_FINAL tax/ENGINE/current_values.csv (rows listed in notes)"]
        p.write_text(json.dumps(r, indent=1), encoding="utf-8")
    return log


def main() -> int:
    cv = pd.read_csv(Path(__import__("os").environ.get("OPTENGINE_DATA_ROOT") or ROOT.parents[1]) / "TAX_DATA_FINAL" / "TAX_DATA_FINAL" / "tax" / "ENGINE" / "current_values.csv",
                     dtype=str, keep_default_na=False)
    ch = build(usable(cv))
    bad = implausible(ch)
    if bad:                                            #: refuse, write nothing (neither the rules nor updates.json)
        print("REFUSED: implausible values, nothing written (a table whose row ids moved? use --only):")
        print("\n".join("  " + b for b in bad))
        return 1
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
    if only:                                           # 21 Nov 2026: the older declared changes cannot be re-applied to the final table (their row ids moved); only the selected states, merged into the declared list
        ch = [c for c in ch if c["state"] in only]
        kept = [c for c in json.loads(OUT.read_text(encoding="utf-8"))["changes"] if c["state"] not in only]
        OUT.write_text(json.dumps({"about": __doc__.strip().splitlines()[0], "changes": kept + ch}, indent=1), encoding="utf-8")
    else:                                              # a full run keeps the declared entries of a state the table copy cannot rebuild (Minnesota, when its rows are absent)
        built = {c["state"] for c in ch}
        kept = [c for c in json.loads(OUT.read_text(encoding="utf-8"))["changes"] if c["state"] not in built] if OUT.exists() else []
        OUT.write_text(json.dumps({"about": __doc__.strip().splitlines()[0], "changes": kept + ch}, indent=1), encoding="utf-8")
    log = apply(ch)
    print("\n".join(log) or "already applied (no value changed)")
    print(f"{len(ch)} declared changes; {len(log)} values changed now")
    return 0


if __name__ == "__main__":
    sys.exit(main())
