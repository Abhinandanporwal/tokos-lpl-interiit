"""Read the collected output of the verification job (RE-157) and print the result tables.   python pipeline/verify_report.py OUT_DIR [--json REPORT.json]

Per task file OUT_DIR/<id>.json = {id, rc, seconds, stdout, stderr}; the A/B and poison tasks print one JSON line (verify_case.py), the suites print unittest output."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def line_json(s: str):
    for ln in reversed((s or "").strip().splitlines()):
        ln = ln.strip()
        if ln.startswith("{") and ln.endswith("}"):
            try:
                return json.loads(ln)
            except ValueError:
                pass
    return None


def unittest_summary(rec):
    txt = (rec.get("stderr") or "") + "\n" + (rec.get("stdout") or "")
    ran = re.findall(r"Ran (\d+) tests? in ([\d.]+)s", txt)
    res = re.findall(r"^(OK[^\n]*|FAILED[^\n]*)$", txt, flags=re.M)
    return {"ran": ran[-1][0] if ran else None, "result": res[-1] if res else None}


def failed_tests(rec):
    txt = (rec.get("stderr") or "")
    return re.findall(r"^(?:FAIL|ERROR): (\S+ \([^)]+\))", txt, flags=re.M)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("--json")
    a = ap.parse_args()
    d = Path(a.out_dir)
    recs = {}
    for p in sorted(d.glob("*.json")):
        if p.name.startswith("rows_"):
            continue
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(r, dict) and "id" in r and "rc" in r:
            recs[r["id"]] = r
    rep = {"tasks": len(recs), "suites": {}, "equality": [], "poison": [], "old_vs_new": []}
    print("tasks collected:", len(recs), "| non-zero exit:", sorted(k for k, v in recs.items() if v["rc"] != 0 and not k.startswith("suite_")))
    for k in ("suite_retirement_v1", "suite_retirement_old", "suite_retirement_new", "suite_retirement_v4", "suite_policy_v3_new"):
        if k in recs:
            s = unittest_summary(recs[k])
            s.update(rc=recs[k]["rc"], seconds=recs[k]["seconds"], failed=failed_tests(recs[k]))
            rep["suites"][k] = s
            print("\n%s: rc=%s ran=%s result=%s (%.0f s)" % (k, s["rc"], s["ran"], s["result"], s["seconds"]))
            for f in s["failed"]:
                print("   FAILED:", f)
    print("\nA/B equality (A = v3 defaults, B = ANNUAL_TAX_POLICY_CACHE=0 and ANNUAL_TAX_POLICY_INDEX=0; same scenario set)")
    keys = sorted({k[4:] for k in recs if k.startswith("eqA_")})
    for k in keys:
        a_, b_ = line_json(recs.get("eqA_" + k, {}).get("stdout")), line_json(recs.get("eqB_" + k, {}).get("stdout"))
        if not a_ or not b_:
            print("  %-22s MISSING (A: %s, B: %s)" % (k, bool(a_), bool(b_)))
            rep["equality"].append({"case": k, "ok": False, "why": "missing result"})
            continue
        same = a_.get("digest") is not None and a_.get("digest") == b_.get("digest")
        modes_differ = (a_.get("index_on") is True) and (b_.get("index_on") is False)
        row = {"case": k, "identical": same, "modes_really_differ": modes_differ, "A_seconds": a_.get("seconds"), "B_seconds": b_.get("seconds"), "rows": a_.get("n_rows"),
               "tax_total_sum": a_.get("tax_total_sum"), "A_status": a_.get("status"), "B_status": b_.get("status"), "A_env": a_.get("env"), "B_env": b_.get("env"),
               "A_policy_module": a_.get("policy_module")}
        rep["equality"].append(row)
        sp = (b_["seconds"] / a_["seconds"]) if a_.get("seconds") and b_.get("seconds") else None
        print("  %-22s identical=%s modes_differ=%s rows=%s tax_sum=%s A=%.1fs B=%.1fs%s" % (k, same, modes_differ, a_.get("n_rows"), a_.get("tax_total_sum"), a_.get("seconds") or 0, b_.get("seconds") or 0,
                                                                                         "  (B/A = %.1fx)" % sp if sp else ""))
    print("\ncache-poisoning check")
    for k in sorted(k for k in recs if k.startswith("poison_")):
        j = line_json(recs[k].get("stdout")) or {}
        rep["poison"].append({"id": k, "ok": j.get("ok"), "checks": j.get("checks"), "hi_level": j.get("hi_level")})
        print("  %-12s ok=%s level=%s checks=%s" % (k, j.get("ok"), j.get("hi_level"), j.get("checks")))
    print("\nV4 (generator V3) against V3 (generator V2): same persona, CI, seed and path count; identical rows expected")
    rep["v4_vs_v3"] = []
    for k in sorted(k for k in recs if k.startswith("v4_")):
        key = k[3:]
        a4, a3 = line_json(recs[k].get("stdout")), line_json(recs.get("eqA_" + key, {}).get("stdout"))
        if not a4 or not a3:
            print("  %-22s MISSING" % key)
            rep["v4_vs_v3"].append({"case": key, "identical": False, "why": "missing"})
            continue
        same = a4.get("digest") is not None and a4.get("digest") == a3.get("digest")
        rep["v4_vs_v3"].append({"case": key, "identical": same, "V4_seconds": a4.get("seconds"), "V3_seconds": a3.get("seconds"), "rows": a4.get("n_rows"), "status": a4.get("status")})
        print("  %-22s identical=%s rows=%s V4 %.1fs V3 %.1fs" % (key, same, a4.get("n_rows"), a4.get("seconds") or 0, a3.get("seconds") or 0))
    print("\nold engine (v1, tax_person2 0.3.0 + index) vs new (v2, tax-engine-v3): same persona, CI, scenario set (seed 20261120, 5 paths to age 100)")
    for k in sorted(k for k in recs if k.startswith("old_")):
        n = k.split("_")[1]
        o, nw = line_json(recs[k].get("stdout")), line_json(recs.get("eqA_%s_s20261120" % n, {}).get("stdout"))
        if not o or not nw:
            print("  %s: missing" % k)
            continue
        row = {"case": n, "old_status": o.get("status"), "new_status": nw.get("status")}
        for fld in ("tax_total_sum", "tax_federal_sum", "tax_state_sum", "wealth_end_sum", "shortfall_rows", "n_rows", "seconds"):
            row[fld + "_old"], row[fld + "_new"] = o.get(fld), nw.get(fld)
        rep["old_vs_new"].append(row)
        print("  %s: status %s -> %s | tax total %s -> %s (federal %s -> %s, state %s -> %s) | wealth_end sum %s -> %s | shortfall rows %s -> %s | %.1fs -> %.1fs" % (
            n, o.get("status"), nw.get("status"), o.get("tax_total_sum"), nw.get("tax_total_sum"), o.get("tax_federal_sum"), nw.get("tax_federal_sum"), o.get("tax_state_sum"), nw.get("tax_state_sum"),
            o.get("wealth_end_sum"), nw.get("wealth_end_sum"), o.get("shortfall_rows"), nw.get("shortfall_rows"), o.get("seconds") or 0, nw.get("seconds") or 0))
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        print("\nwritten", a.json)


if __name__ == "__main__":
    main()
