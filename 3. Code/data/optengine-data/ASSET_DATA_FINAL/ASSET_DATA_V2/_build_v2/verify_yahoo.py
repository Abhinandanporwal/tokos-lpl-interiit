"""Verify the Yahoo collection against data we already trust. Nothing is merged; this only writes reports.

Usage: python -I verify_yahoo.py <ASSET_DATA_V2> <yahoo_dir> <sec_frames_dir> <out_dir>

Checks
  A  Yahoo close vs our close, same day (basis: split-adjusted, not dividend-adjusted).
  B  Stocks: Yahoo dividends vs SEC XBRL (dividends declared / paid per share, annual and quarterly "frames").
  C  Stocks: does OUR close fall by the Yahoo dividend on the Yahoo ex-date (dates and per-share basis).
  D  Funds: Yahoo payments vs our non-Yahoo distribution rows (issuer, loop-verified, teammates' issuer workbooks), date by date.
  E  Funds: Yahoo fiscal-year sums vs SEC annual-report per-share distributions (sec_annual_filings highlights table).
  F  Splits Yahoo reports inside the window, and which of our distribution files are on the declared (unadjusted) basis.
  G  Crypto: Yahoo vs our series.
"""
import sys, os, csv, glob, json, re, collections, statistics, datetime
V2, YDIR, SDIR, OUT = sys.argv[1:5]
os.makedirs(OUT, exist_ok=True)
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
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(header); w.writerows(rows)
def pct(xs, q):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else float("nan")

# ---------------- Yahoo
Y = {}; yerr = {}
for f in sorted(glob.glob(os.path.join(YDIR, "raw", "*.json"))):
    pid = os.path.basename(f)[:-5]
    try:
        j = json.load(open(f, encoding="utf-8")); res = (j.get("chart", {}).get("result") or [None])[0]
        if not res: yerr[pid] = str(j.get("chart", {}).get("error"))[:100]; continue
        ts = res.get("timestamp") or []; q = (res.get("indicators", {}).get("quote") or [{}])[0]
        close = {day(t): c for t, c in zip(ts, q.get("close") or []) if c is not None}
        ev = res.get("events") or {}
        div = collections.defaultdict(float)
        for v in (ev.get("dividends") or {}).values(): div[day(v["date"])] += float(v["amount"])
        cg = collections.defaultdict(float)
        for v in (ev.get("capitalGains") or {}).values(): cg[day(v["date"])] += float(v["amount"])
        sp = {}
        for v in (ev.get("splits") or {}).values():
            if v.get("denominator"): sp[day(v["date"])] = float(v["numerator"]) / float(v["denominator"])
        m = res.get("meta", {})
        Y[pid] = {"close": close, "div": dict(div), "cg": dict(cg), "split": sp, "type": m.get("instrumentType"), "name": m.get("longName") or m.get("shortName") or "", "symbol": m.get("symbol")}
    except Exception as e:
        yerr[pid] = type(e).__name__ + ": " + str(e)[:80]
INV = {r["product_id"]: r for r in rd(os.path.join(V2, "DATA_INVENTORY_PRODUCTS.csv"))}
print("Yahoo files parsed: %d ; unusable: %d %s" % (len(Y), len(yerr), list(yerr.items())[:12]))
print("instrument types:", collections.Counter(y["type"] for y in Y.values()).most_common())

# ---------------- our prices and distributions
P = collections.defaultdict(dict)
for f in sorted(glob.glob(os.path.join(V2, "*", "prices.csv"))):
    for r in rd(f):
        if r["price_field"] in ("close_as_published", "market_close_usd"):
            c = fl(r["close"])
            if c: P[r["product_id"]][r["date"]] = c
SRC = {r["dest_path"]: r for r in rd(os.path.join(V2, "sources.csv"))}
def is_yahoo_source(sf):
    key = sf.split("::")[0]; m = SRC.get(key, {})
    blob = (sf + " " + (m.get("source_group") or "") + " " + (m.get("origin_path") or "") + " " + (m.get("note") or "")).lower()
    return "yahoo" in blob
DR = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(float)))
for f in sorted(glob.glob(os.path.join(V2, "*", "distributions.csv"))):
    for r in rd(f):
        if not r["ex_date"] or r["ex_date"] < LO or (r.get("fill_id") or "").startswith("MMF"): continue      # the money-market fill rows are not source data
        t = fl(r["total_per_share"])
        if t is None:
            t = sum(v for v in (fl(r[c]) for c in ("income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital", "other", "capital_gain_unsplit")) if v)
        DR[r["product_id"]][r["source_file"]][r["ex_date"]] += t

# ---------------- A. closes
rowsA = []
for pid, y in Y.items():
    if pid in ("BTC", "ETH", "USDT"): continue
    o = P.get(pid, {}); com = sorted(set(o) & set(y["close"]))
    if not com: rowsA.append([pid, y["type"], 0, "", "", "", ""]); continue
    df = [abs(y["close"][d] / o[d] - 1) for d in com]
    rowsA.append([pid, y["type"], len(com), "%.5f" % (100 * statistics.median(df)), "%.4f" % (100 * max(df)), sum(1 for x in df if x > 0.005), sum(1 for x in df if x > 0.05)])
