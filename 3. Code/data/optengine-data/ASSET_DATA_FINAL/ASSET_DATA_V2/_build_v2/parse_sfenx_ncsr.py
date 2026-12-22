"""Schwab Fundamental Emerging Markets (Large Company) Index Fund (SFENX) own annual reports (Schwab Capital Trust N-CSR, fiscal year ends 31 October).

Usage: python -I parse_sfenx_ncsr.py <pending_fills/qdi_issuer_2026-11-12>
In the 'Schwab Fundamental Index Funds' report the fund appears in three lists, each as '<fund name> <amount> ...':
  foreign tax credit      'FOREIGN TAX CREDIT FOREIGN SOURCE INCOME ... <fund> $A $B'            -> A
  qualified dividends     'designate the following amounts of the dividend distributions as qualified dividends ... <fund> $Q'
  ordinary income         'tax basis components of distributions paid ... ORDINARY INCOME LONG-TERM CAPITAL GAINS ... <fund> $O ...' (first amount = current fiscal year)
Qualified amounts and Box 1a are stated gross of the foreign tax passed through while the tax-basis ordinary income is net of it, so share = Q / (O + A), as for SWISX.
A fiscal year is written only when all three amounts are found and the share is at most 1. Output sfenx_ncsr_designations.csv (layout of the other designation files).
"""
import re, glob, html, sys, os, csv
PF = sys.argv[1]; raw = os.path.join(PF, "sec_ncsr", "raw")
def load(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).replace("�", "?")
NAME = r"Schwab Fundamental Emerging Markets (?:Large Company|Equity) Index Fund"
AMT = r"\$? ?([\d,]{5,})"
rows = []; notes = []; seen = set()
for f in sorted(glob.glob(os.path.join(raw, "SCHWCAP_*-10-31_*"))):
    b = os.path.basename(f); fye = b.split("_")[1]
    if fye in seen: continue
    t = load(f)
    i = t.find("Schwab Fundamental Index Funds Other Federal Tax Information (unaudited)")
    if i < 0: continue
    seen.add(fye); blk = t[i:i + 6000]
    a = re.search(r"FOREIGN TAX CREDIT FOREIGN SOURCE INCOME.{0,900}?" + NAME + r" " + AMT + r" \$? ?[\d,]{5,}", blk)
    q = re.search(r"as qualified dividends for the purposes? of the maximum rate under (?:section )?1\(h\)(?:\(ii\)|\(11\)) of the Internal Revenue Code\..{0,900}?" + NAME + r" " + AMT, blk)
    j = t.find("tax basis components of distributions paid", i - 120000)
    o = None
    for m in re.finditer(r"tax basis components of distributions paid", t):
        seg = t[m.start():m.start() + 1100]
        if "Fundamental Emerging Markets" in seg:
            o = re.search(NAME + r" " + AMT, seg); break
    if not (a and q and o): notes.append([fye, "amounts missing: ftc %s qdi %s ordinary %s" % (bool(a), bool(q), bool(o))]); continue
    A, Q, O = (int(x.group(1).replace(",", "")) for x in (a, q, o))
    share = Q / (O + A)
    if share > 1.0001: notes.append([fye, "share above 1: %d / %d" % (Q, O + A)]); continue
    rows.append(["SCHWCAP", fye, "Schwab Fundamental Emerging Markets Large Company Index Fund", "fiscal_year", "%.4f" % (100 * share), "Schwab_QDI_dollars_over_(ordinary_income_dollars+foreign_tax_credit_dollars)", b, Q, O + A])
with open(os.path.join(PF, "sfenx_ncsr_designations.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["label", "fiscal_year_end", "fund", "period", "qdi_percent", "form", "source_file", "qdi_dollars", "ordinary_plus_ftc_dollars"]); w.writerows(rows)
for r in rows: print(r[1], "QDI $%s / (ordinary + foreign tax credit) $%s = %s%%" % (r[7], r[8], r[4]))
print("no row:", notes)
