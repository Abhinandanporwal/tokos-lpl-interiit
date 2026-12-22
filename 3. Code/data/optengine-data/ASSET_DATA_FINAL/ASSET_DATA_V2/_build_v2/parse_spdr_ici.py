"""Read State Street's 'SPDR ICI Tax Summary - Primary Layout' workbook (the 2025 year-end tax characterisation, one row per payment).

Usage: python -I parse_spdr_ici.py <pending_fills/qdi_issuer_2026-11-12/spdr>
Columns used (numbers printed in the workbook header): 3 ticker, 7 record date, 8 ex-date, 10 total distribution per share,
14 income dividends, 17 ordinary dividends (Box 1a), 21 qualified dividends (Box 1b), 22 total capital gain, 26 nondividend distributions.
Output spdr_2025_payments.csv (every row as printed) and spdr_2025_by_fund.csv (sum Box 1b / sum Box 1a per ticker).
"""
import sys, os, re, csv, zipfile, collections, xml.etree.ElementTree as ET
D = sys.argv[1]; NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
z = zipfile.ZipFile(os.path.join(D, "raw", "SPDR_ICI_Tax_Summary_Primary.xlsx"))
ss = ["".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)]
sheet = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml", n))[0]
def col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0): n = n * 26 + ord(ch) - 64
    return n
rows = []
for r in ET.fromstring(z.read(sheet)).iter("{%s}row" % NS["m"]):
    cells = {}
    for c in r.findall("m:c", NS):
        v = c.find("m:v", NS)
        if v is not None: cells[col(c.get("r"))] = ss[int(v.text)] if c.get("t") == "s" else v.text
    rows.append(cells)
def num(x):
    try: return float(x)
    except Exception: return None
out = []
for c in rows:
    tk = (c.get(3) or "").strip()
    if re.fullmatch(r"[A-Z0-9]{2,6}", tk) and num(c.get(17)) is not None:
        out.append([tk, c.get(1, ""), c.get(7, ""), c.get(8, ""), c.get(10, ""), c.get(14, ""), c.get(17, ""), c.get(21, ""), c.get(22, ""), c.get(26, ""), c.get(4, ""), c.get(5, "")])
with open(os.path.join(D, "spdr_2025_payments.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "fund_name", "record_date_serial", "ex_date_serial", "total_dist_per_share", "income_dividends", "ordinary_dividends_box1a", "qualified_dividends_box1b", "total_capital_gain", "nondividend", "estimated_flag", "reclass_flag"]); w.writerows(out)
agg = collections.defaultdict(lambda: [0.0, 0.0, 0])
for o in out:
    a = agg[o[0]]; a[0] += num(o[6]) or 0; a[1] += num(o[7]) or 0; a[2] += 1
with open(os.path.join(D, "spdr_2025_by_fund.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "ordinary_box1a_sum", "qualified_box1b_sum", "n_payments", "qualified_share"])
    for k in sorted(agg):
        a = agg[k]; w.writerow([k, "%.6f" % a[0], "%.6f" % a[1], a[2], "%.6f" % (a[1] / a[0]) if a[0] else ""])
print("payment rows", len(out), "tickers", len(agg))
