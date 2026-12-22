"""Run every annuity test CI (data/annuity_test_cis_*, 16 contract cases per annuity holder) through the projection and report, per case type,
how many ran, how many failed and why, and whether the numbers are sane. A robustness sweep, not a result.

    python tools/annuity_sweep.py --cis <ANNUITY_TEST_CIS folder> --client-sets <client_sets folder> [--paths 4] [--workers 6] [--limit N] [--tax real|none]

Needs LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT. Exit code 1 if any case crashes or gives an impossible number.
"""
import argparse
import collections
import glob
import json
import math
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def persona_for(client_sets, set_name, cid):
    hits = glob.glob(os.path.join(client_sets, set_name + "*", "*", "personas", cid + "*.json")) + glob.glob(os.path.join(client_sets, set_name + "*", "personas", cid + "*.json"))
    return hits[0] if hits else None


def run_one(args):
    ci_path, persona_path, paths, tax = args
    sys.path.insert(0, str(ROOT))
    import retirement
    from retirement import path_generator as G
    case = re.search(r"-T(\d+)\.json$", ci_path).group(1)
    out = {"ci": os.path.basename(ci_path), "case": "T" + case}
    try:
        ci = json.load(open(ci_path, encoding="utf-8"))
        per = json.load(open(persona_path, encoding="utf-8"))
        types = sorted({(a["account_facts"].get("annuity") or {}).get("annuity_type") for a in ci["accounts"] if a["account_facts"].get("annuity")})
        out["types"] = types
        scen = G.generate_for_portfolio(ci, per, last_age=100, paths=paths, seed=3)["scenario_set"]
        r = retirement.project(per, ci, {"tax_part": tax}, scenario_set=scen)
        out["status"] = r["status"]
        if r["status"] != "ok":
            out["problem"] = str(r.get("problems") or r.get("reason") or r.get("missing"))[:300]
            return out
        rows = r["path"]
        bad = [k for x in rows for k, v in x.items() if isinstance(v, float) and not math.isfinite(v)]
        neg = [x["year"] for x in rows if (x.get("wealth_end") or 0) < -1e-6]
        out["nonfinite"], out["negative_wealth"] = len(bad), len(neg)
        flags = (r.get("run_record") or {}).get("flags") or []
        out["synthetic_flag"] = any("SYNTHETIC_ANNUITY_LONGEVITY" in f for f in flags)
        out["annuity_income_total"] = round(sum(x.get("annuity_income") or 0.0 for x in rows) / max(1, paths), 0)
        first = min(x["year"] for x in rows)
        out["annuity_balance_y1"] = round(sum(x.get("balance_annuity_nonqualified") or 0.0 for x in rows if x["year"] == first) / max(1, paths), 0)
    except Exception as e:                                   # a crash is the finding
        out["status"] = "CRASH"
        out["problem"] = "%s: %s" % (type(e).__name__, str(e)[:300])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cis", required=True)
    ap.add_argument("--client-sets", required=True)
    ap.add_argument("--paths", type=int, default=4)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--tax", default="none", choices=["none", "real"])
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    jobs = []
    for f in sorted(glob.glob(os.path.join(a.cis, "*", "*-T*.json"))):
        set_name = os.path.basename(os.path.dirname(f))
        cid = os.path.basename(f).split("-")[0]
        p = persona_for(a.client_sets, set_name, cid)
        if p:
            jobs.append((f, p, a.paths, a.tax))
    if a.limit:
        jobs = jobs[::max(1, len(jobs) // a.limit)][:a.limit]
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        res = list(ex.map(run_one, jobs, chunksize=4))
    by = collections.defaultdict(collections.Counter)
    problems = collections.defaultdict(collections.Counter)
    for r in res:
        by[r["case"]][r["status"]] += 1
        if r["status"] != "ok":
            problems[r["case"]][r.get("problem", "")[:160]] += 1
        else:
            by[r["case"]]["synthetic_flag"] += bool(r.get("synthetic_flag"))
            by[r["case"]]["impossible"] += bool(r.get("nonfinite") or r.get("negative_wealth"))
    print("%d CIs run (%d personas found)" % (len(res), len(jobs)))
    for c in sorted(by):
        print("  %s: %s" % (c, dict(by[c])))
        for msg, n in problems[c].most_common(3):
            print("      %3d x %s" % (n, msg))
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    bad = sum(1 for r in res if r["status"] == "CRASH" or r.get("nonfinite") or r.get("negative_wealth"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
