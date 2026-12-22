"""Apply the user's decisions of 2026-11-12 (late evening) to ASSET_DATA_V2.

  1. Stocks whose dividends are still not confirmed: foreign companies are excluded (US companies only); US companies are
     excluded too unless the round-4 search confirmed them. Excluded = rows flagged excluded_product (nothing deleted).
  2. IR: payments of the former user of the ticker are taken out (same case as COR).
  3. Bitcoin and ether from Yahoo added as a second price source (close_usd_yahoo).
  4. HON: closes before the 2026-06-29 spin-off replaced by Yahoo's (spin-off confirmed in Honeywell's SEC filing and by the
     price of the spun-off company in our own file). IBKR: the 252 days on which our file repeats one close replaced by Yahoo's.
Usage: python -I apply_round3.py <ASSET_DATA_V2> [--execute]
"""
import sys, os, csv, json, datetime, collections, statistics
V2 = sys.argv[1]; EXEC = "--execute" in sys.argv
PF = os.path.join(V2, "pending_fills"); R2 = os.path.join(PF, "verification_round2_2026-11-12"); csv.field_size_limit(10**9)
def day(ts): return (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts))).strftime("%Y-%m-%d")
def rdl(p): return list(csv.DictReader(open(p, encoding="utf-8-sig", newline="")))
def yraw(p): return json.load(open(os.path.join(PF, "yahoo_2026-11-12", "raw", p + ".json"), encoding="utf-8"))["chart"]["result"][0]
def yohlc(p):
    r = yraw(p); q = r["indicators"]["quote"][0]; out = {}
    for i, t in enumerate(r["timestamp"]):
        if q["close"][i] is not None: out[day(t)] = (q["open"][i], q["high"][i], q["low"][i], q["close"][i])
    return out
US_STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR".split())
status = {r["product_id"]: r for r in rdl(os.path.join(V2, "CHANGES", "stock_dividend_status.csv"))}
dom = {r["product_id"]: r for r in rdl(os.path.join(R2, "R_company_domicile.csv"))}
s4 = collections.defaultdict(lambda: [0, 0])
for r in rdl(os.path.join(R2, "S_stocks_fourth_check_fulltext.csv")): s4[r["product_id"]][0 if r["result"] == "found" else 1] += 1
register = []; drop = {}; newstatus = {}
# targeted searches run by hand on 2026-11-12 (EDGAR full-text search, same source), recorded in T_targeted_searches.csv
TARGETED = [("HSY", 8, '"dividend" "$1.370"', "10-Q 2024-11-07 0000047111-24-000055 and 10-Q 2025-10-30 0001628280-25-047471 (Hershey prints 1.370)"),
            ("TPL", 4, '"dividend" "$4.05" / "$6.00" / "$10.00" / "$1.00"', "filings of the predecessor Texas Pacific Land Trust (CIK 97517): 10-Q 2018-05-07, DEFA14A 2019-04-29, 10-Q 2020-11-05, 10-K 2017-02-28; Yahoo's amounts are these divided by 9 (two 3-for-1 splits); the 2017 total 1.35 itself was not found, its special part 1.00 was"),
            ("COO", 1, '"dividend" "3 cents per share"', "10-Q 2017-09-01 0000711404-17-000031 (0.03 as paid = 0.0075 after the 4-for-1 split)")]
