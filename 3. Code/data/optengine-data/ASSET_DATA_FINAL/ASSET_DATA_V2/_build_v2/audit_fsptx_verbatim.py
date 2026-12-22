"""Verbatim evidence for every percentage applied to an FSPTX payment: the column header and the row of the Fidelity Select Portfolios N-CSR table it was read from.

Usage: python -I audit_fsptx_verbatim.py <pending_fills/qdi_issuer_2026-11-12>
Reads audit_by_payment.csv (written by apply_fidelity_designations.py), opens the report named in the source column, finds the qualified-dividend table that follows a
'section 1(h)(11)' phrase (the block ends at the next table), and prints the header (month columns) and the 'Technology Portfolio' row inside it. Writes audit_by_payment_verbatim.csv.
"""
import re, glob, html, sys, os, csv
PF = sys.argv[1]; raw = os.path.join(PF, "sec_ncsr", "raw")
def load(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).replace("�", "?").replace("®", "")
STOP = r"The funds? will notify|A percentage of the dividends|Liquidity Risk|Item \d|The funds? hereby designate|The amounts? per share|nonresident alien|short-term capital gain dividends"
MON = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
cache = {}; out = []
for r in csv.DictReader(open(os.path.join(PF, "audit_by_payment.csv"), encoding="utf-8")):
    src = r["percentage_source_report_period_form"]; m = re.search(r"(\w+) FY end (\d{4}-\d{2}-\d{2})", src)
    if not m: out.append(r | {"verbatim_header": "", "verbatim_row": ""}); continue
    lab, fye = m.groups(); fs = sorted(glob.glob(os.path.join(raw, "%s_%s*" % (lab, fye))))
    if not fs: out.append(r | {"verbatim_header": "", "verbatim_row": "report file not found"}); continue
    if fs[0] not in cache: cache[fs[0]] = load(fs[0])
    t = cache[fs[0]]; found = None
    for h in re.finditer(r"1\(h\)\(11\)", t):
        after = t[h.end():h.end() + 4000]; st = re.search(STOP, after); blk = after[:st.start()] if st else after[:3000]
        row = re.search(r"Technology Portfolio (?:\d{1,3}(?:\.\d+)?%|-|\?)(?: (?:\d{1,3}(?:\.\d+)?%|-|\?))*", blk)
        if row:
            hdr = re.match(r"\W*((?:(?:" + MON + r") 20\d\d ?)+|Investor Class[^A-Z]*)", blk)
            found = (hdr.group(1).strip() if hdr else blk[:80], row.group(0)); break
    out.append(r | {"verbatim_header": found[0] if found else "", "verbatim_row": found[1] if found else "row not found in a QDI block"})
cols = list(out[0].keys())
with open(os.path.join(PF, "audit_by_payment_verbatim.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(out)
for r in out: print(r["ex_date"], r["percentage_applied"], "|", r["verbatim_header"], "|", r["verbatim_row"])
