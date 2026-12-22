"""Round 4 (2026-11-12): (a) which of the not-confirmed / mostly-confirmed stocks are foreign companies (SEC submissions data:
state or country of incorporation, business address, annual-report form 10-K vs 20-F/40-F);
(b) one more search of the companies' own SEC filings for the payments still unconfirmed, allowing for Yahoo's rounding to
3 decimals (0.273 may be 0.2725), for amounts Yahoo scaled for a later spin-off, and for a predecessor company's filings.

Usage: python -I verify_round4.py <ASSET_DATA_V2>
"""
import sys, os, csv, json, time, datetime, collections, urllib.request, urllib.parse, urllib.error
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills"); OUT = os.path.join(PF, "verification_round2_2026-11-12")
UA = "asset-data-research-script/1.0"
def D(s): return datetime.date.fromisoformat(s)
def getj(url):
    for a in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40) as r: return json.loads(r.read())
        except urllib.error.HTTPError as e: time.sleep(8 if e.code == 429 else 2)
        except Exception: time.sleep(2)
    return None
tick = json.load(open(os.path.join(PF, "sec_frames_2026-11-12", "raw", "company_tickers.json"), encoding="utf-8"))
CIK = {v["ticker"].upper(): int(v["cik_str"]) for v in tick.values()}
status = {r["product_id"]: r for r in csv.DictReader(open(os.path.join(V2, "CHANGES", "stock_dividend_status.csv"), encoding="utf-8"))}
todo = [p for p, r in status.items() if r["status"] in ("not_confirmed", "mostly_confirmed")]
# (a)
rowsA = []; foreign = set()
for t in todo:
    j = getj("https://data.sec.gov/submissions/CIK%010d.json" % CIK[t]) or {}
    forms = collections.Counter(j.get("filings", {}).get("recent", {}).get("form", []))
    biz = (j.get("addresses") or {}).get("business") or {}
    inc = j.get("stateOfIncorporationDescription") or j.get("stateOfIncorporation") or ""
    annual = "10-K" if forms.get("10-K") else ("20-F" if forms.get("20-F") else ("40-F" if forms.get("40-F") else "?"))
    us_addr = not (biz.get("stateOrCountryDescription") or "").strip() or len((biz.get("stateOrCountry") or "")) == 2 and (biz.get("stateOrCountry") or "").isalpha() and (biz.get("stateOrCountry") or "") not in ("L2", "P7")
    country = biz.get("stateOrCountryDescription") or biz.get("stateOrCountry") or ""
    rowsA.append([t, j.get("name", ""), inc, country, biz.get("city", ""), annual, forms.get("6-K", 0)])
    time.sleep(0.2)
with open(os.path.join(OUT, "R_company_domicile.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "sec_name", "incorporated_in", "business_address_state_or_country", "city", "annual_report_form", "6-K_filings_recent"]); w.writerows(rowsA)
print("=== (a) domicile, from SEC submissions data ===")
for r in rowsA: print("  %-5s %-34s inc: %-16s business: %-18s %-14s annual report: %s  6-K: %s" % (r[0], r[1][:34], r[2][:16], r[3][:18], r[4][:14], r[5], r[6]))

# (b)
cache_p = os.path.join(OUT, "fulltext_cache_round4.json")
cache = json.load(open(cache_p)) if os.path.exists(cache_p) else {}
def fts(cik, q, s, e):
    key = "%d|%s|%s|%s" % (cik, q, s, e)
    if key in cache: return cache[key]
    j = getj("https://efts.sec.gov/LATEST/search-index?q=%s&ciks=%010d&dateRange=custom&startdt=%s&enddt=%s" % (urllib.parse.quote(q), cik, s, e))
    time.sleep(0.15)
    if j is None: return None
    h = j.get("hits", {}); n = (h.get("total") or {}).get("value", 0); f = h.get("hits", [{}])[0].get("_source", {}) if n else {}
    cache[key] = [n, f.get("form", ""), f.get("file_date", ""), f.get("adsh", "")]; return cache[key]
PRED = {"TKO": [(1091907, "World Wrestling Entertainment (predecessor of TKO Group; same share history in the price file)")]}
SCALE = {"HWM": [("2020-04-01", 1.3040)]}     # our close / Yahoo close level before the 2020 separation (Yahoo scaled older dividends by it)
third = collections.defaultdict(dict)
for r in csv.DictReader(open(os.path.join(OUT, "P_stocks_third_check_fulltext.csv"), encoding="utf-8")): third[r["product_id"]][r["ex_date"]] = r
rowsB = []; res = {}
for t in todo:
    left = [(d, float(r["yahoo_amount"])) for d, r in sorted(third[t].items()) if r["result"] != "found"]
    ciks = [(CIK[t], "")] + PRED.get(t, [])
    found = 0
    for d, a in left:
        cands = [a]
        for sd, k in SCALE.get(t, []):
            if d < sd: cands.append(round(a * k, 4))
        more = []
        for c in cands:
            s3 = "%.3f" % c
            if abs(float(s3) - c) < 1e-6: more += [round(c - 0.0005, 4), round(c + 0.0005, 4)]     # Yahoo rounds to 3 decimals
            more.append(round(c, 2)) if abs(round(c, 2) - c) < 0.0006 else None
        cands += more
        s, e = (D(d) - datetime.timedelta(days=200)).isoformat(), (D(d) + datetime.timedelta(days=90)).isoformat()
        hit = None
        for cik, note in ciks:
            for c in cands:
                forms = []
                for nd in (2, 3, 4):
                    if abs(round(c, nd) - c) < 1e-7: forms.append(("%." + str(nd) + "f") % c); break
                if not forms: forms.append("%.4f" % c)
                for f in forms:
                    for v in ("$" + f, "$" + f.lstrip("0")):
                        for q in ('"dividend" "%s per share"' % v, '"dividend" "%s"' % v):
                            r_ = fts(cik, q, s, e)
                            if r_ and r_[0] > 0: hit = (q, r_, cik, note); break
                        if hit: break
                    if hit: break
                if hit: break
            if hit: break
        found += hit is not None
        rowsB.append([t, d, a, "found" if hit else "not found", "" if not hit else hit[0], "" if not hit else hit[1][1], "" if not hit else hit[1][2], "" if not hit else "https://www.sec.gov/Archives/edgar/data/%d/%s/" % (hit[2], hit[1][3].replace("-", "")), "" if not hit else hit[3]])
    json.dump(cache, open(cache_p, "w"))
    res[t] = (len(left), found)
with open(os.path.join(OUT, "S_stocks_fourth_check_fulltext.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "ex_date", "yahoo_amount", "result", "query_that_hit", "form", "filing_date", "filing_folder", "note"]); w.writerows(rowsB)
print("\n=== (b) payments still unconfirmed after round 3: found now / searched ===")
for t in todo:
    n_all = int(status[t]["dividend_rows_added"]); left, f = res[t]
    nf = [(r[1], r[2]) for r in rowsB if r[0] == t and r[3] != "found"]
    print("  %-5s payments %3d | still open before %3d | found now %3d | remaining %3d %s" % (t, n_all, left, f, left - f, [("%s:%g" % (d[2:], a)) for d, a in nf][:14]))
