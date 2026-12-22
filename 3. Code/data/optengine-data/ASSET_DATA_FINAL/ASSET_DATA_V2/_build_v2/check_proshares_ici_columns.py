import sys, glob, os, zipfile, shutil, tempfile, csv
import openpyxl, xlrd
PF = sys.argv[1] + r"\pending_fills\qdi_issuer_2026-11-12"
def rows_of(path):
    if zipfile.is_zipfile(path):
        if not path.lower().endswith(".xlsx"): tmp = os.path.join(tempfile.gettempdir(), "ici_cols_copy.xlsx"); shutil.copyfile(path, tmp); path = tmp
        ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]; return [["" if c is None else c for c in r] for r in ws.iter_rows(values_only=True)]
    ws = xlrd.open_workbook(path).sheets()[0]; return [[ws.cell_value(r, c) for c in range(ws.ncols)] for r in range(ws.nrows)]
out = []
for f in sorted(glob.glob(PF + r"\proshares\raw\ici_primary_*")):
    rr = rows_of(f); hdr = next(i for i, r in enumerate(rr[:40]) if any(str(c).strip().lower().startswith("ticker") for c in r))
    def head(c): return " ".join(str(rr[k][c]).strip() for k in range(hdr - 2, hdr + 1) if c < len(rr[k]) and str(rr[k][c]).strip())
    o, q = head(16), head(20)
    ok = ("ordinary" in o.lower()) and ("qualified" in q.lower())
    out.append([os.path.basename(f), o[:120], q[:120], "OK" if ok else "CHECK"]); print(out[-1])
with open(PF + r"\proshares_ici_column_check.csv", "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["file", "header_text_at_column_17_(Box 1a)", "header_text_at_column_21_(Box 1b)", "check"]); w.writerows(out)
