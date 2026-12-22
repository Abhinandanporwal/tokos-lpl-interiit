"""Liquidity tiers and a high-low spread estimate per product, from our own price tables (ASSET_DATA_V2). TEST of idea 3 in ideas.md; nothing here is a quoted spread.

Usage: python -I liquidity_and_spread_test.py <ASSET_DATA_V2> <COSTS_V2>
Inputs: every prices.csv of the domains 01-08, rows with price_field = close_as_published (exchange prices: close, high, low, volume), the LAST 252 trading days available per product.
Per product:
  adv_usd_median  median of close x volume over those days (average daily dollar volume; a share-volume x price product, not a NAV)
  cs_spread_pct   Corwin-Schultz (2012) high-low estimate of the proportional bid-ask spread, in percent: for two consecutive days
                  beta = ln(H1/L1)^2 + ln(H2/L2)^2 ; gamma = ln(max(H1,H2)/min(L1,L2))^2 ; alpha = (sqrt(2 beta) - sqrt(beta))/(3 - 2 sqrt 2) - sqrt(gamma/(3 - 2 sqrt 2)) ;
                  S = 2 (e^alpha - 1) / (1 + e^alpha). Negative daily values are set to 0 (the authors' convention); the product's figure is the mean of the daily values.
                  Pairs are skipped when the two days are more than 5 calendar days apart, when a price is not positive, or when the close jumps more than 40% (a split or a data break).
  share_zero_days share of daily estimates that were set to 0 (a high value means the estimator cannot resolve the spread: the true spread is smaller than its noise)
Method limits (printed in the output): the estimator was built for stocks; it is noisy for very liquid ETFs, can overstate when volatility is high, and is meaningless for funds that do not trade on an exchange (mutual funds: no spread at all, these are skipped).
Sanity checks printed: (a) Spearman correlation between log ADV and the estimate over products (expected negative); (b) the median estimate by ADV band (expected falling).
Output: <COSTS_V2>/liquidity_spread_estimates.csv
"""
import sys, os, csv, math, datetime, statistics, collections
V2, OUT = sys.argv[1], sys.argv[2]; csv.field_size_limit(10 ** 9)
DOMAINS = {"01": "01_Equities_and_indices", "02": "02_ETFs_and_mutual_funds", "03": "03_Bonds_and_nominal_Treasuries", "04": "04_TIPS", "05": "05_Cash_and_T-bills", "06": "06_Gold_and_commodities", "07": "07_Bitcoin_and_Ethereum", "08": "08_Real_estate_listed_REIT_or_fund"}
K = 3 - 2 * math.sqrt(2)
def cs_pair(h1, l1, h2, l2):
    beta = math.log(h1 / l1) ** 2 + math.log(h2 / l2) ** 2
    gamma = math.log(max(h1, h2) / min(l1, l2)) ** 2
    alpha = (math.sqrt(2 * beta) - math.sqrt(beta)) / K - math.sqrt(gamma / K)
    return 2 * (math.exp(alpha) - 1) / (1 + math.exp(alpha))
def fl(x):
    try: return float(x)
    except Exception: return None
rows_out = []
for dom, folder in DOMAINS.items():
    f = os.path.join(V2, folder, "prices.csv")
    if not os.path.exists(f): continue
    by = collections.defaultdict(list)
    for r in csv.DictReader(open(f, encoding="utf-8-sig")):
        if r["price_field"] != "close_as_published": continue
        c, h, l, v = fl(r["close"]), fl(r["high"]), fl(r["low"]), fl(r["volume"])
        if c is None or h is None or l is None or v is None: continue
        by[r["product_id"]].append((r["date"], c, h, l, v))
    for p, lst in by.items():
        lst = sorted(set(lst))[-252:]
        if len(lst) < 60: rows_out.append([p, dom, len(lst), "", "", "", "", "too few days with volume and high/low"]); continue
        adv = statistics.median(c * v for _, c, h, l, v in lst if v > 0) if any(v > 0 for *_, v in lst) else 0.0
        est = []; skipped = 0
        for a, b in zip(lst, lst[1:]):
            try:
                d1 = datetime.date.fromisoformat(a[0]); d2 = datetime.date.fromisoformat(b[0])
                if (d2 - d1).days > 5 or min(a[2], a[3], b[2], b[3]) <= 0 or a[3] > a[2] or b[3] > b[2] or abs(math.log(b[1] / a[1])) > 0.4: skipped += 1; continue
                est.append(max(cs_pair(a[2], a[3], b[2], b[3]), 0.0))
            except Exception: skipped += 1
        if len(est) < 40: rows_out.append([p, dom, len(lst), "%.0f" % adv, "", "", "", "too few usable day pairs"]); continue
        zero = sum(1 for e in est if e == 0.0) / len(est)
        rows_out.append([p, dom, len(lst), "%.0f" % adv, "%.4f" % (100 * statistics.mean(est)), "%.3f" % zero, len(est), ""])
HDR = ["product_id", "domain", "days_used", "adv_usd_median", "cs_spread_pct", "share_zero_days", "day_pairs_used", "note"]
os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, "liquidity_spread_estimates.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(HDR); w.writerows(sorted(rows_out, key=lambda r: (r[1], r[0])))
ok = [r for r in rows_out if r[4] != "" and float(r[3]) > 0]
print("products with an estimate:", len(ok), "of", len(rows_out), "| by domain:", dict(collections.Counter(r[1] for r in ok)))
def rank(xs):
    o = sorted(range(len(xs)), key=lambda i: xs[i]); rk = [0.0] * len(xs)
    for k_, i in enumerate(o): rk[i] = k_
    return rk
x = [math.log(float(r[3])) for r in ok]; y = [float(r[4]) for r in ok]
rx, ry = rank(x), rank(y); n = len(x); mx, my = sum(rx) / n, sum(ry) / n
rho = sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
print("sanity (a): Spearman correlation of log ADV with the spread estimate = %.2f (expected clearly negative)" % rho)
bands = [(1e9, 1e18, ">= $1bn"), (1e8, 1e9, "$100m-1bn"), (1e7, 1e8, "$10m-100m"), (1e6, 1e7, "$1m-10m"), (0, 1e6, "< $1m")]
print("sanity (b): median estimate (percent) and share of zero days by ADV band, all domains:")
for lo, hi, name in bands:
    sel = [r for r in ok if lo <= float(r[3]) < hi]
    if sel: print("   %-10s products %3d | median spread %.3f%% | median share of zero days %.2f" % (name, len(sel), statistics.median(float(r[4]) for r in sel), statistics.median(float(r[5]) for r in sel)))
for dom in ("01", "02", "08", "06", "07", "03"):
    sel = [r for r in ok if r[1] == dom]
    if sel: print("   domain %s: products %3d | median spread %.3f%% | median ADV $%.0f" % (dom, len(sel), statistics.median(float(r[4]) for r in sel), statistics.median(float(r[3]) for r in sel)))
for t in ("SPY", "IVV", "VOO", "QQQ", "VTI", "AAPL", "MSFT", "TLT", "GLD", "IBIT", "BTC", "FREL", "SCHH", "RWR", "ICF"):
    for r in rows_out:
        if r[0] == t and r[4] != "": print("   %s: ADV $%s | estimate %s%% | zero days %s" % (t, r[3], r[4], r[5]))
