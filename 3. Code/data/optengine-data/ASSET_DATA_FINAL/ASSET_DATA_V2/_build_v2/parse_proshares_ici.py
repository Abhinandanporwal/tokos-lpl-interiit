"""Read ProShares' yearly 'ICI Primary' tax workbooks (proshares.com > Resources > Tax & Filing Documents > Tax Supplements) for NOBL.

Usage: python -I parse_proshares_ici.py <pending_fills/qdi_issuer_2026-11-12>        (works with -I; checked 13 Nov)
Input proshares/raw/ici_primary_<year>.xls[x] (fetched with an honest client name, FETCH_LOG.csv). A file named .xls can be a real old-format workbook or an xlsx container; both are read.
The standard ICI primary layout has one row per payment with column 3 = ticker, 17 = Ordinary Dividends (Box 1a), 21 = Qualified Dividends (Box 1b); the header text is searched first,
those positions are the fallback. share = sum of Box 1b / sum of Box 1a over the year's NOBL rows (Box 1b is part of Box 1a).
Output other/proshares_ici_shares.csv (product_id, year, share, definition, source) and proshares_ici_nobl_rows.csv (every NOBL row as printed).
"""
import sys, os, re, csv, glob, zipfile, datetime
PF = sys.argv[1]; D = os.path.join(PF, "proshares", "raw"); TICK = "NOBL"
def sheets(path):
    if zipfile.is_zipfile(path):
        import openpyxl, shutil, tempfile
        if not path.lower().endswith((".xlsx", ".xlsm")):      # an xlsx container named .xls: openpyxl refuses by extension, so read a copy under the right name
            tmp = os.path.join(tempfile.gettempdir(), "ici_copy_%s.xlsx" % os.path.basename(path).replace(".", "_")); shutil.copyfile(path, tmp); path = tmp
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets: yield ws.title, ([("" if c is None else c) for c in row] for row in ws.iter_rows(values_only=True))
    else:
        import xlrd
        wb = xlrd.open_workbook(path)
        for ws in wb.sheets(): yield ws.name, ([ws.cell_value(r, c) for c in range(ws.ncols)] for r in range(ws.nrows))
def num(x):
    try: return float(x)
    except Exception: return None
rows_out = []; res = {}
for f in sorted(glob.glob(os.path.join(D, "ici_primary_*"))):
    y = int(re.search(r"(\d{4})", os.path.basename(f)).group(1)); n = 0
    for name, it in sheets(f):
        rows = list(it); cT, cO, cQ = 2, 16, 20          # 0-based fallback positions of columns 3, 17, 21
        for r in rows[:40]:
            txt = [str(c).strip().lower() for c in r]
            if any(t.startswith("ticker") for t in txt):
                for i, t in enumerate(txt):
                    if t.startswith("ticker"): cT = i
                    if t.startswith("ordinary dividends") and "(14" in t: cO = i
                    if t.startswith("qualified dividends") and "(18" in t: cQ = i
                break
        for r in rows:
            if len(r) > max(cT, cO, cQ) and str(r[cT]).strip().upper() == TICK and num(r[cO]) is not None and num(r[cQ]) is not None:
                rows_out.append([y, name, r[1] if len(r) > 1 else "", str(r[cT]).strip(), r[7] if len(r) > 7 else "", num(r[cO]), num(r[cQ]), os.path.basename(f)]); n += 1
                a = res.setdefault(y, [0.0, 0.0, 0, os.path.basename(f)]); a[0] += num(r[cO]); a[1] += num(r[cQ]); a[2] += 1
    print(y, os.path.basename(f), "NOBL rows:", n)
os.makedirs(os.path.join(PF, "other"), exist_ok=True)
with open(os.path.join(PF, "proshares_ici_nobl_rows.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["file_year", "sheet", "fund_name", "ticker", "ex_or_record_date_cell", "ordinary_box1a", "qualified_box1b", "file"]); w.writerows(rows_out)
with open(os.path.join(PF, "other", "proshares_ici_shares.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year", "share", "definition", "source"])
    for y, a in sorted(res.items()):
        if a[0] > 0 and 0 <= a[1] / a[0] <= 1: w.writerow([TICK, y, "%.4f" % (a[1] / a[0]), "issuer year-end tax table (ProShares ICI Primary workbook): Box 1b qualified dividends / Box 1a ordinary dividends over the year's %d payment rows (Box 1b is part of Box 1a)" % a[2], "%s (proshares_ici_nobl_rows.csv): Box 1a %.6f, Box 1b %.6f" % (a[3], a[0], a[1])])
for y, a in sorted(res.items()): print(y, "rows", a[2], "Box1a %.6f Box1b %.6f share %.4f" % (a[0], a[1], a[1] / a[0] if a[0] else -1))
