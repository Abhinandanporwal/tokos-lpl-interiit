"""Schwab U.S. REIT ETF (SCHH) own annual reports (Schwab Strategic Trust N-CSR, fiscal year ends in February): qualified dividends designated / ordinary income distributions.

Usage: python -I parse_schh_ncsr.py <pending_fills/qdi_issuer_2026-11-12>
Only reports whose text is SCHH's own (the name 'Schwab U.S. REIT ETF' appears 40+ times) are read.
  qualified  'the fund designate(s/d) $X of the dividend distributions as qualified dividends for the purposes of the maximum rate under section 1(h)(11)'
  ordinary   'Current fiscal year end distributions Ordinary income $Y' (older form) or 'ORDINARY INCOME ORDINARY INCOME $Y $Z' (newer form; the first amount is the current year)
share = X / Y for the fiscal year ended the printed February date. Reports of fiscal years 2019 and 2020 print only the Section 199A figure (no qualified designation): no row.
Output schh_ncsr_designations.csv in the layout of the other designation files (period fiscal_year, qdi_percent = 100 x share); apply_fidelity_designations.py turns it into calendar-year shares.
"""
import re, glob, html, sys, os, csv
PF = sys.argv[1]; raw = os.path.join(PF, "sec_ncsr", "raw")
def load(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).replace("�", "?")
rows = []; seen = set(); notes = []
for f in sorted(glob.glob(os.path.join(raw, "SCHWSTRAT_*-02-*"))):
    b = os.path.basename(f); fye = b.split("_")[1]
    if fye in seen: continue
    t = load(f)
    if t.count("Schwab U.S. REIT ETF") < 40: continue
    seen.add(fye)
    q = re.search(r"the fund designate[sd]? \$ ?([\d,]+) of the dividend distributions as qualified dividends", t)
    o = re.search(r"Current (?:fiscal year end|period) distributions Ordinary income \$ ?([\d,]+)", t) or re.search(r"ORDINARY INCOME ORDINARY INCOME \$ ?([\d,]+) \$ ?[\d,]+", t)
    if not q or not o: notes.append([fye, "no qualified-dividend designation printed" if not q else "ordinary income not found"]); continue
    qd, oi = int(q.group(1).replace(",", "")), int(o.group(1).replace(",", ""))
    if oi <= 0 or qd > oi: notes.append([fye, "figures inconsistent %d / %d" % (qd, oi)]); continue
    rows.append(["SCHWSTRAT", fye, "Schwab U.S. REIT ETF", "fiscal_year", "%.4f" % (100.0 * qd / oi), "Schwab_QDI_dollars_over_ordinary_income_dollars", b, qd, oi])
with open(os.path.join(PF, "schh_ncsr_designations.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["label", "fiscal_year_end", "fund", "period", "qdi_percent", "form", "source_file", "qdi_dollars", "ordinary_income_dollars"]); w.writerows(rows)
for r in rows: print(r[1], "QDI $%s / ordinary $%s = %s%%" % (r[7], r[8], r[4]))
print("no row:", notes)