wr("A_close_yahoo_vs_ours.csv", ["product_id", "yahoo_type", "common_days", "median_abs_diff_pct", "max_abs_diff_pct", "days_diff_over_0.5pct", "days_diff_over_5pct"], rowsA)
okA = [r for r in rowsA if r[2] and r[5] == 0]; badA = [r for r in rowsA if r[2] and r[5] > 0]
print("\nA. closes: products compared=%d ; identical within 0.5%% on every day=%d ; with some day over 0.5%%=%d ; no common days=%d" % (sum(1 for r in rowsA if r[2]), len(okA), len(badA), sum(1 for r in rowsA if not r[2])))
for r in sorted(badA, key=lambda r: -r[5])[:25]: print("     ", r)

# ---------------- B. stocks vs SEC frames
stocks = [p for p in INV if INV[p]["domain"].startswith("01") and p in Y]
tick = json.load(open(os.path.join(SDIR, "raw", "company_tickers.json"), encoding="utf-8"))
CIK = {}
for v in tick.values(): CIK.setdefault(v["ticker"].upper(), int(v["cik_str"]))
facts = collections.defaultdict(list)       # cik -> (concept, start, end, val, period)
for f in glob.glob(os.path.join(SDIR, "raw", "CommonStock*__CY*.json")):
    name = os.path.basename(f)[:-5]; concept, period = name.split("__")
    try: j = json.load(open(f, encoding="utf-8"))
    except Exception: continue
    for d in j.get("data", []):
        if d.get("val") is not None and d.get("start") and d.get("end"): facts[int(d["cik"])].append((concept, d["start"], d["end"], float(d["val"]), period))
def unadj_factor(y, date):
    """Yahoo amounts are adjusted for later splits; multiply by this to get the amount as paid on `date`."""
    k = 1.0
    for sd, ratio in y["split"].items():
        if sd > date: k *= ratio
    return k
def basis_factors(y, date):
    """All factors an SEC figure could be on: adjusted for none, some or all of the later splits/spin-offs (filings restate some, not others)."""
    later = [ratio for sd, ratio in y["split"].items() if sd > date][:6]
    out = {1.0}
    for r in later: out |= {f * r for f in out}
    return out
