""" (30 Nov 2026): the whole back-test over the generated annuity test CIs (the 16 cases T01-T16 of the synthetic package, 771 records in all), package on.
usage:  python tools/annuity_sweep.py <folder with the <client>-v1-T<nn>.json records> <all_personas.json> [--limit N] [--out result.json]
Needs LPL_ANNUITY_SYNTH_PKG and LPL_ANNUITY_SYNTH_DATA_ROOT. Counts, per case, runs that finish ('ok'), that refuse ('refused', with the reason) and that fail; a failure or an impossible number is a defect.
Impossible numbers are checked: a non-finite number anywhere in a finished result, or an annuity series (the monthly series this version builds) whose growth a year lies outside -50%..+30%.
Not every annuity of the 771 records is run by default: pass the folder of one client set (113 records for CLIENTS_100) and say so when you quote the result."""
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from btengine import intake  # noqa: E402
from btengine.api import Backtester  # noqa: E402


def nonfinite(o, path="result"):
    """-> path of the first non-finite number in a nested result, or None"""
    if isinstance(o, float):
        return None if o == o and o not in (float("inf"), float("-inf")) else path
    if isinstance(o, dict):
        for k, v in o.items():
            r = nonfinite(v, "%s.%s" % (path, k))
            if r:
                return r
    elif isinstance(o, (list, tuple)):
        for i, v in enumerate(o):
            r = nonfinite(v, "%s[%d]" % (path, i))
            if r:
                return r
    return None


def series_problems(bt, rec, persona):
    """annuity series of this record outside -50%..+30% a year (or not finite): a list of strings"""
    import numpy as np
    book, err = intake.read(rec, bt.panel, persona)
    out = []
    if err:
        return out
    for p in book.positions():
        if p.series is None:
            continue
        r = np.asarray(p.series, dtype=float)
        g = float(np.prod(1 + r)) ** (12.0 / len(r)) - 1 if np.isfinite(r).all() and (1 + r > 0).all() else float("nan")
        if not (g == g) or g < -0.50 or g > 0.30:
            out.append("%s growth %.3f a year" % (p.pid, g))
    return out


def main():
    folder, personas = sys.argv[1], sys.argv[2]
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "annuity_sweep_result.json"
    raw = json.load(open(personas, encoding="utf-8"))
    raw = raw if isinstance(raw, list) else list(raw.values())
    pers = {}
    for q in raw:
        q = q.get("persona", q)
        pers[str(q.get("persona_id") or q.get("client_id"))] = q
    files = sorted(glob.glob(os.path.join(folder, "*-T*.json")))[:limit]
    bt = Backtester()
    res, tally = [], {}
    for f in files:
        rec = json.load(open(f, encoding="utf-8"))
        cid, case = os.path.basename(f).split("-")[0], os.path.basename(f).split("-")[-1][:3]
        t = time.time()
        try:
            r = bt.run(rec, persona=pers.get(cid))
        except Exception as e:  # noqa: BLE001
            r = {"status": "exception", "error": {"message": "%s: %s" % (type(e).__name__, e)}}
        row = {"file": os.path.basename(f), "case": case, "status": r.get("status"), "reason": (r.get("error") or {}).get("message"), "secs": round(time.time() - t, 1)}
        if r.get("status") == "ok":
            bad = nonfinite(r)
            sp = series_problems(bt, rec, pers.get(cid))
            if bad or sp:
                row["status"] = "impossible"
                row["reason"] = ("non-finite number at %s; " % bad if bad else "") + "; ".join(sp)
        res.append(row)
        tally.setdefault(case, {}).setdefault(r.get("status"), 0)
        tally[case][r.get("status")] += 1
        print(row["file"], row["status"], row["reason"] or "", row["secs"], flush=True)
    json.dump({"tally": tally, "rows": res}, open(out, "w"), indent=1)
    bad = [r for r in res if r["status"] not in ("ok", "refused")]          # failed, exception or impossible
    print("TALLY", json.dumps(tally), "| failed or exception:", len(bad))


if __name__ == "__main__":
    main()
