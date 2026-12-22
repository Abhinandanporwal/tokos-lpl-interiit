"""Money-market fund income: build a monthly income series for SPAXX, SWVXX and VMFXX and measure the error of the fill method.

Usage: python -I mmf_income_fill.py <ASSET_DATA_V2> <treasury_bill_rates.csv (full history)> <out_dir>

Real data used, in this order of preference:
  1. dated payment rows already in distributions.csv (VMFXX only);
  2. the growth of adjusted_close / close in prices.csv (teammates' Yahoo-format files; carries the payments from 2022 on);
  3. FILL: the fund's own annual total return printed in its SEC annual report (N-CSR), spread over the months of that fiscal
     year in proportion to the month-average 4-week Treasury bill rate (Treasury.gov). The year total is real; only the
     month-by-month timing is a proxy.
The same method (3) is also run on months where real data exists, to measure its error.
SEC figures below were read from the report text on 2026-11-12 (files in pending_fills\sec_mmf_reports_2026-11-12\raw).
"""
import sys, os, csv, glob, collections, statistics, datetime
V2, BILLS, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
csv.field_size_limit(10**9)
def rd(p):
    with open(p, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh): yield r
def fl(x):
    try: return float(x)
    except Exception: return None

# fiscal-year totals, percent of a $1.00 share.  (fiscal year end month, {year of the end date: total return %})
SEC = {
    "SPAXX": (4, {2017: 0.12, 2018: 0.78, 2019: 1.79, 2020: 1.42, 2021: 0.01, 2022: 0.01, 2023: 2.72, 2024: 5.05, 2025: 4.57, 2026: 3.72},
              "Fidelity Government Money Market Fund (retail class), 'Total Return', N-CSR filed 2017-06-27, 2022-06-21, 2026-06-22"),
    "SWVXX": (12, {2016: 0.25, 2017: 0.81, 2018: 1.79, 2019: 2.07, 2020: 0.44, 2021: 0.04, 2022: 1.54, 2023: 5.03, 2024: 5.12, 2025: 4.14},
              "Schwab Value Advantage Money Fund, Investor Shares, 'Total return', N-CSR filed 2018-03-02, 2022-03-03, 2026-03-03"),
    # VMFXX: 'Dividends from Net Investment Income' per $1.00 share x 100 (sec_annual_filings highlights table, fiscal year to 31 Aug)
    "VMFXX": (8, {2017: 0.60, 2018: 1.40, 2019: 2.20, 2020: 1.00, 2021: 0.02, 2022: 0.48, 2023: 4.27, 2024: 5.29, 2025: 4.40, 2026: 3.71},
              "Vanguard Federal Money Market Fund, 'Dividends from Net Investment Income' per share, N-CSR (sec_annual_filings table)"),
}
FEE = {"SPAXX": 0.42, "SWVXX": 0.34, "VMFXX": 0.11}     # expense ratio %, fund_metadata.csv (SEC); used only by the fallback proxy

# month-average 4-week bill rate (coupon equivalent, % a year)
bm = collections.defaultdict(list)
for r in rd(BILLS):
    v = fl(r["bill_4wk_coupon_equiv_pct"])
    if v is not None: bm[r["date"][:7]].append(v)
BILL = {m: statistics.mean(v) for m, v in bm.items()}

def months(end_year, end_month):
    y, m = end_year, end_month; out = []
    for _ in range(12):
        out.append("%04d-%02d" % (y, m)); m -= 1
        if m == 0: y, m = y - 1, 12
    return out[::-1]
def method3(fund, lag=0):
    """SEC fiscal-year total spread by T-bill weights -> {month: income % of NAV}"""
    endm, tot, _ = SEC[fund]; out = {}
    for fy, R in tot.items():
        ms = months(fy, endm)
        def w(m):
            y, mo = int(m[:4]), int(m[5:]) - lag
            if mo <= 0: y, mo = y - 1, mo + 12
            return max(BILL.get("%04d-%02d" % (y, mo), 0.0), 0.005)
        ws = [w(m) for m in ms]; s = sum(ws)
        for m, x in zip(ms, ws): out[m] = R * x / s
    return out
def fallback(fund):
    """no SEC figure: (T-bill rate - fund fee), floored at 0.01% a year, /12"""
    return {m: max(BILL[m] - FEE[fund], 0.01) / 12 for m in BILL}

# real data
cl = collections.defaultdict(dict); adj = collections.defaultdict(dict)
for r in rd(os.path.join(V2, "05_Cash_and_T-bills", "prices.csv")):
    if r["product_id"] in SEC and r["price_field"] == "close_as_published":
        c, a = fl(r["close"]), fl(r["adjusted_close"])
        if c and a: cl[r["product_id"]][r["date"]] = c; adj[r["product_id"]][r["date"]] = a
pay = collections.defaultdict(dict)
for f in glob.glob(os.path.join(V2, "*", "distributions.csv")):
    for r in rd(f):
        if r["product_id"] in SEC and r["ex_date"] and not (r.get("fill_id") or ""):
            t = fl(r["total_per_share"])
            if t is not None and "Digrin" in r["source_file"]: pay[r["product_id"]][r["ex_date"]] = t