rowsB = []; rowsBq = []; rowsBy = []
sec_matched = collections.defaultdict(set)      # Yahoo payment dates whose amount equals an SEC quarterly figure
sec_qspan = {}                                  # per stock: first and last date covered by SEC quarterly facts
agg = collections.Counter(); relerr = []
for pid in stocks:
    y = Y[pid]; cik = CIK.get(pid.replace("-", "."), CIK.get(pid, CIK.get(pid.replace("-", ""))))
    ydiv = y["div"]
    npay = len([d for d in ydiv if d >= LO])
    if cik is None: rowsB.append([pid, "", npay, "no CIK in the SEC ticker list", "", "", "", "", "", ""]); agg["no_cik"] += 1; continue
    fs = facts.get(cik, [])
    ann = {}; qtr = {}
    for concept, s, e, v, per in fs:
        if e < "2017-01-01" or v <= 0: continue
        dur = (D(e) - D(s)).days
        (ann if dur > 300 else qtr).setdefault((s, e), {})[concept] = v
    if not ann and not qtr:
        rowsB.append([pid, cik, npay, "no dividend-per-share fact in the SEC frames" if npay else "no SEC fact and no Yahoo dividend (non-payer on both)", "", "", "", "", "", ""]); agg["no_sec_fact_payer" if npay else "nonpayer_both"] += 1; continue
    if not npay:
        rowsB.append([pid, cik, 0, "SEC has dividend facts but Yahoo has no dividends", len(ann), "", "", "", "", ""]); agg["sec_only"] += 1; continue
    # quarterly: is there a Yahoo payment of the same amount (as paid or split-adjusted) with ex-date from 20 days before the quarter start to 100 days after its end?
    qn = qm = 0
    for (s, e), cv in sorted(qtr.items()):
        # "declared" comes before the ex-date, "cash paid" after it: search from 75 days before the quarter to 100 days after it
        lo, hi = (D(s) - datetime.timedelta(days=75)).isoformat(), (D(e) + datetime.timedelta(days=100)).isoformat()
        cands = [(d, a, None) for d, a in ydiv.items() if lo <= d <= hi]
        vals = list(cv.values()); hit = False; best = None
        for d, a, ap in cands:
            for v in vals:
                for x in [a * f for f in basis_factors(y, d)]:
                    re_ = abs(x / v - 1)
                    if best is None or re_ < best: best = re_
                    if re_ <= 0.005 or abs(x - v) < 0.0051: hit = True; sec_matched[pid].add(d)
        qn += 1; qm += hit
        rowsBq.append([pid, s, e, ";".join("%s=%g" % kv for kv in cv.items()), len(cands), "match" if hit else "no match", "" if best is None else "%.4f" % best])
    # annual: Yahoo sum over the fiscal year, allowing ONE lag per company (declaration comes before the ex-date)
    if qtr: sec_qspan[pid] = (min(s for s, e in qtr), max(e for s, e in qtr))
    best_lag = None
    for lag in range(-75, 100, 5):
        n = m_ = 0; errs = []; det = []
        for (s, e), cv in sorted(ann.items()):
            lo, hi = (D(s) + datetime.timedelta(days=lag)).isoformat(), (D(e) + datetime.timedelta(days=lag)).isoformat()
            if lo < "2016-11-01" or hi > HI: continue
            inyr = [(d, a) for d, a in ydiv.items() if lo < d <= hi]
            # the SEC figure may be on the share basis of any date T (filings restate for splits up to their own date): try every T
            cuts = ["0000-00-00"] + sorted(y["split"]) + ["9999-12-31"]
            def asof(d, a, T):
                k = 1.0
                for sd, ratio in y["split"].items():
                    if sd > max(T, d): k *= ratio
                return a * k
            sums = {sum(asof(d, a, T) for d, a in inyr) for T in cuts}
            e_, x_, v_ = min(((abs(x / v - 1), x, v) for x in sums for v in cv.values()), key=lambda t: t[0])
            n += 1; m_ += e_ <= 0.01; errs.append(e_); det.append([pid, s, e, ";".join("%s=%g" % kv for kv in cv.items()), len(inyr), "%.5g" % sum(a for d, a in inyr), "%.5g" % x_, "%.4f" % e_, lag])
        if n and (best_lag is None or m_ > best_lag[1] or (m_ == best_lag[1] and statistics.mean(errs) < statistics.mean(best_lag[3]))): best_lag = (lag, m_, n, errs, det)
    an, am, aerr = (best_lag[2], best_lag[1], best_lag[3]) if best_lag else (0, 0, [])
    relerr += aerr
    if best_lag: rowsBy += best_lag[4]
    worst = max(aerr) if aerr else None
    if an >= 3 and am == an: verdict = "CONFIRMED: every fiscal year within 1% of the SEC figure"
    elif an >= 3 and worst is not None and worst <= 0.05: verdict = "CLOSE: every fiscal year within 5%"
    elif an < 3 and qn >= 4 and qm >= 0.9 * qn: verdict = "CONFIRMED BY QUARTERS: fewer than 3 annual SEC figures, 90%+ of quarterly figures matched"
    elif an == 0 and qn == 0: verdict = "NOT CHECKED: SEC periods fall outside the comparable range"
    else: verdict = "NOT CONFIRMED: at least one fiscal year differs by more than 5% (see the fiscal-years file)"
    rowsB.append([pid, cik, npay, "compared", len(ann), an, am, "%.4f" % statistics.median(aerr) if aerr else "", qn, qm, verdict])
    agg["compared"] += 1; agg["ann_n"] += an; agg["ann_m"] += am; agg["q_n"] += qn; agg["q_m"] += qm
