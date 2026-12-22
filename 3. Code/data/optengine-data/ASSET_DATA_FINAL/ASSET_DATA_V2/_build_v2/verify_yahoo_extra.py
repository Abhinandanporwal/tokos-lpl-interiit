"""Extra checks on the Yahoo collection (run after verify_yahoo.py).

Usage: python -I verify_yahoo_extra.py <ASSET_DATA_V2> <yahoo_dir> <verification_dir> [<extra SEC highlights csv>]
  H  Price-level differences between our closes and Yahoo's, per product (what Yahoo adjusts for that our files do not).
  I  Stocks whose Yahoo dividend list looks like two interleaved series (possible ticker reuse): ex-date fall of the odd payments.
  J  Mutual funds: SEC annual per-share distributions vs OUR rows vs Yahoo (which of the two is short).
  K  Funds of gaps 3 and 5 against the SEC annual-report figures collected today.
"""
import sys, os, csv, glob, json, re, collections, statistics, datetime
V2, YDIR, VER = sys.argv[1:4]
EXTRA = sys.argv[4] if len(sys.argv) > 4 else None
csv.field_size_limit(10**9)
LO, HI = "2016-11-10", "2026-11-11"
def rd(p):
    with open(p, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh): yield r
def fl(x):
    try: return float(x)
    except Exception: return None
def day(ts): return (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts))).strftime("%Y-%m-%d")
def D(s): return datetime.date.fromisoformat(s)
def wr(name, header, rows):
    with open(os.path.join(VER, name), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(header); w.writerows(rows)
Y = {}
for f in sorted(glob.glob(os.path.join(YDIR, "raw", "*.json"))):
    pid = os.path.basename(f)[:-5]
    try:
        res = (json.load(open(f, encoding="utf-8")).get("chart", {}).get("result") or [None])[0]
        if not res: continue
        ts = res.get("timestamp") or []; q = (res.get("indicators", {}).get("quote") or [{}])[0]
        ev = res.get("events") or {}
        allp = collections.defaultdict(float)
        for v in (ev.get("dividends") or {}).values(): allp[day(v["date"])] += float(v["amount"])
        for v in (ev.get("capitalGains") or {}).values(): allp[day(v["date"])] += float(v["amount"])
        sp = {day(v["date"]): float(v["numerator"]) / float(v["denominator"]) for v in (ev.get("splits") or {}).values() if v.get("denominator")}
        Y[pid] = {"close": {day(t): c for t, c in zip(ts, q.get("close") or []) if c is not None}, "div": dict(allp), "split": sp, "name": (res.get("meta") or {}).get("longName") or ""}
    except Exception: pass
INV = {r["product_id"]: r for r in rd(os.path.join(V2, "DATA_INVENTORY_PRODUCTS.csv"))}
P = collections.defaultdict(dict)
for f in sorted(glob.glob(os.path.join(V2, "*", "prices.csv"))):
    for r in rd(f):
        if r["price_field"] == "close_as_published":
            c = fl(r["close"])
            if c: P[r["product_id"]][r["date"]] = c
DR = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(float)))
for f in sorted(glob.glob(os.path.join(V2, "*", "distributions.csv"))):
    for r in rd(f):
        if not r["ex_date"] or (r.get("fill_id") or "").startswith("MMF"): continue
        t = fl(r["total_per_share"])
        if t is None: t = sum(v for v in (fl(r[c]) for c in ("income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital", "other", "capital_gain_unsplit")) if v)
        DR[r["product_id"]][r["source_file"]][r["ex_date"]] += t

# ---------------- H
print("=== H. price level: our close / Yahoo close, per product ===")
rowsH = []; kinds = collections.Counter()
for pid, y in Y.items():
    if pid in ("BTC", "ETH", "USDT"): continue
    o = P.get(pid, {}); com = sorted(set(o) & set(y["close"]))
    if len(com) < 30: continue
    lvl = [o[d] / y["close"][d] for d in com]
    steps = []
    i = 10
    while i < len(com) - 10:
        b = statistics.median(lvl[i - 10:i]); a = statistics.median(lvl[i:i + 10])
        if abs(b / a - 1) > 0.004 and abs(lvl[i - 1] / lvl[i] - 1) > 0.004:
            near = [(sd, r) for sd, r in y["split"].items() if abs((D(com[i]) - D(sd)).days) <= 3]
            steps.append((com[i], b / a, near[0][1] if near else None)); i += 10
        else: i += 1
    first, last = statistics.median(lvl[:10]), statistics.median(lvl[-10:])
    if not steps and abs(first / last - 1) < 0.004: continue
    # effect on the measured 10-year price return if our closes are used as they are
    eff = first / last
    isstock = INV.get(pid, {}).get("domain", "").startswith("01")
    big = [s for s in steps if abs(s[1] - 1) > 0.25]
    kind = "split not applied in our closes" if big and all(abs(s[1] - round(s[1])) < 0.02 or abs(1 / s[1] - round(1 / s[1])) < 0.02 for s in big) else ("spin-off / other corporate action not applied in our closes" if steps else "slow drift")
    kinds[("stock" if isstock else "fund/other", kind)] += 1
    rowsH.append([pid, INV.get(pid, {}).get("domain", ""), len(steps), "; ".join("%s x%.4f%s" % (d, r, "" if e is None else " (Yahoo event ratio %.4g)" % e) for d, r, e in steps[:8]), "%.4f" % eff, kind])
