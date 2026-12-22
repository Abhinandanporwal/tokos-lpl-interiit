"""Add the split events we hold to the splits tables (user decision 13 Nov 2026: 'if we have the split facts, include them').

  python -I add_split_events.py <ASSET_DATA_V2>            (dry run)
  python -I add_split_events.py <ASSET_DATA_V2> --write

Where the events come from
- Yahoo Finance chart data collected on 12 Nov 2026 (pending_fills/yahoo_2026-11-12/raw/<ticker>.json, events.splits), events dated 2016-11-10 or later,
  for products that have price rows and are not flagged excluded_product.
- Split events recorded in FILL_REGISTER.csv (the split corrections of 12 Nov) that Yahoo does not list are added from the register itself.
Every added row is labelled; nothing is merged with the two rows the tables already held (their cells are not touched).
  data_status = collected_yahoo_split_confirmed      the Yahoo event is confirmed by data we hold (basis in CHANGES/split_events_added.csv):
                   register        : a split correction of FILL_REGISTER.csv on the same date with the same ratio (evidence there)
                   (the shares-outstanding series of the iShares files was tried as a second check and dropped: it is itself split-adjusted and shows no jump)
                   issuer_workbook : NOBL, ProShares' own workbooks print exactly twice our split-adjusted amounts (README_V2 1f)
  data_status = collected_yahoo_split_not_confirmed  only Yahoo lists the event; no second evidence was checked
  data_status = from_register_split_correction       not in Yahoo's list; ratio and date from the register row (own-data evidence there)
Columns: ratio_from = old shares, ratio_to = new shares (2-for-1: 1 and 2), split_ratio_as_published = Yahoo's text (e.g. 2:1).
Prices in this data set are already split-adjusted; the rows are a record of the events, not something to apply again.
"""
import csv, os, sys, json, glob, datetime, re, collections, shutil
csv.field_size_limit(10 ** 9)
V2 = sys.argv[1]; WRITE = "--write" in sys.argv; WIN = "2016-11-10"
T = [("01", "01_Equities_and_indices"), ("02", "02_ETFs_and_mutual_funds"), ("03", "03_Bonds_and_nominal_Treasuries"), ("04", "04_TIPS"),
     ("05", "05_Cash_and_T-bills"), ("06", "06_Gold_and_commodities"), ("07", "07_Bitcoin_and_Ethereum"), ("08", "08_Real_estate_listed_REIT_or_fund")]
