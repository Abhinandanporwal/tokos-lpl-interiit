"""Read the tax character of each listed REIT's common-stock dividends from its own 10-K (SEC), where the company prints a qualified-dividend figure.

Usage: python -I parse_reit_tax.py <pending_fills/qdi_issuer_2026-11-12>
Input reits/raw/<TICKER>_<fiscal year end>_<form>_<document> (downloaded from sec.gov, see FETCH_LOG.csv).
Only what the company prints is used:
  - a table row for qualified dividends (a dash printed there = 0 as stated),
  - or a sentence that says the dividends are not / were not classified as qualified (Public Storage, Equinix),
  - or a footnote that gives the qualified part (Healthpeak footnote style).
Whether 'qualified' is a separate row from 'ordinary' or a part of it is taken from the company's own wording and recorded in column relation:
  separate  ordinary_total = ordinary + qualified (+ Section 199A business income where printed as its own row, VTR)
  subset    ordinary_total = ordinary dividends (the company says the qualified part is included in it)
share = qualified / ordinary_total. Later 10-Ks win over earlier ones for the same year (final instead of estimated figures); differences are reported.
Companies whose 10-K prints no qualified figure (AMT, CUBE, DLR, EXR, MAA, O, SPG) produce nothing here and are listed as not found.
"""
import sys, os, re, csv, glob, html, collections
D = sys.argv[1]
def text_of(f):
    t = open(f, "rb").read().decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", html.unescape(t))
    return t.replace("—", "?").replace("–", "?").replace("�", "?")
NUM = r"(?:\d+\.\d+|\d+|\?)"
def vals(s, n):
    toks = re.findall(r"\(?\s?\d+\.\d+|\?|\d+(?:\.\d+)?\s?%?", s)
    out = []
    for x in toks:
        x = x.replace("(", "").replace(" ", "")
        if x == "?": out.append(0.0)
        else:
            try: out.append(float(x.rstrip("%")))
            except Exception: pass
        if len(out) == n: break
    return out
def hdr_years(seg):
    m = re.search(r"(20\d\d)(?:\s*\(\d\))?,?\s+(?:and\s+)?(20\d\d)(?:\s*\(\d\))?(?:,?\s+(?:and\s+)?(20\d\d))?", seg)
    return [int(x) for x in m.groups() if x] if m else []
res = collections.defaultdict(dict)       # ticker -> year -> (q, o, relation, source, quote)
def put(tk, y, q, o, rel, src, quote, fye):
    k = (tk, y)
    if o and o > 0: share = q / o
    else: return
    prev = res[tk].get(y)
    if prev and abs(prev[0] / prev[1] - share) > 0.002 and prev[5] != src:
        conflicts.append((tk, y, "%.4f" % (prev[0] / prev[1]), "%.4f" % share, prev[3], src))
    if prev is None or fye >= prev[6]: res[tk][y] = (q, o, rel, src, quote, src, fye)
