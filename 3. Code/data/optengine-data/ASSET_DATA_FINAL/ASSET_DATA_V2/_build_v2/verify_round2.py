"""Round 2 checks (2026-11-12). Usage: python -I verify_round2.py <ASSET_DATA_STANDARD (frozen, as-collected amounts)> <ASSET_DATA_V2> <out_dir>
 M  ICF, REZ: Yahoo against the issuer's own distribution table (iShares fund download).
 N  BKLC: own-data check of the 3-for-1 split basis (distribution yield against an S&P 500 fund in the same years).
 O  Stocks not confirmed by the SEC frames: second comparison with the full SEC company facts (every quarterly figure, every tag).
"""
import sys, os, csv, re, json, glob, html, collections, statistics, datetime
OLD, V2, OUT = sys.argv[1:4]
PF = os.path.join(V2, "pending_fills"); os.makedirs(OUT, exist_ok=True)
csv.field_size_limit(10**9)
def day(ts): return (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts))).strftime("%Y-%m-%d")
def D(s): return datetime.date.fromisoformat(s)
def fl(x):
    try: return float(x)
    except Exception: return None
def yload(pid):
    res = json.load(open(os.path.join(PF, "yahoo_2026-11-12", "raw", pid + ".json"), encoding="utf-8"))["chart"]["result"][0]
    ts = res.get("timestamp") or []; q = res["indicators"]["quote"][0]; ev = res.get("events") or {}
    p = collections.defaultdict(float)
    for v in (ev.get("dividends") or {}).values(): p[day(v["date"])] += float(v["amount"])
    for v in (ev.get("capitalGains") or {}).values(): p[day(v["date"])] += float(v["amount"])
    sp = {day(v["date"]): float(v["numerator"]) / float(v["denominator"]) for v in (ev.get("splits") or {}).values() if v.get("denominator")}
    return {day(t): c for t, c in zip(ts, q["close"]) if c is not None}, dict(p), sp
def wr(name, hdr, rows):
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(hdr); w.writerows(rows)

# ---------------- M
print("=== M. ICF and REZ: Yahoo against the iShares (issuer) distribution table ===")
MON = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
def pdate(s):
    m = re.match(r"([A-Za-z]{3})[a-z]* (\d{1,2}), (\d{4})", s.strip())
    return "%04d-%02d-%02d" % (int(m.group(3)), MON[m.group(1)], int(m.group(2))) if m else None
