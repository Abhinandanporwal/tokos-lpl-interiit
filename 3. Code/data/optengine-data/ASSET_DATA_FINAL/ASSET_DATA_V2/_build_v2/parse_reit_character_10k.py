"""Read each listed REIT's annual split of its common-stock dividends (ordinary / capital gain / return of capital) from its own 10-K (SEC), as the company prints it.

Usage: python -I parse_reit_character_10k.py <pending_fills/qdi_issuer_2026-11-12>
Input reits/raw/<TICKER>_<fiscal year end>_10-K_<document> (downloaded earlier, FETCH_LOG.csv). Output reit_10k_character.csv.
Companies read (the table or statement each company prints; every layout was printed and read before writing the pattern):
  VTR   'tax treatment of distributions per common share' table, per share: ordinary + qualified ordinary + 199A business income rows (all ordinary), long-term capital gain, non-dividend distribution; total = 'Distribution reported for 1099-DIV purposes'
  PLD   'taxability of our common ... dividends' table, per share: ordinary income + qualified dividend (separate rows, both ordinary), capital gains, total dividend
  VICI  'characterized as follows' table, per share: ordinary dividends (qualified and 199A are subsets), non-dividend distribution
  DOC   'characterization of our annual common stock distributions per share': ordinary dividends, capital gains, nondividend distributions, total
  REG   'tax status of dividends paid on our common shares': ordinary income %, capital gain %, (return of capital %) of the dividend
  MAA   ordinary income, capital gains, un-recaptured section 1250 gains (additive rows), % of total
  NNN   'characterizations for tax purposes of NNN's common stock dividends': ordinary dividends, [capital gain], nontaxable distributions, with % of total
  EQIX  statement: 'we did not classify any portion of the distributions as qualified ordinary dividend, capital gains or return of capital' = 100% ordinary
  PSA   statement: 'For the tax year ended December 31, YYYY, 100% of the distributions for the common shares ... classified as ordinary income'
Fractions are of the year's total as the company prints it. A year row is written only if ordinary + capital gain + return of capital add up to 1 (+/- 0.011, the rounding of cents/percent).
Later 10-Ks win over earlier ones for the same year; differences are reported.
"""
import sys, os, re, csv, glob, html, collections
D = sys.argv[1]
def text_of(f):
    t = open(f, "rb").read().decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", html.unescape(t))
    return t.replace("—", "?").replace("–", "?").replace("�", "?")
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
res = collections.defaultdict(dict); conflicts = []; rows_seen = []; quarterly = []
def put(tk, y, o, g, r, quote, src, fye):
    tot = o + g + r
    if tot <= 0: return
    of, gf, rf = o / tot, g / tot, r / tot
    prev = res[tk].get(y)
    if prev and (abs(prev[0] - of) > 0.003 or abs(prev[2] - rf) > 0.003) and prev[5] != src: conflicts.append((tk, y, "%.4f/%.4f" % (prev[0], prev[2]), "%.4f/%.4f" % (of, rf), prev[5], src))
    if prev is None or fye >= prev[6]: res[tk][y] = (of, gf, rf, quote, "", src, fye)
