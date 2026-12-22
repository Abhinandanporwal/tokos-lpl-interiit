"""Fetch public files for the cost work with a log. Usage: python -I fetch_logged.py <COSTS_V2> <source_label> <url> [<url> ...]
- Saves each file under <COSTS_V2>/sources/raw/<source_label>__<n>_<name>, appends a row to <COSTS_V2>/sources/FETCH_LOG.csv (url, status, bytes, sha256, time, saved file, note).
- Honest client: a plain research User-Agent. For sec.gov hosts the declared contact is read from the environment variable SEC_CONTACT; it is NEVER printed or written to any file or log.
- At most one request per 3 seconds. A 403/401/429 is logged and NOT worked around.
"""
import sys, os, csv, time, hashlib, datetime, re, urllib.request, urllib.error
OUT = sys.argv[1]; label = sys.argv[2]; urls = sys.argv[3:]
RAW = os.path.join(OUT, "sources", "raw"); os.makedirs(RAW, exist_ok=True); LOG = os.path.join(OUT, "sources", "FETCH_LOG.csv")
new = not os.path.exists(LOG)
fh = open(LOG, "a", encoding="utf-8", newline=""); w = csv.writer(fh)
if new: w.writerow(["source_label", "url", "status", "bytes", "sha256", "fetched_utc", "saved_file", "note"])
def ua_for(u):
    base = "student-research-bot/1.0 (academic project)"
    if re.search(r"(^|\.)sec\.gov|adviserinfo", u):
        c = os.environ.get("SEC_CONTACT")
        if not c: return None
        return "%s %s" % (base, c)
    return base
n = 0
for u in urls:
    n += 1; ua = ua_for(u); now = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    if ua is None: w.writerow([label, u, "SKIPPED", 0, "", now, "", "SEC_CONTACT not set"]); continue
    try:
        req = urllib.request.Request(u, headers={"User-Agent": ua, "Accept": "*/*"}); r = urllib.request.urlopen(req, timeout=60); data = r.read(); st = r.status
        ct = r.headers.get("Content-Type", ""); ext = ".pdf" if (b"%PDF" in data[:8] or "pdf" in ct) else ".json" if "json" in ct else ".html" if "html" in ct else ".bin"
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", re.sub(r"^https?://", "", u))[-60:]
        fn = "%s__%d_%s%s" % (label, n, name.rstrip("."), "" if name.lower().endswith(ext) else ext)
        open(os.path.join(RAW, fn), "wb").write(data)
        w.writerow([label, u, st, len(data), hashlib.sha256(data).hexdigest(), now, fn, ct[:60]]); print("OK", st, len(data), fn)
    except urllib.error.HTTPError as e:
        w.writerow([label, u, e.code, 0, "", now, "", "HTTP error, not worked around"]); print("HTTP", e.code, u[:100])
    except Exception as e:
        w.writerow([label, u, "ERR", 0, "", now, "", str(e)[:100].replace(os.environ.get("SEC_CONTACT", "\x00"), "")]); print("ERR", str(e)[:80])
    fh.flush(); time.sleep(3)
fh.close()