rowsM = []
for t in ("ICF", "REZ"):
    x = open(os.path.join(PF, "ishares_issuer_2026-11-12", "raw", t + "_fund_download.xml"), "rb").read().decode("utf-8", "replace")
    m = re.search(r'<ss:Worksheet ss:Name="Distributions">(.*?)</ss:Worksheet>', x, re.S)
    rows = []
    for rw in re.findall(r"<ss:Row>(.*?)</ss:Row>", m.group(1), re.S):
        rows.append([html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<ss:Cell[^>]*>(.*?)</ss:Cell>", rw, re.S)])
    hdr = next(r for r in rows if any("Ex-Date" in c or "Ex-Dividend" in c for c in r))
    print(" ", t, "issuer table header:", hdr, "| data rows:", len(rows) - rows.index(hdr) - 1)
    ie = hdr.index(next(c for c in hdr if "Ex-D" in c)); it = hdr.index(next(c for c in hdr if "Total" in c))
    iss = {}
    for r in rows[rows.index(hdr) + 1:]:
        if len(r) > max(ie, it):
            d = pdate(r[ie]); a = fl(r[it].replace("$", "").replace(",", ""))
            if d and a is not None and a > 0: iss[d] = iss.get(d, 0) + a
    c, yd, sp = yload(t)
    win = {d: a for d, a in iss.items() if "2016-11-10" <= d <= "2026-11-11"}
    yw = {d: a for d, a in yd.items() if "2016-11-10" <= d <= "2026-11-11"}
    same = sorted(set(win) & set(yw)); oy = sorted(set(yw) - set(win)); oi = sorted(set(win) - set(yw))
    def k(d):
        f = 1.0
        for sd, r in sp.items():
            if sd > d: f *= r
        return f
    best = []
    for d in same:
        best.append(min(abs(yw[d] / win[d] - 1), abs(yw[d] * k(d) / win[d] - 1)))
    basis = "issuer amounts as declared" if statistics.median(abs(yw[d] * k(d) / win[d] - 1) for d in same) < statistics.median(abs(yw[d] / win[d] - 1) for d in same) else "issuer amounts on the split-adjusted basis"
    tot_i = sum(win[d] / (k(d) if basis.endswith("declared") else 1) for d in win); tot_y = sum(yw.values())
    print("    issuer payments in the window=%d, Yahoo=%d, same ex-date=%d, only Yahoo=%s, only issuer=%s ; %s (Yahoo splits %s)" % (len(win), len(yw), len(same), oy, oi, basis, sp))
    print("    amount difference on the same dates: median %.4f%%, largest %.3f%%, within 1%%: %d of %d ; ten-year total Yahoo vs issuer: %+.3f%%" % (100 * statistics.median(best), 100 * max(best), sum(1 for b in best if b <= 0.01), len(best), 100 * (tot_y / tot_i - 1)))
    for d in same: rowsM.append([t, d, win[d], yw[d], "%.5f" % k(d), "%.5f" % min(abs(yw[d] / win[d] - 1), abs(yw[d] * k(d) / win[d] - 1))])
wr("M_icf_rez_yahoo_vs_issuer.csv", ["product_id", "ex_date", "issuer_total_distribution", "yahoo_amount", "split_factor_after_this_date", "rel_diff_on_matching_basis"], rowsM)

# ---------------- N
print("\n=== N. BKLC: distribution yield per calendar year, frozen (as printed) amounts, against IVV ===")
close = collections.defaultdict(dict); pay = collections.defaultdict(lambda: collections.defaultdict(dict))
for f in glob.glob(os.path.join(OLD, "*", "prices.csv")):
    with open(f, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["product_id"] in ("BKLC", "IVV", "SPY") and r["price_field"] == "close_as_published" and fl(r["close"]): close[r["product_id"]][r["date"]] = float(r["close"])
for f in glob.glob(os.path.join(OLD, "*", "distributions.csv")):
    with open(f, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["product_id"] in ("BKLC", "IVV", "SPY") and r["ex_date"] >= "2016-11-10":
                t = fl(r["total_per_share"])
                if t is None: t = sum(v for v in (fl(r[c]) for c in ("income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital", "other", "capital_gain_unsplit")) if v)
                pay[r["product_id"]][r["source_file"]][r["ex_date"]] = t
def yld(pid):
    src = max(pay[pid].values(), key=len); out = collections.defaultdict(float)
    for d, a in src.items():
        if d in close[pid]: out[d[:4]] += a / close[pid][d]
    return out
yb, yi = yld("BKLC"), yld("IVV")
ratios = []
for y in sorted(yb):
    if y in yi and "2021" <= y <= "2025":
        ratios.append(yb[y] / yi[y]); print("   %s: BKLC %.2f%% of price, IVV %.2f%% -> BKLC is %.2f times IVV" % (y, 100 * yb[y], 100 * yi[y], yb[y] / yi[y]))
print("   median ratio over full years 2021-2025: %.2f (3 = BKLC amounts are on the pre-split basis; 1 = already adjusted)" % statistics.median(ratios))

# ---------------- O
print("\n=== O. stocks not confirmed by the SEC frames: full SEC company facts ===")
rowsO = []; rowsOd = []; verd = collections.Counter()
prev = {r["product_id"]: r for r in csv.DictReader(open(os.path.join(PF, "verification_after_fix_2026-11-12", "B_stocks_yahoo_vs_sec_per_company.csv"), encoding="utf-8"))}
for f in sorted(glob.glob(os.path.join(PF, "sec_companyfacts_2026-11-12", "raw", "companyfacts_*.json"))):
    t = os.path.basename(f)[13:-5]
    if t not in prev or t in ("DBC", "UUP", "UDN", "GLD", "IAU"): continue
    j = json.load(open(f, encoding="utf-8"))
    facts = []     # (start, end, val, concept, form, unit)
    for tax, cs in j.get("facts", {}).items():
        for name, c in cs.items():
            low = name.lower()
            if not (("dividend" in low or "distribution" in low) and ("pershare" in low or "perunit" in low)): continue
            if any(b in low for b in ("preferred", "convertible", "temporaryequity", "sharebased", "fairvalue", "assumption", "expected")): continue
            for unit, fs in c.get("units", {}).items():
                for x in fs:
                    if x.get("start") and x.get("end") and x.get("val") and x["val"] > 0: facts.append((x["start"], x["end"], float(x["val"]), name, x.get("form", ""), unit))
    c_, yd, sp = yload(t)
    yd = {d: a for d, a in yd.items() if "2016-11-10" <= d <= "2026-11-11"}
    def bases(d, a):
        later = [r for sd, r in sp.items() if sd > d]; out = {a}
        for r in later: out |= {v * r for v in out}
        return out
    cur = set(u for *_, u in facts)
    q = [x for x in facts if 60 <= (D(x[1]) - D(x[0])).days <= 100]
    any_ = facts
    matched = 0; detail = []
    for d, a in sorted(yd.items()):
        lo, hi = (D(d) - datetime.timedelta(days=200)).isoformat(), (D(d) + datetime.timedelta(days=120)).isoformat()
        hit = None
        for s, e, v, name, form, unit in q:
            if e >= lo and s <= hi and any(abs(b / v - 1) <= 0.006 or abs(b - v) < 0.0051 for b in bases(d, a)): hit = (s, e, v, name); break
        if hit is None:
            # an annual or year-to-date figure that equals the sum of the Yahoo payments inside it also confirms those payments
            for s, e, v, name, form, unit in any_:
                if (D(e) - D(s)).days > 100:
                    for lag in (0, -30, -60, 30, 60, 90):
                        s2, e2 = (D(s) + datetime.timedelta(days=lag)).isoformat(), (D(e) + datetime.timedelta(days=lag)).isoformat()
                        if not (s2 < d <= e2): continue
                        inside = [(dd, aa) for dd, aa in yd.items() if s2 < dd <= e2]
                        cuts = ["0000"] + sorted(sp) + ["9999"]
                        for T in cuts:
                            tot = 0.0
                            for dd, aa in inside:
                                kk = 1.0
                                for sd, r in sp.items():
                                    if sd > max(T, dd): kk *= r
                                tot += aa * kk
                            if abs(tot / v - 1) <= 0.006: hit = (s, e, v, name + " (period sum)"); break
                        if hit: break
                if hit: break
        matched += hit is not None
        detail.append([t, d, a, "matched" if hit else "NOT matched", "" if not hit else "%s..%s %g %s" % hit])
    rowsOd += detail
    n = len(yd); share = matched / n if n else None
    usd = [u for u in cur if u.upper().startswith("USD")]
    if not facts: v = "NO SEC per-share dividend figure in any tag"
    elif not usd: v = "SEC figures are not in US dollars (%s): not comparable with Yahoo's dollar amounts" % ",".join(sorted(cur))
    elif share is not None and share >= 0.95: v = "CONFIRMED on the second check (95%+ of Yahoo payments equal an SEC figure)"
    elif share is not None and share >= 0.8: v = "MOSTLY confirmed (80-95% of Yahoo payments equal an SEC figure)"
    else: v = "NOT confirmed"
    verd[v.split("(")[0].split(":")[0].strip()] += 1
    rowsO.append([t, prev[t].get("verdict") or prev[t]["status"], n, matched, "" if share is None else "%.3f" % share, len(q), ",".join(sorted(cur)), v, " ".join("%s:%g" % (r[1][2:], r[2]) for r in detail if r[3] != "matched")[:400]])
wr("O_stocks_second_check_company_facts.csv", ["product_id", "first_check", "yahoo_payments", "matched_to_an_sec_figure", "share", "sec_quarterly_facts", "sec_units", "second_check", "unmatched_yahoo_payments"], rowsO)
wr("O_stocks_second_check_payments.csv", ["product_id", "ex_date", "yahoo_amount", "result", "sec_figure"], rowsOd)
for k_, v_ in verd.most_common(): print("   %3d  %s" % (v_, k_))
tot_p = len(rowsOd); tot_m = sum(1 for r in rowsOd if r[3] == "matched")
print("   payments of these stocks: %d, equal to an SEC figure: %d (%.1f%%)" % (tot_p, tot_m, 100 * tot_m / tot_p))
for r in rowsO:
    if not r[7].startswith("CONFIRMED"): print("    %-5s %3s/%3s  %-58s | units %s | unmatched: %s" % (r[0], r[3], r[2], r[7][:58], r[6][:18], r[8][:150]))
