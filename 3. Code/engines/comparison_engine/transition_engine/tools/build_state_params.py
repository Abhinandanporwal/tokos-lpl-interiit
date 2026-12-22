"""Build reference/state/state_income_tax_2026_final.json = the tax team's state calculator data (state_income_tax_2026.json) with the GAPS filled from the final tax bundle.
    python tools/build_state_params.py <current_values.csv>

What is applied: a filing status for which the team's file has NO rate schedule (or no standard deduction) gets the bundle's `recommended` 2026 rows (tier 1 or 2 only, official documents).
What is NOT applied: a value the two sources both have and disagree on (Ohio's second rate, North Dakota and Vermont thresholds,...). Those stay as the team's file has them and are listed in
reference/state/BUNDLE_DIFFERENCES.md for the data owner to decide (the bundle's row is a tier-2 estimate or preliminary document in some of them). Nothing is invented.
The overlay is recorded in the JSON itself (`overlay` per state) so the calculator and the dashboard can say where a number came from."""
import collections
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import compare_state_bundle as C  # noqa: E402

BASE = os.path.join(HERE, "..", "reference", "state", "state_income_tax_2026.json")
OUT = os.path.join(HERE, "..", "reference", "state", "state_income_tax_2026_final.json")
DOC = os.path.join(HERE, "..", "reference", "state", "BUNDLE_DIFFERENCES.md")


def num(x):
    return ("%.10g" % x) if x is not None else None


def _has_schedule_conflict(s, br):
    mine = s.get("brackets")
    if isinstance(mine, str):
        mine = json.loads(mine)
    for fs in C.FS:
        a = [(C.fl(x[1]), round(C.fl(x[2]), 6)) for x in ((mine or {}).get(fs) or [])]
        b = br.get(fs)
        if a and b and (len(a) != len(b) or any(abs((x[0] or 0) - (y[0] or 0)) > 0.5 or abs(x[1] - y[1]) > 1e-6 for x, y in zip(a, b))):
            return True                                                    # ANY difference, a different number of brackets included
    return False


def main(path):
    d = json.load(open(BASE, encoding="utf-8"))
    bundle = C.load_bundle(path)
    diffs, fills = [], []
    for st, s in sorted(d["states"].items()):
        rows = bundle.get(st, [])
        br, _ = C.bundle_brackets(rows, max_tier=2)
        br_all, _ = C.bundle_brackets(rows)
        std = C.bundle_std(rows)
        ov = collections.OrderedDict()
        conflict = _has_schedule_conflict(s, br_all)               # a state whose schedule the two sources disagree on gets NO schedule filled: its filing statuses must not come from two sources
        mine = s.get("brackets")
        if isinstance(mine, str):
            mine = json.loads(mine)
        if s.get("has_individual_income_tax") and mine is not None:
            for fs in C.FS:
                a = mine.get(fs) or []
                b = br.get(fs)
                if b and not a and not conflict and all(u is not None for u, _ in b[:-1]):
                    lo, out = 0.0, []
                    for u, r in b:
                        out.append([num(lo), num(u), num(r)])
                        lo = u
                    mine[fs] = out
                    ov["brackets_" + fs] = "filled from the final bundle (%d bracket(s), tier 1-2 official rows)" % len(out)
                    fills.append((st, fs, "rate schedule"))
                elif b and a:
                    a2 = [(C.fl(x[1]), round(C.fl(x[2]), 6)) for x in a]
                    ball = br_all.get(fs) or b
                    if len(a2) != len(ball) or any(abs((x[0] or 0) - (y[0] or 0)) > 0.5 or abs(x[1] - y[1]) > 1e-6 for x, y in zip(a2, ball)):
                        diffs.append((st, fs, "rate schedule", a2, ball))
                elif a and not b and br_all.get(fs):                         # the bundle's rows for this status are tier 3+ (or incomplete): compared, listed, never applied
                    a2 = [(C.fl(x[1]), round(C.fl(x[2]), 6)) for x in a]
                    ball = br_all[fs]
                    if len(a2) != len(ball) or any(abs((x[0] or 0) - (y[0] or 0)) > 0.5 or abs(x[1] - y[1]) > 1e-6 for x, y in zip(a2, ball)):
                        diffs.append((st, fs, "rate schedule (bundle rows below tier 2 or incomplete)", a2, ball))
            s["brackets"] = mine
        sd = s.get("standard_deduction") or {}
        amts = sd.get("amounts")
        if sd.get("model") == "fixed" and amts is not None:
            for fs, lst in std.items():
                tiers = [t for _, _, t, _ in lst]
                vals = sorted({v for v, *_ in lst if v is not None})
                if amts.get(fs) is None and vals and min(int(t) for t in tiers) <= 2:
                    amts[fs] = num(vals[0])
                    ov["standard_deduction_" + fs] = "filled from the final bundle (tier %s)" % min(tiers)
                    fills.append((st, fs, "standard deduction"))
                elif amts.get(fs) is not None and vals and C.fl(amts[fs]) not in vals:
                    diffs.append((st, fs, "standard deduction", C.fl(amts[fs]), vals))
        if ov:
            s["overlay"] = ov
    d["dataset_id"] = d["dataset_id"] + "+final-bundle-gaps"
    json.dump(d, open(OUT, "w", encoding="utf-8"), indent=1)
    lines = ["# Where the final tax bundle and the tax team's state file disagree (generated by tools/build_state_params.py)", "",
             "The engine reads `state_income_tax_2026_final.json` = the tax team's file plus the %d GAPS the bundle fills (a filing status with no schedule or no standard deduction). A value both sources have and disagree on is NOT applied; it is listed here for the data owner." % len(fills), "",
             "## Gaps filled (%d)" % len(fills), ""]
    for st, fs, what in fills:
        lines.append("- %s %s %s" % (st, fs, what))
    lines += ["", "## Disagreements, NOT applied (%d)" % len(diffs), "", "| State | Filing status | What | Team file | Final bundle |", "|---|---|---|---|---|"]
    for st, fs, what, a, b in diffs:
        lines.append("| %s | %s | %s | %s | %s |" % (st, fs, what, str(a)[:90], str(b)[:90]))
    open(DOC, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("filled %d gaps; %d disagreements listed in %s" % (len(fills), len(diffs), os.path.basename(DOC)))


if __name__ == "__main__":
    main(sys.argv[1])
