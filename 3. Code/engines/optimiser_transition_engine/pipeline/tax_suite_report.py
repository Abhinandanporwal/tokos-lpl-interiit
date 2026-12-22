"""Compare the tax-suite results BEFORE and AFTER the privacy scrub, test by test, and between the two Param runs (hm node and cpu node).

    python pipeline/tax_suite_report.py PAIRS.json OUT_DIR [OUT_DIR2...] [--json REPORT.json]

OUT_DIR = a collected out_<job> folder holding res_<label>_<pre|post>.json (tax_suite_runner.py) and the cmd_worker records suite_<label>_<side>.json.  PAIRS.json = the.pairs.json the builder wrote
(the files the scrub changed per pair).  A pair is CLEAN when every test id has the same outcome before and after, in every run given."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(d):
    d = Path(d)
    res = {}
    for p in sorted(d.glob("res_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        res[p.stem[4:]] = r
    rec = {}
    for p in sorted(d.glob("suite_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        rec[r["id"][6:]] = r
    return res, rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pairs")
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--json")
    a = ap.parse_args()
    meta = json.loads(Path(a.pairs).read_text(encoding="utf-8"))
    runs = [load(d) for d in a.dirs]
    rep = {"pairs": {}, "runs": len(runs)}
    clean_all = True
    for label, m in meta.items():
        row = {"changed_files": len(m["changed"]), "runs": []}
        flips = {}
        for ri, (res, rec) in enumerate(runs):
            pre, post = res.get("%s_pre" % label), res.get("%s_post" % label)
            if not pre or not post:
                row["runs"].append({"run": ri, "missing": [s for s, x in (("pre", pre), ("post", post)) if not x],
                                    "rc": {s: (rec.get("%s_%s" % (label, s)) or {}).get("rc") for s in ("pre", "post")}})
                clean_all = False
                continue
            po, qo = pre["outcomes"], post["outcomes"]
            ids = sorted(set(po) | set(qo))
            both = [(i, po[i][0], qo[i][0]) for i in ids if i in po and i in qo and po[i][0] != qo[i][0]]
            added = [(i, qo[i][0]) for i in ids if i not in po]       # tests that exist only after (new tests)
            removed = [(i, po[i][0]) for i in ids if i not in qo]
            diff = both
            same_bad = [i for i in ids if i in po and i in qo and po[i][0] in ("fail", "error") and qo[i][0] in ("fail", "error")]
            row["runs"].append({"run": ri, "pre_counts": pre["counts"], "post_counts": post["counts"], "pre_tests": pre["tests_run"], "post_tests": post["tests_run"],
                                "pre_seconds": pre["seconds"], "post_seconds": post["seconds"], "python": pre["info"]["python"], "jsonschema": pre["info"].get("jsonschema"),
                                "numpy": pre["info"].get("numpy"), "scipy": pre["info"].get("scipy"), "git": pre["info"].get("git"),
                                "flipped": diff, "added_tests": added, "removed_tests": removed, "fail_or_error_on_both_sides": len(same_bad), "failing_both_sides_ids": same_bad})
            for i, x, y in diff:
                flips.setdefault(i, []).append((ri, x, y))
            if diff or removed or any(k != "ok" and k != "skip" for _, k in added):
                clean_all = False
        row["flipped_ids"] = sorted(flips)
        rep["pairs"][label] = row
    # between-run (flaky) check: same tree side, same id, different outcome in the two runs
    if len(runs) > 1:
        rep["between_runs"] = {}
        for label in meta:
            for side in ("pre", "post"):
                k = "%s_%s" % (label, side)
                a0, a1 = runs[0][0].get(k), runs[1][0].get(k)
                if a0 and a1:
                    d = [i for i in sorted(set(a0["outcomes"]) | set(a1["outcomes"])) if (a0["outcomes"].get(i) or ["absent"])[0] != (a1["outcomes"].get(i) or ["absent"])[0]]
                    rep["between_runs"][k] = d
    rep["all_clean"] = clean_all
    print("tests before/after the scrub, per pair (run 0 = %s)" % a.dirs[0])
    for label, row in rep["pairs"].items():
        for r in row["runs"]:
            if "missing" in r:
                print("  %-6s run %d: MISSING %s rc=%s" % (label, r["run"], r["missing"], r["rc"]))
                continue
            print("  %-6s run %d: before %s | after %s | flipped %d | new tests %d (%s) | removed %d | failing on both sides %d | %.0fs/%.0fs | py %s jsonschema %s numpy %s scipy %s" % (
                label, r["run"], r["pre_counts"], r["post_counts"], len(r["flipped"]), len(r["added_tests"]), ",".join(sorted({k for _, k in r["added_tests"]})) or "-", len(r["removed_tests"]),
                r["fail_or_error_on_both_sides"], r["pre_seconds"], r["post_seconds"], r["python"], r["jsonschema"], r["numpy"], r["scipy"]))
            for i, x, y in r["flipped"]:
                print("      FLIPPED %s: %s -> %s" % (i, x, y))
            for i, k in r["added_tests"]:
                if k not in ("ok", "skip"):
                    print("      NEW TEST NOT OK %s: %s" % (i, k))
            for i, k in r["removed_tests"]:
                print("      REMOVED %s (was %s)" % (i, k))
    if "between_runs" in rep:
        print("\nbetween the two runs (same tree, different outcome = unstable test):", {k: len(v) for k, v in rep["between_runs"].items() if v} or "none")
    print("\nALL CLEAN" if clean_all else "\nNOT CLEAN: see FLIPPED / MISSING lines")
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        print("written", a.json)


if __name__ == "__main__":
    main()
