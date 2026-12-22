"""FSPTX: compare our income / short-term / long-term split with the fund's own Financial Highlights, per fiscal year, as RATIOS (immune to the 10-for-1 split of 2018-08-10).

Usage: python -I check_fsptx_highlights.py <ASSET_DATA_V2>
Highlights (Fidelity Select Portfolios N-CSR, fiscal year ends in February, fund = 'Technology Portfolio'): per share 'Distributions from net investment income' and
'Distributions from net realized gain' for the last five fiscal years; a report prints the numbers on the share basis of its date, so every fiscal year is taken from the NEWEST report that
prints it. Ours: sum over the fiscal year of income, short-term gain and long-term gain in our table (split-adjusted). Compared:
  realized-gain share  = gain / (income + gain)        highlights vs ours (ours: stg + ltg)
Fidelity's per-share income row is net investment income; its realized-gain row holds short- and long-term gains together, so the comparison is on the combined gain.
A year agrees when the two realized-gain shares differ by at most 0.02. Output pending_fills/qdi_issuer_2026-11-12/fsptx_highlights_check.csv.
"""
import re, glob, html, sys, os, csv, datetime
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills", "qdi_issuer_2026-11-12"); RAW = os.path.join(PF, "sec_ncsr", "raw"); csv.field_size_limit(10 ** 9)
def load(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", html.unescape(t)).replace("\u00ae", "")
    t = re.sub(r"(?<!\S)\ufffd(?!\S)", "-", t)       # the report prints a dash as a lone replacement character: keep it as '-' (nil), then drop the rest (inside words)
    return t.replace("\ufffd", "")
TOK = re.compile(r"\(?\d*\.\d+\)?|[-–—]")    # a figure or a dash (hyphen, en dash, em dash = nil); footnote letters (A, B, C ...) are not tokens
def vals(chunk): return [0.0 if x in "-–—" else float("0" + x.strip("()")) for x in TOK.findall(chunk)]
hl = {}                                    # fiscal year -> (income, gain, report fye)
for f in sorted(glob.glob(os.path.join(RAW, "FIDSELECT_*-02-*"))):
    fye = os.path.basename(f).split("_")[1]; t = load(f)
    for m in re.finditer(r"Technology Portfolio Years? ended (?:February|Feb\.?) \d+,? (20\d\d.{0,60}?) Selected Per.{0,3}Share Data.{0,900}?Distributions from net investment income (.{0,80}?) Distributions from net realized gain (.{0,80}?) Total distributions", t):
        yrs = re.findall(r"\b(20\d\d)\b", m.group(1)); inc = vals(m.group(2)); gain = vals(m.group(3))
        if len(yrs) == len(inc) == len(gain):
            for y, i_, g_ in zip(yrs, inc, gain): hl[int(y)] = (i_, g_, fye)       # later reports overwrite earlier ones: newest basis
        else: print("COUNT MISMATCH", fye, yrs, inc, gain)
ours = {}
for r in csv.DictReader(open(os.path.join(V2, "02_ETFs_and_mutual_funds", "distributions.csv"), encoding="utf-8-sig")):
    if r["product_id"] != "FSPTX": continue
    d = datetime.date.fromisoformat(r["ex_date"]); fy = d.year if d.month <= 2 else d.year + 1
    a = ours.setdefault((fy, r["ex_date"]), [0.0, 0.0, 0.0])
    for k, c in enumerate(("income", "short_term_capital_gain", "long_term_capital_gain")):
        try: a[k] = max(a[k], float(r[c])) if (r[c] or "").strip() else a[k]
        except Exception: pass
fyo = {}
for (fy, ex), a in ours.items():
    b = fyo.setdefault(fy, [0.0, 0.0, 0.0, 0])
    b[0] += a[0]; b[1] += a[1]; b[2] += a[2]; b[3] += 1
rows = []
for fy in sorted(set(hl) | set(fyo)):
    h = hl.get(fy); o = fyo.get(fy)
    if not h or not o: rows.append([fy, h and "%.3f/%.3f" % h[:2] or "", o and "%.4f/%.4f/%.4f" % tuple(o[:3]) or "", "", "", "not in both"]); continue
    hs = h[1] / (h[0] + h[1]) if (h[0] + h[1]) > 0 else None; os_ = (o[1] + o[2]) / (o[0] + o[1] + o[2]) if (o[0] + o[1] + o[2]) > 0 else None
    ok = hs is not None and os_ is not None and abs(hs - os_) <= 0.02
    if h[0] + h[1] < 0.005 and o[0] + o[1] + o[2] < 0.005:        # the report rounds to zero and ours is below half a cent: no ratio exists, amounts agree
        rows.append([fy, "%.3f / %.3f" % (h[0], h[1]), "%.4f / %.4f / %.4f (%d payments)" % (o[0], o[1], o[2], o[3]), "", "", "agree (both round to zero)"]); continue
    rows.append([fy, "%.3f / %.3f" % (h[0], h[1]), "%.4f / %.4f / %.4f (%d payments)" % (o[0], o[1], o[2], o[3]), "%.3f" % hs if hs is not None else "", "%.3f" % os_ if os_ is not None else "", "agree" if ok else "DISAGREE"])
with open(os.path.join(PF, "fsptx_highlights_check.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["fiscal_year_ended_feb", "highlights_income / realized_gain_per_share", "ours_income / short_term / long_term (sum of payments)", "realized_gain_share_highlights", "realized_gain_share_ours", "check"]); w.writerows(rows)
for r in rows: print(r)
print("highlights years read:", sorted(hl))