real_adj = {}; stepdays = collections.Counter()
for f in SEC:
    ds = sorted(adj[f]); mo = collections.defaultdict(float)
    for i in range(1, len(ds)):
        g = (adj[f][ds[i]] / cl[f][ds[i]]) / (adj[f][ds[i - 1]] / cl[f][ds[i - 1]]) - 1
        if g > 1e-6:
            # a step on the first days of a month is the payment for the month before
            d = datetime.date.fromisoformat(ds[i]); stepdays[d.day] += 1
            m = ds[i][:7] if d.day > 10 else (d.replace(day=1) - datetime.timedelta(days=1)).strftime("%Y-%m")
            mo[m] += g * 100
    real_adj[f] = dict(mo)
print("day-of-month of the adjusted-close steps:", sorted(stepdays.items()))
real_pay = {f: {} for f in SEC}
for d, v in pay["VMFXX"].items(): real_pay["VMFXX"][d[:7]] = real_pay["VMFXX"].get(d[:7], 0) + v * 100

def err(a, b, ms):
    d = [a[m] - b[m] for m in ms if m in a and m in b]
    return (len(d), statistics.mean(abs(x) for x in d), max(abs(x) for x in d), statistics.mean(d)) if d else (0, 0, 0, 0)
rep = []
print("\n=== error of the fill method on months where real data exists (income in % of NAV per MONTH; 0.01 = 1 basis point) ===")
for f in SEC:
    for lag in (0, 1):
        m3 = method3(f, lag); fb = fallback(f)
        for label, real in (("payment rows", real_pay[f]), ("adjusted close", real_adj[f])):
            ms = sorted(set(real) & set(m3))
            # full months only: 2022-01 is the first reliable adjusted-close month
            if label == "adjusted close": ms = [m for m in ms if m >= "2022-03" and m <= "2026-09"]
            if not ms: continue
            n, mae, mx, bias = err(m3, real, ms); n2, mae2, mx2, bias2 = err(fb, real, ms)
            avg = statistics.mean(real[m] for m in ms)
            print("  %s lag=%d vs %-14s months=%2d avg real monthly income=%.3f | SEC total + T-bill timing: mean abs err=%.4f max=%.4f bias=%+.4f | T-bill minus fee: mean abs err=%.4f max=%.4f bias=%+.4f" % (f, lag, label, n, avg, mae, mx, bias, mae2, mx2, bias2))
            rep.append([f, lag, label, n, round(avg, 4), round(mae, 4), round(mx, 4), round(bias, 4), round(mae2, 4), round(mx2, 4), round(bias2, 4)])
print("\n=== yearly totals: real vs SEC vs fallback (percent) ===")
for f in SEC:
    endm, tot, _ = SEC[f]; fb = fallback(f)
    for fy in sorted(tot):
        ms = months(fy, endm)
        ra = sum(real_adj[f].get(m, 0) for m in ms) if all(m >= "2022-01" for m in ms) and all(m <= "2026-10" for m in ms) else None
        rp = sum(real_pay[f][m] for m in ms) if all(m in real_pay[f] for m in ms) else None
        print("  %s fiscal year to %04d-%02d: SEC %.2f | adjusted-close sum %s | payment-row sum %s | T-bill minus fee %.2f | T-bill %.2f" % (f, fy, endm, tot[fy], "%.2f" % ra if ra is not None else "  - ", "%.2f" % rp if rp is not None else "  - ", sum(fb.get(m, 0) for m in ms), sum(BILL.get(m, 0) for m in ms) / 12))
with open(os.path.join(OUT, "mmf_fill_method_error.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["fund", "tbill_lag_months", "real_data_used", "months", "avg_real_monthly_income_pct", "method3_mean_abs_err", "method3_max_abs_err", "method3_bias", "fallback_mean_abs_err", "fallback_max_abs_err", "fallback_bias"]); w.writerows(rep)

# candidate monthly series (window months 2016-11 .. 2026-10), best available basis per month
rows = []
for f in SEC:
    m3 = method3(f, 0)
    y, m = 2016, 11
    while (y, m) <= (2026, 10):
        k = "%04d-%02d" % (y, m)
        if k in real_pay[f]: rows.append([f, k, "%.5f" % (real_pay[f][k] / 100), "sourced_payment_row", "distributions.csv (Digrin file)"])
        elif k >= "2022-02" and k in real_adj[f]: rows.append([f, k, "%.5f" % (real_adj[f][k] / 100), "derived_from_adjusted_close", "prices.csv adjusted_close / close (teammates' Yahoo-format file)"])
        elif k in m3: rows.append([f, k, "%.5f" % (m3[k] / 100), "proxy_sec_annual_total_tbill_timing", SEC[f][2] + " ; Daily Treasury Bill Rates (Treasury.gov) 4-week coupon equivalent"])
        else: rows.append([f, k, "", "no_data", ""])
        m += 1
        if m == 13: y, m = y + 1, 1
with open(os.path.join(OUT, "mmf_monthly_income_candidate.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "month", "income_per_share_usd", "basis", "source"]); w.writerows(rows)
c = collections.Counter((r[0], r[3]) for r in rows)
print("\n=== candidate series: months by basis ===")
for k, v in sorted(c.items()): print("  ", k, v)
