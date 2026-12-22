"""Where did FSPTX's two entries for December 2020 (17% and 100%) come from? Prints every '1(h)(11)' block of the Fidelity Select Portfolios report for the fiscal year ended
28 Feb 2021 and the 'Technology Portfolio' rows inside each, with the column header that precedes them.
Usage: python -I audit_fsptx_provenance.py <pending_fills/qdi_issuer_2026-11-12>
"""
import re, glob, html, sys, os
raw = os.path.join(sys.argv[1], "sec_ncsr", "raw")
def load(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).replace("�", "?").replace("®", "")
t = load(sorted(glob.glob(os.path.join(raw, "FIDSELECT_2021-02-28*")))[0])
hits = [m.start() for m in re.finditer(r"1\(h\)\(11\)", t)]
print("1(h)(11) occurrences:", len(hits))
for k, h in enumerate(hits):
    after = t[h:h + 3200]
    hdr = re.search(r"((?:(?:January|February|March|April|May|June|July|August|September|October|November|December) 20\d\d ?)+)", after)
    rows = [(m.start(), m.group(0)) for m in re.finditer(r"Technology Portfolio (?:\d{1,3}%|-|\?) (?:\d{1,3}%|-|\?)", after)]
    print("--- block", k, "at", h, "| preceding words:", t[max(0, h - 160):h + 20].encode("ascii", "replace").decode()[-180:])
    print("    column header after the phrase:", hdr.group(1) if hdr else None, "| Technology Portfolio rows:", rows[:4])
    if k == 0 and not rows: print("    block text:", after[:260].encode("ascii", "replace").decode())
