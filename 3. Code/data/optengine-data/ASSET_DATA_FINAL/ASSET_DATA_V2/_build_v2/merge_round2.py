"""Merge the collected data the user accepted on 2026-11-12 (after verification) into ASSET_DATA_V2.

  1. Stock dividends from Yahoo -> new table 01_Equities_and_indices\distributions.csv (status per stock from the three SEC checks).
     COR: the payments that belong to a former user of the ticker are left out.
  2. Fund distributions from Yahoo for funds that had none or had holes: 11 Fidelity sector ETFs, ONEQ, SMH, UUP, UDN, NOBL,
     FSTGX, FUAMX, FIPDX (each as a separate source next to any rows we already had).
     Where Yahoo misses one quarterly payment of the fiscal year to 2022-07-31 (checked against the SEC year total), the missing
     payment is added as a labelled proxy = SEC year total minus the Yahoo payments, dated on the sibling funds' ex-date.
  3. ICF and REZ from the issuer's own table (iShares fund download), with the income / gain / return-of-capital columns.
  4. USDT rows flagged as an excluded product (the user dropped USDT). Nothing is deleted.

Usage: python -I merge_round2.py <ASSET_DATA_V2> [--execute]
"""
import sys, os, csv, re, json, html, glob, collections, datetime
V2 = sys.argv[1]; EXEC = "--execute" in sys.argv
PF = os.path.join(V2, "pending_fills"); csv.field_size_limit(10**9)
LO, HI = "2016-11-10", "2026-11-11"
def day(ts): return (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts))).strftime("%Y-%m-%d")
def rdl(p): return list(csv.DictReader(open(p, encoding="utf-8-sig", newline="")))
def yload(pid):
    res = json.load(open(os.path.join(PF, "yahoo_2026-11-12", "raw", pid + ".json"), encoding="utf-8"))["chart"]["result"][0]
    ev = res.get("events") or {}; p = collections.defaultdict(float); kinds = {}
    for v in (ev.get("dividends") or {}).values(): p[day(v["date"])] += float(v["amount"]); kinds[day(v["date"])] = "dividend"
    for v in (ev.get("capitalGains") or {}).values(): p[day(v["date"])] += float(v["amount"]); kinds[day(v["date"])] = kinds.get(day(v["date"]), "") + "+capital gain"
    return {d: a for d, a in p.items() if LO <= d <= HI and a > 0}, kinds
HDR = list(csv.DictReader(open(os.path.join(V2, "02_ETFs_and_mutual_funds", "distributions.csv"), encoding="utf-8-sig", newline="")).fieldnames)
INV = {r["product_id"]: r for r in rdl(os.path.join(V2, "DATA_INVENTORY_PRODUCTS.csv"))}
def row(pid, d, amt, typ, src, status, fid, **extra):
    r = {h: "" for h in HDR}
    r.update({"product_id": pid, "ex_date": d, "total_per_share": ("%.6f" % amt).rstrip("0").rstrip("."), "type_as_published": typ, "currency": "USD", "source_file": src, "data_status": status, "fill_id": fid}); r.update(extra)
    return r
register = []; add = collections.defaultdict(list)       # folder -> rows

# ---------- 1. stocks
B = {r["product_id"]: r for r in rdl(os.path.join(PF, "verification_after_fix_2026-11-12", "B_stocks_yahoo_vs_sec_per_company.csv"))}
O = {r["product_id"]: r for r in rdl(os.path.join(PF, "verification_round2_2026-11-12", "O_stocks_second_check_company_facts.csv"))}
Pp = collections.defaultdict(lambda: [0, 0])
p3 = os.path.join(PF, "verification_round2_2026-11-12", "P_stocks_third_check_fulltext.csv")
if os.path.exists(p3):
    for r in rdl(p3): Pp[r["product_id"]][0 if r["result"] == "found" else 1] += 1
cor_foreign = set()
for r in rdl(os.path.join(PF, "verification_after_fix_2026-11-12", "I_stocks_offrhythm_payments.csv")) if os.path.exists(os.path.join(PF, "verification_after_fix_2026-11-12", "I_stocks_offrhythm_payments.csv")) else []:
    pass
