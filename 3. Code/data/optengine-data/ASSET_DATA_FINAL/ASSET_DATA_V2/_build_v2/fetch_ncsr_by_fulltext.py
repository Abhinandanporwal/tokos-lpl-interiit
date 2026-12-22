"""Find a fund's SEC annual reports (N-CSR) with EDGAR full-text search, save them and print the financial-highlights passage.

Usage: python -I fetch_ncsr_by_fulltext.py <out_dir> "<fund name as printed>" <label> <startdt> <enddt> [--contact-from-env]
The Archives documents need an identified User-Agent (SEC_CONTACT env var; never printed or saved).
"""
import sys, os, re, csv, json, html, time, hashlib, datetime, urllib.request, urllib.parse
OUT, NAME, LABEL, S, E = sys.argv[1:6]
RAW = os.path.join(OUT, "raw"); os.makedirs(RAW, exist_ok=True)
UA = os.environ.get("SEC_CONTACT", "") if "--contact-from-env" in sys.argv else "asset-data-research-script/1.0"
def get(url, ua):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=120) as r: return r.read()
q = urllib.parse.quote('"%s"' % NAME)
CIKARG = next((a.split("=")[1] for a in sys.argv if a.startswith("--cik=")), None)      # optional: only this registrant
j = json.loads(get("https://efts.sec.gov/LATEST/search-index?q=%s&forms=N-CSR&dateRange=custom&startdt=%s&enddt=%s%s" % (q, S, E, "&ciks=%010d" % int(CIKARG) if CIKARG else ""), "asset-data-research-script/1.0"))
hits = j.get("hits", {}).get("hits", [])
print("full-text hits:", (j.get("hits", {}).get("total") or {}).get("value"))
lw = csv.writer(open(os.path.join(OUT, "FETCH_LOG.csv"), "a", encoding="utf-8", newline=""))
seen = set()
for h in hits:
    src = h["_source"]; adsh, fn = h["_id"].split(":"); cik = int(src["ciks"][0])
    if adsh in seen: continue
    seen.add(adsh)
    url = "https://www.sec.gov/Archives/edgar/data/%d/%s/%s" % (cik, adsh.replace("-", ""), fn)
    dest = os.path.join(RAW, "%s_%s_%s" % (LABEL, src["file_date"], fn))
    if not os.path.exists(dest):
        try: b = get(url, UA); open(dest, "wb").write(b); lw.writerow([os.path.basename(dest), url, "ok", len(b), hashlib.sha256(b).hexdigest(), datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")])
        except Exception as e: print("  fetch failed", url, type(e).__name__); continue
        time.sleep(0.4)
    t = open(dest, "rb").read().decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t); t = re.sub(r"\s+", " ", html.unescape(t))
    print("\n==", src["file_date"], src.get("period_ending"), fn, "chars", len(t))
    n = 0
    for m in re.finditer(re.escape(NAME), t):
        seg = t[m.start():m.start() + 1500]
        if re.search(r"(?i)distributions", seg) and re.search(r"(?i)net asset value", seg[:700]):
            print("   ...", seg.encode("ascii", "replace").decode()[:1400]); n += 1
            if n >= 2: break
    if n == 0: print("   (no financial-highlights passage found right after the fund name)")
