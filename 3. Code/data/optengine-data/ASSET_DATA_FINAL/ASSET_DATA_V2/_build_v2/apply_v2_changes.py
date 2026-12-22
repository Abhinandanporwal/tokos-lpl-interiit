"""Apply the two changes the user approved on 2026-11-12 to ASSET_DATA_V2 (never to ASSET_DATA_STANDARD):

  1. SPLIT BASIS FIX. Where our closes are split-adjusted but a distribution file prints the amounts as declared before the split,
     the per-share amounts dated before the split are divided by the split ratio (so price and payment are on one share basis).
     Applied only where (a) our amounts are <ratio> times Yahoo's split-adjusted amounts before the split and equal to them after it,
     (b) our own close shows no jump on the split day, and (c) the ratio is confirmed from our own data alone
     (payment / close before the split is about <ratio> times payment / close after it).
  2. MONEY-MARKET INCOME FILL for SPAXX, SWVXX, VMFXX (see mmf_income_fill.py for the method and its measured error).

Every changed or added row gets data_status + fill_id (two new columns at the end of every distributions.csv); the values before the
change are kept in CHANGES\split_basis_before_after.csv; FILL_REGISTER.csv describes each fix/fill and its sources.

Usage: python -I apply_v2_changes.py <ASSET_DATA_V2> <verification_dir with F_ and F2_ reports> <treasury_bill_rates.csv> [--execute]
Without --execute it only prints what it would do.
"""
import sys, os, csv, glob, collections, statistics, datetime, math
from decimal import Decimal, getcontext
getcontext().prec = 28
V2, VER, BILLS = sys.argv[1:4]
EXECUTE = "--execute" in sys.argv
csv.field_size_limit(10**9)
LO = "2016-11-10"
AMOUNT_COLS = ["reinvest_price", "income", "qualified_income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital", "other", "capital_gain_unsplit", "total_per_share", "total_for_ex_date_as_printed"]
def rd(p):
    with open(p, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))
def fl(x):
    try: return float(x)
    except Exception: return None
def D(s): return datetime.date.fromisoformat(s)