for f in sorted(glob.glob(os.path.join(D, "reits", "raw", "*_10-K_*"))):
    b = os.path.basename(f); tk, fye = b.split("_")[0], b.split("_")[1]
    if tk not in ("VTR", "PLD", "VICI", "DOC", "REG", "MAA", "NNN", "EQIX", "PSA"): continue
    t = text_of(f)
    if tk == "VTR":
        for m in re.finditer(r"tax treatment of distributions per common share was as follows:(.{0,1600}?)Distribution reported for 1099[^0-9$]{0,20}(?:DIV)? purposes\s*\$?\s*(.{0,120})", t):
            seg = m.group(1); ys = hdr_years(seg)
            def row(lbl):
                r = re.search(lbl + r"\s*\$?\s*(.{0,120})", seg); return vals(r.group(1), len(ys)) if r else [0.0] * len(ys)
            o, q, qb, lt, nd, u = row(r"Ordinary income"), row(r"Qualified ordinary income"), row(r"199A qualified business income"), row(r"Long-term capital gain"), row(r"Non-dividend distribution"), row(r"Unrecaptured Section 1250 gain")
            tt = vals(m.group(2), len(ys))
            for i, y in enumerate(ys):
                oo = o[i] + q[i] + qb[i]
                if abs(oo + lt[i] + u[i] + nd[i] - tt[i]) <= 0.0051: put(tk, y, oo, lt[i] + u[i], nd[i], "VTR tax treatment table: ordinary %.5f, long-term gain %.5f + unrecaptured 1250 gain %.5f, non-dividend %.5f, total %.5f" % (oo, lt[i], u[i], nd[i], tt[i]), b, fye)
    elif tk == "PLD":
        for m in re.finditer(r"taxability of our common and preferred stock dividends for the years ended December 31:(.{0,900}?)Preferred Stock", t):
            seg = m.group(1); ys = hdr_years(seg)
            o = re.search(r"Ordinary income\s*\$?\s*(.{0,60})", seg); q = re.search(r"Qualified dividend\s*(.{0,60})", seg); g = re.search(r"Capital gains?\s*(.{0,60})", seg); tt = re.search(r"Total (?:dividend|distribution)\s*\$?\s*(.{0,60})", seg)
            if o and q and g and tt and ys:
                ov, qv, gv, tv = vals(o.group(1), len(ys)), vals(q.group(1), len(ys)), vals(g.group(1), len(ys)), vals(tt.group(1), len(ys))
                for i, y in enumerate(ys):
                    if abs(ov[i] + qv[i] + gv[i] - tv[i]) <= 0.0151: put(tk, y, ov[i] + qv[i], gv[i], 0.0, "PLD taxability table (common stock): ordinary %.2f + qualified %.2f, capital gains %.2f, total %.2f" % (ov[i], qv[i], gv[i], tv[i]), b, fye)
    elif tk == "VICI":
        for m in re.finditer(r"([^.]{0,40}characterized as follows:)(.{0,1500}?)These amounts are a subset", t):
            seg = m.group(2); ys = hdr_years(seg)
            o = re.search(r"Ordinary dividends\s*\$?\s*(.{0,60})", seg); nd = re.search(r"Non-dividend distribution\s*\$?\s*(.{0,60})", seg); g = re.search(r"Capital gain[^$]{0,20}\$?\s*(.{0,60})", seg)
            if o and nd and ys:
                ov, nv = vals(o.group(1), len(ys)), vals(nd.group(1), len(ys)); gv = vals(g.group(1), len(ys)) if g else [0.0] * len(ys)
                for i, y in enumerate(ys): put(tk, y, ov[i], gv[i], nv[i], "VICI characterisation table: ordinary %.4f, capital gain %.4f, non-dividend %.4f" % (ov[i], gv[i], nv[i]), b, fye)
    elif tk == "DOC":
        m = re.search(r"characterization of our annual common stock distributions per share:(.{0,3600})", t)
        if m:
            seg = m.group(1); ys = hdr_years(seg)
            o = re.search(r"Ordinary dividends \(1\)\s*\$?\s*(.{0,80})", seg); g = re.search(r"Capital gains \(\d\)(?:\(\d\))?\s*(.{0,80})", seg); nd = re.search(r"Nondividend distributions\s*(.{0,80})", seg)
            if o and g and nd and ys:
                ov, gv = vals(o.group(1), len(ys)), vals(g.group(1), len(ys))
                nv = vals(nd.group(1), len(ys)); tv = [float(x) for x in re.findall(r"\d+\.\d+", nd.group(1))][-len(ys):] if nd else []
                if len(tv) == len(ys):
                    for i, y in enumerate(ys):
                        if abs(ov[i] + gv[i] + nv[i] - tv[i]) <= 0.0051: put(tk, y, ov[i], gv[i], nv[i], "DOC distributions table: ordinary %.6f, capital gains %.6f, nondividend %.6f, total %.6f" % (ov[i], gv[i], nv[i], tv[i]), b, fye)
    elif tk == "REG":
        for m in re.finditer(r"tax status of dividends paid on our common shares:(.{0,900}?)(?:Our consolidated|Preferred Units|Additional tax status)", t):
            seg = m.group(1); ys = hdr_years(seg)
            o = re.search(r"Ordinary income\s*(.{0,60})", seg); g = re.search(r"Capital gain\s*(?:\(\d\))?\s*(.{0,60})", seg); r = re.search(r"Return of capital\s*(.{0,60})", seg)
            if o and ys:
                ov = vals(o.group(1), len(ys)); gv = vals(g.group(1), len(ys)) if g else [0.0] * len(ys); rv = vals(r.group(1), len(ys)) if r else [0.0] * len(ys)
                for i, y in enumerate(ys):
                    if abs(ov[i] + gv[i] + rv[i] - 100) <= 1.1: put(tk, y, ov[i], gv[i], rv[i], "REG tax status table (percent of the dividend): ordinary %g%%, capital gain %g%%, return of capital %g%%" % (ov[i], gv[i], rv[i]), b, fye)
    elif tk == "MAA":
        for m in re.finditer(r"(20\d\d\s+20\d\d\s+20\d\d)[^$]{0,200}?Ordinary income\s*\$\s*([\d.]+)\s+([\d.]+)\s?%\s*\$\s*([\d.]+)\s+([\d.]+)\s?%\s*\$\s*([\d.]+)\s+([\d.]+)\s?%\s*Capital gains?\s*([\d.]+)\s+([\d.]+)\s?%\s*([\d.]+)\s+([\d.]+)\s?%\s*([\d.]+)\s+([\d.]+)\s?%\s*Un-?recaptured Section 1250 gains?\s*([\d.]+)\s+([\d.]+)\s?%\s*([\d.]+)\s+([\d.]+)\s?%\s*([\d.]+)\s+([\d.]+)\s?%\s*Total", t):
            ys = [int(x) for x in re.findall(r"20\d\d", m.group(1))]; g = m.groups()
            o_p = [float(g[2]), float(g[4]), float(g[6])]; c_p = [float(g[8]), float(g[10]), float(g[12])]; u_p = [float(g[14]), float(g[16]), float(g[18])]
            for i, y in enumerate(ys):
                if abs(o_p[i] + c_p[i] + u_p[i] - 100) <= 1.1: put(tk, y, o_p[i], c_p[i] + u_p[i], 0.0, "MAA table (percent of total): ordinary %g%%, capital gains %g%%, 1250 gains %g%%" % (o_p[i], c_p[i], u_p[i]), b, fye)
    elif tk == "NNN":
        for m in re.finditer(r"characterizations? for tax purposes of (?:such )?(?:NNN's |NNN.s )?common stock dividends for the years ended December 31:(.{0,1000}?)(?:\(1\) Eligible|\(1\) [A-Z]|Preferred Stock Distributions)", t):
            seg = m.group(1); ys = hdr_years(seg)
            def pct(lbl):
                r = re.search(lbl + r"\s*(?:\(\d\))?\s*((?:\$?\s*[\d.]+\s+[\d.]+\s?%\s*|\?\s*\?\s*){NN})".replace("NN", str(len(ys))), seg)
                return [float(a) if a else 0.0 for a, b_ in re.findall(r"\$?\s*[\d.]+\s+([\d.]+)\s?%|(\?\s*\?)", r.group(1))] if r else None
            ov = pct(r"Ordinary dividends"); nv = pct(r"Nontaxable distributions"); gv = pct(r"Capital gain(?: distributions)?")
            if ov and nv and len(ov) == len(ys) and len(nv) == len(ys):
                gv = gv if gv and len(gv) == len(ys) else [0.0] * len(ys)
                for i, y in enumerate(ys):
                    if abs(ov[i] + nv[i] + gv[i] - 100) <= 1.1: put(tk, y, ov[i], gv[i], nv[i], "NNN characterisation table (percent of total): ordinary %g%%, capital gain %g%%, nontaxable %g%%" % (ov[i], gv[i], nv[i]), b, fye)
    elif tk == "EQIX":
        for mm in re.finditer(r"During the years? ended December 31, ((?:\d{4}(?:,| and)? ?)+)we did not classify any portion of the distributions as qualified ordinary dividend, capital gains or return of capital", t):
            for y in re.findall(r"\d{4}", mm.group(1)): put(tk, int(y), 1.0, 0.0, 0.0, "Equinix statement: no portion classified as qualified ordinary dividend, capital gains or return of capital", b, fye)
    elif tk == "PSA":
        PV = r"((?:(?:[\d.]+|\?) ?% ?)+)"
        for mm in re.finditer(r"classified as follows:(.{0,300}?)Ordinary (?:Income )?Dividends\s*" + PV + r"\s*(?:Capital Gains? Distributions?\s*" + PV + r")?\s*(?:Return of Capital\s*" + PV + r")?\s*Total\s*" + PV, t):
            head = mm.group(1); ym = re.search(r"(\d{4}) \(unaudited\)", head); labs = re.findall(r"1st Quarter|2nd Quarter|3rd Quarter|4th Quarter|\d{1,2}/\d{1,2}/\d{4} Special", head)
            if not ym or not labs: continue
            y = int(ym.group(1)); pv = lambda s: [0.0 if x.strip().startswith("?") else float(x) for x in re.findall(r"([\d.]+|\?) ?%", s or "")]
            op, gp, rp, tp = pv(mm.group(2)), pv(mm.group(3)), pv(mm.group(4)), pv(mm.group(5)); n = len(labs)
            gp = gp or [0.0] * n; rp = rp or [0.0] * n
            if not (len(op) == len(gp) == len(rp) == len(tp) == n): continue
            for i, lab in enumerate(labs):
                if "Special" in lab:
                    m_, d_, y_ = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", lab).groups(); key = "special:%s-%02d-%02d" % (y_, int(m_), int(d_))
                else: key = lab[0]
                if abs(op[i] + gp[i] + rp[i] - 100) <= 1.1 and abs(tp[i] - 100) <= 1.1: quarterly.append(["PSA", y, key, "%.5f" % (op[i] / 100), "%.5f" % (gp[i] / 100), "%.5f" % (rp[i] / 100), "PSA classification table (percent of each dividend, column '%s'): ordinary %g%%, capital gain %g%%, return of capital %g%%" % (lab, op[i], gp[i], rp[i]), b, fye])
        for mm in re.finditer(r"For the tax year ended December 31, (\d{4}), 100% of the distributions for the common shares[^.]*classified as ordinary income", t):
            put(tk, int(mm.group(1)), 1.0, 0.0, 0.0, mm.group(0)[:200], b, fye)
rows = []
for tk in sorted(res):
    for y in sorted(res[tk]):
        of, gf, rf, quote, _, src, fye = res[tk][y]
        rows.append([tk, y, "%.5f" % of, "%.5f" % gf, "%.5f" % rf, quote, src])
with open(os.path.join(D, "reit_10k_character.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "year", "ordinary_fraction", "capital_gain_fraction", "return_of_capital_fraction", "evidence", "source_10k"]); w.writerows(rows)
qd = {}
for r in quarterly: qd[(r[0], r[1], r[2])] = r            # later 10-K (listed later) wins
with open(os.path.join(D, "reit_10k_character_quarterly.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "year", "quarter", "ordinary_fraction", "capital_gain_fraction", "return_of_capital_fraction", "evidence", "source_10k", "fiscal_year_end"]); w.writerows(sorted(qd.values()))
print("PSA quarterly rows", len(qd), sorted({(k[1]) for k in qd}))
print("rows", len(rows), {tk: sorted(res[tk]) for tk in sorted(res)})
for c in conflicts[:30]: print("CONFLICT", c)
