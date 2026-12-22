"""Compare the engine's state parameters (reference/state/state_income_tax_2026.json, the tax team's resident calculator data) with the final tax bundle (current_values.csv, `recommended` 2026 rows,
topics ST-01 rates and ST-02 deductions / exemptions).
    python tools/compare_state_bundle.py <current_values.csv> [--json out.json]
Prints, per state: rate / bracket differences, standard deduction differences, gaps the bundle fills (the JSON has none and the bundle has one) and values the JSON has that the bundle does not.
`--json` writes the findings for tools/build_state_params.py."""
import collections
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
JS = os.path.join(HERE, "..", "reference", "state", "state_income_tax_2026.json")
FS = ("single", "mfj", "mfs", "hoh", "qss")


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def load_bundle(path):
    rows = [r for r in csv.DictReader(open(path, encoding="utf-8-sig", newline="")) if len(r["jurisdiction"]) == 2 and r["jurisdiction"] != "FED" and r["recommended"] == "1" and r["tax_year"] == "2026"
            and r["superseded_by"] == "" and r["evidence_only"] != "1"]
    by = collections.defaultdict(list)
    for r in rows:
        by[r["jurisdiction"]].append(r)
    return by


def bundle_brackets(rows, max_tier=None):
    """-> {fs: [(upper or None, rate)]} from bracket_rate / bracket_upper rows that name 'bracket N' in the condition (ordered by N), plus flat rate"""
    import re
    out = {}
    for fs in FS:
        rate, up = {}, {}
        for r in rows:
            if r["topic_id"] != "ST-01" or r["filing_status"] != fs or r["param"] not in ("bracket_rate", "bracket_upper"):
                continue
            if max_tier is not None and int(r["tier"]) > max_tier:
                continue                                                      # only official 2026 documents (tier 1-2) when the caller asks
            if re.search(r"surtax|surcharge|additional|capital|alternat|ltcg|gain|interest|dividend|estate|trust|withholding|minimum", r["condition"].lower()):
                continue                                                      # a surtax, a gains schedule or an estate / trust schedule is not the resident ordinary schedule
            m = re.search(r"bracket (\d+)", r["condition"]) or re.search(r"row (\d+)", r["condition"])
            if not m:
                continue
            n = int(m.group(1))
            (rate if r["param"] == "bracket_rate" else up)[n] = fl(r["value"])
        if rate:
            out[fs] = [(up.get(n), round(rate[n], 6)) for n in sorted(rate)]
    flat = [fl(r["value"]) for r in rows if r["topic_id"] == "ST-01" and r["param"] in ("flat_rate", "pit_rate", "income_tax_rate") and r["filing_status"] in ("all", "not_applicable", "")]
    return out, flat


def bundle_std(rows):
    out = {}
    for r in rows:
        if r["topic_id"] == "ST-02" and r["param"] in ("standard_deduction", "state_standard_deduction") and r["filing_status"] in FS:
            c = r["condition"].lower()
            if "dependent" in c and "cannot" not in c and "not" not in c:
                continue
            out.setdefault(r["filing_status"], []).append((fl(r["value"]), r["row_id"], r["tier"], c[:50]))
    return out


def main(path, out_json=None):
    js = json.load(open(JS, encoding="utf-8"))["states"]
    bundle = load_bundle(path)
    findings = {}
    n_diff = n_fill = n_ok = 0
    for st in sorted(js):
        s, rows = js[st], bundle.get(st, [])
        br, flat = bundle_brackets(rows)
        std = bundle_std(rows)
        notes = []
        mine = s.get("brackets")
        if isinstance(mine, str):
            mine = json.loads(mine)
        if s.get("has_individual_income_tax") and mine:
            for fs in FS:
                a = [(fl(x[1]), round(fl(x[2]), 6)) for x in (mine.get(fs) or [])]
                b = br.get(fs)
                if b is None:
                    if a:
                        notes.append("%s: JSON has %d bracket(s), the bundle has none under 'bracket N'" % (fs, len(a)))
                    continue
                if not a:
                    notes.append("FILL %s: the JSON has no schedule, the bundle has %d bracket(s)" % (fs, len(b)))
                    n_fill += 1
                    findings.setdefault(st, {}).setdefault("brackets_fill", {})[fs] = b
                elif [(u, r) for u, r in b][: len(a)] != a and (abs(len(a) - len(b)) or any(abs((x[0] or 0) - (y[0] or 0)) > 0.5 or abs(x[1] - y[1]) > 1e-6 for x, y in zip(a, b))):
                    notes.append("DIFFER %s brackets: JSON %s | bundle %s" % (fs, a[:4], b[:4]))
                    n_diff += 1
                    findings.setdefault(st, {}).setdefault("brackets_differ", {})[fs] = b
                else:
                    n_ok += 1
        sd = (s.get("standard_deduction") or {})
        amts = sd.get("amounts") or {}
        for fs, lst in std.items():
            mine_v = fl(amts.get(fs)) if amts else None
            vals = sorted({v for v, *_ in lst if v is not None})
            if mine_v is None and sd.get("model") in ("fixed", None, "none") and vals:
                notes.append("FILL %s standard deduction: JSON model %r has none, the bundle has %s (%s)" % (fs, sd.get("model"), vals[:2], [(rid, "t" + t) for _, rid, t, _ in lst][:2]))
                n_fill += 1
                findings.setdefault(st, {}).setdefault("std_fill", {})[fs] = vals[0]
            elif mine_v is not None and mine_v not in vals and vals:
                notes.append("DIFFER %s standard deduction: JSON %.0f | bundle %s (%s)" % (fs, mine_v, vals[:3], [(rid, "t" + t) for _, rid, t, _ in lst][:2]))
                n_diff += 1
                findings.setdefault(st, {}).setdefault("std_differ", {})[fs] = vals[0]
            elif mine_v is not None:
                n_ok += 1
        if notes:
            print("%s  (JSON: %s / %s)" % (st, s.get("structure"), sd.get("model")))
            for n in notes:
                print("    " + n)
    print("\nagree %d, differ %d, gaps the bundle fills %d" % (n_ok, n_diff, n_fill))
    if out_json:
        json.dump(findings, open(out_json, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[sys.argv.index("--json") + 1] if "--json" in sys.argv else None)
