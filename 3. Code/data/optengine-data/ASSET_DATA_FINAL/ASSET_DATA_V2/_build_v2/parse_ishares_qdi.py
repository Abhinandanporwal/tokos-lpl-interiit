"""Read the iShares 'QDI Summary' PDFs (one per calendar year, downloaded from ishares.com/us/library/tax) into one table.

Usage: python -I parse_ishares_qdi.py <pending_fills/qdi_issuer_2026-11-12/ishares>
Reads raw/<year>-*qdi-summary*.pdf, writes ishares_qdi_by_year.csv: ticker, year, qdi_percent, fund name as printed, source file.
The issuer's own definition (printed in each PDF): 'the percentage of calendar year dividends paid by iShares ETFs that represent QDI'.
Every number is read from the PDF text; nothing is typed in by hand.
"""
import sys, os, re, csv, glob, pypdf
D = sys.argv[1]
rows = []; bad = []
for f in sorted(glob.glob(os.path.join(D, "raw", "*qdi-summary*.pdf"))):
    year = int(re.match(r"(\d{4})", os.path.basename(f)).group(1))
    text = "\n".join((p.extract_text() or "") for p in pypdf.PdfReader(f).pages)
    n = 0
    for line in text.splitlines():
        line = line.replace("�", " ").replace("‐", "-")
        m = re.match(r"^\s*([A-Z][A-Z0-9]{1,5})\s+(.+?)\s+(\d{1,3}(?:\.\d+)?)\s*%\s*$", line)
        if m:
            rows.append([m.group(1), year, m.group(3), re.sub(r"\s+", " ", m.group(2)).strip(), os.path.basename(f)]); n += 1
        elif re.search(r"\d\s*%", line) and not re.search(r"(?i)percentage|QDI Summary|Box 1b", line):
            bad.append((year, line.strip()[:100]))
    print(year, "rows read:", n)
with open(os.path.join(D, "ishares_qdi_by_year.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "year", "qdi_percent", "fund_name_as_printed", "source_file"]); w.writerows(rows)
print("total rows", len(rows), "| lines with a % that were not read:", len(bad))
for b in bad[:25]: print("   not read:", b)