status_rows = []; cnt = collections.Counter(); n_div = 0
for pid, b in sorted(B.items()):
    pays, _ = yload(pid)
    if not pays: status_rows.append([pid, 0, "no dividend in Yahoo; SEC shows none either" if b["status"].startswith("no SEC fact and no Yahoo") else b["status"], ""]); cnt["non-payer"] += 1; continue
    v1 = b.get("verdict") or ""
    if v1.startswith("CONFIRMED"): st, why = "confirmed", "check 1: yearly/quarterly SEC XBRL figures (frames)"
    else:
        o = O.get(pid); n = len(pays)
        m2 = int(o["matched_to_an_sec_figure"]) if o else 0
        f3 = Pp[pid][0]
        if o and o["second_check"].startswith("CONFIRMED"): st, why = "confirmed", "check 2: every SEC company-facts figure (%d of %d payments equal an SEC figure)" % (m2, n)
        elif n and (m2 + f3) / n >= 0.95: st, why = "confirmed", "check 2 + 3: %d of %d payments equal an SEC figure and %d more amounts are printed in the company's own filings" % (m2, n, f3)
        elif n and (m2 + f3) / n >= 0.80: st, why = "mostly_confirmed", "%d of %d payments confirmed (SEC figure %d, company filings %d)" % (m2 + f3, n, m2, f3)
        else: st, why = "not_confirmed", "%d of %d payments confirmed (SEC figure %d, company filings %d)" % (m2 + f3, n, m2, f3)
    left_out = 0
    if pid == "COR":
        # payments of 2019-2021 on a late-March/June/September/December rhythm with amounts 1.10-1.27 are not Cencora's (price does not fall; SEC year totals exclude them)
        for d in list(pays):
            if "2019-03-01" <= d <= "2021-12-31" and 1.05 <= pays[d] <= 1.30: del pays[d]; left_out += 1
        why += "; %d payments of another company (former user of the ticker) left out" % left_out
    for d, a in sorted(pays.items()):
        add["01_Equities_and_indices"].append(row(pid, d, a, "Yahoo dividend amount (split-adjusted)", "pending_fills\\yahoo_2026-11-12\\raw\\%s.json" % pid, "collected_yahoo_" + st, "YH-STOCK-DIV")); n_div += 1
    cnt[st] += 1; status_rows.append([pid, len(pays), st, why])
print("1. stocks:", dict(cnt), "| dividend rows:", n_div)
register.append(["YH-STOCK-DIV", "collected", "stocks (see CHANGES\\stock_dividend_status.csv)", "01_Equities_and_indices\\distributions.csv (new table), %d rows" % n_div, "Yahoo dividend amounts and ex-dates, split-adjusted (same basis as our closes)", "Yahoo Finance chart API retrieved 2026-11-12; checked against SEC XBRL frames, SEC company facts and SEC full-text search of the companies' filings; ex-dates checked in aggregate against the fall of our closes", "APPLIED", "per stock: %s" % dict(cnt), "2026-11-12"])

# ---------- 2. funds from Yahoo
FUNDS = "FCOM FDIS FENY FHLC FIDU FMAT FNCL FREL FSTA FTEC FUTY ONEQ SMH UUP UDN NOBL FSTGX FUAMX FIPDX".split()
EVID = {"SMH": "SEC N-CSR (VanEck ETF Trust): 7 fiscal years 2017-2023 equal within rounding", "UUP": "SEC 10-K per-share distributions: 7 years equal to the cent", "UDN": "SEC 10-K per-share distributions: 7 years equal to the cent",
        "NOBL": "SEC N-CSR (ProShares Trust): fiscal years 2019-2023 within 0.3%", "FSTGX": "SEC N-CSR: 5 of 5 fiscal years within 1%", "FUAMX": "SEC N-CSR: 4 of 5 fiscal years within 2% (launch year not comparable)", "FIPDX": "SEC N-CSR: 2018-2021 within 0.5%"}