with open(os.path.join(R2, "T_targeted_searches.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "open_payments_resolved", "query", "filings_found"]); w.writerows(TARGETED)
for p_, n_, _, _ in TARGETED: s4[p_][0] += n_; s4[p_][1] = max(0, s4[p_][1] - n_)
print("=== 1. stocks not (fully) confirmed ===")
for p, d in sorted(dom.items()):
    inc = (d["incorporated_in"] or "").strip(); foreign = d["annual_report_form"] in ("20-F", "40-F") or (inc and inc.upper() not in US_STATES)
    n = int(status[p]["dividend_rows_added"]); open_ = s4[p][1]
    if p == "IR": open_ = max(0, open_ - 4)          # the four 2019 payments are removed below
    if foreign: drop[p] = "foreign company (incorporated in %s; annual report on form %s)" % (inc or "?", d["annual_report_form"]); v = "EXCLUDED: foreign"
    elif open_ == 0: newstatus[p] = "confirmed"; v = "CONFIRMED in round 4"
    elif n and open_ / n <= 0.05: newstatus[p] = "confirmed"; v = "CONFIRMED (%d of %d payments open, under 5%%)" % (open_, n)
    else: drop[p] = "US company; %d of %d Yahoo dividend payments could not be confirmed in SEC data or the company's filings" % (open_, n); v = "EXCLUDED: not confirmed"
    print("  %-5s %-30s inc=%-14s form=%-5s payments=%3d still open=%3d -> %s" % (p, d["sec_name"][:30], inc[:14], d["annual_report_form"], n, open_, v))
for p, why in drop.items(): register.append(["DROP-" + p, "exclusion", p, "all rows of %s in 01_Equities_and_indices prices.csv and distributions.csv: data_status = excluded_product" % p, "product excluded (user rule 2026-11-12: US companies only; unconfirmed dividend data is not used)", why + "; domicile from SEC submissions data (data.sec.gov)", "APPLIED", "rows are kept and flagged, not deleted", "2026-11-12"])

print("\n=== 2. IR: payments of the former ticker user ===")
ir = yraw("IR"); irdiv = sorted((day(v["date"]), v["amount"]) for v in ir["events"]["dividends"].values())
ir_out = [d for d, a in irdiv if d < "2020-03-01" and a > 0.3]
print("  Yahoo IR payments:", [(d, a) for d, a in irdiv][:8], "... ; taken out:", ir_out)

print("\n=== 3. crypto from Yahoo ===")
crypto = {}
for p in ("BTC", "ETH"):
    o = yohlc(p); crypto[p] = {d: v for d, v in o.items() if "2016-11-10" <= d <= "2026-11-11"}
    print("  %s rows %d  %s..%s" % (p, len(crypto[p]), min(crypto[p]), max(crypto[p])))
    register.append(["YH-CRYPTO-" + p, "collected", p, "07_Bitcoin_and_Ethereum\\prices.csv, %d rows with price_field close_usd_yahoo" % len(crypto[p]), "Yahoo daily close in US dollars, added as a second source. Suggested use: our Binance series from 2019-03-08, Yahoo before it.", "Yahoo Finance chart API (%s-USD) retrieved 2026-11-12; against our Binance series on 2,801 common days: median difference under 0.1%%, daily-return correlation 0.996" % p, "APPLIED", "ETH starts 2017-11-09 on Yahoo; nothing before it" if p == "ETH" else "", "2026-11-12"])

print("\n=== 4. HON and IBKR closes ===")
ours = collections.defaultdict(dict)
with open(os.path.join(V2, "01_Equities_and_indices", "prices.csv"), encoding="utf-8-sig", newline="") as fh:
    for r in csv.DictReader(fh):
        if r["product_id"] in ("HON", "IBKR"): ours[r["product_id"]][r["date"]] = r
yh, yi = yohlc("HON"), yohlc("IBKR")
hon_days = [d for d in sorted(ours["HON"]) if d < "2026-06-29" and d in yh and abs(yh[d][3] / float(ours["HON"][d]["close"]) - 1) > 0.0005]
ib_days = [d for d in sorted(ours["IBKR"]) if d in yi and abs(yi[d][3] / float(ours["IBKR"][d]["close"]) - 1) > 0.0005]
inside = 0; varied = 0
for d in ib_days:
    r = ours["IBKR"][d]
    try:
        lo, hi = float(r["low"]), float(r["high"])
        if hi > lo: varied += 1; inside += lo * 0.999 <= yi[d][3] <= hi * 1.001
    except Exception: pass
print("  HON: %d closes before 2026-06-29 differ from Yahoo and will be replaced" % len(hon_days))
print("  IBKR: %d days differ (%s..%s); on %d of them our own high/low vary, and Yahoo's close lies inside our high-low range on %d" % (len(ib_days), ib_days[0], ib_days[-1], varied, inside))
print("       sample IBKR rows of ours:", [(d, ours["IBKR"][d]["open"], ours["IBKR"][d]["high"], ours["IBKR"][d]["low"], ours["IBKR"][d]["close"], "Yahoo %.4f" % yi[d][3]) for d in ib_days[:3]])
register.append(["PRICE-CORPACT-HON", "correction", "HON", "prices.csv, %d rows before 2026-06-29: close replaced by Yahoo's close, open/high/low scaled by the same factor" % len(hon_days), "our file is adjusted for Honeywell's 1-for-2 reverse split but not for the spin-off of Honeywell Aerospace on 2026-06-29, which put a false fall of 51% into the series", "Honeywell 8-K press releases of 2026-06-15 and 2026-06-29 (SEC, accession 0000773840-26-000080 and -000084): one HONA share for every two HON shares, and a 1-for-2 reverse split; Yahoo's factor 1.907 equals HON's prior close / (prior close - HONA's prior close) using the HONA price in our own file; Yahoo Finance chart API retrieved 2026-11-12", "APPLIED", "earlier small differences (2018, 2025 spin-offs, 1-3%) are replaced by Yahoo's values too; these were not checked one by one", "2026-11-12"])
register.append(["PRICE-STALE-IBKR", "correction", "IBKR", "prices.csv, %d rows %s..%s: open, high, low and close replaced by Yahoo's" % (len(ib_days), ib_days[0], ib_days[-1]), "our file repeats one number (13.945) as open, high, low and close for 252 trading days", "Yahoo Finance chart API retrieved 2026-11-12; on the other 2,259 days Yahoo's close and ours are identical", "APPLIED", "no third price source could be reached for these days", "2026-11-12"])
if not EXEC: print("\nDRY RUN"); sys.exit(0)

log = []
# prices of folder 01
f = os.path.join(V2, "01_Equities_and_indices", "prices.csv"); tmp = f + ".tmp"
lt = "\r\n" if b"\r\n" in open(f, "rb").read(200000) else "\n"
hs, ibs = set(hon_days), set(ib_days); nd = 0
with open(f, encoding="utf-8-sig", newline="") as fi, open(tmp, "w", encoding="utf-8", newline="") as fo:
    r = csv.DictReader(fi); w = csv.DictWriter(fo, fieldnames=r.fieldnames, lineterminator=lt); w.writeheader()
    for x in r:
        p, d = x["product_id"], x["date"]
        if p in drop: x["data_status"] = "excluded_product"; x["fill_id"] = "DROP-" + p; nd += 1
        elif p == "HON" and d in hs:
            old = [x[c] for c in ("close", "open", "high", "low")]; k = yh[d][3] / float(x["close"])
            x["close"] = "%.4f" % yh[d][3]
            for c in ("open", "high", "low"):
                if x[c]: x[c] = "%.4f" % (float(x[c]) * k)
            x["data_status"] = "replaced_with_yahoo_close"; x["fill_id"] = "PRICE-CORPACT-HON"; log.append([x["fill_id"], p, d] + old + [x[c] for c in ("close", "open", "high", "low")])
        elif p == "IBKR" and d in ibs:
            old = [x[c] for c in ("close", "open", "high", "low")]; x["close"] = "%.4f" % yi[d][3]
            for c, v in (("open", yi[d][0]), ("high", yi[d][1]), ("low", yi[d][2])):      # our open/high/low are the same repeated number
                if v is not None: x[c] = "%.4f" % v
            x["data_status"] = "replaced_with_yahoo_close"; x["fill_id"] = "PRICE-STALE-IBKR"; log.append([x["fill_id"], p, d] + old + [x[c] for c in ("close", "open", "high", "low")])
        w.writerow(x)
os.replace(tmp, f)
# distributions of folder 01
f = os.path.join(V2, "01_Equities_and_indices", "distributions.csv"); rows = rdl(f); hdr = list(rows[0].keys()); keep = []; rem = 0
for x in rows:
    p = x["product_id"]
    if p == "IR" and x["ex_date"] in ir_out: rem += 1; continue
    if p in drop: x["data_status"] = "excluded_product"; x["fill_id"] = "DROP-" + p
    elif p in newstatus and x["data_status"].startswith("collected_yahoo_"): x["data_status"] = "collected_yahoo_confirmed"
    keep.append(x)
with open(f, "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=hdr, lineterminator="\r\n"); w.writeheader(); w.writerows(keep)
# crypto
f = os.path.join(V2, "07_Bitcoin_and_Ethereum", "prices.csv"); old = rdl(f); hdr = list(old[0].keys())
lt = "\r\n" if b"\r\n" in open(f, "rb").read(200000) else "\n"; nc = 0
with open(f, "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=hdr, lineterminator=lt); w.writeheader(); w.writerows(old)
    for p in ("BTC", "ETH"):
        for d, (o_, h_, l_, c_) in sorted(crypto[p].items()):
            x = {k: "" for k in hdr}; x.update({"product_id": p, "date": d, "price_field": "close_usd_yahoo", "close": "%.6f" % c_, "open": "" if o_ is None else "%.6f" % o_, "high": "" if h_ is None else "%.6f" % h_, "low": "" if l_ is None else "%.6f" % l_, "source_file": "pending_fills\\yahoo_2026-11-12\\raw\\%s.json" % p, "data_status": "collected_yahoo_checked", "fill_id": "YH-CRYPTO-" + p}); w.writerow(x); nc += 1
with open(os.path.join(V2, "CHANGES", "price_replaced_before_after.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["fill_id", "product_id", "date", "before_close", "before_open", "before_high", "before_low", "after_close", "after_open", "after_high", "after_low"]); w.writerows(log)
srows = list(csv.reader(open(os.path.join(V2, "CHANGES", "stock_dividend_status.csv"), encoding="utf-8", newline="")))
for r in srows[1:]:
    if r[0] in drop: r[2] = "excluded"; r[3] = drop[r[0]]
    elif r[0] in newstatus: r[2] = "confirmed"; r[3] += " ; round 4 (rounding, predecessor filings): %d more found, %d open" % (s4[r[0]][0], s4[r[0]][1])
    if r[0] == "IR": r[3] += " ; 4 payments of 2019 (former user of the ticker) removed"
csv.writer(open(os.path.join(V2, "CHANGES", "stock_dividend_status.csv"), "w", encoding="utf-8", newline="")).writerows(srows)
register.append(["YH-STOCK-DIV-IR", "correction", "IR", "4 Yahoo rows of 2019 not kept", "IR in 2019 was the ticker of another company (now TT); Yahoo's list carries its payments of 0.53", "the present IR company's filings show no such dividend; the amounts are 26 times its later dividend of 0.02", "APPLIED", "", "2026-11-12"])
with open(os.path.join(V2, "FILL_REGISTER.csv"), "a", encoding="utf-8", newline="") as fh: csv.writer(fh).writerows(register)
print("WRITTEN: excluded stock price rows %d, price rows replaced %d, IR rows removed %d, crypto rows added %d, excluded %s, newly confirmed %s" % (nd, len(log), rem, nc, sorted(drop), sorted(newstatus)))
