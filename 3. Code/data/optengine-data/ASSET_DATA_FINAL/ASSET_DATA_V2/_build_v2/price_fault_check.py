"""HON, IBKR, CRH: what exactly is wrong in our closes, and can Yahoo be trusted for them?
Usage: python -I price_fault_check.py <ASSET_DATA_V2>
Own-data tests only (no third price source was reachable): repeated closes, agreement with Yahoo on the other days,
and for HON the value of the spun-off company (HONA is in our own price file)."""
import sys, os, csv, json, datetime, statistics, collections, urllib.request, urllib.parse
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills")
def day(ts): return (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts))).strftime("%Y-%m-%d")
want = {"HON", "HONA", "IBKR", "CRH", "MSFT", "JPM", "Q", "SOLS"}
rows = collections.defaultdict(dict)
with open(os.path.join(V2, "01_Equities_and_indices", "prices.csv"), encoding="utf-8-sig", newline="") as fh:
    for r in csv.DictReader(fh):
        if r["product_id"] in want: rows[r["product_id"]][r["date"]] = r
def yc(p):
    res = json.load(open(os.path.join(PF, "yahoo_2026-11-12", "raw", p + ".json"), encoding="utf-8"))["chart"]["result"][0]
    return {day(t): c for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]) if c is not None}, res
for p in ("IBKR", "CRH", "HON", "MSFT", "JPM"):
    o = {d: float(r["close"]) for d, r in rows[p].items()}; y, _ = yc(p); ds = sorted(set(o) & set(y))
    rep_o = [ds[i] for i in range(1, len(ds)) if o[ds[i]] == o[ds[i - 1]]]; rep_y = [ds[i] for i in range(1, len(ds)) if abs(y[ds[i]] / y[ds[i - 1]] - 1) < 1e-9]
    lvl = [o[d] / y[d] for d in ds]; exact = sum(1 for v in lvl if abs(v - 1) < 0.0005)
    # longest run of repeated closes in ours
    run = best = 0; bestend = ""
    for i in range(1, len(ds)):
        run = run + 1 if o[ds[i]] == o[ds[i - 1]] else 0
        if run > best: best, bestend = run, ds[i]
    print("%-5s days=%d | our close equal to the previous day's: %d days (Yahoo: %d) | longest run of identical closes in ours: %d days ending %s | days where ours = Yahoo within 0.05%%: %d" % (p, len(ds), len(rep_o), len(rep_y), best + 1 if best else 1, bestend, exact))
    if p in ("IBKR", "CRH"):
        bad = [d for d in ds if abs(o[d] / y[d] - 1) > 0.0005]
        print("      days that differ from Yahoo: %d, first %s last %s ; sample of ours around a repeat: %s" % (len(bad), bad[0] if bad else "", bad[-1] if bad else "", [(d, rows[p][d]["close"], rows[p][d]["volume"], "%.2f" % y[d]) for d in ds[ds.index(rep_o[0]) - 2: ds.index(rep_o[0]) + 4]] if rep_o else ""))
print()
o = {d: float(r["close"]) for d, r in rows["HON"].items()}; y, res = yc("HON")
for d in sorted(o):
    if "2026-06-10" <= d <= "2026-07-03": print("  HON %s ours %.2f  Yahoo %.2f | HONA ours %s | Yahoo/ours %.4f" % (d, o[d], y.get(d, float("nan")), rows["HONA"].get(d, {}).get("close", "-"), y.get(d, float("nan")) / o[d]))
print("  Yahoo events for HON:", sorted((day(v["date"]), v.get("splitRatio")) for v in ((res.get("events") or {}).get("splits") or {}).values()))
yh, _ = yc("HONA") if os.path.exists(os.path.join(PF, "yahoo_2026-11-12", "raw", "HONA.json")) else ({}, None)
print("  HONA Yahoo first dates:", sorted(yh)[:3], [round(yh[d], 2) for d in sorted(yh)[:3]])
# SEC full-text: Honeywell's own filings about the distribution
q = urllib.parse.quote('"Honeywell Aerospace" "distribution" "for every"')
try:
    j = json.loads(urllib.request.urlopen(urllib.request.Request("https://efts.sec.gov/LATEST/search-index?q=%s&ciks=0000773840&dateRange=custom&startdt=2026-04-01&enddt=2026-07-31" % q, headers={"User-Agent": "asset-data-research-script/1.0"}), timeout=40).read())
    for h in j["hits"]["hits"][:8]: print("  SEC hit:", h["_source"]["form"], h["_source"]["file_date"], h["_id"], (h["_source"].get("file_description") or "")[:60])
except Exception as e: print("  SEC search error", e)
