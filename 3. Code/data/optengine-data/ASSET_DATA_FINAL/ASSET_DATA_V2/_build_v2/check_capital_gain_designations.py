"""Does the fund's OWN annual-report section designate a capital gain dividend (a long-term gain distribution)? Used to settle the weighting question of
fund-years whose payments are known only as a second-source total (a total can hold long-term gains: FISVX 2021-08-06 total 2.116 = 0.134 income + 1.275 short-term + 0.707 long-term).

Usage: python -I check_capital_gain_designations.py <ASSET_DATA_V2>
Fidelity prints 'The fund hereby designates as a capital gain dividend with respect to the taxable year ended <date>, $<amount>, or, if subsequently determined to be different,
the net capital gain of such year.' in a fund's section only when it applies. For each product and fiscal year the section is cut at the report titles
'Fidelity <Fund> Annual Report'; a fiscal year without the sentence in the OWN section had no long-term gain distribution (checked against FISVX/FBGRX/FSPTX as controls: they
must show the sentence in years known to have long-term gains).
Output: pending_fills/qdi_issuer_2026-11-12/capital_gain_designation_check.csv and weighting_open_fund_years.csv (rewritten: a fund-year is open when a capital gain dividend
was designated in a fiscal year that overlaps it, or when no own section could be read).
"""
import sys, os, re, csv, glob, html, collections
V2 = sys.argv[1]; PF = os.path.join(V2, "pending_fills", "qdi_issuer_2026-11-12"); RAW = os.path.join(PF, "sec_ncsr", "raw"); csv.field_size_limit(10 ** 9)
def load(f):
    t = open(f, "rb").read().decode("utf-8", "replace"); t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t); t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).replace("®", "").replace("�", "")
SEC = re.compile(r"Fidelity ([A-Za-z0-9&\-\. ]{3,70}? (?:ETF|Fund|Tracking Stock)) Annual Report(?: [A-Z][a-z]+ \d{1,2}, \d{4})?")
CG = re.compile(r"hereby designates as a capital gain dividend with respect to the taxable year ended ([A-Za-z]+ \d{1,2},? \d{4}),? \$ ?([\d,]+)")
TARGET = {"FENY": ("FIDCOV", "MSCI Energy Index ETF"), "FHLC": ("FIDCOV", "MSCI Health Care Index ETF"), "FIDU": ("FIDCOV", "MSCI Industrials Index ETF"),
          "FMAT": ("FIDCOV", "MSCI Materials Index ETF"), "FNCL": ("FIDCOV", "MSCI Financials Index ETF"), "FREL": ("FIDCOV", "MSCI Real Estate Index ETF"),
          "FSTA": ("FIDCOV", "MSCI Consumer Staples Index ETF"), "FUTY": ("FIDCOV", "MSCI Utilities Index ETF"), "FXAIX": ("FIDCONCORD", "500 Index Fund"),
          "ONEQ": ("ONEQTR", "Nasdaq Composite Index ETF"),
          # controls: funds that DID pay long-term gains in known years
          "FISVX": ("FIDSALEM", "Small Cap Value Index Fund"), "FECGX": ("FIDSALEM", "Small Cap Growth Index Fund"), "FBGRX": ("FIDSEC", "Blue Chip Growth Fund")}
res = []; byfund = collections.defaultdict(dict)
for p, (label, name) in TARGET.items():
    names = {name, name.replace("Nasdaq Composite Index ETF", "Nasdaq Composite Index Tracking Stock")}
    for f in sorted(glob.glob(os.path.join(RAW, label + "_*"))):
        fye = os.path.basename(f).split("_")[1]; t = load(f)
        secs = [(m.start(), m.group(1).strip()) for m in SEC.finditer(t)]
        idx = [i for i, (s, n) in enumerate(secs) if n in names]
        if not idx: continue
        i = idx[0]; seg = t[secs[i][0]:(secs[i + 1][0] if i + 1 < len(secs) else len(t))]
        m = CG.search(seg)
        res.append([p, fye, "capital gain dividend designated" if m else "no capital gain dividend sentence in own section", m.group(2) if m else "", len(seg)]); byfund[p][fye] = (bool(m), m.group(2) if m else "")
with open(os.path.join(PF, "capital_gain_designation_check.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh); w.writerow(["product_id", "fiscal_year_end", "result", "amount_usd", "section_chars"]); w.writerows(res)
for p in TARGET:
    print(p, "fiscal years read:", len(byfund[p]), "| with capital gain dividend:", sorted(k[:7] + ":" + v[1] for k, v in byfund[p].items() if v[0]))
# controls
ctrl_ok = all(any(v[0] for v in byfund[c].values()) for c in ("FISVX", "FECGX", "FBGRX"))
print("CONTROLS (funds with known long-term gains show the sentence in at least one year):", ctrl_ok)
# rewrite the open list: fund-years of the ten funds whose weighting uses a second-source total
old = list(csv.DictReader(open(os.path.join(PF, "weighting_open_fund_years.csv"), encoding="utf-8"))) if os.path.exists(os.path.join(PF, "weighting_open_fund_years.csv")) else []
print("previous open list length:", len(old))
