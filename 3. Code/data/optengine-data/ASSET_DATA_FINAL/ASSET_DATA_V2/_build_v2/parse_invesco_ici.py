"""Read Invesco's yearly 'ICI Primary' tax workbooks (one row per payment: Box 1a ordinary dividends, Box 1b qualified dividends).

Usage: python -I parse_invesco_ici.py <pending_fills/qdi_issuer_2026-11-12/invesco>
The sheet called 'Primary ICI Report' of every raw/*.xlsx is read. Columns are found by their printed header text
('Ticker', 'Ordinary Dividends (14+15+16)' / 'Dividends', 'Qualified Dividends* (18+19+20)' / 'Dividends*', 'Total Distribution Per Share').
Output: invesco_payments.csv (every payment row as printed, with the file's year) and invesco_by_fund_year.csv (sum Box 1b / sum Box 1a).
Rows flagged in the workbook as a correction/reclass/estimate are kept and counted separately (columns 4-6 of the primary layout).
"""
import sys, os, re, csv, glob, zipfile, collections, xml.etree.ElementTree as ET
D = sys.argv[1]; M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"; NS = {"m": M}
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
def colno(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0): n = n * 26 + ord(ch) - 64
    return n
def num(x):
    try: return float(x)
    except Exception: return None
allrows = []; agg = collections.defaultdict(lambda: [0.0, 0.0, 0]); notes = []
for f in sorted(glob.glob(os.path.join(D, "raw", "*.xlsx"))):
    year = int(re.search(r"(20\d\d)", os.path.basename(f).replace("2024-02-10-2025", "2024")).group(1))
    z = zipfile.ZipFile(f)
    ss = ["".join(t.text or "" for t in si.iter("{%s}t" % M)) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)]
    wb = ET.fromstring(z.read("xl/workbook.xml")); rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rid = {r.get("Id"): r.get("Target") for r in rels}
    target = None
    for s in wb.iter("{%s}sheet" % M):
        if s.get("name") == "Primary ICI Report": target = rid[s.get(R)]
    path = "xl/" + target.lstrip("/").replace("xl/", "") if target else None
    rows = []
    for r in ET.fromstring(z.read(path)).iter("{%s}row" % M):
        cells = {}
        for c in r.findall("m:c", NS):
            v = c.find("m:v", NS)
            if v is not None: cells[colno(c.get("r"))] = ss[int(v.text)] if c.get("t") == "s" else v.text
        rows.append(cells)
    hdr = None
    for c in rows:
        txt = {k: (v or "").strip().lower() for k, v in c.items()}
        if any(v.startswith("ticker") for v in txt.values()) and any(v.startswith("qualified dividends") or v == "dividends*" for v in txt.values()):
            hdr = txt; break
        # two-line headers (2021/2022 files): the words are split over two rows; fall back to the known positions below
    cT, cTot, cOrd, cQ = 3, 10, 17, 21
    if hdr:
        for k, v in hdr.items():
            if k > 30: continue      # the 2021/2022 files carry other tables (state columns etc.) further right; Box 1a/1b are columns 17 and 21
            if v.startswith("ticker"): cT = k
            if v.startswith("ordinary dividends"): cOrd = k
            if v.startswith("qualified dividends"): cQ = k
            if v.startswith("total distribution"): cTot = k
    else:
        notes.append("%s: header not on one row, fixed positions %s used" % (os.path.basename(f), (cT, cOrd, cQ)))
    n = 0
    for c in rows:
        tk = (c.get(cT) or "").strip()
        if re.fullmatch(r"[A-Z][A-Z0-9]{1,5}", tk) and num(c.get(cOrd)) is not None and num(c.get(cQ)) is not None:
            allrows.append([year, tk, c.get(1, ""), c.get(7, ""), c.get(8, ""), c.get(cTot, ""), c.get(cOrd, ""), c.get(cQ, ""), c.get(4, ""), c.get(5, ""), c.get(6, ""), os.path.basename(f)])
            a = agg[(tk, year)]; a[0] += num(c.get(cOrd)); a[1] += num(c.get(cQ)); a[2] += 1; n += 1
    print(os.path.basename(f), "year", year, "payment rows", n, "cols", (cT, cOrd, cQ))
with open(os.path.join(D, "invesco_payments.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["file_year", "ticker", "fund_name", "record_date", "ex_date", "total_per_share", "ordinary_box1a", "qualified_box1b", "flag_E", "flag_R", "flag_C_X", "file"]); w.writerows(allrows)
with open(os.path.join(D, "invesco_by_fund_year.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "year", "ordinary_sum", "qualified_sum", "n_rows", "qualified_share"])
    for (tk, y), a in sorted(agg.items()): w.writerow([tk, y, "%.6f" % a[0], "%.6f" % a[1], a[2], "%.6f" % (a[1] / a[0]) if a[0] else ""])
for n in notes: print("NOTE", n)
