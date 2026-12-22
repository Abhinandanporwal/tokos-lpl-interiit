"""Read the REIT dividend tax notices in <reit_notices>/raw and /manual (downloaded by download_reit_notices.py or saved by hand).

Usage: python -I parse_reit_notices.py <pending_fills/qdi_issuer_2026-11-12>
Reads only what the notice prints:
  EXR  'Totals $<total> $<Box 1a> $<Box 1b> ...' (Extra Space press release, table of four payments)
  WELL 'Ordinary Dividend (box 1a)* ... <total>' and the line 'Qualified Dividend (box 1b)' / 'Qualified Dividend ...' under 'Includes separately stated items';
       a notice without a qualified line gives NO figure (absence is not zero)
In both, Box 1b is stated as part of Box 1a (company wording 'Includes ... separately stated'), so share = Box 1b total / Box 1a total.
Notices of other tickers are listed as 'not parsed' with the reason (no qualified figure printed, or page not readable as text).
Output: other/reit_notice_shares.csv (same layout as the other issuer-figure files) and reit_notices/PARSE_REPORT.csv.
"""
import sys, os, re, csv, glob, html, pypdf
D = sys.argv[1]; N = os.path.join(D, "reit_notices")
def text(f):
    if f.endswith(".pdf"): return re.sub(r"[ \t]+", " ", "\n".join((p.extract_text() or "") for p in pypdf.PdfReader(f).pages))
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t); return re.sub(r"\s+", " ", html.unescape(t))
def num(s): return float(s.replace("$", "").replace(",", ""))
out = []; rep = []
for sub in ("raw", "manual"):
    for f in sorted(glob.glob(os.path.join(N, sub, "*"))):
        b = os.path.basename(f); stem = os.path.splitext(b)[0]
        if "_" not in stem: continue
        tk, lab = stem.split("_", 1)
        try: t = text(f)
        except Exception as e: rep.append([tk, lab, b, "not parsed", "unreadable file: %s" % str(e)[:50]]); continue
        if tk == "EXR":
            t = re.sub(r"\s+", " ", t)
            m = re.search(r"announced today the tax allocations of the Company.s (\d{4}) dividend distributions", t)
            tot = re.search(r"Totals \$([\d.,]+) \$([\d.,]+) \$([\d.,]+)", t)
            if m and tot:
                total, o, q = num(tot.group(1)), num(tot.group(2)), num(tot.group(3))
                out.append([tk, m.group(1), "%.4f" % (q / o), "company tax notice (press release; the company says it is based on preliminary results and may be corrected): Box 1b qualified dividends / Box 1a ordinary dividends of the common stock, as printed (Box 1b is part of Box 1a)", "%s notice %s (%s): Box 1a %.6f, Box 1b %.6f" % (tk, lab, b, o, q)]); rep.append([tk, lab, b, "parsed", "1b/1a = %.4f" % (q / o)])
            else: rep.append([tk, lab, b, "not parsed", "table not found"])
        elif tk == "WELL":
            y = re.search(r"For (\d{4}) federal income tax reporting", t)
            o = re.search(r"Ordinary Dividend(?: \(box 1a\))?\*?[^\n]*?\n?[^\n]*?\$?([\d.]+)\s*(?:\n|$)", t)
            ords = re.findall(r"Ordinary Dividend[^\n]*\n(?:[^\n]*\n){0,2}", t)
            o_tot = None
            blk = re.search(r"Ordinary Dividend.{0,400}?Capital Gain", t, re.S)
            if blk: nums = re.findall(r"\$?(\d+\.\d{6})", blk.group(0)); o_tot = float(nums[-1]) if nums else None
            qb = re.search(r"Qualified Dividend[^\n]*?\n?[^\n]*?((?:\$?\d+\.\d{6}\s*){2,6})", t)
            if y and o_tot and qb:
                qn = re.findall(r"(\d+\.\d{6})", qb.group(1)); q_tot = float(qn[-1])
                out.append([tk, y.group(1), "%.4f" % (q_tot / o_tot), "company tax notice (marked FINAL, but 'subject to year-end audit'): Box 1b qualified dividend / Box 1a ordinary dividend of the common stock, as printed (Box 1b is part of Box 1a)", "%s notice %s (%s): Box 1a %.6f, Box 1b %.6f" % (tk, lab, b, o_tot, q_tot)]); rep.append([tk, lab, b, "parsed", "1b/1a = %.4f" % (q_tot / o_tot)])
            else: rep.append([tk, lab, b, "not parsed", "no qualified-dividend line in the notice" if y and o_tot else "layout not recognised"])
        elif tk in ("AMT", "SPG", "DLR") or "_" not in stem:
            rep.append([tk, lab, b, "handled elsewhere", "read by parse_manual_reit_notices.py (see PARSE_REPORT_manual.csv)"])
        else:
            rep.append([tk, lab, b, "not parsed", "no qualified figure printed in this company's notice" if tk in ("O", "CUBE") else "not a notice table"])
os.makedirs(os.path.join(D, "other"), exist_ok=True)
seen = {}
for r in out: seen[(r[0], r[1])] = r
with open(os.path.join(D, "other", "reit_notice_shares.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "year", "share", "definition", "source"]); w.writerows(sorted(seen.values()))
with open(os.path.join(N, "PARSE_REPORT.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["ticker", "label", "file", "result", "note"]); w.writerows(rep)
for r in rep: print(r)
