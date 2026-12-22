"""Read the American Tower, Simon and Digital Realty tax notices saved in <reit_notices>/manual (saved by the browser script or by hand).

Usage: python -I parse_manual_reit_notices.py <pending_fills/qdi_issuer_2026-11-12> <ASSET_DATA_V2>
Every file in manual\\ is identified BY ITS CONTENT (ticker from the company name / common-stock CUSIP printed in the notice, year from the title line), never by its file name,
and every file appears in reit_notices/PARSE_REPORT_manual.csv, parsed or not.
Only the common-stock block is read (it is cut at the next 'CUSIP' / preferred-stock heading).
share = qualified dividends / ordinary dividends of the notice's TAX YEAR (a December payment can belong to the next tax year; this is the company's own allocation).
Checks printed for every notice (a failed check blocks the row):
  C1 AMT, SPG, DLR: ordinary = qualified + Section 199A (AMT from 2018 on, SPG, DLR) where the notice prints a 199A column/row
  C2 totals = sum of the rows (AMT sums; DLR total row against the quarterly rows; SPG Totals column against the four quarters)
  C3 DLR: Box 1a total equals the ordinary-income dollar figure printed in the notice's own sentence
  C4 the notice's cash amounts are compared with our own distribution table (matches counted, mismatches reported, not blocking)
  C5 share between 0 and 0.10 (a value outside means a column slipped)
Provenance: each file's SHA-256 is added to DOWNLOAD_LOG.csv if not already there ('saved by user, URL not recorded' for files without a logged URL).
Output other/reit_notice_manual_shares.csv (product_id, year, share, definition, source) and PARSE_REPORT_manual.csv.
"""
import sys, os, re, csv, glob, html, hashlib, datetime, collections, pypdf
PF, V2 = sys.argv[1], sys.argv[2]; N = os.path.join(PF, "reit_notices"); M = os.path.join(N, "manual")
csv.field_size_limit(10 ** 9)
def raw_text(f):
    if f.lower().endswith(".pdf"): return "\n".join((p.extract_text() or "") for p in pypdf.PdfReader(f).pages)
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", "\n", t); return html.unescape(t)
def flat(t): return re.sub(r"[\s ?]+", " ", t)
def sha(f): return hashlib.sha256(open(f, "rb").read()).hexdigest()
# our own payments for check C4
OUR = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(V2, "08_Real_estate_listed_REIT_or_fund", "distributions.csv"), encoding="utf-8-sig")):
    if r["product_id"] in ("AMT", "SPG", "DLR"):
        try: OUR[r["product_id"]].append((datetime.date.fromisoformat(r["ex_date"]), float(r["total_per_share"] or r["income"] or 0)))
        except Exception: pass
def our_match(tk, d, amt, tol_days=6):
    return any(abs((x - d).days) <= tol_days and abs(y - amt) < 0.0051 for x, y in OUR[tk])
def mdy(s):
    m, d, y = s.split("/"); return datetime.date(int(y), int(m), int(d))