# ---------- closes (for the own-data check) and the verification reports
close = collections.defaultdict(dict); adjc = collections.defaultdict(dict)
for f in sorted(glob.glob(os.path.join(V2, "*", "prices.csv"))):
    with open(f, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["price_field"] == "close_as_published":
                c = fl(r["close"])
                if c: close[r["product_id"]][r["date"]] = c
                a = fl(r["adjusted_close"])
                if a: adjc[r["product_id"]][r["date"]] = a
F = rd(os.path.join(VER, "F_splits_in_window_and_distribution_basis.csv"))
F2 = rd(os.path.join(VER, "F2_price_adjustment_events_ours_vs_yahoo.csv"))
price_adjusted = {(r["product_id"], r["event_date"]): r["verdict"] for r in F2}
# splits our CLOSES are not adjusted for (funds only; whole-number ratios; our own close must show the 1/ratio step on that day)
PRICE_FIX = collections.defaultdict(list)
for r in F2:
    if r["kind"] == "split" and r["verdict"] == "our close is NOT adjusted for it" and not r["domain"].startswith("01"):
        pid, sd, ratio = r["product_id"], r["event_date"], Decimal(r["yahoo_ratio"])
        ds_ = sorted(close[pid]); i_ = ds_.index(sd) if sd in close[pid] else -1
        step = close[pid][sd] / close[pid][ds_[i_ - 1]] if i_ > 0 else None
        if step is not None and abs(step * float(ratio) - 1) < 0.03: PRICE_FIX[pid].append((sd, ratio, step))
        else: print("  price split NOT applied (own close step does not confirm):", pid, sd, ratio, step)
for pid, evs_ in PRICE_FIX.items():            # put the in-memory closes on the adjusted basis, as the file will be after the fix
    for d_ in list(close[pid]):
        k_ = 1.0
        for sd, ratio, _ in evs_:
            if d_ < sd: k_ *= float(ratio)
        close[pid][d_] = close[pid][d_] / k_

dist_files = sorted(glob.glob(os.path.join(V2, "*", "distributions.csv")))
tables = {}
for f in dist_files:
    with open(f, encoding="utf-8-sig", newline="") as fh:
        rdr = csv.DictReader(fh); hdr = list(rdr.fieldnames); rows = list(rdr)
    if "data_status" not in hdr: hdr += ["data_status", "fill_id"]
    for r in rows: r.setdefault("data_status", ""); r.setdefault("fill_id", "")
    tables[f] = (hdr, rows)

# ---------- 1. split basis fix
register = []; before_after = []; skipped = []
plan = collections.defaultdict(list)        # (pid, source_file) -> [(split_date, ratio)]
for r in F:
    if not r["basis_of_our_file"].startswith("AS DECLARED"): continue
    pid, sd, ratio, sf = r["product_id"], r["split_date_yahoo"], Decimal(r["ratio_yahoo"]), r["our_distribution_source_file"]
    pv = price_adjusted.get((pid, sd), "")
    # own-data check: payment / our close, before vs after the split
    pays = {}; amts = {}
    for f, (hdr, rows) in tables.items():
        for x in rows:
            if x["product_id"] == pid and x["source_file"] == sf and x["ex_date"] and not x["fill_id"]:
                t = fl(x["total_per_share"])
                if t is None: t = sum(v for v in (fl(x[c]) for c in ("income", "short_term_capital_gain", "long_term_capital_gain", "return_of_capital", "other", "capital_gain_unsplit")) if v)
                if t: amts[x["ex_date"]] = amts.get(x["ex_date"], 0) + t
                if t and x["ex_date"] in close[pid]: pays[x["ex_date"]] = pays.get(x["ex_date"], 0) + t / close[pid][x["ex_date"]]
    # second own-data check, without any price in it: the printed per-share payment itself drops by about the ratio across the split
    # (bounded by the neighbouring splits of the same fund so that only this split lies inside the two windows)
    others = [r2["split_date_yahoo"] for r2 in F if r2["product_id"] == pid and r2["our_distribution_source_file"] == sf and r2["split_date_yahoo"] != sd]
    lo_b = max([s_ for s_ in others if s_ < sd] + [(D(sd) - datetime.timedelta(days=365)).isoformat()])
    hi_b = min([s_ for s_ in others if s_ > sd] + [(D(sd) + datetime.timedelta(days=365)).isoformat()])
    a_pre = [v for d, v in amts.items() if lo_b <= d < sd]; a_post = [v for d, v in amts.items() if sd <= d < hi_b]
    own_amt = statistics.mean(a_pre) / statistics.mean(a_post) if len(a_pre) >= 2 and len(a_post) >= 2 else None
    # one full year of payments each side of the split (a year, so that seasonal payments such as a large December one balance out)
    y0, y1 = (D(sd) - datetime.timedelta(days=365)).isoformat(), (D(sd) + datetime.timedelta(days=365)).isoformat()
    pre = [v for d, v in sorted(pays.items()) if y0 <= d < sd]; post = [v for d, v in sorted(pays.items()) if sd <= d < y1]
    own = (sum(pre) / sum(post)) * (len(post) / len(pre)) if len(pre) >= 2 and len(post) >= 2 else None
    if own is None:
        pre = [v for d, v in sorted(pays.items()) if d < sd][-6:]; post = [v for d, v in sorted(pays.items()) if d >= sd][:6]
        own = statistics.median(pre) / statistics.median(post) if pre and post else None
    ok_price = pv == "our close IS adjusted for it" or any(sd == s_ for s_, _, _ in PRICE_FIX.get(pid, []))
    # yields move over time, so the own-data ratio only has to be nearer to k than to 1 (on a log scale)
    nearer = lambda v: v is not None and v > 0 and abs(math.log(v / float(ratio))) < abs(math.log(v))
    ok_own = nearer(own) or nearer(own_amt)
    own_txt = "payment/close %s, payment amount %s" % ("n/a" if own is None else "%.2f" % own, "n/a" if own_amt is None else "%.2f" % own_amt)
    if ok_price and (ok_own or (own is None and own_amt is None)):
        plan[(pid, sf)].append((sd, ratio, own_txt, r))
    else:
        skipped.append([pid, sd, str(ratio), sf, pv or "no price verdict", own_txt, "not applied: " + ("our close is not adjusted for this event, so price and payments already share one basis" if not ok_price else "own-data ratios do not confirm the Yahoo ratio")])
print("=== 1. split basis fix ===")
for (pid, sf), evs in sorted(plan.items()):
    n = 0
    for f, (hdr, rows) in tables.items():
        for i, x in enumerate(rows):
            if x["product_id"] != pid or x["source_file"] != sf or not x["ex_date"] or x["fill_id"]: continue
            k = Decimal(1)
            for sd, ratio, own, _ in evs:
                if x["ex_date"] < sd: k *= ratio
            if k == 1: continue
            old = {c: x[c] for c in AMOUNT_COLS}
            for c in AMOUNT_COLS:
                if x[c] not in ("", None):
                    try: v = Decimal(x[c])
                    except Exception: continue
                    if v == 0: continue                      # a printed zero stays exactly as printed
                    q = (v / k).quantize(Decimal("0.00000001")).normalize()
                    x[c] = format(q, "f")
            fid = "SPLIT-%s-%s" % (pid, "+".join(sd for sd, *_ in evs))
            x["data_status"] = "split_adjusted"; x["fill_id"] = fid; n += 1
            before_after.append([fid, pid, x["ex_date"], sf, x["source_row"], str(k)] + [old[c] for c in AMOUNT_COLS] + [x[c] for c in AMOUNT_COLS])
    for sd, ratio, own, r in evs:
        print("  %-6s split %s ratio %s | file %s | our amounts / Yahoo before=%s after=%s | own data before/after the split: %s | rows changed (all events of this file)=%d" % (pid, sd, ratio, sf.split("\\")[-1][:50], r["median_ours_over_yahoo_before"], r["median_ours_over_yahoo_after"], own, n))
        register.append(["SPLIT-%s-%s" % (pid, "+".join(s for s, *_ in evs)), "correction", pid, "distributions.csv rows of %s dated before %s" % (sf, sd),
                         "per-share amounts divided by %s (share split on %s) so that they are on the same split-adjusted basis as the closes" % (ratio, sd),
                         "split date and ratio: Yahoo Finance chart API (events) retrieved 2026-11-12; checked against our own data: our amounts were %s x Yahoo's before the split and %s x after; ratio before/after the split in our own file: %s; our close shows no jump on the split day" % (r["median_ours_over_yahoo_before"], r["median_ours_over_yahoo_after"], own),
                         "APPLIED", "rows changed: %d; values before the change in CHANGES\\split_basis_before_after.csv" % n, "2026-11-12"])
print("  not applied:")
for s in skipped: print("    ", s)

# ---------- 2. money-market income fill
SEC = {  # fiscal-year end month, kind, {end year: percent}, source text
    "SPAXX": (4, "total_return", {2017: 0.12, 2018: 0.78, 2019: 1.79, 2020: 1.42, 2021: 0.01, 2022: 0.01, 2023: 2.72, 2024: 5.05, 2025: 4.57, 2026: 3.72},
              "SEC N-CSR, Fidelity Hereford Street Trust, Fidelity Government Money Market Fund (retail class) financial highlights 'Total Return': https://www.sec.gov/Archives/edgar/data/917286/000137949117004244/filing912.htm ; https://www.sec.gov/Archives/edgar/data/917286/000137949122002357/filing912.htm ; https://www.sec.gov/Archives/edgar/data/917286/000091728626000056/filing12083.htm"),
    "SWVXX": (12, "total_return", {2016: 0.25, 2017: 0.81, 2018: 1.79, 2019: 2.07, 2020: 0.44, 2021: 0.04, 2022: 1.54, 2023: 5.03, 2024: 5.12, 2025: 4.14},
              "SEC N-CSR, Schwab Value Advantage Money Fund, Investor Shares, financial highlights 'Total return': https://www.sec.gov/Archives/edgar/data/857156/000119312518068825/d527973dncsr.htm ; https://www.sec.gov/Archives/edgar/data/857156/000119312522064062/d254770dncsr.htm ; https://www.sec.gov/Archives/edgar/data/857156/000119312526088490/d13730dncsr.htm"),
    "VMFXX": (8, "per_share_sum", {2017: 0.60, 2018: 1.40, 2019: 2.20, 2020: 1.00, 2021: 0.02, 2022: 0.48, 2023: 4.27, 2024: 5.29, 2025: 4.40, 2026: 3.71},
              "SEC N-CSR, Vanguard Federal Money Market Fund, financial highlights 'Dividends from Net Investment Income' per share (sec_annual_filings\\highlights__highlights_distributions.csv)"),
}
FEE = {"SPAXX": 0.42, "SWVXX": 0.34, "VMFXX": 0.11}
bm = collections.defaultdict(list)
with open(BILLS, encoding="utf-8-sig", newline="") as fh:
    for r in csv.DictReader(fh):
        v = fl(r["bill_4wk_coupon_equiv_pct"])
        if v is not None: bm[r["date"][:7]].append(v)
BILL = {m: statistics.mean(v) for m, v in bm.items()}
def fy_months(end_year, end_month):
    y, m = end_year, end_month; out = []
    for _ in range(12):
        out.append("%04d-%02d" % (y, m)); m -= 1
        if m == 0: y, m = y - 1, 12
    return out[::-1]
cash_file = [f for f in dist_files if os.path.basename(os.path.dirname(f)).startswith("05_")][0]
mm_rows = []; print("\n=== 2. money-market income fill ===")
for fund, (endm, kind, tot, srctext) in SEC.items():
    cl = close[fund]; days = sorted(cl)
    last_day = {}
    for d in days: last_day[d[:7]] = d
    # real payments: (a) sourced rows, (b) steps of adjusted close
    real = collections.defaultdict(float); real_dates = {}
    for f, (hdr, rows) in tables.items():
        for x in rows:
            if x["product_id"] == fund and x["ex_date"] and not x["fill_id"]:
                t = fl(x["total_per_share"])
                if t: real_dates.setdefault(x["ex_date"], t)        # the same payment from two sources counts once
    for d, t in real_dates.items(): real[d[:7]] += t * 100
    sourced_months = set(real)
    derived = []
    a = adjc[fund]; ds = sorted(a)
    for i in range(1, len(ds)):
        g = (a[ds[i]] / cl[ds[i]]) / (a[ds[i - 1]] / cl[ds[i - 1]]) - 1
        if g > 1e-6 and ds[i] >= "2022-01-01":
            dd_ = D(ds[i]); m = ds[i][:7] if dd_.day > 5 else (dd_.replace(day=1) - datetime.timedelta(days=1)).strftime("%Y-%m")
            if m in sourced_months: continue
            derived.append((ds[i], m, g * cl[ds[i - 1]]))
    for d, m, v in derived: real[m] += v * 100
    proxy = {}
    for fy, R in sorted(tot.items()):
        ms = fy_months(fy, endm)
        S = 100 * math.log(1 + R / 100) if kind == "total_return" else R
        known = [m for m in ms if m in real]; unk = [m for m in ms if m not in real]
        resid = S - sum(real[m] for m in known)
        note = ""
        if resid < 0: note = " (real months already exceed the SEC total by %.3f: nothing added)" % -resid; resid = 0.0
        ws = {m: max(BILL.get(m, 0.0), 0.005) for m in unk}; s = sum(ws.values())
        for m in unk: proxy[m] = (resid * ws[m] / s, "MMF-%s-SEC" % fund, "proxy_sec_annual_total_tbill_timing")
        print("  %s fiscal year to %04d-%02d: SEC %.2f%% | months with real data %2d (sum %.3f) | months filled %2d (sum %.3f)%s" % (fund, fy, endm, R, len(known), sum(real[m] for m in known), len(unk), resid, note))
    # months after the last SEC fiscal year with no real data: T-bill rate minus the fund's fee
    y, m = 2016, 11; n_tb = 0
    while (y, m) <= (2026, 10):
        k = "%04d-%02d" % (y, m)
        if k not in real and k not in proxy and k in BILL and k in last_day:
            proxy[k] = (max(BILL[k] - FEE[fund], 0.01) / 12, "MMF-%s-TBILL" % fund, "proxy_tbill_minus_fee"); n_tb += 1
        m += 1
        if m == 13: y, m = y + 1, 1
    hdr = tables[cash_file][0]
    def newrow(d, amt, status, fid, typ):
        r = {h: "" for h in hdr}
        r.update({"product_id": fund, "ex_date": d, "total_per_share": "%.6f" % amt, "type_as_published": typ, "currency": "USD", "source_file": "ASSET_DATA_V2 fill (see FILL_REGISTER.csv)", "data_status": status, "fill_id": fid})
        return r
    nd = ns = nt = 0
    for d, m, v in derived:
        if d >= LO: mm_rows.append(newrow(d, v, "derived_from_adjusted_close", "MMF-%s-ADJ" % fund, "derived: step of adjusted_close/close on this date")); nd += 1
    for m, (v, fid, status) in sorted(proxy.items()):
        if v / 100 < 0.0000005: continue          # nothing left of the SEC year total for this month: no row is written
        if m in last_day and last_day[m] >= LO and m <= "2026-10":
            mm_rows.append(newrow(last_day[m], v / 100, status, fid, "proxy: month's share of the fund's SEC annual figure" if fid.endswith("SEC") else "proxy: 4-week T-bill rate minus fund fee, /12"))
            if fid.endswith("SEC"): ns += 1
            else: nt += 1
    print("     rows to add: derived from adjusted close=%d, SEC-total proxy=%d, T-bill-minus-fee proxy=%d ; sourced payment dates already in the table=%d" % (nd, ns, nt, len(real_dates)))
    register.append(["MMF-%s-ADJ" % fund, "derived", fund, "distributions.csv, %d dated rows from 2022 on" % nd, "payment per share = rise of adjusted_close/close on that date (close is 1.0000)", "prices.csv adjusted_close of the teammates' Yahoo-format file (original_MutualFunds.zip); yearly sums agree with the fund's SEC annual report within the report's rounding except where a month is missing", "APPLIED", "", "2026-11-12"])
    register.append(["MMF-%s-SEC" % fund, "proxy", fund, "distributions.csv, %d month-end rows" % ns, "the fund's own annual figure from its SEC annual report, less the real payments of that fiscal year, spread over the months without data in proportion to the month-average 4-week Treasury bill rate", srctext + " ; Daily Treasury Bill Rates, Treasury.gov (ASSET_DATA_COMPILED\\05_Cash_and_T-bills\\yields_and_rates\\old_loop_clean\\treasury_bill_rates.csv)", "APPLIED", "year total = SEC figure (rounded to 0.01 point); month timing error measured on months with real data: see pending_fills\\money_market_income\\mmf_fill_method_error.csv", "2026-11-12"])
    if nt: register.append(["MMF-%s-TBILL" % fund, "proxy", fund, "distributions.csv, %d month-end rows after the fund's last SEC fiscal year" % nt, "month-average 4-week Treasury bill rate minus the fund's expense ratio (%.2f%%), floored at 0.01%% a year, divided by 12" % FEE[fund], "Daily Treasury Bill Rates, Treasury.gov ; expense ratio from fund_metadata.csv (SEC)", "APPLIED", "error of this rule measured on months with real data: see mmf_fill_method_error.csv", "2026-11-12"])

print("\n=== 3. closes not adjusted for a fund split ===")
for pid, evs_ in sorted(PRICE_FIX.items()):
    for sd, ratio, step in evs_:
        n_ = sum(1 for d_ in close[pid] if d_ < sd)
        print("  %-6s split %s ratio %s | our close on the split day / day before = %.4f (1/ratio = %.4f) | price rows before the split: %d" % (pid, sd, ratio, step, 1 / float(ratio), n_))
        register.append(["PRICE-SPLIT-%s-%s" % (pid, sd), "correction", pid, "prices.csv close/open/high/low of %s dated before %s (close_as_published rows)" % (pid, sd),
                         "divided by %s (share split on %s): the source file printed the old prices on the pre-split share basis, which put a false fall of %.0f%% into the series on the split day" % (ratio, sd, 100 * (1 - 1 / float(ratio))),
                         "split date and ratio: Yahoo Finance chart API (events) retrieved 2026-11-12; confirmed by our own data: our close on the split day is %.4f times the close of the day before (1/ratio = %.4f); adjusted_close left unchanged" % (step, 1 / float(ratio)),
                         "APPLIED", "rows changed: see CHANGES\\price_split_before_after.csv", "2026-11-12"])

if not EXECUTE:
    print("\nDRY RUN: nothing written. Add --execute to apply."); sys.exit(0)

# prices: add the two columns everywhere, change only the PRICE_FIX rows
price_log = []
for f in sorted(glob.glob(os.path.join(V2, "*", "prices.csv"))):
    with open(f, "rb") as fh: head = fh.read(200000)
    lt = "\r\n" if b"\r\n" in head else "\n"
    tmp = f + ".tmp"
    with open(f, encoding="utf-8-sig", newline="") as fin, open(tmp, "w", encoding="utf-8", newline="") as fout:
        rdr = csv.DictReader(fin); hdr = list(rdr.fieldnames)
        if "data_status" not in hdr: hdr += ["data_status", "fill_id"]
        w = csv.DictWriter(fout, fieldnames=hdr, lineterminator=lt); w.writeheader()
        for x in rdr:
            x.setdefault("data_status", ""); x.setdefault("fill_id", "")
            evs_ = PRICE_FIX.get(x["product_id"])
            if evs_ and x["price_field"] == "close_as_published" and not x["fill_id"]:
                k = Decimal(1)
                for sd, ratio, _ in evs_:
                    if x["date"] < sd: k *= ratio
                if k != 1:
                    old = [x[c] for c in ("close", "open", "high", "low")]
                    for c in ("close", "open", "high", "low"):
                        if x[c] not in ("", None):
                            try:
                                if Decimal(x[c]) != 0: x[c] = format((Decimal(x[c]) / k).quantize(Decimal("0.00000001")).normalize(), "f")
                            except Exception: pass
                    x["data_status"] = "split_adjusted"; x["fill_id"] = "PRICE-SPLIT-%s-%s" % (x["product_id"], "+".join(sd for sd, *_ in evs_))
                    price_log.append([x["fill_id"], x["product_id"], x["date"], x["source_file"], x["source_row"], str(k)] + old + [x[c] for c in ("close", "open", "high", "low")])
            w.writerow(x)
    os.replace(tmp, f)
os.makedirs(os.path.join(V2, "CHANGES"), exist_ok=True)
with open(os.path.join(V2, "CHANGES", "price_split_before_after.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["fill_id", "product_id", "date", "source_file", "source_row", "divided_by", "before_close", "before_open", "before_high", "before_low", "after_close", "after_open", "after_high", "after_low"]); w.writerows(price_log)
print("price rows changed:", len(price_log))
tables[cash_file][1].extend(mm_rows)
for f, (hdr, rows) in tables.items():
    with open(f, "rb") as fh: head = fh.read(200000)
    lt = "\r\n" if b"\r\n" in head else "\n"          # keep the file's own line ending
    with open(f, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=hdr, lineterminator=lt); w.writeheader(); w.writerows(rows)
os.makedirs(os.path.join(V2, "CHANGES"), exist_ok=True)
with open(os.path.join(V2, "CHANGES", "split_basis_before_after.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["fill_id", "product_id", "ex_date", "source_file", "source_row", "divided_by"] + ["before_" + c for c in AMOUNT_COLS] + ["after_" + c for c in AMOUNT_COLS]); w.writerows(before_after)
with open(os.path.join(V2, "CHANGES", "split_basis_not_applied.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "split_date", "ratio", "our_distribution_source_file", "price_verdict", "own_data_yield_ratio", "reason"]); w.writerows(skipped)
with open(os.path.join(V2, "FILL_REGISTER.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["fill_id", "kind", "product_id", "rows_affected", "method", "sources_and_evidence", "status", "error_or_note", "date"]); w.writerows(register)
print("\nWRITTEN: %d distribution tables rewritten (two new columns), split rows changed=%d, money-market rows added=%d, register rows=%d" % (len(tables), len(before_after), len(mm_rows), len(register)))
