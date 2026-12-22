"""ONEQ: is the realized gain of FY2020 (Nov 30, 2020) all long-term, according to the fund's own tax-character notes?

Usage: python -I check_oneq_tax_character.py <pending_fills/qdi_issuer_2026-11-12>
Reads, in each ONEQTR N-CSR (single-fund reports, fiscal years ending Nov 30, 2016-2025), the sentence 'The tax character of distributions paid was as follows:' and its table (Ordinary Income,
Long-term Capital Gains, Total; dollars). PASS when
  (1) the FY2020 table has a Long-term Capital Gains line and NO short-term line, and ordinary + long-term = total;
  (2) a long-term gain appears in FY2020 only (every other fiscal year printed in the ten reports has Ordinary Income only, or a dash on the gain line), which matches the per-share Financial Highlights
      (realized gain 0.32 per share in FY2020, none in the other years: realized_gain_distributions_per_share.csv);
  (3) informational, not a test: LTCG dollars / 0.32 per share = implied shares at the December 2019 record date, compared with the shares outstanding at Nov 30, 2019 printed in the FY2019 report
      (6,460,000 shares on the share basis of that report; the fund later split its shares, so the two numbers differ by the split factor and by flows).
(A dollar-ratio test of gain / total against the per-share highlights was tried first and withdrawn: the dollar totals depend on the shares outstanding at each payment date, the highlights do not.)
Output oneq_tax_character_check.csv.
"""
import sys, os, re, csv, html, glob, collections
PF = sys.argv[1]; RAW = os.path.join(PF, "sec_ncsr", "raw")
def txt(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t); return re.sub(r"\s+", " ", html.unescape(t))
years = {}                     # fiscal year -> dict(ord, lt, st, total, source)
for f in sorted(glob.glob(os.path.join(RAW, "ONEQTR_*"))):
    t = txt(f); m = re.search(r"tax character of distributions paid was as follows: November 30, (\d{4}) November 30, (\d{4})(.{0,200})", t)
    if not m: continue
    y1, y2, body = int(m.group(1)), int(m.group(2)), m.group(3)
    body = re.split(r"\d\. [A-Z]|Delayed Delivery|Restricted Securities|New Rule|New Accounting|FASB|Derivative", body)[0]           # the table ends where the next note starts
    def cols(label):
        r = re.search(label + r"\s+((?:\$ ?[\d,]{5,}|[\d,]{5,}|\?|-|\u2013)(?:\s+(?:\$ ?[\d,]{5,}|[\d,]{5,}|\?|-|\u2013))?)", body)
        if not r: return None
        toks = re.findall(r"[\d,]{5,}|\?|-|\u2013", r.group(1)); vals = [float(x.replace(",", "")) if x not in ("?", "-", "\u2013") else 0.0 for x in toks]
        return vals
    o, lt, st, tot = cols(r"Ordinary Income"), cols(r"Long.{1,2}term Capital Gains"), cols(r"Short.{1,2}term Capital Gains"), cols(r"Total")
    for i, y in enumerate((y1, y2)):
        if o and len(o) > i: years[y] = dict(ord=o[i], lt=(lt[i] if lt and len(lt) > i else None), st=(st[i] if st and len(st) > i else None), total=(tot[i] if tot and len(tot) > i else o[i]), src=os.path.basename(f), has_lt_line=lt is not None, has_st_line=st is not None)
rows = []; ok = True
for y in sorted(years):
    a = years[y]; rows.append(["FY%d" % y, a["ord"], a["lt"] if a["lt"] is not None else "(no line)", a["st"] if a["st"] is not None else "(no line)", a["total"], a["src"]])
a20 = years.get(2020)
if not a20 or not a20["has_lt_line"] or a20["has_st_line"] or abs(a20["ord"] + (a20["lt"] or 0) - a20["total"]) > 1: ok = False
lt_years = sorted(y for y, a in years.items() if (a["lt"] or 0) > 0)
if lt_years != [2020]: ok = False
hl = collections.defaultdict(float)
for r in csv.DictReader(open(os.path.join(PF, "realized_gain_distributions_per_share.csv"), encoding="utf-8")):
    if r["product_id"] == "ONEQ": hl[int(r["fiscal_year"])] = float(r["realized_gain_per_share"] or 0)
hl_years = sorted(y for y, g in hl.items() if g > 0)
if hl_years != [2020]: ok = False
implied = (a20["lt"] / 0.32) if a20 and a20["lt"] else None
summary = [["fiscal years read from the notes", sorted(years)], ["years with a long-term capital gain in the notes", lt_years], ["years with a realized gain in the Financial Highlights", hl_years],
           ["FY2020 note: ordinary / long-term / short-term line / total", "%s / %s / %s / %s" % (a20["ord"], a20["lt"], "present" if a20["has_st_line"] else "none printed", a20["total"]) if a20 else "not read"],
           ["informational: implied shares at the Dec 2019 record date (LTCG $ / 0.32 per share, post-split basis)", "%.0f" % implied if implied else ""], ["informational: shares outstanding Nov 30, 2019 (FY2019 report, pre-split basis)", "6,460,000"],
           ["RESULT", "PASS: the FY2020 realized gain is long-term (the note prints no short-term line) and no other year has a gain, in the notes and in the highlights" if ok else "FAIL"]]
with open(os.path.join(PF, "oneq_tax_character_check.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["fiscal_year", "ordinary_income_$", "long_term_capital_gains_$", "short_term_capital_gains_$", "total_$", "report"]); w.writerows(rows)
    w.writerow([]); w.writerow(["summary", "value"]); w.writerows(summary)
for r in rows: print(r)
for r in summary: print(r)