rows = []; rep = []; out = []
ROW = re.compile(r"(\d\d/\d\d/\d{4}) (\d\d/\d\d/\d{4}) -?\$?\s?([\d.]+)\*? -?\$?\s?([\d.]+) -?\$?\s?([\d.]+)")
for f in sorted(glob.glob(os.path.join(M, "*"))):
    b = os.path.basename(f)
    try: raw = raw_text(f); t = flat(raw)
    except Exception as e: rep.append([b, "", "", "not parsed", "unreadable: %s" % str(e)[:60], sha(f)]); continue
    tk = "AMT" if "03027X100" in t else "SPG" if "828806109" in t else "DLR" if "253868103" in t else None
    ym = re.search(r"for (?:its )?(\d{4}) distributions", t, re.I) or re.search(r"tax treatment of its (\d{4}) dividends", t) or re.search(r"(\d{4}) year-end tax reporting", t)
    yr = int(ym.group(1)) if ym else None
    h = sha(f)
    if not tk or not yr: rep.append([b, tk or "", yr or "", "not parsed", "ticker or year not identified from the content (no common-stock CUSIP / title year)", h]); continue
    checks = []; ok = True; q = o = None; ev = ""
    if tk == "AMT":
        i = t.find("03027X100"); j = min([k for k in (t.find("CUSIP", i + 10), t.find("About American Tower", i)) if k > 0] or [len(t)])
        blk = t[i:j]; rr = ROW.findall(blk)
        if not rr: rep.append([b, tk, yr, "not parsed", "no payment rows in the common-stock block", h]); continue
        cash = sum(float(x[2]) for x in rr); o = sum(float(x[3]) for x in rr); q = sum(float(x[4]) for x in rr)
        # C1 ordinary = qualified + 199A (2018+: the 199A figure is the 5th number of the row in 2018-2020 and 2021+ layouts differ; check on the notice text)
        c1 = None
        if yr >= 2018:
            hit = 0
            for mrow in re.finditer(r"(\d\d/\d\d/\d{4}) (\d\d/\d\d/\d{4}) ((?:-?\$?\s?\d+\.\d+\*? ?){4,7})", blk):
                nums = [float(z) for z in re.findall(r"\d+\.\d+", mrow.group(3))]          # cash, ordinary, qualified, then the later columns (199A is one of them)
                if len(nums) >= 4 and any(abs(nums[1] - nums[2] - c) < 0.000002 for c in nums[3:]): hit += 1
            c1 = (hit == len(rr) and hit > 0)
            checks.append("C1 ordinary=qualified+199A on %d of %d rows" % (hit, len(rr))); ok &= bool(c1)
        m4 = sum(1 for x in rr if our_match("AMT", mdy(x[0]), float(x[2])))
        checks.append("C4 %d of %d cash amounts found in our table" % (m4, len(rr)))
        ev = "AMT notice %d: %d payment rows, cash %.6f, ordinary %.6f, qualified %.6f" % (yr, len(rr), cash, o, q)
        final = "final" if "final income allocations" in t else "stated as year-end tax reporting information"
        defin = "company tax notice (%s): qualified taxable dividends / ordinary taxable dividends of the common stock, tax year %d (qualified is included in ordinary)" % (final, yr)
    elif tk == "SPG":
        i = t.find("828806109"); j = t.find("CUSIP", i + 10); blk = t[i:j if j > 0 else len(t)]
        def line(label):
            m = re.search(label + r"[^$]*?((?:\$ ?-?[\d.]+ ?){4,5})", blk)
            return [float(x) for x in re.findall(r"[\d.]+", m.group(1))] if m else None
        ordl, ql, l199 = line(r"Taxable Ordinary Dividends"), line(r"Qualified Dividends"), line(r"Section 199A Dividends \(1\)")
        if not (ordl and ql and len(ordl) >= 5 and len(ql) >= 5): rep.append([b, tk, yr, "not parsed", "Totals column not found", h]); continue
        o, q = ordl[4], ql[4]
        okc2 = abs(sum(ordl[:4]) - o) < 0.00002 and abs(sum(ql[:4]) - q) < 0.00002; checks.append("C2 quarters sum to Totals: %s" % okc2); ok &= okc2
        if l199 and len(l199) >= 5:
            c1 = abs(o - q - l199[4]) < 0.00002; checks.append("C1 ordinary=qualified+199A: %s" % c1); ok &= c1
        ev = "SPG notice %d common stock: ordinary Totals %.6f, qualified Totals %.6f" % (yr, o, q)
        tot = re.search(r"Total Distribution per Share[^$]*\$ ?([\d.]+) \$ ?([\d.]+) \$ ?([\d.]+) \$ ?([\d.]+)", blk)
        if tot:      # C4 for SPG: each quarterly cash amount against our own SPG payments (ex-date in the tax year or the January after)
            amts = [float(x) for x in tot.groups()]
            m4 = sum(1 for a in amts if any(abs(y_ - a) < 0.0051 and x_.year in (yr, yr + 1) for x_, y_ in OUR["SPG"]))
            checks.append("C4 %d of %d cash amounts found in our table" % (m4, len(amts)))
        else: checks.append("C4 not run (cash row not read)")
        defin = "company tax notice (year-end tax reporting information): qualified dividends / taxable ordinary dividends of the common stock, tax year %d (qualified is included in ordinary)" % yr
    else:   # DLR
        i = t.find("253868103"); j = t.find("CUSIP", i + 10); blk = raw[raw.find("253868103"):]
        blk = re.split(r"CUSIP #", blk)[0]            # the text starts right after the common-stock 'CUSIP #'; cut at the next CUSIP (preferred stock)
        sent = re.search(r"\$([\d.]+) per share \((\d+)%\) as ordinary income", t)
        # values after the table header, one per line in the raw text
        body = re.sub(r"[ ?]", "", blk); lines = [x.strip() for x in body.split("\n")]
        vals = [x for x in lines if re.fullmatch(r"\$?\(?-?[\d,]*\.?\d*\)?-?|\$-", x) and x not in ("", "$", "-")]
        dates = [x for x in lines if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", x)]
        nrows = len(dates) // 2
        # data start: first date line; numbers after it
        k0 = lines.index(dates[0]); data = []
        for x in lines[k0:]:
            if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", x): continue
            if re.fullmatch(r"\$-|\$\s?[\d,]+\.\d+", x): data.append(0.0 if x == "$-" else float(x.replace("$", "").replace(",", "")))
            elif x.startswith("(1)") or x.startswith("Please note"): break
        # row pairs (two dates then ncol values); the totals row has no dates
        ncol = len(data) // (nrows + 1) if nrows else 0
        has_box3 = "Box 3" in body
        if ncol * (nrows + 1) != len(data) or ncol < 9 or not sent: rep.append([b, tk, yr, "not parsed", "table not recognised (%d values for %d rows)" % (len(data), nrows), h]); continue
        rowsv = [data[r * ncol:(r + 1) * ncol] for r in range(nrows)]; totv = data[nrows * ncol:]
        o, q = totv[2], totv[3]
        c2 = abs(sum(r[2] for r in rowsv) - o) < 0.00003 and abs(sum(r[3] for r in rowsv) - q) < 0.00003; checks.append("C2 quarterly rows sum to the total row: %s" % c2); ok &= c2
        c3 = abs(float(sent.group(1)) - o) < 0.000002; checks.append("C3 Box 1a total %.6f = ordinary income in the notice's sentence %s: %s" % (o, sent.group(1), c3)); ok &= c3
        c5 = ncol - 1 - (2 if True else 0)
        i5 = ncol - 3          # Box 5 (Section 199A) is third from the end in both layouts (2022 has an extra Box 3 earlier; the two Section 1061 columns come last)
        c1 = all(abs(r[2] - r[3] - r[i5]) < 0.000002 for r in rowsv); checks.append("C1 Box 1a = Box 1b + Box 5 (199A) on every quarter: %s" % c1); ok &= c1
        if q == 0.0: checks.append("zero printed as '$-' accepted because Box 5 (199A) equals Box 1a in every quarter: %s" % all(abs(r[2] - r[i5]) < 0.000002 for r in rowsv))
        ev = "DLR notice %d: Box 1a total %.6f, Box 1b total %.6f" % (yr, o, q)
        defin = "company tax notice (preliminary: the notice says the company's tax return for the year was not yet filed): Box 1b qualified dividend / Box 1a ordinary dividend of the common stock, tax year %d (Box 1b is part of Box 1a)" % yr
        m4 = 0
        for r_i in range(nrows):
            d = mdy(dates[2 * r_i]); m4 += 1 if our_match("DLR", d, rowsv[r_i][0], 20) else 0
        checks.append("C4 %d of %d cash amounts found in our table" % (m4, nrows))
    share = q / o if o else None
    c5ok = share is not None and 0 <= share <= 0.10; checks.append("C5 share in 0..10%%: %s" % c5ok); ok &= c5ok
    if ok:
        out.append([tk, yr, "%.4f" % share, defin, "%s (%s; sha256 %s...): %s" % (b, "saved in manual folder", h[:12], ev)])
        rep.append([b, tk, yr, "parsed", "share %.4f; %s | %s" % (share, ev, " | ".join(checks)), h])
    else: rep.append([b, tk, yr, "BLOCKED by a check", " | ".join(checks), h])
# provenance: hash every manual file into DOWNLOAD_LOG.csv unless already logged
log = os.path.join(N, "DOWNLOAD_LOG.csv"); logged = open(log, encoding="utf-8").read()
with open(log, "a", newline="", encoding="utf-8") as fh:
    lw = csv.writer(fh)
    for f in sorted(glob.glob(os.path.join(M, "*"))):
        h = sha(f)
        if h in logged: continue
        lw.writerow(["", "", "", "saved by user from the company site, URL not recorded: " + os.path.basename(f), os.path.getsize(f), h, datetime.datetime.utcfromtimestamp(os.path.getmtime(f)).strftime("%Y-%m-%dT%H:%M:%SZ")])
os.makedirs(os.path.join(PF, "other"), exist_ok=True)
seen = {}
for r in out: seen[(r[0], r[1])] = r
with open(os.path.join(PF, "other", "reit_notice_manual_shares.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year", "share", "definition", "source"]); w.writerows(sorted(seen.values()))
with open(os.path.join(N, "PARSE_REPORT_manual.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["file", "ticker", "year", "result", "note", "sha256"]); w.writerows(rep)
for r in rep: print(r[:5])
print("files:", len(rep), "parsed:", sum(1 for r in rep if r[3] == "parsed"))
