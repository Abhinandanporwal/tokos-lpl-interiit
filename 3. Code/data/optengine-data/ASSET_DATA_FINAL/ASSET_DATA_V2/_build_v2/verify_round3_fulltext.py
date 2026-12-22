"""Round 3 (2026-11-12): for stocks still not confirmed, look for each Yahoo dividend amount in the company's OWN SEC filings.

Source: SEC EDGAR full-text search (https://efts.sec.gov/LATEST/search-index), which searches the text of filings since 2001.
For each unmatched Yahoo payment the query is:  "dividend"  AND  "$<amount> per share" (and spelling variants), restricted to
the company's CIK and to filings dated from 150 days before to 60 days after the ex-date.
A hit means: a filing of that company, in that period, prints that per-share amount together with the word dividend.
It does not prove the ex-date. No hit does not prove the amount wrong (wording differs, foreign filers file differently).

Usage: python -I verify_round3_fulltext.py <ASSET_DATA_V2>
"""
import sys, os, csv, json, time, datetime, collections, urllib.request, urllib.parse, urllib.error
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills"); OUT = os.path.join(PF, "verification_round2_2026-11-12")
def day(ts): return (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts))).strftime("%Y-%m-%d")
def D(s): return datetime.date.fromisoformat(s)
tick = json.load(open(os.path.join(PF, "sec_frames_2026-11-12", "raw", "company_tickers.json"), encoding="utf-8"))
CIK = {v["ticker"].upper(): int(v["cik_str"]) for v in tick.values()}
second = {r["product_id"]: r for r in csv.DictReader(open(os.path.join(OUT, "O_stocks_second_check_company_facts.csv"), encoding="utf-8"))}
todo = [t for t, r in second.items() if not r["second_check"].startswith("CONFIRMED")]
pays = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(OUT, "O_stocks_second_check_payments.csv"), encoding="utf-8")):
    if r["product_id"] in todo and r["result"] != "matched": pays[r["product_id"]].append((r["ex_date"], float(r["yahoo_amount"])))
def splits(t):
    res = json.load(open(os.path.join(PF, "yahoo_2026-11-12", "raw", t + ".json"), encoding="utf-8"))["chart"]["result"][0]
    return {day(v["date"]): float(v["numerator"]) / float(v["denominator"]) for v in ((res.get("events") or {}).get("splits") or {}).values() if v.get("denominator")}
cache_p = os.path.join(OUT, "fulltext_cache.json")
cache = json.load(open(cache_p)) if os.path.exists(cache_p) else {}
def fts(cik, phrase, s, e):
    key = "%d|%s|%s|%s" % (cik, phrase, s, e)
    if key in cache: return cache[key]
    q = urllib.parse.quote('"dividend" "%s"' % phrase)
    url = "https://efts.sec.gov/LATEST/search-index?q=%s&ciks=%010d&dateRange=custom&startdt=%s&enddt=%s" % (q, cik, s, e)
    out = None
    for a in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "asset-data-research-script/1.0"})
            with urllib.request.urlopen(req, timeout=40) as r: j = json.loads(r.read())
            h = j.get("hits", {}); n = (h.get("total") or {}).get("value", 0)
            first = h.get("hits", [{}])[0].get("_source", {}) if n else {}
            out = [n, first.get("form", ""), first.get("file_date", ""), first.get("adsh", "")]; break
        except urllib.error.HTTPError as e_:
            if e_.code == 429: time.sleep(10)
            else: time.sleep(2)
        except Exception: time.sleep(2)
    time.sleep(0.15)
    if out is not None: cache[key] = out
    return out or [None, "", "", ""]
def fmt(v):
    outs = []
    for nd in (2, 3, 4):
        if abs(round(v, nd) - v) < 6e-5 * max(1, v):
            s = ("%." + str(nd) + "f") % v
            outs += ["$" + s, "$" + s.lstrip("0")] if v < 1 else ["$" + s]
            if nd == 2 and s.endswith("0"): outs.append("$" + s[:-1])
            break
    return outs
rows = []; per = {}
for t in todo:
    cik = CIK.get(t.replace("-", "."), CIK.get(t)); sp = splits(t)
    hit = miss = err = 0
    for d, a in pays[t]:
        cands = {round(a, 5)}
        for sd, r in sp.items():
            if sd > d: cands |= {round(c * r, 5) for c in cands}
        s, e = (D(d) - datetime.timedelta(days=150)).isoformat(), (D(d) + datetime.timedelta(days=60)).isoformat()
        found = None; tried = 0
        for c in sorted(cands, key=lambda x: len(("%.5f" % x).rstrip("0"))):
            for f in fmt(c):
                for tail in (" per share", " per common share", " per ordinary share"):
                    r_ = fts(cik, f + tail, s, e); tried += 1
                    if r_[0] is None: err += 1
                    elif r_[0] > 0: found = (f + tail, r_); break
                if found: break
            if found: break
        if found: hit += 1
        else: miss += 1
        rows.append([t, d, a, "found" if found else "not found", "" if not found else found[0], "" if not found else found[1][0], "" if not found else found[1][1], "" if not found else found[1][2], "" if not found else "https://www.sec.gov/Archives/edgar/data/%d/%s/" % (cik, found[1][3].replace("-", ""))])
    per[t] = (hit, miss, err)
    json.dump(cache, open(cache_p, "w"))
    print("%-5s unmatched Yahoo payments=%3d : amount found in the company's filings=%3d, not found=%3d %s" % (t, hit + miss, hit, miss, "(query errors %d)" % err if err else ""))
with open(os.path.join(OUT, "P_stocks_third_check_fulltext.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "ex_date", "yahoo_amount", "result", "phrase_found", "filings_with_it", "first_form", "first_filing_date", "filing_folder"]); w.writerows(rows)
tot = len(rows); f_ = sum(1 for r in rows if r[3] == "found")
print("TOTAL unmatched payments searched: %d ; found in the company's own filings: %d (%.1f%%)" % (tot, f_, 100 * f_ / max(1, tot)))
