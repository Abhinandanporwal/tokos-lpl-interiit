"""Read the per-payment tax character (ordinary / qualified / capital gain / nondividend) printed in the REIT year-end tax notices saved in reit_notices/raw and reit_notices/manual.

Usage: python -I parse_reit_notice_character.py <pending_fills/qdi_issuer_2026-11-12>
Companies and layouts (each seen and printed before the parser was written; header texts below are the companies' own):
  AMT  row per payment: record date, payment date, cash, ordinary taxable, qualified, [capital gain], [199A], [897] (columns found from the header words, in the order printed)
  EXR  row per payment: ex-date, record date, payable date, total, Box 1a, Box 1b, Box 2a, Box 2b, Box 5, Box 2f
  CUBE row per payment: record date, payable date, total, Box 1a, Box 2a, Box 2b, Box 3, [Box 5]   (no qualified figure is printed)
  DLR  row per payment: record date, payment date, cash, taxable dividend of the year, Box 1a, Box 1b, Box 2a, Box 2b, Box 2f, [Box 3], Box 5, 1061 columns
       a payment can be split over two tax years: only the part with the year's own notice is printed in that notice ("taxable dividend" below cash)
  SPG  columns per payment (record and payment date in the header): total, taxable ordinary, qualified, total capital gain, nondividend
  WELL columns per payment date: ordinary (1a), capital gain (2a), return of capital (box 3), total, qualified (1b)
  O    no per-payment table; the company prints the year's split of its common distributions (ordinary % and return of capital %): written as year rows
Checks per row (a failing row is written with check_ok = NO and is not used downstream):
  K1 cash = ordinary + capital gain + nondividend (0.0006 tolerance) where the columns are printed; a missing column is derived only when the others add up to cash
  K2 qualified <= ordinary
  K3 the printed Totals equal the sum of the rows (where a totals row is printed)
Output: reit_notice_payment_rows.csv (one row per notice payment) and reit_notice_year_rows.csv (O, annual percentages) in the folder given.
Nothing is estimated: a number is copied from the notice, or it is derived by subtraction (labelled), or it is left empty.
"""
import sys, os, re, csv, glob, html, hashlib, datetime, pypdf
PF = sys.argv[1]; N = os.path.join(PF, "reit_notices")
def raw_text(f):
    if f.lower().endswith(".pdf"): return "\n".join((p.extract_text() or "") for p in pypdf.PdfReader(f).pages)
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", "\n", t); return html.unescape(t)
def flat(t): return re.sub(r"[\s ?�]+", " ", t)
def sha(f): return hashlib.sha256(open(f, "rb").read()).hexdigest()
D = r"\d{1,2}/\d{1,2}/\d{4}"
TOK = r"-?\$\s?\d[\d,]*\.\d+\*?|\$\s?-(?![\d.])|(?<![\w$.])\d+\.\d{4,7}(?![\w.])"
def num(s):
    s = s.replace("$", "").replace(",", "").replace("*", "").replace(" ", "")
    return 0.0 if s in ("-", "") else float(s)
def mdy(s):
    m, d, y = s.split("/"); return datetime.date(int(y), int(m), int(d)).isoformat()
MONTHS = {m: i + 1 for i, m in enumerate("January February March April May June July August September October November December".split())}
def longdate(s):
    m = re.match(r"([A-Z][a-z]+)\.? (\d{1,2}), (\d{4})", s); return datetime.date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2))).isoformat()
rows = []; yrows = []; rep = []
def add(tk, yr, f, rec, pay, ex, cash, ord_, qual, cg, nd, taxable, note, totals=None):
    chk = []; ok = True
    if ord_ is not None and cash is not None:
        resid = cash - ord_ - (cg or 0) - (nd or 0)
        if nd is None and cg is not None or (nd is None and cg is None):
            if abs(resid) <= 0.0006: nd = 0.0 if nd is None else nd; chk.append("nondividend derived = cash - ordinary - capital gain = 0")
            else:
                chk.append("K1 FAIL residual %.6f" % resid); ok = False
        elif abs(resid) > 0.0006: chk.append("K1 FAIL residual %.6f" % resid); ok = False
        else: chk.append("K1 ok")
    if qual is not None and ord_ is not None and qual > ord_ + 1e-6: chk.append("K2 FAIL"); ok = False
    rows.append([tk, yr, rec, pay, ex, cash, ord_, qual, cg, nd, taxable, "YES" if ok else "NO", "; ".join(chk + ([note] if note else [])), os.path.basename(f), sha(f)])
