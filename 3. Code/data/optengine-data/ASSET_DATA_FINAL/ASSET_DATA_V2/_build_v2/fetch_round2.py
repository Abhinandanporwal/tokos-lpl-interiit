"""Round 2 collection (2026-11-12): (1) iShares issuer data-download files for ICF and REZ (BlackRock, issuer source);
(2) SEC XBRL company facts for the stocks whose Yahoo dividends were not confirmed by the SEC frames.

Usage: python -I fetch_round2.py <ASSET_DATA_V2>
Generic User-Agent only; no personal details.
"""
import sys, os, csv, json, time, hashlib, datetime, urllib.request, urllib.error
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills")
UA_B = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
def get(url, dest, ua, logw):
    if os.path.exists(dest) and os.path.getsize(dest) > 500: return "have"
    status, body = "", b""
    for a in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=90) as r: body = r.read()
            status = "ok"; break
        except urllib.error.HTTPError as e:
            status = "HTTP %s" % e.code
            if e.code in (403, 404): break
            time.sleep(4)
        except Exception as e: status = type(e).__name__; time.sleep(4)
    if status == "ok": open(dest, "wb").write(body)
    logw.writerow([os.path.basename(dest), url, status, len(body), hashlib.sha256(body).hexdigest() if body else "", datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")])
    return status
# 1. iShares
d = os.path.join(PF, "ishares_issuer_2026-11-12"); os.makedirs(os.path.join(d, "raw"), exist_ok=True)
lf = open(os.path.join(d, "FETCH_LOG.csv"), "a", encoding="utf-8", newline=""); lw = csv.writer(lf)
for t, pid in (("ICF", 239482), ("REZ", 239545)):
    u = "https://www.blackrock.com/varnish-api/blk-one01-product-data/product-data/api/v1/get-fund-document?appType=PRODUCT_PAGE&appSubType=ISHARES&targetSite=us-ishares&locale=en_US&portfolioId=%d&component=fundDownload&userType=individual" % pid
    print(t, get(u, os.path.join(d, "raw", t + "_fund_download.xml"), UA_B, lw)); time.sleep(1)
lf.close()
# 2. SEC company facts
tick = json.load(open(os.path.join(PF, "sec_frames_2026-11-12", "raw", "company_tickers.json"), encoding="utf-8"))
CIK = {v["ticker"].upper(): int(v["cik_str"]) for v in tick.values()}
want = []
for r in csv.DictReader(open(os.path.join(PF, "verification_after_fix_2026-11-12", "B_stocks_yahoo_vs_sec_per_company.csv"), encoding="utf-8")):
    v = r.get("verdict") or ""
    if v.startswith("NOT CONFIRMED") or v.startswith("CLOSE") or r["status"].startswith("no dividend-per-share fact"): want.append(r["product_id"])
d = os.path.join(PF, "sec_companyfacts_2026-11-12"); os.makedirs(os.path.join(d, "raw"), exist_ok=True)
lf = open(os.path.join(d, "FETCH_LOG.csv"), "a", encoding="utf-8", newline=""); lw = csv.writer(lf)
c = {}
for t in want:
    cik = CIK.get(t.replace("-", "."), CIK.get(t))
    if not cik: print(t, "no CIK"); continue
    s = get("https://data.sec.gov/api/xbrl/companyfacts/CIK%010d.json" % cik, os.path.join(d, "raw", "companyfacts_%s.json" % t), "asset-data-research-script/1.0", lw)
    c[s] = c.get(s, 0) + 1; time.sleep(0.25)
lf.close(); print("company facts:", len(want), c)