conflicts = []
files = sorted(glob.glob(os.path.join(D, "reits", "raw", "*_10-K_*")))
for f in files:
    b = os.path.basename(f); tk, fye = b.split("_")[0], b.split("_")[1]; t = text_of(f); fy = int(fye[:4])
    if tk == "VTR":
        for m in re.finditer(r"tax treatment of distributions per common share was as follows:(.{0,1600}?)Distribution reported for 1099", t):
            seg = m.group(1); ys = hdr_years(seg)
            def row(lbl):
                r = re.search(lbl + r"\s*\$?\s*(.{0,120})", seg); return vals(r.group(1), len(ys)) if r else [0.0] * len(ys)
            o = row(r"Ordinary income"); q = row(r"Qualified ordinary income"); qb = row(r"199A qualified business income")
            for i, y in enumerate(ys):
                tot = o[i] + q[i] + qb[i]
                put(tk, y, q[i], tot, "separate (ordinary + qualified + 199A business income rows)", b, "VTR tax treatment table", fye)
    if tk == "PLD":
        for m in re.finditer(r"taxability of our common and preferred stock dividends for the years ended December 31:(.{0,1500}?)Preferred Stock", t):
            seg = m.group(1); ys = hdr_years(seg)
            o = re.search(r"Ordinary income\s*\$?\s*(.{0,60})", seg); q = re.search(r"Qualified dividend\s*(.{0,60})", seg)
            if o and q and ys:
                ov, qv = vals(o.group(1), len(ys)), vals(q.group(1), len(ys))
                for i, y in enumerate(ys): put(tk, y, qv[i], ov[i] + qv[i], "separate (ordinary + qualified rows)", b, "PLD taxability table, common stock", fye)
    if tk == "VICI":
        for m in re.finditer(r"([^.]{0,40}characterized as follows:)(.{0,1500}?)These amounts are a subset", t):
            seg = m.group(2); ys = hdr_years(seg)
            o = re.search(r"Ordinary dividends\s*\$?\s*(.{0,60})", seg); q = re.search(r"Qualified dividend \(\d\)\s*\$?\s*(.{0,60})", seg)
            if o and q and ys:
                ov, qv = vals(o.group(1), len(ys)), vals(q.group(1), len(ys))
                for i, y in enumerate(ys): put(tk, y, qv[i], ov[i], "subset (company: amounts are a subset of ordinary dividends)", b, "VICI characterisation table", fye)
    if tk == "REG":
        for m in re.finditer(r"tax status of dividends paid on our common shares:(.{0,900}?)(?:Our consolidated|Preferred Units)", t):
            seg = m.group(1); ys = hdr_years(seg)
            o = re.search(r"Ordinary income\s*(.{0,60})", seg); q = re.search(r"Qualified dividend income\s*(.{0,60})", seg)
            if o and q and ys:
                ov, qv = vals(o.group(1), len(ys)), vals(q.group(1), len(ys))
                for i, y in enumerate(ys): put(tk, y, qv[i], ov[i] + qv[i], "separate (percentages add up: ordinary + capital gain + return of capital + qualified = 100%)", b, "REG tax status table", fye)
    if tk == "NNN":
        for m in re.finditer(r"characterizations? for tax purposes of (?:such )?common stock dividends for the years ended December 31:(.{0,1200}?)(?:Capital gain|Nontaxable)", t):
            seg = m.group(1); ys = hdr_years(seg)
            o = re.search(r"Ordinary dividends\s*(.{0,160}?)Qualified dividends\s*(.{0,160})", seg + " Capital gain")
            if o and ys:
                def pairs(s):
                    out = []
                    for x in re.finditer(r"\$?\s*(\d+\.\d+)\s+\d+\.\d+\s?%|\?\s+\?", s):
                        out.append(float(x.group(1)) if x.group(1) else 0.0)
                    return out
                ov, qv = pairs(o.group(1)), pairs(o.group(2))
                n = min(len(ys), len(ov), len(qv))
                for i in range(n): put(tk, ys[i], qv[i], ov[i] + qv[i], "separate (ordinary + qualified rows)", b, "NNN characterisation table", fye)
    if tk == "DOC":
        m = re.search(r"characterization of our annual common stock distributions per share:(.{0,3600})", t)
        if m:
            seg = m.group(1); ys = hdr_years(seg); o = re.search(r"Ordinary dividends \(1\)\s*\$?\s*(.{0,80})", seg); foot = seg
            if o and ys:
                ov = vals(o.group(1), len(ys))
                for i, y in enumerate(ys):
                    q = None
                    a = re.search(r"For the years? ended December 31, %d, the amount includes \$ ?([\d.]+) of ordinary dividends[^$]{0,80}?\$ ?([\d.]+) of qualified dividend income" % y, foot)
                    a2 = re.search(r"%d[^.]{0,120}?includes \$ ?([\d.]+) of ordinary dividends[^$]{0,90}?and \$ ?([\d.]+) of qualified dividend income" % y, foot)
                    c = re.search(r"%d,? (?:and \d{4},? )?(?:respectively, )?all \$ ?([\d.]+)[^.]{0,40}of ordinary dividends[^.]{0,30}qualified as business income" % y, foot) or re.search(r"For the years? ended December 31, (?:\d{4} and )?%d,? all " % y, foot)
                    if a or a2: q = float((a or a2).group(2))
                    elif c: q = 0.0
                    if q is not None: put(tk, y, q, ov[i], "subset (footnote: ordinary dividends include the qualified dividend income)", b, "DOC distributions table and footnote (1)", fye)
    if tk == "PSA":
        m = re.search(r"For the tax year ended December 31, (\d{4}), 100% of the distributions for the common shares[^.]*classified as ordinary income\. Such dividends do not constitute", t)
        for mm in re.finditer(r"(?:ordinary income dividends|dividends) distributed for the tax year ended December 31, (\d{4}),? (?:do not constitute|are not) qualified", t):
            put(tk, int(mm.group(1)), 0.0, 1.0, "company statement: ordinary income dividends are not qualified dividend income", b, mm.group(0)[:200], fye)
        if m: put(tk, int(m.group(1)), 0.0, 1.0, "company statement: ordinary income dividends are not qualified dividend income", b, m.group(0)[:200], fye)
    if tk == "EQIX":
        for mm in re.finditer(r"During the years? ended December 31, ((?:\d{4}(?:,| and)? ?)+)we did not classify any portion of the distributions as qualified ordinary dividend", t):
            for y in re.findall(r"\d{4}", mm.group(1)): put(tk, int(y), 0.0, 1.0, "company statement: no portion classified as qualified ordinary dividend", b, mm.group(0)[:220], fye)
        # the company's own classification table: 'Fiscal YYYY ... Total $ <total> $ <nonqualified> [$ <qualified> $ <return of capital>]'
        for mm in re.finditer(r"Fiscal (\d{4}) (?:\d+/\d+/\d{4} ){2}.{0,1100}?Total \$ ([\d.,]+) \$ ([\d.,]+)(?: \$ ([\d.,\-?]+) \$ ([\d.,\-?]+))?", t):
            y, tot, nonq, q = int(mm.group(1)), float(mm.group(2).replace(",", "")), float(mm.group(3).replace(",", "")), mm.group(4)
            qv = 0.0 if q in (None, "-", "?") else float(q.replace(",", ""))
            if q is None and abs(tot - nonq) > 0.005: continue          # table without a qualified column and a different total: not a plain classification, skip
            put(tk, y, qv, nonq + qv, "company classification table: nonqualified vs qualified ordinary dividend", b, mm.group(0)[:200], fye)
rows = []
for tk in sorted(res):
    for y in sorted(res[tk]):
        q, o, rel, src, quote, _, fye = res[tk][y]
        rows.append([tk, y, "%.6f" % q, "%.6f" % o, "%.4f" % (q / o), rel, src, quote])
with open(os.path.join(D, "reit_tax_character.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "year", "qualified", "ordinary_total", "share", "relation", "source_10k", "evidence"]); w.writerows(rows)
os.makedirs(os.path.join(D, "other"), exist_ok=True)
with open(os.path.join(D, "other", "reit_10k_shares.csv"), "w", encoding="utf-8", newline="") as fh:       # picked up by collect_issuer_figures.py
    w = csv.writer(fh); w.writerow(["product_id", "year", "share", "definition", "source"])
    for r in rows:
        if 2016 <= int(r[1]) <= 2026:
            w.writerow([r[0], r[1], r[4], "company annual report (SEC 10-K): qualified dividends / ordinary dividends of the common stock for that calendar year, as the company prints them (%s)" % r[5], "%s: %s (see reit_tax_character.csv)" % (r[0], r[6])])
print("rows", len(rows), {tk: len(res[tk]) for tk in sorted(res)})
for c in conflicts[:20]: print("CONFLICT", c)