K = rdl(os.path.join(PF, "verification_after_fix_2026-11-12", "K_gap_funds_sec_vs_ours_vs_yahoo.csv"))
sib, _ = yload("FDIS"); sib_fy = sorted(d for d in sib if "2021-07-31" < d <= "2022-07-31")
for pid in FUNDS:
    pays, kinds = yload(pid); folder = [f for f in os.listdir(V2) if f[:2] == INV[pid]["domain"][:2]][0]
    for d, a in sorted(pays.items()):
        add[folder].append(row(pid, d, a, "Yahoo %s amount (split-adjusted)" % kinds.get(d, "dividend"), "pending_fills\\yahoo_2026-11-12\\raw\\%s.json" % pid, "collected_yahoo_sec_checked", "YH-FUND-" + pid))
    note = EVID.get(pid, "SEC N-CSR per-share distributions by fiscal year")
    k22 = [r for r in K if r["product_id"] == pid and r["fiscal_year_end"] == "2022-07-31"]
    if k22 and float(k22[0]["yahoo_diff_pct"]) < -5:
        sec, ysum = float(k22[0]["sec_total_distributions_per_share"]), float(k22[0]["yahoo_sum"])
        have = sorted(d for d in pays if "2021-07-31" < d <= "2022-07-31")
        missing = [d for d in sib_fy if not any(abs((datetime.date.fromisoformat(d) - datetime.date.fromisoformat(h)).days) <= 10 for h in have)]
        if missing:
            each = (sec - ysum) / len(missing)
            for d in missing: add[folder].append(row(pid, d, each, "proxy: SEC fiscal-year total minus the Yahoo payments of that year", "SEC N-CSR per-share distributions (pending_fills\\sec_highlights_2026-11-12) and Yahoo", "proxy_sec_year_total_residual", "YH-FUND-%s-FY2022" % pid))
            register.append(["YH-FUND-%s-FY2022" % pid, "proxy", pid, "distributions.csv, %d row(s) dated %s" % (len(missing), ", ".join(missing)), "Yahoo misses %d quarterly payment(s) in the fiscal year to 2022-07-31: SEC total %.3f, Yahoo %.3f; the difference %.3f is added%s on the ex-date(s) of the sibling fund FDIS" % (len(missing), sec, ysum, sec - ysum, " in equal parts" if len(missing) > 1 else ""), "SEC N-CSR financial highlights (Fidelity Covington Trust)", "APPLIED", "year total exact to the SEC's rounding; the date is the sibling funds' ex-date", "2026-11-12"])
            note += "; fiscal year to 2022-07-31 completed from the SEC total (%d payment)" % len(missing)
        else: note += "; fiscal year to 2022-07-31 is %.0f%% below the SEC total and no missing quarter could be identified: NOT patched" % float(k22[0]["yahoo_diff_pct"])
    register.append(["YH-FUND-" + pid, "collected", pid, "distributions.csv, %d rows" % len(pays), "Yahoo distribution amounts and ex-dates (split-adjusted), added as a separate source", "Yahoo Finance chart API retrieved 2026-11-12; " + note, "APPLIED", "", "2026-11-12"])
    print("2. %-6s rows=%3d | %s" % (pid, len(pays), note[:150]))

# ---------- 3. ICF, REZ from the issuer
MON = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
def pdate(s):
    m = re.match(r"([A-Za-z]{3})[a-z]* (\d{1,2}), (\d{4})", s.strip())
    return "%04d-%02d-%02d" % (int(m.group(3)), MON[m.group(1)], int(m.group(2))) if m else ""
def num(s):
    s = s.replace("$", "").replace(",", "").strip()
    try: float(s); return s
    except Exception: return ""
