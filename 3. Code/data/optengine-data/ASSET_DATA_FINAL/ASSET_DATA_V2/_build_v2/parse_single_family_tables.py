"""Read the qualified-dividend percentage of single funds from their SEC annual reports (N-CSR): VanEck SMH, BNY Mellon BKLC, Direxion QQQE.

Usage: python -I parse_single_family_tables.py <pending_fills/qdi_issuer_2026-11-12>
Each report prints a table (or one sentence) with the percentage of ordinary dividends of the tax year designated as qualified dividend income:
  VanEck   'Fund | Ordinary Income Amount Paid Per Share | Qualified Dividend Income for Individuals | ...' for 'the taxable year ended <date>'
  BNY      'Qualified Dividend Income (a) | Dividends-Received Deduction (a) | ...' rows, or 'reports X% of ordinary income dividends ... as qualified dividend income'
  Direxion 'Funds | DRD | QDI | QII | QSTG' rows for 'the year ended <date>'
The tax-year end date printed in the report is used as the window end (fiscal_year_end). Output singles_ncsr_designations.csv (same layout as the Fidelity file).
"""
import sys, os, re, csv, glob, html
D = sys.argv[1]
def text_of(f):
    t = open(f, "rb").read().decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t))
MONTHS = {m: i + 1 for i, m in enumerate("January February March April May June July August September October November December".split())}
def iso(s):
    m = re.search(r"([A-Z][a-z]+) (\d{1,2}), (\d{4})", s)
    return "%s-%02d-%02d" % (m.group(3), MONTHS[m.group(1)], int(m.group(2))) if m else None
rows = []
for f in sorted(glob.glob(os.path.join(D, "sec_ncsr", "raw", "*"))):
    b = os.path.basename(f); lab = b.split("_")[0]
    if lab not in ("VANECK", "BNYETF", "DIREX"): continue
    t = text_of(f)
    if lab == "VANECK":
        for hm in re.finditer(r"distributions paid during the taxable year ended ([A-Z][a-z]+ \d{1,2}, \d{4}):", t):
            seg = t[hm.end():hm.end() + 9000]
            m = re.search(r"(?<=[\d\-%?\*—–] )Semiconductor ETF\*? (?:[?—–] )?\$? ?(\d+\.\d+) (\d{1,3}(?:\.\d+)?|-|—|–) ?%?", seg)
            if m and m.group(2) not in ("-", "—", "–"): rows.append(["VANECK", iso(hm.group(1)), "VanEck Semiconductor ETF", "fiscal_year", m.group(2), "VanEck_table_QDI_percent", b])
            elif m: rows.append(["VANECK", iso(hm.group(1)), "VanEck Semiconductor ETF", "fiscal_year", "0", "VanEck_table_QDI_dash_means_none", b])
    if lab == "BNYETF":
        fye = None
        for hm in re.finditer(r"for its fiscal (?:year|period) ended ([A-Z][a-z]+ \d{1,2}, \d{4})", t): fye = iso(hm.group(1)); break
        qh = re.search(r"Qualified Dividend Income \(a\) Dividends- ?Received Deduction \(a\) Interest Related Dividends \(a\) Long Term Capital Gains", t)
        m = re.search(r"BNY Mellon US Large Cap Core Equity ETF (\d{1,3}(?:\.\d+)?)%", t[qh.end():qh.end() + 1500]) if qh else None
        if m and fye: rows.append(["BNYETF", fye, "BNY Mellon US Large Cap Core Equity ETF", "fiscal_year", m.group(1), "BNY_table_QDI_percent", b])
        else:
            s = re.search(r"reports (\d{1,3}(?:\.\d+)?)% of ordinary income dividends paid during the fiscal (?:year|period) ended ([A-Z][a-z]+ \d{1,2}, \d{4}) as qualified dividend income", t)
            if s and "Large Cap Core Equity ETF" in t and "Mid Cap" not in t: rows.append(["BNYETF", iso(s.group(2)), "BNY Mellon US Large Cap Core Equity ETF", "fiscal_year", s.group(1), "BNY_sentence_QDI_percent_single_fund_report", b])
    if lab == "DIREX":
        fye = re.match(r"[A-Z]+_(\d{4}-\d{2}-\d{2})_", b).group(1)      # the tax year ends on the fund's fiscal year end (October 31) in every report
        for hm in re.finditer(r"Funds DRD QDI QII QSTG", t):
            seg = t[hm.end():hm.end() + 6000]
            m = re.search(r"Direxion NASDAQ-100\W{0,4}\s*Equal Weighted Index Shares\W{0,3}(\d{1,3}(?:\.\d+)?)\s?%\W{0,3}(\d{1,3}(?:\.\d+)?)\s?%", seg)
            if m: rows.append(["DIREX", fye, "Direxion NASDAQ-100(R) Equal Weighted Index ETF", "fiscal_year", m.group(2), "Direxion_table_QDI_percent_second_column", b])
seen = set(); out = []
for r in rows:
    k = tuple(r[:5])
    if k in seen: continue
    seen.add(k); out.append(r)
with open(os.path.join(D, "singles_ncsr_designations.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["label", "fiscal_year_end", "fund", "period", "qdi_percent", "form", "source_file"]); w.writerows(out)
print("rows", len(out))
for r in sorted(out, key=lambda x: (x[2], x[1])): print("  ", r[2][:42], r[1], r[4])