wr("H_price_level_differences_ours_vs_yahoo.csv", ["product_id", "domain", "level_steps", "steps (date x our level before/after)", "our_first_level_over_last_level", "kind"], rowsH)
for k, v in sorted(kinds.items()): print("   ", k, v)
stk = [r for r in rowsH if r[1].startswith("01")]
sz = sorted(abs(float(r[4]) - 1) for r in stk)
print("   stocks affected: %d ; size of the cumulative difference (our level at the start of the window vs at the end): median %.1f%%, over 5%%: %d, over 20%%: %d" % (len(stk), 100 * statistics.median(sz) if sz else 0, sum(1 for x in sz if x > .05), sum(1 for x in sz if x > .2)))
print("   largest (stocks):", [(r[0], r[4], r[3][:70]) for r in sorted(stk, key=lambda r: -abs(float(r[4]) - 1))[:14]])
print("   funds/other:", [(r[0], r[4], r[3][:60]) for r in rowsH if not r[1].startswith("01")])

# ---------------- I
print("\n=== I. stocks: payments that break the stock's own rhythm ===")
stocks = [p for p in INV if INV[p]["domain"].startswith("01") and p in Y]
allret = collections.defaultdict(list)
for pid in stocks:
    o = P.get(pid, {}); ds = sorted(o)
    for i in range(1, len(ds)): allret[ds[i]].append(o[ds[i]] / o[ds[i - 1]] - 1)
med = {d: statistics.median(v) for d, v in allret.items()}
rowsI = []
for pid in stocks:
    dv = sorted((d, a) for d, a in Y[pid]["div"].items() if d >= LO)
    if len(dv) < 8: continue
    odd = []
    for i in range(1, len(dv)):
        if (D(dv[i][0]) - D(dv[i - 1][0])).days < 50: odd.append(i)
    if len(odd) < 4: continue
    # of each close pair, the 'odd' payment is the one whose amount differs most from the stock's median payment
    mamt = statistics.median(a for _, a in dv)
    oddp = []
    for i in odd:
        a, b = dv[i - 1], dv[i]
        oddp.append(a if abs(a[1] / mamt - 1) > abs(b[1] / mamt - 1) else b)
    oddp = sorted(set(oddp))
    o = P.get(pid, {}); ds = sorted(o); idx = {d: i for i, d in enumerate(ds)}
    xs = []; ys = []
    for d, a in oddp:
        if d in idx and idx[d] > 0:
            prev = ds[idx[d] - 1]; xs.append(a / o[prev]); ys.append(o[d] / o[prev] - 1 - med.get(d, 0))
    if len(xs) < 4: continue
    ratio = -statistics.mean(ys) / statistics.mean(xs)
    se = statistics.pstdev(ys) / len(ys) ** 0.5
    verdict = "price does NOT fall on these dates: likely not this company's payments" if statistics.mean(ys) > -0.35 * statistics.mean(xs) and statistics.mean(xs) > 2.5 * se else ("price falls: real extra payments (special / variable dividends)" if ratio > 0.6 else "cannot tell")
    rowsI.append([pid, Y[pid]["name"][:40], len(dv), len(oddp), "%.3f" % (100 * statistics.mean(xs)), "%.3f" % (100 * statistics.mean(ys)), "%.2f" % ratio, verdict, " ".join("%s:%g" % (d[2:], a) for d, a in oddp[:10])])
wr("I_stocks_offrhythm_payments.csv", ["product_id", "yahoo_name", "payments", "off_rhythm_payments", "mean_payment_pct_of_price", "mean_exdate_move_pct", "share_of_payment_the_price_fell_by", "verdict", "examples"], rowsI)
for r in sorted(rowsI, key=lambda r: float(r[6])): print("   ", r[0], r[1], "| payments", r[2], "odd", r[3], "| mean odd payment %s%% move %s%% -> fell by %s of it |" % (r[4], r[5], r[6]), r[7], "|", r[8][:90])

