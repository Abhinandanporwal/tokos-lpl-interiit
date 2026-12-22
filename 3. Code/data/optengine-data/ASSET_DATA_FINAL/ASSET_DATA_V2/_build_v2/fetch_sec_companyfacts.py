"""Fetch SEC XBRL company facts for a few tickers and list every per-share/unit distribution or dividend fact by period.

Usage: python -I fetch_sec_companyfacts.py <sec_frames_dir (for company_tickers.json)> <out_dir> TICKER [TICKER ...]
Source: https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json   (generic User-Agent)
"""
import sys, os, json, csv, time, hashlib, datetime, urllib.request, urllib.error
SDIR, OUT = sys.argv[1], sys.argv[2]; RAW = os.path.join(OUT, "raw"); os.makedirs(RAW, exist_ok=True)
tick = json.load(open(os.path.join(SDIR, "raw", "company_tickers.json"), encoding="utf-8"))
CIK = {v["ticker"].upper(): (int(v["cik_str"]), v["title"]) for v in tick.values()}
logf = open(os.path.join(OUT, "FETCH_LOG.csv"), "a", encoding="utf-8", newline=""); w = csv.writer(logf)
for t in sys.argv[3:]:
    if t not in CIK: print(t, "not in the SEC ticker list"); continue
    cik, title = CIK[t]; url = "https://data.sec.gov/api/xbrl/companyfacts/CIK%010d.json" % cik
    dest = os.path.join(RAW, "companyfacts_%s.json" % t)
    if not os.path.exists(dest):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "asset-data-research-script/1.0", "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=90) as r: body = r.read()
            open(dest, "wb").write(body)
            w.writerow(["companyfacts_%s.json" % t, url, "ok", len(body), hashlib.sha256(body).hexdigest(), datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")])
        except urllib.error.HTTPError as e:
            print(t, "HTTP", e.code); w.writerow(["companyfacts_%s.json" % t, url, "HTTP %s" % e.code, 0, "", ""]); continue
        time.sleep(0.5)
    j = json.load(open(dest, encoding="utf-8"))
    print("=====", t, cik, title)
    for tax, concepts in j.get("facts", {}).items():
        for name, c in concepts.items():
            if not any(k in name.lower() for k in ("distribution", "dividend")): continue
            for unit, facts in c.get("units", {}).items():
                if "/" not in unit and "per" not in unit.lower(): continue
                seen = {}
                for f in facts:
                    if f.get("form") in ("10-K", "10-K/A") and f.get("start") and f.get("end") and (datetime.date.fromisoformat(f["end"]) - datetime.date.fromisoformat(f["start"])).days > 300:
                        seen[(f["start"], f["end"])] = f["val"]
                if seen: print("  %s:%s [%s] annual (10-K): %s" % (tax, name, unit, {e[:4] + "(" + s[5:7] + "-" + e[5:7] + ")": v for (s, e), v in sorted(seen.items())}))
logf.close()
