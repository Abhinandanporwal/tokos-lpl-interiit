"""Download the REIT dividend tax-notice pages listed in notice_urls.csv with an honest client name (no browser disguise).

Usage (anyone can run it; Python 3 standard library only):
    python -I download_reit_notices.py <reit_notices folder>
The folder must contain notice_urls.csv (ticker,label,url,source_note). Files are saved to <folder>/raw/<TICKER>_<label>.<pdf|html>
and logged in <folder>/DOWNLOAD_LOG.csv (url, status, bytes, SHA-256, time). A page the site refuses (HTTP 403/401, or a login/captcha page)
is NOT worked around: it is listed at the end as 'save by hand', and you can save it yourself from your browser (File > Save page as, or Print > Save as PDF)
into <folder>/manual/ named <TICKER>_<label>.pdf or .html (same naming). The parser reads both folders.
Nothing here logs in to anything or sends personal details.
"""
import sys, os, csv, hashlib, time, datetime, urllib.request
D = sys.argv[1]; RAW = os.path.join(D, "raw"); os.makedirs(RAW, exist_ok=True); os.makedirs(os.path.join(D, "manual"), exist_ok=True)
rows = list(csv.DictReader(open(os.path.join(D, "notice_urls.csv"), encoding="utf-8")))
log = os.path.join(D, "DOWNLOAD_LOG.csv"); new = not os.path.exists(log)
lw = csv.writer(open(log, "a", newline="", encoding="utf-8"))
if new: lw.writerow(["ticker", "label", "url", "status", "bytes", "sha256", "fetched_utc"])
refused = []
for r in rows:
    tk, lab, url = r["ticker"], r["label"], r["url"]
    stem = "%s_%s" % (tk, lab)
    if any(os.path.exists(os.path.join(D, sub, stem + ext)) for sub in ("raw", "manual") for ext in (".pdf", ".html")):
        print("have", stem); continue
    try:
        resp = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "asset-data-research-script/1.0", "Accept-Encoding": "identity"}), timeout=60)
        b = resp.read(); ext = ".pdf" if b[:5] == b"%PDF-" else ".html"
        if ext == ".html" and (b"captcha" in b[:20000].lower() or b"access denied" in b[:5000].lower()): raise RuntimeError("captcha/denied page")
        open(os.path.join(RAW, stem + ext), "wb").write(b)
        lw.writerow([tk, lab, url, "ok", len(b), hashlib.sha256(b).hexdigest(), datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")]); print("ok  ", stem, len(b))
    except Exception as e:
        lw.writerow([tk, lab, url, "refused/failed: " + str(e)[:60], 0, "", datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")]); refused.append((stem, url)); print("FAIL", stem, str(e)[:60])
    time.sleep(1.0)
if refused:
    print("\nSAVE BY HAND (open the link in your browser, save as <name>.pdf or <name>.html into the 'manual' folder):")
    for s, u in refused: print("  ", s, "<-", u)