for t in ("ICF", "REZ"):
    x = open(os.path.join(PF, "ishares_issuer_2026-11-12", "raw", t + "_fund_download.xml"), "rb").read().decode("utf-8", "replace")
    m = re.search(r'<ss:Worksheet ss:Name="Distributions">(.*?)</ss:Worksheet>', x, re.S)
    rows = [[html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<ss:Cell[^>]*>(.*?)</ss:Cell>", rw, re.S)] for rw in re.findall(r"<ss:Row>(.*?)</ss:Row>", m.group(1), re.S)]
    hi_ = next(i for i, r in enumerate(rows) if "Ex-Date" in r); h = rows[hi_]; n = 0
    for r in rows[hi_ + 1:]:
        if len(r) < len(h): continue
        g = dict(zip(h, r)); d = pdate(g["Ex-Date"])
        if not (LO <= d <= HI) or not num(g["Total Distribution"]) or float(num(g["Total Distribution"])) <= 0: continue
        add["08_Real_estate_listed_REIT_or_fund"].append(row(t, d, float(num(g["Total Distribution"])), "Total Distribution | Income | ST Cap Gains | LT Cap Gains | Return of Capital (iShares)", "pending_fills\\ishares_issuer_2026-11-12\\raw\\%s_fund_download.xml" % t, "collected_issuer", "ISSUER-ISHARES-" + t,
                    record_date=pdate(g["Record Date"]), payable_date=pdate(g["Payable Date"]), income=num(g["Income"]), short_term_capital_gain=num(g["ST Cap Gains"]), long_term_capital_gain=num(g["LT Cap Gains"]), return_of_capital=num(g["Return of Capital"]))); n += 1
    register.append(["ISSUER-ISHARES-" + t, "collected", t, "distributions.csv, %d rows" % n, "the issuer's own distribution table with the per-payment split into income, short-term gain, long-term gain and return of capital", "iShares / BlackRock fund data download retrieved 2026-11-12; Yahoo agrees on every ex-date in the window and on every amount within 0.25%", "APPLIED", "", "2026-11-12"])
    print("3. %s issuer rows=%d" % (t, n))

# ---------- 4. USDT
register.append(["DROP-USDT", "exclusion", "USDT", "07_Bitcoin_and_Ethereum\\prices.csv rows of USDT: data_status = excluded_product", "USDT is dropped as a product (user decision 2026-11-12): a dollar-pegged token, not in the 46-ticker list. The rows are kept and flagged, not deleted.", "user decision", "APPLIED", "", "2026-11-12"])
tot = sum(len(v) for v in add.values()); print("rows to add by folder:", {k: len(v) for k, v in add.items()}, "total", tot)
if not EXEC: print("DRY RUN"); sys.exit(0)
for folder, rows in add.items():
    f = os.path.join(V2, folder, "distributions.csv")
    if os.path.exists(f):
        old = rdl(f)
        if any((r.get("fill_id") or "").startswith(("YH-", "ISSUER-")) for r in old): sys.exit("already merged in " + f)
        lt = "\r\n" if b"\r\n" in open(f, "rb").read(200000) else "\n"
    else: old, lt = [], "\r\n"
    with open(f, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=HDR, lineterminator=lt); w.writeheader(); w.writerows(old); w.writerows(rows)
f = os.path.join(V2, "07_Bitcoin_and_Ethereum", "prices.csv"); tmp = f + ".tmp"; nu = 0
lt = "\r\n" if b"\r\n" in open(f, "rb").read(200000) else "\n"
with open(f, encoding="utf-8-sig", newline="") as fi, open(tmp, "w", encoding="utf-8", newline="") as fo:
    r = csv.DictReader(fi); w = csv.DictWriter(fo, fieldnames=r.fieldnames, lineterminator=lt); w.writeheader()
    for x in r:
        if x["product_id"] == "USDT": x["data_status"] = "excluded_product"; x["fill_id"] = "DROP-USDT"; nu += 1
        w.writerow(x)
os.replace(tmp, f)
with open(os.path.join(V2, "CHANGES", "stock_dividend_status.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "dividend_rows_added", "status", "basis"]); w.writerows(status_rows)
with open(os.path.join(V2, "FILL_REGISTER.csv"), "a", encoding="utf-8", newline="") as fh: csv.writer(fh).writerows(register)
print("WRITTEN: rows added %d, USDT rows flagged %d, register rows added %d" % (tot, nu, len(register)))
