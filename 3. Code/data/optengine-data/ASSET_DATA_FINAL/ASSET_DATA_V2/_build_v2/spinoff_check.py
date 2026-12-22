"""Spin-off check: for every date where our close / Yahoo close changes level, what did each series do on that day,
and did a new company start trading in OUR data around that date (the spun-off company)?

Usage: python -I spinoff_check.py <ASSET_DATA_V2> <out_dir>
"""
import sys, os, csv, json, glob, statistics, datetime, collections
V2, OUT = sys.argv[1], sys.argv[2]
PF = os.path.join(V2, "pending_fills"); csv.field_size_limit(10**9)
def day(ts): return (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts))).strftime("%Y-%m-%d")
def D(s): return datetime.date.fromisoformat(s)
INV = {r["product_id"]: r for r in csv.DictReader(open(os.path.join(V2, "DATA_INVENTORY_PRODUCTS.csv"), encoding="utf-8-sig"))}
P = collections.defaultdict(dict)
with open(os.path.join(V2, "01_Equities_and_indices", "prices.csv"), encoding="utf-8-sig", newline="") as fh:
    for r in csv.DictReader(fh):
        try: P[r["product_id"]][r["date"]] = float(r["close"])
        except Exception: pass
starts = {p: min(d) for p, d in P.items() if d}
allret = collections.defaultdict(list)
for p, o in P.items():
    ds = sorted(o)
    for i in range(1, len(ds)): allret[ds[i]].append(o[ds[i]] / o[ds[i - 1]] - 1)
med = {d: statistics.median(v) for d, v in allret.items()}
rows = []
for h in csv.DictReader(open(os.path.join(PF, "verification_after_fix_2026-11-12", "H_price_level_differences_ours_vs_yahoo.csv"), encoding="utf-8")):
    pid = h["product_id"]
    if pid not in P: continue
    res = json.load(open(os.path.join(PF, "yahoo_2026-11-12", "raw", pid + ".json"), encoding="utf-8"))["chart"]["result"][0]
    ts = res["timestamp"]; q = res["indicators"]["quote"][0]["close"]
    yc = {day(t): c for t, c in zip(ts, q) if c is not None}
    ysp = {day(v["date"]): v["numerator"] / v["denominator"] for v in ((res.get("events") or {}).get("splits") or {}).values() if v.get("denominator")}
    o = P[pid]; com = sorted(set(o) & set(yc)); lvl = [o[d] / yc[d] for d in com]
    i = 10
    while i < len(com) - 10:
        b = statistics.median(lvl[i - 10:i]); a = statistics.median(lvl[i:i + 10])
        if abs(b / a - 1) > 0.004 and abs(lvl[i - 1] / lvl[i] - 1) > 0.004:
            d = com[i]; ro = o[d] / o[com[i - 1]] - 1; ry = yc[d] / yc[com[i - 1]] - 1; m = med.get(d, 0)
            near = [(sd, r) for sd, r in ysp.items() if abs((D(d) - D(sd)).days) <= 3]
            newco = [p for p, s in starts.items() if p != pid and abs((D(s) - D(d)).days) <= 7 and s > "2016-11-20"]
            # which series shows the abnormal move?
            ao, ay = ro - m, ry - m
            if abs(ao) > 3 * abs(ay) and abs(ao) > 0.004: who = "OUR close has the abnormal move (ours not adjusted, Yahoo adjusted)"
            elif abs(ay) > 3 * abs(ao) and abs(ay) > 0.004: who = "YAHOO's close has the abnormal move (Yahoo not adjusted, ours adjusted)"
            else: who = "both move: the two sources adjust by different factors"
            rows.append([pid, d, "%.4f" % (b / a), "%+.2f%%" % (100 * ro), "%+.2f%%" % (100 * ry), "%+.2f%%" % (100 * m), "" if not near else "%.4g" % near[0][1], ",".join(newco), who])
            i += 10
        else: i += 1
with open(os.path.join(OUT, "Q_spinoff_events.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "date", "our_level_before_over_after", "our_return_that_day", "yahoo_return_that_day", "median_stock_return_that_day", "yahoo_event_ratio", "new_company_in_our_data_within_7_days", "reading"]); w.writerows(rows)
c = collections.Counter(r[8].split(":")[0].split("(")[0].strip() for r in rows)
print("level-change events:", len(rows), "in", len(set(r[0] for r in rows)), "stocks"); print(dict(c))
for r in sorted(rows, key=lambda r: -abs(float(r[2]) - 1)): print("  %-5s %s level x%s | ours %s Yahoo %s market %s | Yahoo ratio %-6s | new company: %-10s | %s" % (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8][:48]))
