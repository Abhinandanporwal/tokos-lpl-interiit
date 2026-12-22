"""Read T. Rowe Price's own yearly 'Tax Information T. Rowe Price Funds' PDFs (public, troweprice.com) for the qualified dividend income percentage of PRDSX and RPMGX.

Usage: python -I parse_trowe_qdi.py <pending_fills/qdi_issuer_2026-11-12>
Input trowe/raw/TROWE_<year>.pdf (2018-2025; fetched with an honest client name, see FETCH_LOG.csv; the 2025 file's address follows the pattern of the 2019-2024 files).
The table 'QUALIFIED DIVIDEND INCOME PERCENTAGE' is defined by T. Rowe as 'the percentage of ordinary income dividends paid by T. Rowe Price funds that may qualify for taxation
at the reduced capital gains rate', i.e. the same quantity as our share. Rows are matched by fund name ('Mid-Cap Growth' = RPMGX; 'QM U.S. Small-Cap Growth Equity' and, from 2023,
'Integrated U.S. Small-Cap Growth Equity' = PRDSX, same fund renamed; 'Mid-Cap Growth Portfolio' is the variable-annuity portfolio and is NOT used).
A number is written. A DASH ( - or an en/em dash that the PDF text shows as '?' or another odd character) is written as 0: T. Rowe prints the dash for funds that certainly pay ordinary income with no part qualifying (its bond and money-market funds: Cash Reserves, Corporate Income, GNMA in the 2021 table), and prints N/A for funds that paid no ordinary dividend that year (Blue Chip Growth, Health Sciences, Tax-Efficient Equity). N/A writes nothing.
Output other/trowe_qdi_shares.csv (product_id, year, share, definition, source) and trowe_qdi_rows_seen.csv (every row matched, including dashes).
"""
import sys, os, re, csv, glob, pypdf
PF = sys.argv[1]; D = os.path.join(PF, "trowe", "raw")
NAMES = {"RPMGX": ["Mid-Cap Growth"], "PRDSX": ["QM U.S. Small-Cap Growth Equity", "QM U.S Small-Cap Growth Equity", "Integrated U.S. Small-Cap Growth Equity"]}
out = []; seen = []
for f in sorted(glob.glob(os.path.join(D, "TROWE_*.pdf"))):
    y = int(os.path.basename(f)[6:10]); r = pypdf.PdfReader(f)
    for i, p in enumerate(r.pages):
        t = p.extract_text() or ""
        if not re.search(r"QUALIFIED DIVIDEND INCOME", t): continue
        for line in (l.strip() for l in t.splitlines()):
            for prod, names in NAMES.items():
                for n in names:
                    m = re.fullmatch(re.escape(n) + r"\s+(N/A|\d{1,3}(?:\.\d+)?%?|[^\w\s/.%])", line)
                    if m:
                        v = m.group(1); seen.append([prod, y, i + 1, line, v])
                        if v != "N/A":
                            isdash = not re.fullmatch(r"\d{1,3}(?:\.\d+)?%?", v)
                            if not isdash and not (0 <= float(v.rstrip("%")) <= 100): continue
                            if isdash: v = "0"
                            out.append([prod, y, "%.4f" % (float(v.rstrip("%")) / 100), "issuer year-end tax table (T. Rowe Price 'Tax Information', Qualified Dividend Income Percentage): percentage of ordinary income dividends that may qualify, tax year %d%s" % (y, " (printed as a dash = none qualifying)" if isdash else ""), "TROWE_%d.pdf page %d, row '%s' (trowe_qdi_rows_seen.csv)" % (y, i + 1, line)])
uniq = {}
for r in out: uniq[(r[0], r[1])] = r
os.makedirs(os.path.join(PF, "other"), exist_ok=True)
with open(os.path.join(PF, "other", "trowe_qdi_shares.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year", "share", "definition", "source"]); w.writerows(sorted(uniq.values()))
with open(os.path.join(PF, "trowe_qdi_rows_seen.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year", "pdf_page", "row_text", "value"]); w.writerows(seen)
for r in seen: print(r)
print("written:", [(r[0], r[1], r[2]) for r in sorted(uniq.values())])

