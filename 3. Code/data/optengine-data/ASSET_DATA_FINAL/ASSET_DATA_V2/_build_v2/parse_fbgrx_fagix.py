"""Own-fund evidence for FBGRX (Fidelity Blue Chip Growth Fund) and FAGIX (Fidelity Capital & Income Fund) from their own SEC annual reports.

Usage: python -I parse_fbgrx_fagix.py <pending_fills/qdi_issuer_2026-11-12>
Each Fidelity N-CSR holds one 'Fidelity <Fund> Fund Annual Report' section per fund. Only the fund's OWN section is read (Series and K6 funds are other funds).
FBGRX: the sentence '... designate(s) P% of (each) dividend(s) distributed [in <month>] during the fiscal year as amounts which may be taken into account as a dividend
       for the purposes of the maximum rate under section 1(h)(11)' whose subject names 'Blue Chip Growth' (plain, with Class K, or in the class list). Written to
       fbgrx_ncsr_designations.csv in the layout of the other designation files; apply_fidelity_designations.py turns them into calendar-year shares.
FAGIX: Fidelity prints the paragraph only when something is designated (the same report prints none for the other high-income funds and prints it for the one that holds
       stocks, Series High Income). A fiscal year whose own section has NO 1(h)(11) paragraph is evidence that nothing was designated qualified:
       other/own_no_designation_shares.csv gets share 0 for the calendar years fully inside the fiscal years read, with that wording; nothing is written for a fiscal
       year whose section holds a paragraph.
"""
import re, glob, html, sys, os, csv
PF = sys.argv[1]; raw = os.path.join(PF, "sec_ncsr", "raw")
def load(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).replace("®", "").replace("�", "")
SEC = re.compile(r"Fidelity ([A-Za-z0-9&\- ]{3,60}? Fund) Annual Report(?: [A-Z][a-z]+ \d{1,2}, \d{4})?")
def own_section(t, key):
    secs = [(m.start(), m.group(1).strip()) for m in SEC.finditer(t)]
    for i, (p, n) in enumerate(secs):
        if n == key: return t[p:(secs[i + 1][0] if i + 1 < len(secs) else len(t))]
    return None
rows = []; un = []; fagix = []
for f in sorted(glob.glob(os.path.join(raw, "FIDSEC_*"))):
    b = os.path.basename(f); fye = b.split("_")[1]; seg = own_section(load(f), "Blue Chip Growth Fund")
    if seg is None: un.append([fye, "FBGRX", "own section not found", b]); continue
    h = re.search(r"1\(h\)\(11\)", seg)
    if not h: continue                                            # no paragraph = nothing designated that fiscal year (no ordinary dividend paid)
    pre = seg[max(0, h.start() - 700):h.end()]
    starts = [m for m in re.finditer(r"(?:Blue Chip Growth(?: Fund)?(?: and Class K)? designates?|Class A, Class M, Class C, Blue Chip Growth Fund, Class K, Class I and Class Z designate|Blue Chip Growth and Class K designate)", pre)]
    if not starts: un.append([fye, "FBGRX", "paragraph subject is not Blue Chip Growth (another fund's text)", b]); continue
    body = pre[starts[-1].start():]
    m1 = re.match(r"Blue Chip Growth designates (\d{1,3}(?:\.\d+)?)%[^.]*?of the dividends? distributed in ([A-Z][a-z]+)", body)
    m2 = re.match(r".{0,160}?designates? (\d{1,3}(?:\.\d+)?)% of (?:each |the )?dividends? distributed during the fiscal year", body)
    if m1: rows.append(["FIDSEC", fye, "Fidelity Blue Chip Growth Fund", m1.group(2), m1.group(1), "own_section_per_month", b])
    elif m2: rows.append(["FIDSEC", fye, "Fidelity Blue Chip Growth Fund", "fiscal_year", m2.group(1), "own_section_single", b])
    else: un.append([fye, "FBGRX", "sentence form not recognised", body[:200]])
for f in sorted(glob.glob(os.path.join(raw, "FIDSUMMER_*"))):
    b = os.path.basename(f); fye = b.split("_")[1]
    if not fye.endswith("-04-30"): continue                       # the Summer Street Trust files other reports (other fiscal year ends) too; the fund's fiscal year ends 30 April
    seg = own_section(load(f), "Capital & Income Fund")
    if seg is None: fagix.append([fye, "section not found", b]); continue
    has_head = "Distributions (Unaudited)" in seg                  # the tax paragraph sits under this heading; absence only counts as evidence when the heading is inside the fund's own section
    fagix.append([fye, "paragraph present" if re.search(r"1\(h\)\(11\)", seg) else ("no qualified-dividend paragraph in the fund's own section (heading 'Distributions (Unaudited)' present)" if has_head else "heading 'Distributions (Unaudited)' not inside the own section: absence proves nothing"), b])