wr("B_stocks_yahoo_vs_sec_per_company.csv", ["product_id", "sec_cik", "yahoo_dividends_in_window", "status", "sec_fiscal_years", "fiscal_years_compared", "fiscal_years_within_1pct", "median_rel_diff_annual", "sec_quarters", "sec_quarters_matched_by_a_yahoo_payment", "verdict"], rowsB)
vc = collections.Counter((r[10].split(":")[0] if len(r) > 10 else r[3]) for r in rowsB)
print("   verdict per stock:", dict(vc))
print("   NOT CONFIRMED:", sorted(r[0] for r in rowsB if len(r) > 10 and r[10].startswith("NOT CONFIRMED")))
print("   payers with no SEC dividend fact:", sorted(r[0] for r in rowsB if r[3].startswith("no dividend-per-share fact")), "| no CIK:", sorted(r[0] for r in rowsB if r[3].startswith("no CIK")), "| SEC only:", sorted(r[0] for r in rowsB if r[3].startswith("SEC has")))
wr("B_stocks_yahoo_vs_sec_fiscal_years.csv", ["product_id", "sec_period_start", "sec_period_end", "sec_values", "yahoo_payments_in_year", "yahoo_sum_split_adjusted", "yahoo_sum_on_closest_basis", "rel_diff", "lag_days_used"], rowsBy)
offs = sorted([r for r in rowsBy if float(r[7]) > 0.01], key=lambda r: -float(r[7]))
print("   fiscal years off by more than 1%%: %d ; size of the difference: 1-5%%: %d, 5-30%%: %d, over 30%%: %d" % (len(offs), sum(1 for r in offs if float(r[7]) <= .05), sum(1 for r in offs if .05 < float(r[7]) <= .3), sum(1 for r in offs if float(r[7]) > .3)))
for r in offs[::max(1, len(offs) // 30)][:30]: print("       ", r)
wr("B_stocks_yahoo_vs_sec_quarters.csv", ["product_id", "sec_period_start", "sec_period_end", "sec_values", "yahoo_payments_in_search_window", "result", "smallest_rel_diff"], rowsBq)
print("\nB. stocks vs SEC: stocks with a Yahoo file=%d ; %s" % (len(stocks), dict(agg)))
if agg["ann_n"]: print("   fiscal years compared=%d within 1%%=%d (%.1f%%) ; quarters compared=%d matched=%d (%.1f%%)" % (agg["ann_n"], agg["ann_m"], 100 * agg["ann_m"] / agg["ann_n"], agg["q_n"], agg["q_m"], 100 * agg["q_m"] / max(1, agg["q_n"])))
if relerr: print("   annual relative difference: median=%.4f%% 90th pct=%.3f%% 95th=%.3f%% 99th=%.2f%% ; share over 5%%=%.2f%%" % (100 * statistics.median(relerr), 100 * pct(relerr, .9), 100 * pct(relerr, .95), 100 * pct(relerr, .99), 100 * sum(1 for x in relerr if x > 0.05) / len(relerr)))
full = [r for r in rowsB if r[3] == "compared" and r[5] and r[5] == r[6]]
part = [r for r in rowsB if r[3] == "compared" and r[5] and r[5] != r[6]]
print("   companies with every compared fiscal year within 1%%: %d ; with at least one year off: %d" % (len(full), len(part)))
for r in sorted(part, key=lambda r: r[6] / r[5])[:20]: print("      ", r)

# ---------------- C. ex-date fall on OUR closes with Yahoo dividends (stocks), market move removed with the day's median stock move
allret = collections.defaultdict(list); ser = {}
for pid in stocks:
    o = P.get(pid, {}); ds = sorted(o); ser[pid] = (o, ds, {d: i for i, d in enumerate(ds)})
    for i in range(1, len(ds)): allret[ds[i]].append(o[ds[i]] / o[ds[i - 1]] - 1)
med = {d: statistics.median(v) for d, v in allret.items()}
xs, ys = [], []; per = []
for pid in stocks:
    o, ds, idx = ser[pid]; x1, y1 = [], []
    for ex, amt in Y[pid]["div"].items():
        if ex in idx and idx[ex] > 0 and ex >= LO:
            prev = ds[idx[ex] - 1]; x1.append(amt / o[prev]); y1.append(o[ex] / o[prev] - 1 - med.get(ex, 0))
    xs += x1; ys += y1
    if len(x1) >= 8: per.append((pid, len(x1), statistics.mean(x1), statistics.mean(y1)))
def slope(xs, ys):
    mx, my = statistics.mean(xs), statistics.mean(ys); sxx = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
if xs:
    print("\nC. stocks ex-date test: payments=%d ; mean payment=%.3f%% of price ; mean market-adjusted move on the ex-date=%.3f%% ; slope=%.2f (-1 = price falls by the full payment)" % (len(xs), 100 * statistics.mean(xs), 100 * statistics.mean(ys), slope(xs, ys)))
    big = [(x, y) for x, y in zip(xs, ys) if x > 0.01]
    if big: print("   payments over 1%% of price: n=%d mean payment=%.2f%% mean move=%.2f%% slope=%.2f" % (len(big), 100 * statistics.mean(x for x, _ in big), 100 * statistics.mean(y for _, y in big), slope([x for x, _ in big], [y for _, y in big])))
    # control: same amounts placed 5 trading days EARLIER (a wrong date) should show no fall
    xc, yc = [], []
    for pid in stocks:
        o, ds, idx = ser[pid]
        for ex, amt in Y[pid]["div"].items():
            if ex in idx and idx[ex] > 6 and ex >= LO:
                d2 = ds[idx[ex] - 5]; prev = ds[idx[ex] - 6]; xc.append(amt / o[prev]); yc.append(o[d2] / o[prev] - 1 - med.get(d2, 0))
    print("   control (same payments, date moved 5 trading days earlier): mean move=%.3f%% slope=%.2f" % (100 * statistics.mean(yc), slope(xc, yc)))
# payments with and without an SEC match (only inside the span the SEC quarterly facts cover)
gm, gu = ([], []), ([], [])
unm_by = collections.Counter()
for pid in stocks:
    if pid not in sec_qspan: continue
    o, ds, idx = ser[pid]; s0, e0 = sec_qspan[pid]
    for ex, amt in Y[pid]["div"].items():
        if ex in idx and idx[ex] > 0 and ex >= LO and s0 <= ex <= e0:
            prev = ds[idx[ex] - 1]; g = gm if ex in sec_matched[pid] else gu
            g[0].append(amt / o[prev]); g[1].append(o[ex] / o[prev] - 1 - med.get(ex, 0))
            if ex not in sec_matched[pid]: unm_by[pid] += 1
for label, g in (("Yahoo payments whose amount equals an SEC quarterly figure", gm), ("Yahoo payments with NO matching SEC quarterly figure", gu)):
    if len(g[0]) > 20: print("   %s: n=%d mean payment=%.3f%% mean ex-date move=%.3f%% slope=%.2f" % (label, len(g[0]), 100 * statistics.mean(g[0]), 100 * statistics.mean(g[1]), slope(g[0], g[1])))
print("   stocks with the most unmatched payments:", unm_by.most_common(25))
wr("C_stocks_exdate_test_per_company.csv", ["product_id", "payments", "mean_payment_frac_of_price", "mean_market_adjusted_exdate_move"], [[p, n, "%.5f" % a, "%.5f" % b] for p, n, a, b in per])

# ---------------- F. splits (needed before D: put Yahoo and ours on one basis)
rowsF = []
for pid, y in Y.items():
    for sd, ratio in sorted(y["split"].items()):
        if not (LO <= sd <= HI): continue
        o = P.get(pid, {}); ds = sorted(o); step = ""
        if sd in o:
            i = ds.index(sd)
            if i > 0: step = "%.3f" % (o[sd] / o[ds[i - 1]])
        evs_all = sorted((d_, r_) for d_, r_ in y["split"].items() if LO <= d_ <= HI)
        prev_sd = max([d_ for d_, _ in evs_all if d_ < sd], default="0000-00-00")
        for sf, ours in (DR.get(pid) or {"": {}}).items():
            ycomb_ = collections.defaultdict(float)
            for d_, a_ in y["div"].items(): ycomb_[d_] += a_
            for d_, a_ in y["cg"].items(): ycomb_[d_] += a_
            def expd(d_):          # factor by which an as-declared amount exceeds Yahoo's split-adjusted amount
                k_ = 1.0
                for s_, r_ in evs_all:
                    if s_ > d_: k_ *= r_
                return k_
            pairs = [(d_, ours[d_] / ycomb_[d_]) for d_ in ours if d_ in ycomb_ and ycomb_[d_] > 0 and ours[d_] > 0]
            seg = [r_ for d_, r_ in pairs if prev_sd <= d_ < sd]                     # payments between the previous split and this one
            post = [r_ for d_, r_ in pairs if d_ >= max(s_ for s_, _ in evs_all)]    # payments after the last split
            allpre = [(r_, expd(d_)) for d_, r_ in pairs if d_ < max(s_ for s_, _ in evs_all)]
            mseg = statistics.median(seg) if seg else None
            if not allpre: basis = ""
            else:
                dec_fit = statistics.median(r_ / e_ for r_, e_ in allpre); adj_fit = statistics.median(r_ for r_, e_ in allpre)
                if abs(dec_fit - 1) < 0.03 and abs(adj_fit - 1) >= 0.03: basis = "AS DECLARED (not split-adjusted): amounts before each split need dividing by its ratio"
                elif abs(adj_fit - 1) < 0.03: basis = "already split-adjusted"
                else: basis = "unclear (median ours/Yahoo before the last split %.3f)" % adj_fit
            rowsF.append([pid, INV.get(pid, {}).get("domain", ""), sd, "%.6g" % ratio, step, sf, len(seg), "" if mseg is None else "%.4f" % mseg, len(post), "%.4f" % statistics.median(post) if post else "", basis])
wr("F_splits_in_window_and_distribution_basis.csv", ["product_id", "domain", "split_date_yahoo", "ratio_yahoo", "our_close_ratio_across_split_day", "our_distribution_source_file", "our_payments_before_split_also_in_yahoo", "median_ours_over_yahoo_before", "payments_after", "median_ours_over_yahoo_after", "basis_of_our_file"], rowsF)
sp_prod = sorted(set(r[0] for r in rowsF))
print("\nF. splits inside the window (Yahoo): products=%d (stocks %d, others %d)" % (len(sp_prod), sum(1 for p in sp_prod if INV.get(p, {}).get("domain", "").startswith("01")), sum(1 for p in sp_prod if not INV.get(p, {}).get("domain", "").startswith("01"))))
fb = collections.Counter((("stock" if r[1].startswith("01") else "fund/other"), r[10].split(":")[0].split("(")[0].strip() or "no distribution rows of ours to compare") for r in rowsF)
for k_, v_ in sorted(fb.items()): print("     ", k_, v_)
print("   AS DECLARED (fund/other):", sorted(set((r[0], r[5].split("\\")[-1][:28]) for r in rowsF if r[10].startswith("AS DECLARED") and not r[1].startswith("01"))))
print("   AS DECLARED (stocks):", sorted(set(r[0] for r in rowsF if r[10].startswith("AS DECLARED") and r[1].startswith("01"))))
print("   unclear:", sorted(set((r[0], r[2], r[3], r[5].split("\\")[-1][:28], r[10]) for r in rowsF if r[10].startswith("unclear"))))
badstep = [r for r in rowsF if r[4] and abs(float(r[4]) - 1) > 0.25]
print("   products whose OUR close jumps on the split day (price not split-adjusted):", sorted(set(r[0] for r in badstep)))

# ---------------- F2. every event Yahoo adjusts its prices for (splits AND spin-offs): are OUR closes adjusted for it?
# level = our close / Yahoo close. If our series is not adjusted for an event of ratio k, the level is k times higher before the event than after.
rowsF2 = []; cnt = collections.Counter()
for pid, y in Y.items():
    if pid in ("BTC", "ETH", "USDT"): continue
    o = P.get(pid, {}); com = sorted(set(o) & set(y["close"]))
    if len(com) < 30: continue
    lvl = {d: o[d] / y["close"][d] for d in com}
    evs = sorted((sd, r) for sd, r in y["split"].items() if LO <= sd <= HI)
    for sd, ratio in evs:
        before = [lvl[d] for d in com if d < sd][-40:]; after = [lvl[d] for d in com if d >= sd][:40]
        if len(before) < 5 or len(after) < 5: verdict, jump = "cannot tell (too few days around the event)", ""
        else:
            jump = statistics.median(before) / statistics.median(after)
            if abs(jump - 1) < 0.002: verdict = "our close IS adjusted for it"
            elif abs(jump / ratio - 1) < 0.01: verdict = "our close is NOT adjusted for it"
            else: verdict = "unclear"
            jump = "%.4f" % jump
        kind = "split" if abs(ratio - round(ratio)) < 1e-9 or abs(1 / ratio - round(1 / ratio)) < 1e-9 else "spin-off or other adjustment"
        cnt[(("stock" if INV.get(pid, {}).get("domain", "").startswith("01") else "fund/other"), kind, verdict)] += 1
        rowsF2.append([pid, INV.get(pid, {}).get("domain", ""), sd, "%.6g" % ratio, kind, jump, verdict])
    # level shifts NOT explained by a Yahoo event (another kind of difference between the two sources)
    for i in range(10, len(com) - 10):
        b = statistics.median(lvl[d] for d in com[i - 10:i]); a = statistics.median(lvl[d] for d in com[i:i + 10])
        if abs(b / a - 1) > 0.004 and abs(lvl[com[i - 1]] / lvl[com[i]] - 1) > 0.004:
            if not any(abs((D(com[i]) - D(sd)).days) <= 3 for sd, _ in evs):
                rowsF2.append([pid, INV.get(pid, {}).get("domain", ""), com[i], "", "level shift with no Yahoo event", "%.4f" % (b / a), "our close / Yahoo close changes level here"])
                cnt[(("stock" if INV.get(pid, {}).get("domain", "").startswith("01") else "fund/other"), "level shift with no Yahoo event", "")] += 1
wr("F2_price_adjustment_events_ours_vs_yahoo.csv", ["product_id", "domain", "event_date", "yahoo_ratio", "kind", "our_level_before_over_after", "verdict"], rowsF2)
print("\nF2. events Yahoo adjusts prices for, and whether our closes are adjusted too:")
for k, v in sorted(cnt.items()): print("     ", k, v)
na = [r for r in rowsF2 if r[6] == "our close is NOT adjusted for it"]
print("   products with at least one event our closes are NOT adjusted for: %d ->" % len(set(r[0] for r in na)), [(r[0], r[2], r[3]) for r in sorted(na, key=lambda r: -abs(float(r[3]) - 1))[:60]])

# ---------------- D. funds: Yahoo vs our non-Yahoo rows
def adj_ours(pid, sf, ours):
    """put our amounts on Yahoo's split-adjusted basis when section F found the file to be 'as declared'"""
    out = dict(ours)
    for r in rowsF:
        if r[0] == pid and r[5] == sf and r[10].startswith("AS DECLARED"):
            k = float(r[3])
            for d in out:
                if d < r[2]: out[d] = out[d] / k
    return out
rowsD = []; tot = collections.Counter(); amt_err = []; grp = collections.defaultdict(collections.Counter)
for pid, y in Y.items():
    if INV.get(pid, {}).get("domain", "").startswith("01") or pid not in DR: continue
    ycomb = collections.defaultdict(float)
    for d, a in y["div"].items(): ycomb[d] += a
    for d, a in y["cg"].items(): ycomb[d] += a
    ycomb = {d: a for d, a in ycomb.items() if d >= LO}
    for sf, ours0 in DR[pid].items():
        if is_yahoo_source(sf): continue
        ours = adj_ours(pid, sf, {d: a for d, a in ours0.items() if a > 0})
        if not ours: continue
        lo, hi = min(ours), max(ours)
        yy = {d: a for d, a in ycomb.items() if lo <= d <= hi}
        same = sorted(set(yy) & set(ours)); oy = sorted(set(yy) - set(ours)); oo = sorted(set(ours) - set(yy)); shifted = 0; sh_pairs = []
        for d in list(oy):
            for k in (1, -1, 2, -2, 3, -3, 4, -4, 5, -5):
                e = (D(d) + datetime.timedelta(days=k)).isoformat()
                if e in oo: oy.remove(d); oo.remove(e); shifted += 1; sh_pairs.append((d, e)); break
        re_ = [abs(yy[d] / ours[d] - 1) for d in same] + [abs(yy[d] / ours[e] - 1) for d, e in sh_pairs]
        w1 = sum(1 for x in re_ if x <= 0.01)
        ysum = sum(yy.values()); osum = sum(ours.values())
        g = SRC.get(sf.split("::")[0], {}).get("source_group") or "?"
        rowsD.append([pid, INV[pid]["domain"], y["type"], sf, g, len(ours), len(yy), len(same), shifted, len(oy), len(oo), w1, "%.4f" % (100 * statistics.median(re_)) if re_ else "", "%.3f" % (100 * (ysum / osum - 1)) if osum else "", ";".join(oy[:6]), ";".join(oo[:6])])
        for k_, v_ in (("ours", len(ours)), ("yahoo", len(yy)), ("same", len(same)), ("shifted", shifted), ("only_yahoo", len(oy)), ("only_ours", len(oo)), ("amt_ok", w1), ("pairs", len(re_))):
            tot[k_] += v_; grp[g][k_] += v_
        amt_err += re_
wr("D_funds_yahoo_vs_our_nonyahoo_rows.csv", ["product_id", "domain", "yahoo_type", "our_source_file", "our_source_group", "our_payments", "yahoo_payments_same_span", "same_date", "date_shifted_1_to_5_days", "only_in_yahoo", "only_in_ours", "amount_within_1pct", "median_amount_diff_pct", "yahoo_total_vs_ours_pct", "only_yahoo_dates", "only_ours_dates"], rowsD)
print("\nD. funds, Yahoo vs our non-Yahoo rows: product-source pairs=%d ; %s" % (len(rowsD), dict(tot)))
if tot["ours"]:
    print("   of OUR payments: found in Yahoo on the same date %.1f%%, within 5 days %.1f%%, missing from Yahoo %.1f%% ; of matched pairs amount within 1%%: %.1f%% ; extra in Yahoo (not in ours): %d = %.1f%% of Yahoo's" % (100 * tot["same"] / tot["ours"], 100 * tot["shifted"] / tot["ours"], 100 * tot["only_ours"] / tot["ours"], 100 * tot["amt_ok"] / max(1, tot["pairs"]), tot["only_yahoo"], 100 * tot["only_yahoo"] / max(1, tot["yahoo"])))
    print("   amount difference of matched pairs: median=%.4f%% 90th=%.3f%% 95th=%.3f%% 99th=%.2f%%" % (100 * statistics.median(amt_err), 100 * pct(amt_err, .9), 100 * pct(amt_err, .95), 100 * pct(amt_err, .99)))
    for g, c in sorted(grp.items()): print("     group %-28s ours=%5d same=%5d shifted=%4d only_ours=%4d only_yahoo=%4d amount ok=%5d of %5d" % (g, c["ours"], c["same"], c["shifted"], c["only_ours"], c["only_yahoo"], c["amt_ok"], c["pairs"]))
    tv = [abs(float(r[13])) for r in rowsD if r[13] and int(r[5]) >= 8]
    print("   total paid over the common span, Yahoo vs ours, per product-source pair (>=8 payments): n=%d median abs diff=%.3f%% 90th=%.2f%% 95th=%.2f%% ; pairs over 5%%=%d" % (len(tv), statistics.median(tv), pct(tv, .9), pct(tv, .95), sum(1 for x in tv if x > 5)))
    for r in sorted([r for r in rowsD if r[13] and int(r[5]) >= 8 and abs(float(r[13])) > 5], key=lambda r: -abs(float(r[13])))[:25]: print("      ", r[0], r[3].split("\\")[-1][:45], "ours=%s yahoo=%s same=%s onlyY=%s onlyO=%s total diff %s%%" % (r[5], r[6], r[7], r[9], r[10], r[13]))

# ---------------- E. funds: Yahoo fiscal-year sums vs SEC annual-report per-share distributions
HIx = collections.defaultdict(dict)
MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}
for r in rd(os.path.join(V2, "sec_annual_filings", "highlights__highlights_distributions.csv")):
    if r["class_matches_ticker"] != "yes" or r["parse_check"] != "ok": continue
    m = re.match(r"\s*([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})\s*$", r["period_as_printed"]); a = fl(r["amount"])
    if not m or m.group(1).lower() not in MONTHS or a is None: continue
    end = "%04d-%02d-%02d" % (int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    HIx[(r["product_id"], end)].setdefault(r["line_item"], a)
rowsE = []; eerr = []
for (pid, end), li in sorted(HIx.items()):
    if pid not in Y or end > HI: continue
    tot_ = li.get("distributions_total")
    if tot_ is None: tot_ = (li.get("distributions_net_investment_income") or 0) + (li.get("distributions_realized_gains") or 0)
    if not tot_ or tot_ <= 0: continue
    e = D(end)
    try: s = e.replace(year=e.year - 1)                    # the fiscal year is (same date one year earlier, end]
    except ValueError: s = e.replace(year=e.year - 1, day=28)
    if e.month == 2 and e.day >= 28: s = datetime.date(e.year - 1, 3, 1) - datetime.timedelta(days=1)      # year ends on 28/29 February
    lo = s.isoformat()
    if lo < "2016-11-01": continue
    y = Y[pid]; allp = collections.defaultdict(float)
    for d, a in y["div"].items(): allp[d] += a
    for d, a in y["cg"].items(): allp[d] += a
    sa = sum(a for d, a in allp.items() if lo < d <= end); sp_ = sum(a * unadj_factor(y, d) for d, a in allp.items() if lo < d <= end)
    best = min((sa, sp_), key=lambda x: abs(x / tot_ - 1))
    re_ = best / tot_ - 1; eerr.append(abs(re_))
    rowsE.append([pid, INV.get(pid, {}).get("domain", ""), end, "%.4f" % tot_, "%.4f" % best, "%.3f" % (100 * re_), sum(1 for d in allp if lo < d <= end)])
wr("E_funds_yahoo_vs_sec_annual_per_share.csv", ["product_id", "domain", "fiscal_year_end", "sec_total_distributions_per_share", "yahoo_sum_same_year", "diff_pct", "yahoo_payments"], rowsE)
if eerr:
    print("\nE. funds vs SEC annual per-share distributions: fund-years=%d funds=%d ; within 1%%=%.1f%% within 2%%=%.1f%% within 5%%=%.1f%% ; median abs diff=%.3f%% 90th=%.2f%% 95th=%.2f%%" % (len(eerr), len(set(r[0] for r in rowsE)), 100 * sum(1 for x in eerr if x <= .01) / len(eerr), 100 * sum(1 for x in eerr if x <= .02) / len(eerr), 100 * sum(1 for x in eerr if x <= .05) / len(eerr), 100 * statistics.median(eerr), 100 * pct(eerr, .9), 100 * pct(eerr, .95)))
    byp = collections.defaultdict(list)
    for r in rowsE: byp[r[0]].append(abs(float(r[5])))
    worst = sorted(((statistics.median(v), p, len(v)) for p, v in byp.items()), reverse=True)[:15]
    print("   funds with the largest median difference:", [(p, n, "%.1f%%" % m) for m, p, n in worst])

# ---------------- G. crypto
print("\nG. crypto")
for pid, alt in (("BTC", "BTCUSDT"), ("ETH", "ETHUSDT"), ("USDT", None)):
    if pid not in Y: print("  ", pid, "no Yahoo file", yerr.get(pid)); continue
    c = Y[pid]["close"]; ds = sorted(c)
    miss = [(ds[i - 1], ds[i]) for i in range(1, len(ds)) if (D(ds[i]) - D(ds[i - 1])).days > 1]
    inw = [d for d in ds if LO <= d <= HI]; need = (D(HI) - D(LO)).days + 1
    print("   %s Yahoo %s: first=%s last=%s ; days inside the window=%d of %d ; gaps=%s ; min=%.4f max=%.4f" % (pid, Y[pid]["symbol"], ds[0], ds[-1], len(inw), need, miss[:4], min(c[d] for d in inw), max(c[d] for d in inw)))
    for o_id in (pid, alt):
        if o_id and o_id in P:
            o = P[o_id]; com = sorted(set(o) & set(c)); df = [abs(c[d] / o[d] - 1) for d in com]
            print("      vs our %-8s common days=%d median diff=%.3f%% 95th=%.2f%% 99th=%.2f%% max=%.2f%%" % (o_id, len(com), 100 * statistics.median(df), 100 * pct(df, .95), 100 * pct(df, .99), 100 * max(df)))
            r1 = []; r2 = []
            for i in range(1, len(com)):
                if (D(com[i]) - D(com[i - 1])).days == 1: r1.append(c[com[i]] / c[com[i - 1]] - 1); r2.append(o[com[i]] / o[com[i - 1]] - 1)
            if len(r1) > 30:
                m1, m2 = statistics.mean(r1), statistics.mean(r2)
                cor = sum((a - m1) * (b - m2) for a, b in zip(r1, r2)) / (sum((a - m1) ** 2 for a in r1) * sum((b - m2) ** 2 for b in r2)) ** 0.5
                print("         daily-return correlation=%.4f ; annualised volatility Yahoo=%.1f%% ours=%.1f%%" % (cor, 100 * statistics.pstdev(r1) * 365 ** 0.5, 100 * statistics.pstdev(r2) * 365 ** 0.5))
print("\nreports written to", OUT)
