"""Collect SEC XBRL "frames" for dividends per share (all filers at once, one file per period) and the ticker-to-CIK list.

Usage:  python -I fetch_sec_frames.py <out_dir> [--contact-from-env]
Source: https://data.sec.gov/api/xbrl/frames/us-gaap/<concept>/USD-per-shares/<period>.json  and  https://www.sec.gov/files/company_tickers.json
By default a generic User-Agent is sent. With --contact-from-env the value of the SEC_CONTACT environment variable is sent to sec.gov
(the SEC asks automated clients to identify themselves); it is never printed or written to any file.
"""
import sys, os, csv, time, hashlib, datetime, urllib.request, urllib.error

OUT = sys.argv[1]
RAW = os.path.join(OUT, "raw")
os.makedirs(RAW, exist_ok=True)
UA = "asset-data-research-script/1.0"
if "--contact-from-env" in sys.argv:
    c = os.environ.get("SEC_CONTACT", "")
    if not c: sys.exit("SEC_CONTACT is not set")
    UA = c
CONCEPTS = ["CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid"]
periods = ["CY%d" % y for y in range(2016, 2027)]
for y in range(2016, 2027):
    for q in (1, 2, 3, 4):
        if (y, q) >= (2016, 3) and (y, q) <= (2026, 3): periods.append("CY%dQ%d" % (y, q))
jobs = [("company_tickers.json", "https://www.sec.gov/files/company_tickers.json")]
for c in CONCEPTS:
    for p in periods:
        jobs.append(("%s__%s.json" % (c, p), "https://data.sec.gov/api/xbrl/frames/us-gaap/%s/USD-per-shares/%s.json" % (c, p)))
logp = os.path.join(OUT, "FETCH_LOG.csv")
new = not os.path.exists(logp)
logf = open(logp, "a", encoding="utf-8", newline=""); w = csv.writer(logf)
if new: w.writerow(["file", "url", "status", "bytes", "sha256", "retrieved_utc"])
ok = bad = 0
for name, url in jobs:
    dest = os.path.join(RAW, name)
    if os.path.exists(dest) and os.path.getsize(dest) > 200: continue
    status, body = "", b""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r: body = r.read()
            status = "ok"; break
        except urllib.error.HTTPError as e:
            status = "HTTP %s" % e.code
            if e.code in (403, 404): break
            time.sleep(5)
        except Exception as e:
            status = type(e).__name__; time.sleep(5)
    if status == "ok":
        with open(dest, "wb") as fh: fh.write(body)
        ok += 1
    else: bad += 1
    w.writerow([name, url, status, len(body), hashlib.sha256(body).hexdigest() if body else "", datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")]); logf.flush()
    if bad >= 3 and ok == 0: print("stopping early: first requests refused (%s)" % status); break
    time.sleep(0.4)
logf.close()
print("done: ok=%d not ok=%d of %d" % (ok, bad, len(jobs)))