# FRESX: Fidelity Real Estate Investment Portfolio (Fidelity Select Portfolios, fiscal year ends 31 July). Only plain sentences are read:
# 'The fund designates P1%[, P2%...] of the dividends distributed in <months>, respectively during the fiscal year as amounts which may be taken into account ... 1(h)(11)'.
# Class-list sentences (several classes with different percentages, FY2017, FY2019, FY2026) are not read; a fiscal year with no paragraph is NOT treated as zero here.
MON = "January|February|March|April|May|June|July|August|September|October|November|December"
SELSEC = re.compile(r"(?:Fidelity\W{0,3} )?(?:Select )?([A-Za-z0-9&\- ]{3,60}? Portfolio) Annual Report(?: [A-Z][a-z]+ \d{1,2}, \d{4})?")
fres = []
for f in sorted(glob.glob(os.path.join(raw, "FIDSELECT_*-07-31_*"))):
    b = os.path.basename(f); fye = b.split("_")[1]; t = load(f)
    secs = [(m.start(), m.group(1).strip()) for m in SELSEC.finditer(t)]
    idx = [i for i, (p, n) in enumerate(secs) if n.endswith("Real Estate Investment Portfolio")]
    if not idx: fres.append([fye, "section not found", b]); continue
    i = idx[0]; seg = t[secs[i][0]:(secs[i + 1][0] if i + 1 < len(secs) else len(t))]; h = re.search(r"1\(h\)\(11\)", seg)
    if not h: fres.append([fye, "no paragraph in own section (not treated as zero)", b]); continue
    pre = seg[max(0, h.start() - 650):h.end()]
    m = re.search(r"The fund designates ((?:\d{1,3}(?:\.\d+)?%(?:, and |, | and )?)+) of the dividends? distributed in ((?:(?:" + MON + r")(?:, and |, | and |,)?)+) ?,? ?respectively during the fiscal year as amounts which may be taken into account", pre)
    if not m: fres.append([fye, "paragraph present but a class-list or unrecognised sentence (not read)", b]); continue
    pc = re.findall(r"(\d{1,3}(?:\.\d+)?)%", m.group(1)); mo = re.findall(MON, m.group(2))
    if len(pc) != len(mo): fres.append([fye, "months/percentages count differ", b]); continue
    for a, c in zip(mo, pc): fres.append([fye, "read (kept out of the designation file: own evidence too partial to assign calendar years; the sibling proxy is used)", b])
with open(os.path.join(PF, "fresx_own_section_check.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["fiscal_year_end", "result", "source_file"]); w.writerows(fres)
with open(os.path.join(PF, "fbgrx_ncsr_designations.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["label", "fiscal_year_end", "fund", "period", "qdi_percent", "form", "source_file"]); w.writerows(rows)
with open(os.path.join(PF, "fagix_own_section_check.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["fiscal_year_end", "result", "source_file"]); w.writerows(fagix)
# FAGIX: FYE 30 April. Calendar year y lies fully inside FY(y) [Jan-Apr] and FY(y+1) [May-Dec]; both must have been read and both free of a paragraph.
res = {r[0][:4]: r[1] for r in fagix}; out = []
for y in range(2016, 2026):
    a, c = res.get(str(y)), res.get(str(y + 1))
    # 2016: our data window starts 10 Nov 2016, so only the fiscal year ended April 2017 is needed for that year
    if (y == 2016 and c and c.startswith("no qualified")) or (a and c and a.startswith("no qualified") and c.startswith("no qualified")):
        out.append(["FAGIX", y, "0.0000", "own-fund evidence: no qualified-dividend designation printed in the fund's own SEC annual reports (fiscal years ended April %d and %d); the same reports print one for funds that did designate, so none was designated" % (y, y + 1), "SEC N-CSR of Fidelity Summer Street Trust, section 'Fidelity Capital & Income Fund Annual Report' (fagix_own_section_check.csv)"])
os.makedirs(os.path.join(PF, "other_own_zero"), exist_ok=True)
with open(os.path.join(PF, "other_own_zero", "own_no_designation_shares.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year", "share", "definition", "source"]); w.writerows(out)
print("FBGRX designation rows:", len(rows)); [print("  ", r[1], r[3], r[4], r[5]) for r in rows]
print("FBGRX unassigned:", un)
print("FAGIX fiscal years:", [(r[0], r[1][:18]) for r in fagix]); print("FAGIX calendar years with evidence:", [o[1] for o in out])