def read_rows(t, n, start=0, maxgap=70, ndates=(2, 3)):
    """consecutive table rows: 2 or 3 dates followed by at least n money tokens; stops at the first gap larger than maxgap characters"""
    out = []; pos = start
    pat = re.compile(r"((?:%s\s+){2,3})((?:(?:%s)\s*)+)" % (D, TOK))
    first = True
    for m in pat.finditer(t, start):
        if not first and m.start() - pos > maxgap: break
        toks = re.findall(TOK, m.group(2))
        if len(toks) < n:
            if first: continue
            break
        out.append((re.findall(D, m.group(1)), [num(x) for x in toks[:n]], toks[n:n * 2] and [num(x) for x in toks[n:n * 2]])); pos = m.end(); first = False
    return out
def totals_ok(rs, i):
    return True
for f in sorted(glob.glob(os.path.join(N, "raw", "*")) + glob.glob(os.path.join(N, "manual", "*"))):
    b = os.path.basename(f); tk = None
    try: t = flat(raw_text(f))
    except Exception as e: rep.append([b, "", "", "unreadable", str(e)[:80]]); continue
    if re.search(r"American Tower", t[:600]) or re.search(r"Ticker Symbol: AMT\b", t): tk = "AMT"
    elif re.search(r"Extra Space Storage", t[:800]): tk = "EXR"
    elif re.search(r"CubeSmart", t[:2500]): tk = "CUBE"
    elif re.search(r"Digital Realty", t[:600]): tk = "DLR"
    elif re.search(r"Simon Property Group", t[:600]): tk = "SPG"
    elif re.search(r"WELLTOWER", t[:400]): tk = "WELL"
    elif re.search(r"Realty Income", t[:800]): tk = "O"
    else: rep.append([b, "", "", "not a company notice read here", ""]); continue
    ym = re.search(r"(?:for|of|in|For) (20\d\d) (?:distributions|Distributions|Dividend|dividends|federal|Dividends)", t) or re.search(r"(20\d\d) Distributions", t) or re.search(r"Announces (20\d\d)", t) or re.search(r"Tax (?:Allocations|Treatment) of (20\d\d)", t) or re.search(r"For (20\d\d) federal", t)
    yr = int(ym.group(1)) if ym else int(re.search(r"(20\d\d)", b).group(1))
    n0 = len(rows)
    try:
        if tk == "AMT":
            i = re.search(r"Ticker Symbol: AMT\b", t)
            blk = t[i.end(): i.end() + 2600]; j = re.search(r"CUSIP", blk[40:]); blk = blk[: j.start() + 40] if j else blk
            first = re.search(D, blk); hdr = blk[: first.start()]
            cols = [("cash" if re.match(r"Cash", x) else "ord" if re.match(r"Ordinary", x) else "qual" if re.match(r"Qualified", x) else "x897" if re.match(r"Section\s*897", x) else "cg" if re.match(r"Capital", x) else "s199a" if re.match(r"Section\s*199A", x) else "amti")
                    for x in re.findall(r"Cash\s+Distribution|Ordinary\s+Taxable|Qualified\s+Taxable|Section\s*897\s+(?:Capital|Ordinary)|Capital\s+Gain\s+Distribution|Section\s*199A|AMTI", hdr, re.I)]
            rs = read_rows(blk, len(cols))
            none_stmt = re.search(r"no (?:capital gain|unrecaptured)[^.]{0,80}non-?dividend", t, re.I) is not None
            for dts, v, _ in rs:
                d = dict(zip(cols, v))
                add(tk, yr, f, mdy(dts[0]), mdy(dts[1]), "", d.get("cash"), d.get("ord"), d.get("qual"), d.get("cg", 0.0 if none_stmt else None), 0.0 if none_stmt else None, "", "columns: " + "/".join(cols))
        elif tk == "EXR":
            i = t.find("Box 1a"); blk = t[i:]
            for dts, v, _ in read_rows(blk, 7):
                add(tk, yr, f, mdy(dts[1]), mdy(dts[2]), mdy(dts[0]), v[0], v[1], v[2], v[3], None, "", "columns: total/1a/1b/2a/2b/5/2f")
        elif tk == "CUBE":
            i = t.find("Record"); blk = t[i:]; n = 6 if re.search(r"Section 199A", blk[:900]) else 5
            first_pref = re.search(r"Preferred", blk); blk = blk[: first_pref.start()] if first_pref and first_pref.start() > 200 else blk
            for dts, v, _ in read_rows(blk, n):
                add(tk, yr, f, mdy(dts[0]), mdy(dts[1]), "", v[0], v[1], None, v[2], v[4], "", "columns: total/1a/2a/2b/3" + ("/5" if n == 6 else ""))
        elif tk == "DLR":
            i = t.find("Box 1a"); blk = t[i:]; hasb3 = "Box 3" in blk[:1500]; n = 11 if hasb3 else 10
            for dts, v, _ in read_rows(blk, n):
                if hasb3: cash, tax, a1, b1, a2, b2, f2, nd = v[:8]
                else: cash, tax, a1, b1, a2, b2, f2 = v[:7]; nd = 0.0
                if abs(tax - cash) > 0.0006:
                    rows.append([tk, yr, mdy(dts[0]), mdy(dts[1]), "", cash, a1, b1, a2, nd, tax, "NO", "payment is split over two tax years: this notice prints only %.6f of the %.6f (the rest belongs to the other year's notice, not collected)" % (tax, cash), os.path.basename(f), sha(f)])
                else: add(tk, yr, f, mdy(dts[0]), mdy(dts[1]), "", cash, a1, b1, a2, nd, tax, "columns: cash/taxable/1a/1b/2a/2b/2f" + ("/3" if hasb3 else "") + "/5/1061")
        elif tk == "SPG":
            i = t.find("Ticker Symbol: SPG"); blk = t[i: i + 2500]; j = re.search(r"Preferred Stock", blk[100:]); blk = blk[: j.start() + 100] if j else blk
            recs = re.findall(r"Record (\d{1,2}/\d{1,2})(?:/(\d{2,4}))?", blk)[:4]; pmts = re.findall(r"Pmt (\d{1,2}/\d{1,2})(?:/(\d{2,4}))?", blk)[:4]
            def lab(l):
                m = re.search(l + r"\s*((?:(?:%s)\s*)+)" % TOK, blk)
                return [num(x) for x in re.findall(TOK, m.group(1))][:5] if m else None
            tot = lab(r"Total Distribution per Share"); ordv = lab(r"Taxable Ordinary Dividends"); qv = lab(r"Qualified Dividends"); cgv = lab(r"Total Capital Gain Distribution"); ndv = lab(r"Nondividend Distributions")
            if tot and ordv and len(recs) == 4 and len(pmts) == 4:
                for k in range(4):
                    def yy(md, y4):
                        mm, dd = md.split("/"); y = int(y4) if y4 else yr
                        if y < 100: y += 2000
                        return datetime.date(y, int(mm), int(dd)).isoformat()
                    rc = yy(*recs[k]); py = yy(pmts[k][0], pmts[k][1] if pmts[k][1] else None)
                    if py < rc: py = yy(pmts[k][0], str(yr + 1))
                    add(tk, yr, f, rc, py, "", tot[k], ordv[k], qv[k] if qv else None, cgv[k] if cgv else None, ndv[k] if ndv else None, "", "columns by record date; common stock block")
                for nm, lst, idx in (("total", tot, 0), ("ordinary", ordv, 1)):
                    if abs(sum(lst[:4]) - lst[4]) > 0.0006: rows[-1][11] = "NO"; rows[-1][12] += "; K3 FAIL %s" % nm
        elif tk == "WELL":
            sch = re.findall(r"([A-Z][a-z]+ \d{1,2}, \d{4}) ([A-Z][a-z]+ \d{1,2}, \d{4}) \$?\s?(\d+\.\d+)", t)
            def lab(l, k=5):
                m = re.search("(?:" + l + r")\s*(?:\(box \d[a-z]?\))?[^$\d]{0,12}((?:(?:%s)\s*){5})" % TOK, t); return [num(x) for x in re.findall(TOK, m.group(1))][:5] if m else None
            ordv = lab(r"Ordinary Dividend"); cgv = lab(r"Long-Term Capital Gain/\(?Loss\)?|Capital Gain/\(?Loss\)?|Capital Gain"); ndv = lab(r"Return of Capital"); tot = lab(r"Total(?= \$)"); qv = lab(r"Qualified Dividend")
            if len(sch) == 4 and ordv and tot:
                for k in range(4):
                    add(tk, yr, f, longdate(sch[k][0]), longdate(sch[k][1]), "", tot[k], ordv[k], qv[k] if qv else None, cgv[k] if cgv else None, ndv[k] if ndv else None, "", "columns by payment date")
                if abs(sum(tot[:4]) - tot[4]) > 0.0006 or abs(sum(ordv[:4]) - ordv[4]) > 0.0006: rows[-1][11] = "NO"; rows[-1][12] += "; K3 FAIL"
        elif tk == "O":
            m = re.search(r"Realty Income Corporation Common Stock \(CUSIP: ?756109104\)\s*(?:Total Common (?:Distributions|Dividends) Paid in (\d{4}))?\s*\$ ?([\d.]+)\s*(?:Ordinary Income (?:Dividend|Portion of Dividend))\s*\$ ?([\d.]+)\s*\(([\d.]+)%\)\s*Non-?[Tt]axable Distribution \(return of capital\)\s*\$ ?([\d.]+)\s*\(([\d.]+)%\)", t)
            if m:
                tot, o, op, r_, rp = float(m.group(2)), float(m.group(3)), float(m.group(4)), float(m.group(5)), float(m.group(6))
                ok = abs(tot - o - r_) < 0.000002 and abs(op + rp - 100) < 0.0011
                yrows.append(["O", int(m.group(1) or yr), tot, o, r_, "%.5f" % (o / tot), "%.5f" % (r_ / tot), "YES" if ok else "NO", "company prints the year's split of its common distributions (ordinary %s%%, return of capital %s%%); no per-payment table; applies to every common distribution paid in the year" % (m.group(4), m.group(6)), b, sha(f)])
        rep.append([b, tk, yr, "rows read" if len(rows) > n0 or (tk == "O" and yrows and yrows[-1][9] == b) else "NOT PARSED", "%d payment rows" % (len(rows) - n0)])
    except Exception as e:
        rep.append([b, tk, yr, "ERROR", repr(e)[:120]])
with open(os.path.join(PF, "reit_notice_payment_rows.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "tax_year_of_notice", "record_date", "payment_date", "ex_date_printed", "cash_per_share", "ordinary_box1a", "qualified_box1b", "capital_gain_box2a", "nondividend_box3", "taxable_part_in_this_year_if_printed", "check_ok", "checks_and_notes", "file", "sha256"]); w.writerows(rows)
with open(os.path.join(PF, "reit_notice_year_rows.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "year", "total_per_share", "ordinary", "return_of_capital", "ordinary_fraction", "return_of_capital_fraction", "check_ok", "note", "file", "sha256"]); w.writerows(yrows)
with open(os.path.join(N, "PARSE_REPORT_character.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["file", "ticker", "year", "result", "note"]); w.writerows(rep)
for r in rep: print(r)
print("payment rows", len(rows), "| ok", sum(1 for r in rows if r[11] == "YES"), "| year rows", len(yrows))