HDR = ["product_id", "date", "ratio_from", "ratio_to", "split_ratio_as_published", "source_file", "source_row"]
dom = {}; excl = set(); shares = collections.defaultdict(list)
for tb, folder in T:
    with open(os.path.join(V2, folder, "prices.csv"), encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            dom.setdefault(r["product_id"], folder)
            if r["data_status"] == "excluded_product": excl.add(r["product_id"])
            if r["shares_outstanding"]:
                try: shares[r["product_id"]].append((r["date"], float(r["shares_outstanding"])))
                except ValueError: pass
for v in shares.values(): v.sort()
# register events
reg_ev = {}
for r in csv.DictReader(open(os.path.join(V2, "FILL_REGISTER.csv"), encoding="utf-8-sig")):
    if r["fill_id"].startswith(("SPLIT-", "PRICE-SPLIT-")):
        m = re.search(r"divided by ([0-9.]+) \(share split on (\d{4}-\d{2}-\d{2})\)", r["method"])
        if not m: raise SystemExit("cannot read the register row " + r["fill_id"])
        reg_ev[(r["product_id"], m.group(2))] = (float(m.group(1)), r["fill_id"])
def D(s): return datetime.date.fromisoformat(s)
rows = []; ev_log = []; seen = set(); not_ours = []; skipped_excl = 0
raw = os.path.join(V2, "pending_fills", "yahoo_2026-11-12", "raw")
for f in sorted(glob.glob(os.path.join(raw, "*.json"))):
    t = os.path.basename(f)[:-5]
    try: sp = json.load(open(f, encoding="utf-8"))["chart"]["result"][0].get("events", {}).get("splits", {})
    except Exception: continue
    for key, v in sorted(sp.items()):
        d = datetime.datetime.utcfromtimestamp(int(v["date"])).date().isoformat()
        if d < WIN: continue
        if t not in dom: not_ours.append((t, d)); continue
        if t in excl: skipped_excl += 1; continue
        num, den = float(v["numerator"]), float(v["denominator"]); ratio = num / den
        basis = ""; detail = ""
        if (t, d) in reg_ev and abs(reg_ev[(t, d)][0] / ratio - 1) < 0.001:
            basis = "register"; detail = reg_ev[(t, d)][1]
        elif t == "NOBL" and d == "2026-05-28" and ratio == 2.0:
            basis = "issuer_workbook"; detail = "ProShares ICI workbooks print exactly twice our split-adjusted amounts (README_V2 section 1f, proshares_ici_nobl_rows.csv)"
        if not basis and t == "ONEQ" and d == "2021-04-08" and ratio == 10.0:
            basis = "fund_annual_report"; detail = "the fund's own annual report (N-CSR fiscal year ended 2021-11-30) states: On April 8, 2021, the fund underwent a 10-for-1 share split; its financial highlights restate the FY2020 distribution from 3.42 to .34 per share"
        status = "collected_yahoo_split_confirmed" if basis else "collected_yahoo_split_not_confirmed"
        fid = "YH-SPLITS-CONFIRMED" if basis else "YH-SPLITS-NOT-CONFIRMED"
        fmt = lambda x: ("%d" % x) if x == int(x) else ("%s" % x)
        rows.append((dom[t], [t, d, fmt(den), fmt(num), v.get("splitRatio", ""), "pending_fills\\yahoo_2026-11-12\\raw\\%s.json" % t, "events.splits key " + key, status, fid]))
        ev_log.append([dom[t], t, d, fmt(den), fmt(num), status, basis or "none", detail]); seen.add((t, d))
for (p, d), (divisor, fid0) in sorted(reg_ev.items()):
    if (p, d) in seen or p not in dom: continue
    if divisor >= 1: rf, rt = "1", ("%d" % divisor if divisor == int(divisor) else "%s" % divisor)
    else:
        inv = 1 / divisor; rf, rt = ("%d" % inv if abs(inv - round(inv)) < 1e-9 else "%s" % inv), "1"
    rows.append((dom[p], [p, d, rf, rt, "", "FILL_REGISTER.csv", fid0, "from_register_split_correction", "REG-SPLITS"]))
    ev_log.append([dom[p], p, d, rf, rt, "from_register_split_correction", "register_only", "not in Yahoo's event list; ratio from the register row " + fid0])
c = collections.Counter((r[1][7]) for r in rows); bydom = collections.Counter((r[0][:2], r[1][7]) for r in rows)
print("events to add:", len(rows), dict(c)); print("by table:", dict(sorted(bydom.items())))
print("confirmation basis:", dict(collections.Counter(e[6] for e in ev_log)))
print("Yahoo events of tickers that are not products of ours:", len(not_ours), "| events of excluded products skipped:", skipped_excl)
for chk in ("NOBL", "ONEQ", "VGT", "SCHP", "BIL"): print("  ", chk, [(e[2], e[3] + "->" + e[4], e[5], e[6]) for e in ev_log if e[1] == chk])
if WRITE:
    BK = os.path.join(V2, "CHANGES", "backup_before_split_events"); os.makedirs(BK, exist_ok=True)
    per = collections.defaultdict(list)
    for folder, r in rows: per[folder].append(r)
    for folder, new in sorted(per.items()):
        path = os.path.join(V2, folder, "splits.csv"); old = []
        if os.path.exists(path):
            with open(path, encoding="utf-8-sig", newline="") as fh:
                rd = csv.reader(fh); h = next(rd); old = list(rd)
            if h != HDR: raise SystemExit("unexpected header (already done?) in " + path)
            shutil.copy2(path, os.path.join(BK, folder + "__splits.csv"))
        with open(path, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n"); w.writerow(HDR + ["data_status", "fill_id"])
            for o in old: w.writerow(o + ["", ""])
            for r in sorted(new, key=lambda x: (x[0], x[1])): w.writerow(r)
        print("  wrote", folder, "splits.csv: kept", len(old), "added", len(new))
    with open(os.path.join(V2, "CHANGES", "split_events_added.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n"); w.writerow(["domain_folder", "product_id", "date", "ratio_from", "ratio_to", "data_status", "confirmation_basis", "confirmation_detail"]); w.writerows(sorted(ev_log))
    print("WRITTEN")
else:
    print("DRY RUN: nothing written")