# ---------------- J and K: SEC annual per-share distributions vs ours vs Yahoo
MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}
def load_hi(path, need_class_match=True):
    out = collections.defaultdict(dict)
    for r in rd(path):
        if r.get("parse_check") != "ok": continue
        if need_class_match and r.get("class_matches_ticker") != "yes": continue
        m = re.match(r"\s*([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})\s*$", r["period_as_printed"]); a = fl(r["amount"])
        if not m or m.group(1).lower() not in MONTHS or a is None: continue
        end = "%04d-%02d-%02d" % (int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
        out[(r.get("product_id") or r.get("ticker"), end)].setdefault(r["line_item"], a)
    return out
def fy_window(end):
    e = D(end)
    try: s = e.replace(year=e.year - 1)
    except ValueError: s = e.replace(year=e.year - 1, day=28)
    if e.month == 2 and e.day >= 28: s = datetime.date(e.year - 1, 3, 1) - datetime.timedelta(days=1)      # 28/29 Feb year ends
    return s.isoformat(), end
def unadj(y, d):
    k = 1.0
    for sd, r in y["split"].items():
        if sd > d: k *= r
    return k
def compare(HIx, label, fname):
    rows = []; ey = []; eo = []
    for (pid, end), li in sorted(HIx.items()):
        if pid not in Y or end > HI: continue
        tot = li.get("distributions_total")
        if tot is None: tot = (li.get("distributions_net_investment_income") or 0) + (li.get("distributions_realized_gains") or 0) + (li.get("distributions_return_of_capital") or 0)
        if not tot or tot <= 0: continue
        lo, hi = fy_window(end)
        if lo < "2016-11-01": continue
        y = Y[pid]
        ys_adj = sum(a for d, a in y["div"].items() if lo < d <= hi); ys_paid = sum(a * unadj(y, d) for d, a in y["div"].items() if lo < d <= hi)
        ysum = min((ys_adj, ys_paid), key=lambda x: abs(x / tot - 1)); yn = sum(1 for d in y["div"] if lo < d <= hi)
        best_o = None
        for sf, ours in DR.get(pid, {}).items():
            s = sum(a for d, a in ours.items() if lo < d <= hi); n = sum(1 for d in ours if lo < d <= hi)
            for cand in (s, s * 1.0):
                if best_o is None or abs(cand / tot - 1) < abs(best_o[0] / tot - 1): best_o = (cand, n, sf.split("\\")[-1][:40])
        rows.append([pid, INV.get(pid, {}).get("domain", ""), end, "%.4f" % tot, "%.4f" % ysum, yn, "%.2f" % (100 * (ysum / tot - 1)), "" if not best_o else "%.4f" % best_o[0], "" if not best_o else best_o[1], "" if not best_o else "%.2f" % (100 * (best_o[0] / tot - 1)), "" if not best_o else best_o[2]])
        ey.append((pid, ysum / tot - 1))
        if best_o: eo.append((pid, best_o[0] / tot - 1))
    wr(fname, ["product_id", "domain", "fiscal_year_end", "sec_total_distributions_per_share", "yahoo_sum", "yahoo_payments", "yahoo_diff_pct", "our_best_source_sum", "our_payments", "our_diff_pct", "our_source"], rows)
    print("\n=== %s: fund-years=%d funds=%d ===" % (label, len(rows), len(set(r[0] for r in rows))))
    byp = collections.defaultdict(list); byo = collections.defaultdict(list)
    for p, e in ey: byp[p].append(e)
    for p, e in eo: byo[p].append(e)
    for p in sorted(byp):
        v = byp[p]; vo = byo.get(p, [])
        print("   %-6s %-24s years=%2d | Yahoo vs SEC: median %+6.1f%% worst %+7.1f%% within 2%%: %2d | ours vs SEC: %s" % (p, INV.get(p, {}).get("domain", "")[:24], len(v), 100 * statistics.median(v), 100 * max(v, key=abs), sum(1 for x in v if abs(x) <= 0.02), ("median %+6.1f%% worst %+7.1f%% within 2%%: %2d" % (100 * statistics.median(vo), 100 * max(vo, key=abs), sum(1 for x in vo if abs(x) <= 0.02))) if vo else "no rows of ours"))
    allv = [abs(e) for _, e in ey]
    if allv: print("   ALL: Yahoo within 1%%: %.0f%%, within 2%%: %.0f%%, within 5%%: %.0f%% of %d fund-years; median abs diff %.2f%%" % (100 * sum(1 for x in allv if x <= .01) / len(allv), 100 * sum(1 for x in allv if x <= .02) / len(allv), 100 * sum(1 for x in allv if x <= .05) / len(allv), len(allv), 100 * statistics.median(allv)))
    return rows
compare(load_hi(os.path.join(V2, "sec_annual_filings", "highlights__highlights_distributions.csv")), "J. funds already in our SEC table (class matches the ticker)", "J_funds_sec_vs_ours_vs_yahoo.csv")
if EXTRA and os.path.exists(EXTRA):
    hx = load_hi(EXTRA, need_class_match=True)
    matched = set(p for p, _ in hx)
    loose = load_hi(EXTRA, need_class_match=False)
    unm = sorted(set(p for p, _ in loose) - matched)
    for k, v in loose.items():
        if k[0] in unm: hx[k] = v
    print("\n(extra SEC file: %d fund-year keys; share class matched to the ticker for %s; class NOT matched, first class printed is used, for %s)" % (len(hx), sorted(matched), unm))
    compare(hx, "K. gap-3 and gap-5 funds, SEC annual reports collected 2026-11-12", "K_gap_funds_sec_vs_ours_vs_yahoo.csv")
