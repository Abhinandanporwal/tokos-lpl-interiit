"""Collect Yahoo Finance chart data (daily close, dividends, splits, capital gains) for every product of the inventory.

Usage:  python -I fetch_yahoo.py <inventory.csv> <out_dir>
Writes one raw JSON per ticker into <out_dir>\raw and a log <out_dir>\FETCH_LOG.csv (ticker, url, status, bytes, sha256, time).
Nothing is merged into the data tables here: the raw files are a candidate source that must be verified first.
Source: https://query1.finance.yahoo.com/v8/finance/chart/<ticker>  (allowed by the user on 2026-11-12, to be verified before use).
No personal details are sent: the request carries a generic browser User-Agent only.
"""
import sys, os, csv, time, hashlib, datetime, urllib.request, urllib.error

INV, OUT = sys.argv[1], sys.argv[2]
RAW = os.path.join(OUT, "raw")
os.makedirs(RAW, exist_ok=True)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
P1 = 1477958400            # 2016-11-01 00:00 UTC (a few days before the window start, for the previous close)
P1_LONG = 1262304000       # 2010-01-01, for series whose first available date we want to see
P2 = int(time.time())
SKIP = {"BTCUSDT", "ETHUSDT", "GOLD_PRICE", "IVV_2"}      # not Yahoo tickers (exchange pairs, a metal price, a duplicate id)
MAP = {"BTC": "BTC-USD", "ETH": "ETH-USD", "USDT": "USDT-USD"}

with open(INV, encoding="utf-8-sig", newline="") as fh:
    ids = [r["product_id"] for r in csv.DictReader(fh)]
jobs = [(p, MAP.get(p, p)) for p in ids if p not in SKIP]
logp = os.path.join(OUT, "FETCH_LOG.csv")
new = not os.path.exists(logp)
logf = open(logp, "a", encoding="utf-8", newline="")
w = csv.writer(logf)
if new: w.writerow(["product_id", "yahoo_ticker", "url", "status", "bytes", "sha256", "retrieved_utc"])
ok = bad = 0
for pid, sym in jobs:
    dest = os.path.join(RAW, pid + ".json")
    if os.path.exists(dest) and os.path.getsize(dest) > 500:
        continue
    p1 = P1_LONG if sym.endswith("-USD") else P1
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?period1=%d&period2=%d&interval=1d&events=div%%2Csplits%%2CcapitalGains" % (sym, p1, P2)
    status, body = "", b""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url if attempt < 2 else url.replace("query1", "query2"), headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                body = r.read()
            status = "ok"; break
        except urllib.error.HTTPError as e:
            status = "HTTP %s" % e.code
            try: body = e.read()
            except Exception: body = b""
            if e.code == 404: break
            time.sleep(8 * (attempt + 1))
        except Exception as e:
            status = type(e).__name__; time.sleep(8 * (attempt + 1))
    if body:
        with open(dest, "wb") as fh: fh.write(body)
    if status == "ok": ok += 1
    else: bad += 1
    w.writerow([pid, sym, url.replace("period2=%d" % P2, "period2=<now>"), status, len(body), hashlib.sha256(body).hexdigest() if body else "", datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")])
    logf.flush()
    time.sleep(1.1)
logf.close()
print("done: ok=%d not ok=%d of %d jobs" % (ok, bad, len(jobs)))
